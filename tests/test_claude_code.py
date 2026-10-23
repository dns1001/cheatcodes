"""Offline checks of the Claude Code setup: profile format, hook wiring, settings merge, plugin.

The rendered hook commands are executed as Claude Code would run them, so these tests cover
the path from frontmatter to guard decision without calling a model. The end-to-end run
against the real CLI lives in test_claude_code_e2e.py.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "cc-setup", "scripts"))
import render  # noqa: E402

try:
    import yaml
except ImportError:  # PyYAML is optional; frontmatter parsing tests skip without it
    yaml = None

# Subagent frontmatter fields documented for Claude Code; unknown fields are silently ignored there.
DOCUMENTED_FIELDS = {
    "name", "description", "tools", "disallowedTools", "model", "permissionMode", "maxTurns",
    "autoCompactWindow", "skills", "mcpServers", "hooks", "memory", "background", "omitClaudeMd",
    "effort", "isolation", "color", "initialPrompt", "experimental",
}
PROFILES = ["cc-frontier-read", "cc-frontier-write", "cc-standard-read", "cc-standard-write", "cc-utility-read", "cc-utility-write"]
MODELS = ["--model", "frontier=opus", "--model", "standard=sonnet", "--model", "utility=haiku", "--effort", "frontier=high"]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = render.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def frontmatter(path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    match = re.match(r"^---\n(.*?)\n---\n\n(.*)$", text, re.S)
    if not match:
        raise AssertionError(f"{path} has no frontmatter block")
    return yaml.safe_load(match.group(1)), match.group(2)


def run_hook(command, payload, env=None, cwd=None):
    result = subprocess.run(["sh", "-c", command], input=json.dumps(payload), text=True,
                            capture_output=True, env=env, cwd=cwd)
    return result.returncode, result.stderr


def bash(command, agent_type=None):
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    if agent_type:
        payload["agent_type"] = agent_type
    return payload


def read(path, agent_type=None):
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": path}}
    if agent_type:
        payload["agent_type"] = agent_type
    return payload


@unittest.skipIf(yaml is None, "PyYAML is needed to parse frontmatter")
class ClaudeProfileTest(unittest.TestCase):
    def setUp(self):
        self.home = os.path.join(tempfile.mkdtemp(), "home with space")
        code, _, err = run("render", "--home", self.home, "--harness", "claude-code", *MODELS)
        self.assertEqual(code, 0, err)
        self.agents = os.path.join(self.home, ".claude", "agents")

    def profile(self, name):
        return frontmatter(os.path.join(self.agents, name + ".md"))

    def test_profiles_use_documented_frontmatter(self):
        self.assertEqual(sorted(os.listdir(self.agents)), sorted(p + ".md" for p in PROFILES))
        for name in PROFILES:
            meta, body = self.profile(name)
            self.assertEqual(meta["name"], name)
            self.assertTrue(meta["description"])
            self.assertLessEqual(set(meta), DOCUMENTED_FIELDS, name)
            self.assertIn("without recursively delegating", body)

    def test_models_and_effort_follow_the_tiers(self):
        self.assertEqual(self.profile("cc-frontier-read")[0]["model"], "opus")
        self.assertEqual(self.profile("cc-frontier-read")[0]["effort"], "high")
        self.assertEqual(self.profile("cc-standard-write")[0]["model"], "sonnet")
        self.assertNotIn("effort", self.profile("cc-standard-write")[0])
        self.assertEqual(self.profile("cc-utility-read")[0]["model"], "haiku")

    def test_tool_allowlists(self):
        for name in PROFILES:
            tools = {t.strip() for t in self.profile(name)[0]["tools"].split(",")}
            self.assertNotIn("Agent", tools)
            self.assertNotIn("Task", tools)
            self.assertFalse(any(t.startswith("mcp__") for t in tools))
            if name.endswith("-read"):
                self.assertEqual(tools, {"Read", "Glob", "Grep", "Bash", "Skill"}, name)
            else:
                self.assertEqual(tools, {"Read", "Glob", "Grep", "Bash", "Skill", "Edit", "Write"}, name)

    def hook_command(self, name):
        hooks = self.profile(name)[0]["hooks"]["PreToolUse"]
        self.assertEqual(len(hooks), 1)
        self.assertEqual(hooks[0]["matcher"], render.CLAUDE_HOOK_MATCHER)
        for tool in ("Bash", "Read", "Grep", "Edit", "Write"):
            self.assertIn(tool, hooks[0]["matcher"].split("|"))
        return hooks[0]["hooks"][0]["command"]

    def test_read_profile_hook_blocks_writes_and_env_reads(self):
        command = self.hook_command("cc-standard-read")
        self.assertEqual(run_hook(command, bash("git status --short"))[0], 0)
        self.assertEqual(run_hook(command, bash("git diff HEAD -- src 2>&1"))[0], 0)
        code, stderr = run_hook(command, bash("touch file.txt"))
        self.assertEqual(code, 2)
        self.assertIn("Blocked by cheatcodes policy", stderr)
        self.assertEqual(run_hook(command, bash("git log > out.txt"))[0], 2)
        self.assertEqual(run_hook(command, read("/repo/.env"))[0], 2)
        self.assertEqual(run_hook(command, read("/repo/src/app.ts"))[0], 0)

    def test_write_profile_hook_blocks_history_changes(self):
        command = self.hook_command("cc-frontier-write")
        self.assertEqual(run_hook(command, bash("npm test && npx vitest run"))[0], 0)
        for blocked in ("git commit -m x", "git push", "npm run lint; git reset --hard", "rm -rf node_modules"):
            self.assertEqual(run_hook(command, bash(blocked))[0], 2, blocked)
        self.assertEqual(run_hook(command, read("/repo/.env.local"))[0], 2)


class ClaudeProjectScopeTest(unittest.TestCase):
    def setUp(self):
        self.project = os.path.join(tempfile.mkdtemp(), "repo with space")
        os.makedirs(os.path.join(self.project, ".claude"))
        self.settings_path = os.path.join(self.project, ".claude", "settings.json")

    def render_project(self, *extra):
        return run("render", "--home", tempfile.mkdtemp(), "--scope", "project", "--project-dir", self.project,
                   "--harness", "claude-code", *MODELS, *extra)

    def settings(self):
        with open(self.settings_path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_settings_hook_is_merged_idempotently(self):
        existing = {
            "permissions": {"allow": ["Bash(npm test)"]},
            "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "./format.sh"}]}],
                      "PostToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": "./lint.sh"}]}]},
        }
        with open(self.settings_path, "w", encoding="utf-8") as handle:
            json.dump(existing, handle)
        self.assertEqual(self.render_project()[0], 0)
        self.assertEqual(self.render_project()[0], 0)
        settings = self.settings()
        self.assertEqual(settings["permissions"]["allow"], existing["permissions"]["allow"])
        self.assertEqual(settings["permissions"]["deny"], render.claude_read_rules(render.load_json("policy.json")))
        self.assertEqual(settings["hooks"]["PostToolUse"], existing["hooks"]["PostToolUse"])
        pre = settings["hooks"]["PreToolUse"]
        self.assertEqual(pre[0], existing["hooks"]["PreToolUse"][0])
        self.assertEqual(sum(render.is_cheatcodes_hook(e) for e in pre), 1)

    def test_settings_hook_guards_only_cheatcodes_workers(self):
        self.assertEqual(self.render_project()[0], 0)
        command = [e for e in self.settings()["hooks"]["PreToolUse"] if render.is_cheatcodes_hook(e)][0]["hooks"][0]["command"]
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.project)
        cases = [
            (bash("touch x", "cc-standard-read"), 2),
            (bash("git status", "cc-standard-read"), 0),
            (bash("git push", "cheatcodes:cc-standard-write"), 2),
            (bash("npm test", "cc-utility-write"), 0),
            (read(".env", "cc-frontier-read"), 2),
            (bash("touch x"), 0),                    # main session
            (bash("git push", "Explore"), 0),        # other agents
            (bash("git push", "my-cc-standard-write-copy"), 0),
        ]
        for payload, expected in cases:
            self.assertEqual(run_hook(command, payload, env=env, cwd=self.project)[0], expected, payload)

    def test_profile_hooks_point_into_the_project(self):
        self.assertEqual(self.render_project()[0], 0)
        with open(os.path.join(self.project, ".claude", "agents", "cc-standard-read.md"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('"$CLAUDE_PROJECT_DIR/.cheatcodes/guard.py" read', text)
        self.assertTrue(os.path.exists(os.path.join(self.project, ".cheatcodes", "guard.py")))
        self.assertTrue(os.path.exists(os.path.join(self.project, ".cheatcodes", "policy.json")))

    def test_invalid_settings_are_left_untouched(self):
        with open(self.settings_path, "w", encoding="utf-8") as handle:
            handle.write("{ not json")
        code, _, err = self.render_project()
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", err)
        with open(self.settings_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{ not json")

    def test_doctor_reports_the_settings_hook(self):
        self.render_project()
        home = tempfile.mkdtemp()
        code, out, _ = run("doctor", "--home", home, "--scope", "project", "--project-dir", self.project)
        self.assertEqual(code, 0, out)
        self.assertIn(f"ok {self.settings_path}", out)
        os.remove(self.settings_path)
        code, out, _ = run("doctor", "--home", home, "--scope", "project", "--project-dir", self.project)
        self.assertEqual(code, 1)
        self.assertIn(f"! {self.settings_path}: permission deny rules missing", out)
        self.assertIn(".env reads: guarded (worker hooks)", out)


class ClaudeLocationsTest(unittest.TestCase):
    def test_claude_config_dir_is_respected(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/opt/claude-config"}):
            self.assertEqual(render.Locations("user", None, None).agents_dir("claude-code"), "/opt/claude-config/agents")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            self.assertEqual(render.Locations("user", None, None).agents_dir("claude-code"),
                             os.path.join(os.path.expanduser("~"), ".claude", "agents"))


class ClaudePluginTest(unittest.TestCase):
    def test_skill_folders_match_skill_names(self):
        skills = os.path.join(ROOT, "skills")
        for name in sorted(os.listdir(skills)):
            with open(os.path.join(skills, name, "SKILL.md"), encoding="utf-8") as handle:
                self.assertIn(f"\nname: {name}\n", handle.read(), name)

    def test_manifest_versions_match(self):
        paths = [".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json"]
        versions = set()
        for path in paths:
            with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
                versions.add(json.load(handle)["version"])
        with open(os.path.join(ROOT, ".claude-plugin", "marketplace.json"), encoding="utf-8") as handle:
            versions.update(p["version"] for p in json.load(handle)["plugins"])
        self.assertEqual(len(versions), 1, versions)

    @unittest.skipIf(shutil.which("claude") is None, "claude CLI not installed")
    def test_claude_plugin_validates(self):
        result = subprocess.run(["claude", "plugin", "validate", ROOT], capture_output=True, text=True, timeout=120)
        output = result.stdout + result.stderr
        if "Validation" not in output:
            self.skipTest(f"this claude build cannot run plugin validate: {output.strip()[:200]}")
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("Validation passed", output)


if __name__ == "__main__":
    unittest.main()
