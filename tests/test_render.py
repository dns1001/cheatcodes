import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "cc-setup", "scripts")
sys.path.insert(0, SCRIPTS)
import render  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "opencode")
MODELS = ["--model", "frontier=FRONTIER_MODEL", "--model", "standard=STANDARD_MODEL", "--model", "utility=UTILITY_MODEL"]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = render.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()

    def read(self, *parts):
        with open(os.path.join(self.home, *parts), encoding="utf-8") as handle:
            return handle.read()

    def test_opencode_matches_reference_profiles(self):
        # The fixtures are a working OpenCode setup. Rendered profiles match it except for
        # the shell rules added since: read workers deny `git diff --no-index`, and every
        # worker denies commands that name a protected file.
        code, _, _ = run("render", "--home", self.home, "--harness", "opencode", *MODELS, "--effort", "standard=medium")
        self.assertEqual(code, 0)
        secret_lines = [f"    {render.yaml_key(p)}: {a}" for p, a in render.secret_command_rules(render.load_json("policy.json"))]
        added = {'    "*--no-index*": deny', *secret_lines}
        for name in sorted(os.listdir(FIXTURES)):
            with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
                expected = handle.read()
            rendered = self.read(".config", "opencode", "agents", name)
            self.assertIn("\n".join(secret_lines) + "\n---", rendered, name)
            self.assertEqual(name.endswith("-read.md"), '"*--no-index*": deny' in rendered, name)
            kept = "".join(line for line in rendered.splitlines(keepends=True) if line.rstrip("\n") not in added)
            self.assertEqual(kept, expected, name)

    def test_every_harness_renders_six_profiles(self):
        expected = {
            "opencode": (".config/opencode/agents", ".md"),
            "claude-code": (".claude/agents", ".md"),
            "codex": (".codex/agents", ".toml"),
            "cursor": (".cursor/agents", ".md"),
            "copilot": (".copilot/agents", ".agent.md"),
        }
        for harness, (folder, ext) in expected.items():
            code, _, _ = run("render", "--home", self.home, "--harness", harness, *MODELS)
            self.assertEqual(code, 0, harness)
            names = sorted(os.listdir(os.path.join(self.home, folder)))
            self.assertEqual(len(names), 6, harness)
            self.assertTrue(all(n.startswith("cc-") and n.endswith(ext) for n in names), names)
        self.assertTrue(os.path.exists(os.path.join(self.home, ".config", "cheatcodes", "guard.py")))

    def test_codex_profiles_are_valid_toml(self):
        try:
            import tomllib
        except ImportError:
            self.skipTest("tomllib requires Python 3.11")
        run("render", "--home", self.home, "--harness", "codex", *MODELS, "--effort", "frontier=high")
        data = tomllib.loads(self.read(".codex", "agents", "cc-frontier-read.toml"))
        self.assertEqual(data["model"], "FRONTIER_MODEL")
        self.assertEqual(data["model_reasoning_effort"], "high")
        self.assertIn("read-only", data["developer_instructions"])

    def test_read_profiles_cannot_edit(self):
        run("render", "--home", self.home, "--harness", "claude-code", "--harness", "cursor", "--harness", "copilot", *MODELS)
        claude = self.read(".claude", "agents", "cc-standard-read.md")
        self.assertIn("tools: Read, Glob, Grep, Bash, Skill\n", claude)
        self.assertIn("guard.py\" read'", claude)
        self.assertIn("tools: Read, Glob, Grep, Bash, Skill, Edit, Write\n", self.read(".claude", "agents", "cc-standard-write.md"))
        self.assertIn("readonly: true", self.read(".cursor", "agents", "cc-standard-read.md"))
        self.assertIn("tools: ['read', 'search', 'execute']\n", self.read(".copilot", "agents", "cc-standard-read.agent.md"))

    def test_unset_tiers_inherit(self):
        run("render", "--home", self.home, "--harness", "opencode", "--harness", "claude-code", "--harness", "cursor")
        self.assertNotIn("model:", self.read(".config", "opencode", "agents", "cc-utility-read.md"))
        self.assertIn("model: inherit", self.read(".claude", "agents", "cc-utility-read.md"))
        self.assertIn("model: inherit", self.read(".cursor", "agents", "cc-utility-read.md"))

    def test_edited_profiles_are_not_overwritten(self):
        run("render", "--home", self.home, "--harness", "claude-code", *MODELS)
        path = os.path.join(self.home, ".claude", "agents", "cc-frontier-read.md")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("local tweak\n")
        code, _, err = run("render", "--home", self.home, "--harness", "claude-code", "--model", "frontier=OTHER")
        self.assertEqual(code, 1)
        self.assertIn("cc-frontier-read.md", err)
        self.assertIn("local tweak", self.read(".claude", "agents", "cc-frontier-read.md"))
        self.assertIn("model: OTHER", self.read(".claude", "agents", "cc-frontier-write.md"))
        code, _, _ = run("render", "--home", self.home, "--harness", "claude-code", "--model", "frontier=OTHER", "--force")
        self.assertEqual(code, 0)
        self.assertNotIn("local tweak", self.read(".claude", "agents", "cc-frontier-read.md"))

    def test_from_config_rerenders_saved_choices(self):
        run("render", "--home", self.home, "--harness", "cursor", *MODELS, "--effort", "standard=low")
        os.remove(os.path.join(self.home, ".cursor", "agents", "cc-standard-write.md"))
        code, _, _ = run("render", "--home", self.home, "--from-config")
        self.assertEqual(code, 0)
        self.assertIn("model: STANDARD_MODEL[effort=low]", self.read(".cursor", "agents", "cc-standard-write.md"))
        config = json.loads(self.read(".config", "cheatcodes", "config.json"))
        self.assertEqual(config["harnesses"]["cursor"]["models"]["frontier"], "FRONTIER_MODEL")

    def test_project_scope_uses_repository_paths(self):
        project = tempfile.mkdtemp()
        code, _, _ = run("render", "--home", self.home, "--scope", "project", "--project-dir", project, "--harness", "claude-code", "--harness", "copilot", *MODELS)
        self.assertEqual(code, 0)
        with open(os.path.join(project, ".claude", "agents", "cc-standard-read.md"), encoding="utf-8") as handle:
            self.assertIn('"$CLAUDE_PROJECT_DIR/.cheatcodes/guard.py" read', handle.read())
        self.assertTrue(os.path.exists(os.path.join(project, ".github", "agents", "cc-standard-read.agent.md")))
        self.assertTrue(os.path.exists(os.path.join(project, ".cheatcodes", "guard.py")))
        with open(os.path.join(project, ".cheatcodes", "config.json"), encoding="utf-8") as handle:
            config = json.load(handle)
        self.assertIn(os.path.join(".claude", "agents", "cc-standard-read.md"), config["files"])

    def test_doctor_reports_installation(self):
        run("render", "--home", self.home, "--harness", "codex", *MODELS)
        code, out, _ = run("doctor", "--home", self.home)
        self.assertEqual(code, 0)
        self.assertIn("ok cc-frontier-read.toml", out)
        self.assertIn("read-only: advisory", out)


if __name__ == "__main__":
    unittest.main()
