"""Offline Codex profile contracts and real CLI plugin installation without model calls.

The live session checks, including the read-only skill-loading regression, are in
test_codex_e2e.py. These checks don't claim to enforce advisory worker permissions.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    import tomllib
except ImportError:
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/cc-setup/scripts"))
import render  # noqa: E402

PROFILES = [f"cc-{tier}-{access}" for tier in ("frontier", "standard", "utility") for access in ("read", "write")]
MODELS = ["--model", "frontier=FRONTIER_MODEL", "--model", "standard=STANDARD_MODEL", "--model", "utility=UTILITY_MODEL"]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = render.main(list(argv))
    return code, out.getvalue(), err.getvalue()


@unittest.skipIf(tomllib is None, "Python 3.11+ is needed to parse TOML")
class CodexProfileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cheatcodes-codex-offline-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home with space"
        code, _, err = run("render", "--home", str(self.home), "--harness", "codex", *MODELS,
                           "--effort", "frontier=high", "--effort", "utility=low")
        self.assertEqual(code, 0, err)

    def profile(self, name):
        return tomllib.loads((self.home / ".codex/agents" / (name + ".toml")).read_text())

    def test_all_profiles_parse_with_documented_fields(self):
        self.assertEqual(sorted(p.stem for p in (self.home / ".codex/agents").glob("*.toml")), sorted(PROFILES))
        fields = {"name", "description", "model", "model_reasoning_effort", "developer_instructions"}
        for name in PROFILES:
            with self.subTest(profile=name):
                data = self.profile(name)
                self.assertEqual(data["name"], name)
                self.assertTrue(data["description"])
                self.assertLessEqual(set(data), fields)
                self.assertIn("without recursively delegating", data["developer_instructions"])

    def test_models_and_effort_follow_every_tier(self):
        for name in PROFILES:
            tier = name.split("-")[1]
            data = self.profile(name)
            self.assertEqual(data["model"], tier.upper() + "_MODEL")
            self.assertEqual(data.get("model_reasoning_effort"), {"frontier": "high", "utility": "low"}.get(tier))

    def test_unset_models_and_effort_are_omitted(self):
        code, _, err = run("render", "--home", str(self.home), "--harness", "codex")
        self.assertEqual(code, 0, err)
        for name in PROFILES:
            data = self.profile(name)
            self.assertNotIn("model", data)
            self.assertNotIn("model_reasoning_effort", data)

    def test_read_profiles_allow_skill_and_working_tree_inspection(self):
        # Regression: the Git-only shell allowlist prevented Codex from reading
        # installed SKILL.md files and untracked source through its shell tools.
        for name in PROFILES:
            if name.endswith("-read"):
                instructions = self.profile(name)["developer_instructions"]
                self.assertIn("read-only shell inspection and search", instructions)
                self.assertIn("load assigned skills", instructions)
                self.assertIn("including untracked files", instructions)
                self.assertNotIn("Shell use is limited to", instructions)
                self.assertIn("Do not create, edit, move, or delete files", instructions)
                self.assertIn("output redirection, or command substitution", instructions)

    def test_read_profiles_keep_explicit_git_network_and_cache_restrictions(self):
        for name in PROFILES:
            if name.endswith("-read"):
                instructions = self.profile(name)["developer_instructions"]
                for pattern, action in render.load_json("policy.json")["bash"]["read"]:
                    if action == "deny" and pattern != "*":
                        self.assertIn("`" + pattern.strip("*") + "`", instructions)
                self.assertIn("Do not make network requests", instructions)
                self.assertIn("`curl`", instructions)
                self.assertIn("`wget`", instructions)
                self.assertIn("or run builds, tests, package managers", instructions)
                self.assertIn("write caches or artifacts", instructions)

    def test_all_profiles_exclude_protected_files_from_content_searches(self):
        for name in PROFILES:
            instructions = self.profile(name)["developer_instructions"]
            self.assertIn("Do not read files matching", instructions)
            for pattern, _ in render.load_json("policy.json")["read_files"]:
                if pattern != "*":
                    self.assertIn("`" + pattern + "`", instructions)
            self.assertIn("except `*.env.example`", instructions)
            self.assertIn("Exclude those protected files from all content searches", instructions)
            self.assertIn("recursive searches", instructions)
            self.assertIn("hidden or ignored files", instructions)
            self.assertIn("exclusion-only globs so ordinary files remain in scope", instructions)
            self.assertIn("inspect allowed exception files separately", instructions)

    def test_worker_policy_remains_advisory_instructions(self):
        for name in PROFILES:
            data = self.profile(name)
            instructions = data["developer_instructions"]
            self.assertIn("Do not read files matching `*.env`, `*.env.*`, except `*.env.example`", instructions)
            self.assertIn("Do not use MCP tools or dispatch other agents", instructions)
            if name.endswith("-write"):
                self.assertIn("Never run `git commit`", instructions)
                self.assertIn("`git push`", instructions)
            for unsupported in ("sandbox_mode", "approval_policy", "model_provider", "hooks", "tools"):
                self.assertNotIn(unsupported, data)

    def test_project_scope_uses_project_agents_and_doctor_reports_advisory(self):
        project = Path(self.temp.name) / "repo with space"
        code, _, err = run("render", "--home", str(self.home), "--scope", "project", "--project-dir", str(project),
                           "--harness", "codex", *MODELS)
        self.assertEqual(code, 0, err)
        for name in PROFILES:
            data = tomllib.loads((project / ".codex/agents" / (name + ".toml")).read_text())
            self.assertEqual(data["name"], name)
        code, out, _ = run("doctor", "--home", str(self.home), "--scope", "project", "--project-dir", str(project))
        self.assertEqual(code, 0, out)
        for label in ("read-only", "shell policy"):
            self.assertIn(label + ": advisory", out)
        # Secret files are protected by the OS sandbox through the cheatcodes permission profile.
        self.assertIn(".env reads: enforced (OS sandbox)", out)


class CodexLocationsTest(unittest.TestCase):
    def test_codex_home_override_and_project_scope(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": "/custom/codex"}):
            self.assertEqual(render.Locations("user", None, None).agents_dir("codex"), "/custom/codex/agents")
            self.assertEqual(render.Locations("project", "/repo", None).agents_dir("codex"), "/repo/.codex/agents")
            self.assertEqual(render.Locations("user", None, "/isolated").agents_dir("codex"), "/isolated/.codex/agents")


class CodexPluginTest(unittest.TestCase):
    def test_manifest_and_marketplace_paths_resolve_from_plugin_root(self):
        manifest = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(manifest["name"], "cheatcodes")
        self.assertEqual(manifest["skills"], "./skills/")
        self.assertTrue((ROOT / manifest["skills"]).is_dir())
        marketplace = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
        entry = next(p for p in marketplace["plugins"] if p["name"] == manifest["name"])
        self.assertEqual(entry["source"]["source"], "local")
        self.assertEqual((ROOT / entry["source"]["path"]).resolve(), ROOT)
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")

    @unittest.skipIf(shutil.which("codex") is None, "codex CLI not installed")
    def test_real_cli_discovers_and_installs_all_plugin_skills(self):
        with tempfile.TemporaryDirectory(prefix="cheatcodes-codex-plugin-") as temp:
            env = dict(os.environ, CODEX_HOME=temp)

            def cli(*args):
                result = subprocess.run(["codex", "plugin", *args, "--json"], env=env, cwd=temp,
                                        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return json.loads(result.stdout)

            added = cli("marketplace", "add", str(ROOT))
            self.assertEqual(added["marketplaceName"], "cheatcodes")
            available = cli("list", "--marketplace", "cheatcodes", "--available")
            self.assertIn("cheatcodes@cheatcodes", [p["pluginId"] for p in available["available"]])
            installed = cli("add", "cheatcodes@cheatcodes")
            cache = Path(installed["installedPath"])
            self.assertTrue(cache.resolve().is_relative_to(Path(temp).resolve()))
            expected = sorted(p.name for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file())
            self.assertEqual(sorted(p.parent.name for p in (cache / "skills").glob("*/SKILL.md")), expected)
            self.assertTrue((cache / "skills/cc-setup/scripts/render.py").is_file())
            plugins = cli("list", "--marketplace", "cheatcodes")["installed"]
            self.assertEqual(len(plugins), 1)
            self.assertTrue(plugins[0]["enabled"])


if __name__ == "__main__":
    unittest.main()
