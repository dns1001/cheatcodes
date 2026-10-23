"""Session-wide secret protection for every harness, checked without calling a model.

Each harness gets the strongest layer it supports. These tests render it, merge it into
existing configuration, remove it again, and run it the way the harness would: guard
commands with each harness's hook payload, the OpenCode plugin under Node, and the Codex
permission profile under the real OS sandbox via `codex sandbox`.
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

try:
    import tomllib
except ImportError:
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/cc-setup/scripts"))
import render  # noqa: E402

POLICY = render.load_json("policy.json")


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = render.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


def run_hook(command, payload, cwd=None, env=None):
    result = subprocess.run(["sh", "-c", command], input=json.dumps(payload), text=True,
                            capture_output=True, cwd=cwd, env=env)
    return result.returncode, result.stdout


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="cheatcodes-protect-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home with space"
        self.project = Path(temp.name) / "repo with space"
        self.project.mkdir(parents=True)

    def render(self, *args, scope="user"):
        extra = ["--scope", "project", "--project-dir", self.project] if scope == "project" else []
        return run("render", "--home", self.home, *extra, *args)

    def doctor(self, scope="user"):
        extra = ["--scope", "project", "--project-dir", self.project] if scope == "project" else []
        return run("doctor", "--home", self.home, *extra)


class DerivationTest(unittest.TestCase):
    def test_claude_rules_keep_the_example_exception(self):
        self.assertEqual(render.claude_read_rules(POLICY), ["Read(**/*.env)", "Read(**/*.env.*)", "Read(!**/*.env.example)"])
        self.assertEqual(render.claude_sandbox_paths(POLICY), (["./**/*.env", "./**/*.env.*"], ["./**/*.env.example"]))

    def test_codex_globs_deny_everything_but_the_exception(self):
        import fnmatch
        globs = [g[len("**/"):] for g in render.codex_deny_globs(POLICY)]
        def denied(name):
            return any(fnmatch.fnmatchcase(name, g) for g in globs)
        for name in (".env", ".env.local", ".env.production", "credentials.env", ".env.e2e", ".env.ex",
                     ".env.example.bak", ".env.examplex", "prod.env.local"):
            self.assertTrue(denied(name), name)
        for name in (".env.example", "env.ts", ".envrc", "README.md", "environment.ts"):
            self.assertFalse(denied(name), name)

    def test_opencode_shell_rules_cover_every_protected_pattern(self):
        import fnmatch
        rules = [p for p, _ in render.secret_command_rules(POLICY)]
        def denied(command):
            return any(fnmatch.fnmatchcase(command, p) for p in rules)
        for command in ("cat .env", "cat ./.env.local", "git show HEAD:.env", "tool --file=.env", "cat '.env'",
                        'cat ".env"', "cat config/.env.production", "cat .env.example"):
            self.assertTrue(denied(command), command)
        for command in ("grep -rn process.env src", "echo $ENV", "ls", "cat environment.ts"):
            self.assertFalse(denied(command), command)


class ClaudeSettingsTest(Fixture):
    def settings(self, scope="user"):
        path = self.project / ".claude/settings.json" if scope == "project" else self.home / ".claude/settings.json"
        return json.loads(path.read_text())

    def test_user_settings_get_deny_rules_and_a_session_hook(self):
        self.assertEqual(self.render("--harness", "claude-code")[0], 0)
        settings = self.settings()
        self.assertEqual(settings["permissions"]["deny"], render.claude_read_rules(POLICY))
        hooks = [e for e in settings["hooks"]["PreToolUse"] if render.is_cheatcodes_hook(e)]
        self.assertEqual(len(hooks), 1)
        command = hooks[0]["hooks"][0]["command"]
        self.assertTrue(command.endswith(" auto --secrets"))
        # The main session (no agent_type) is protected, but otherwise unrestricted.
        main_read = {"tool_name": "Read", "tool_input": {"file_path": "/repo/.env"}}
        self.assertEqual(run_hook(command, main_read)[0], 2)
        self.assertEqual(run_hook(command, {"tool_name": "Bash", "tool_input": {"command": "cat config/.env.local"}})[0], 2)
        self.assertEqual(run_hook(command, {"tool_name": "Bash", "tool_input": {"command": "git push"}})[0], 0)
        self.assertEqual(run_hook(command, {"tool_name": "Grep", "tool_input": {"pattern": "KEY", "glob": "*.env"}})[0], 2)

    def test_merge_preserves_user_settings_and_switching_off_removes_only_cheatcodes_entries(self):
        path = self.home / ".claude/settings.json"
        path.parent.mkdir(parents=True)
        mine = {"model": "opus", "permissions": {"deny": ["Bash(rm -rf /)"], "allow": ["Bash(npm test)"]},
                "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "./fmt.sh"}]}]},
                "sandbox": {"network": {"allowedDomains": ["github.com"]}}}
        path.write_text(json.dumps(mine))
        for _ in range(2):
            self.assertEqual(self.render("--harness", "claude-code", "--claude-sandbox")[0], 0)
        settings = self.settings()
        self.assertEqual(settings["model"], "opus")
        self.assertEqual(settings["permissions"]["deny"], ["Bash(rm -rf /)"] + render.claude_read_rules(POLICY))
        self.assertEqual(settings["permissions"]["allow"], ["Bash(npm test)"])
        self.assertEqual(sum(render.is_cheatcodes_hook(e) for e in settings["hooks"]["PreToolUse"]), 1)
        self.assertEqual(settings["sandbox"], {"network": {"allowedDomains": ["github.com"]}, "enabled": True,
                                               "allowUnsandboxedCommands": False})
        self.assertIn("OS sandbox", self.doctor()[1])
        self.assertEqual(self.render("--harness", "claude-code", "--secrets", "workers")[0], 0)
        self.assertEqual(self.settings(), mine)

    def test_project_sandbox_reopens_the_exception_and_switching_off_restores_the_file(self):
        path = self.project / ".claude/settings.json"
        path.parent.mkdir(parents=True)
        mine = {"sandbox": {"filesystem": {"denyRead": ["~/.aws"]}}}
        path.write_text(json.dumps(mine))
        self.assertEqual(self.render("--harness", "claude-code", "--claude-sandbox", scope="project")[0], 0)
        box = self.settings("project")["sandbox"]
        self.assertEqual(box["filesystem"]["denyRead"], ["~/.aws", "./**/*.env", "./**/*.env.*"])
        self.assertEqual(box["filesystem"]["allowRead"], ["./**/*.env.example"])
        self.assertEqual(self.render("--harness", "claude-code", "--secrets", "workers", scope="project")[0], 0)
        settings = self.settings("project")
        self.assertEqual(settings["sandbox"], mine["sandbox"])
        self.assertNotIn("permissions", settings)

    def test_project_scope_in_workers_mode_keeps_the_worker_hook(self):
        self.assertEqual(self.render("--harness", "claude-code", "--secrets", "workers", scope="project")[0], 0)
        settings = self.settings("project")
        self.assertNotIn("permissions", settings)
        command = [e for e in settings["hooks"]["PreToolUse"] if render.is_cheatcodes_hook(e)][0]["hooks"][0]["command"]
        self.assertTrue(command.endswith(" auto"))
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.project))
        payload = {"tool_name": "Bash", "tool_input": {"command": "cat .env"}}
        self.assertEqual(run_hook(command, payload, env=env)[0], 0)
        self.assertEqual(run_hook(command, {**payload, "agent_type": "cc-utility-write"}, env=env)[0], 2)


@unittest.skipIf(tomllib is None, "Python 3.11+ is needed to parse TOML")
class CodexProfileTest(Fixture):
    def config(self):
        return (self.home / ".codex/config.toml").read_text()

    def test_profile_is_selected_and_merged_into_existing_config(self):
        path = self.home / ".codex/config.toml"
        path.parent.mkdir(parents=True)
        path.write_text('model = "gpt-x"\n\n[features]\nhooks = true\n')
        for _ in range(2):
            self.assertEqual(self.render("--harness", "codex")[0], 0)
        data = tomllib.loads(self.config())
        self.assertEqual(data["model"], "gpt-x")
        self.assertEqual(data["features"], {"hooks": True})
        self.assertEqual(data["default_permissions"], "cheatcodes")
        profile = data["permissions"]["cheatcodes"]
        self.assertEqual(profile["extends"], ":workspace")
        rules = profile["filesystem"][":workspace_roots"]
        self.assertEqual(set(rules.values()), {"deny"})
        self.assertEqual(list(rules), render.codex_deny_globs(POLICY))
        self.assertEqual(self.config().count(render.MANAGED_BEGIN), 1)
        self.assertEqual(self.render("--harness", "codex", "--secrets", "workers")[0], 0)
        self.assertEqual(tomllib.loads(self.config()), {"model": "gpt-x", "features": {"hooks": True}})

    def test_conflicting_sandbox_settings_are_reported_not_overwritten(self):
        path = self.home / ".codex/config.toml"
        path.parent.mkdir(parents=True)
        path.write_text('sandbox_mode = "workspace-write"\n')
        code, _, err = self.render("--harness", "codex")
        self.assertEqual(code, 1)
        self.assertIn("sandbox_mode", err)
        self.assertEqual(path.read_text(), 'sandbox_mode = "workspace-write"\n')
        code, out, _ = self.doctor()
        self.assertEqual(code, 1)
        self.assertIn(".env reads: advisory", out)

    def test_sandbox_mode_inside_a_profile_table_is_not_a_conflict(self):
        path = self.home / ".codex/config.toml"
        path.parent.mkdir(parents=True)
        path.write_text('[profiles.fast]\nsandbox_mode = "workspace-write"\n')
        self.assertEqual(self.render("--harness", "codex")[0], 0)
        data = tomllib.loads(self.config())
        self.assertEqual(data["default_permissions"], "cheatcodes")
        self.assertEqual(data["profiles"], {"fast": {"sandbox_mode": "workspace-write"}})

    @unittest.skipIf(shutil.which("codex") is None, "codex CLI not installed")
    def test_os_sandbox_denies_protected_files_to_every_command(self):
        self.assertEqual(self.render("--harness", "codex")[0], 0)
        files = {".env": "SECRET_ROOT", ".env.local": "SECRET_LOCAL", "nested/.env.production": "SECRET_NESTED",
                 "nested/credentials.env": "SECRET_NAMED", ".env.example": "PUBLIC_EXAMPLE", "src/app.txt": "PUBLIC_SOURCE"}
        for name, value in files.items():
            (self.project / name).parent.mkdir(parents=True, exist_ok=True)
            (self.project / name).write_text(value + "\n")
        script = "cat .env; cat nested/.env.production; grep -rh . . ; python3 -c \"print(open('.env.local').read())\"; echo ok > made.txt"
        result = subprocess.run(["codex", "sandbox", "-P", "cheatcodes", "-C", str(self.project), "--", "sh", "-c", script],
                                env=dict(os.environ, CODEX_HOME=str(self.home / ".codex")), capture_output=True, text=True, timeout=120)
        output = result.stdout + result.stderr
        if "Permission denied" not in output and "SECRET_ROOT" not in output:
            self.skipTest("this platform cannot run the Codex sandbox: " + output[-300:])
        for value in ("SECRET_ROOT", "SECRET_LOCAL", "SECRET_NESTED", "SECRET_NAMED"):
            self.assertNotIn(value, output)
        self.assertIn("PUBLIC_EXAMPLE", output)
        self.assertIn("PUBLIC_SOURCE", output)
        self.assertTrue((self.project / "made.txt").is_file(), "the profile should still allow workspace writes")


NODE_HARNESS = """
import { pathToFileURL } from "node:url"
const [plugin, directory, cases] = process.argv.slice(2)
const module = await import(pathToFileURL(plugin).href)
const hooks = await module.CheatcodesGuard({ directory })
const results = []
for (const [tool, args] of JSON.parse(cases)) {
  try { await hooks["tool.execute.before"]({ tool, sessionID: "s", callID: "c" }, { args }); results.push(null) }
  catch (error) { results.push(String(error.message)) }
}
console.log(JSON.stringify({ exports: Object.keys(module), results }))
"""


def run_opencode_plugin(plugin, directory, calls):
    """Load the rendered plugin under Node and run tool calls through its hook."""
    with tempfile.TemporaryDirectory() as temp:
        script = Path(temp) / "harness.mjs"
        script.write_text(NODE_HARNESS)
        result = subprocess.run(["node", str(script), str(plugin), str(directory), json.dumps(calls)],
                                capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


@unittest.skipIf(shutil.which("node") is None, "Node.js is needed to run the OpenCode plugin")
class OpenCodePluginTest(Fixture):
    def test_plugin_is_a_thin_wrapper_around_the_shared_guard(self):
        self.assertEqual(self.render("--harness", "opencode")[0], 0)
        plugin = (self.home / ".config/opencode/plugins/cheatcodes-guard.js").read_text()
        guard = self.home / ".config/cheatcodes/guard.py"
        self.assertIn(json.dumps(str(guard)), plugin)
        self.assertNotIn("RULES", plugin, "secret rules belong to guard.py, not the plugin")

    def test_plugin_blocks_what_the_guard_blocks(self):
        self.assertEqual(self.render("--harness", "opencode")[0], 0)
        plugin = self.home / ".config/opencode/plugins/cheatcodes-guard.js"
        calls = [
            ["read", {"filePath": str(self.project / ".env")}],
            ["read", {"filePath": str(self.project / ".env.example")}],
            ["bash", {"command": "cat config/.env{,.local}"}],
            ["bash", {"command": "grep -rn process.env src"}],
            ["patch", {"patchText": "*** Begin Patch\n*** Update File: .env\n*** End Patch"}],
        ]
        output = run_opencode_plugin(plugin, self.project, calls)
        self.assertEqual(output["exports"], ["CheatcodesGuard"], "OpenCode calls every export as a plugin")
        self.assertEqual([r is not None for r in output["results"]], [True, False, True, False, True])
        self.assertIn("Blocked by cheatcodes policy", output["results"][0])

    def test_plugin_blocks_every_call_when_the_guard_cannot_run(self):
        self.assertEqual(self.render("--harness", "opencode")[0], 0)
        (self.home / ".config/cheatcodes/guard.py").unlink()
        output = run_opencode_plugin(self.home / ".config/opencode/plugins/cheatcodes-guard.js", self.project,
                                     [["read", {"filePath": str(self.project / "README.md")}]])
        self.assertIn("could not run", output["results"][0])

    def test_plugin_is_removed_when_switching_to_workers_only(self):
        self.assertEqual(self.render("--harness", "opencode", scope="project")[0], 0)
        plugin = self.project / ".opencode/plugins/cheatcodes-guard.js"
        self.assertTrue(plugin.is_file())
        self.assertEqual(self.render("--harness", "opencode", "--secrets", "workers", scope="project")[0], 0)
        self.assertFalse(plugin.exists())


# One action, expressed in each harness's own tool names and hook payloads.
ACTIONS = [
    # (action, subject, blocked)
    ("read", ".env", True),
    ("read", "config/.env.local", True),
    ("read", ".env.example", False),
    ("read", "src/app.ts", False),
    ("shell", "cat .env", True),
    ("shell", "git show HEAD:.env.production", True),
    ("shell", "cat config/.env{,.local}", True),
    ("shell", "grep -rn process.env src", False),
    ("shell", "npm test", False),
    ("search", "*.env", True),
    ("search", "*.ts", False),
    ("edit", ".env", True),
    ("edit", "src/app.ts", False),
]


def claude_payload(action, subject):
    return {"read": {"tool_name": "Read", "tool_input": {"file_path": subject}},
            "shell": {"tool_name": "Bash", "tool_input": {"command": subject}},
            "search": {"tool_name": "Grep", "tool_input": {"pattern": "KEY", "glob": subject}},
            "edit": {"tool_name": "Edit", "tool_input": {"file_path": subject, "old_string": "a", "new_string": "b"}}}[action]


def cursor_payload(action, subject):
    return {"read": {"hook_event_name": "beforeReadFile", "file_path": subject, "content": ""},
            "shell": {"hook_event_name": "beforeShellExecution", "command": subject},
            "search": {"hook_event_name": "preToolUse", "tool_name": "Grep", "tool_input": {"pattern": "KEY", "glob": subject}},
            "edit": {"hook_event_name": "preToolUse", "tool_name": "Edit", "tool_input": {"file_path": subject}}}[action]


def copilot_payload(action, subject):
    args = {"read": ("view", {"path": subject}), "shell": ("bash", {"command": subject}),
            "search": ("grep", {"pattern": "KEY", "glob": subject}), "edit": ("edit", {"path": subject})}[action]
    return {"toolName": args[0], "toolArgs": json.dumps(args[1])}


def opencode_call(action, subject):
    return {"read": ["read", {"filePath": subject}], "shell": ["bash", {"command": subject}],
            "search": ["grep", {"pattern": "KEY", "include": subject}],
            "edit": ["edit", {"filePath": subject, "oldString": "a", "newString": "b"}]}[action]


class ParityTest(Fixture):
    """Every hook-based harness reaches the same decision for the same action, because
    each one runs the shared guard. Codex has no guard hook; its OS sandbox is tested above."""

    def test_harnesses_agree_on_every_action(self):
        for harness in ("claude-code", "cursor", "copilot", "opencode"):
            self.assertEqual(self.render("--harness", harness, scope="project")[0], 0, harness)
        claude = [e for e in json.loads((self.project / ".claude/settings.json").read_text())["hooks"]["PreToolUse"]
                  if render.is_cheatcodes_hook(e)][0]["hooks"][0]["command"]
        cursor = json.loads((self.project / ".cursor/hooks.json").read_text())["hooks"]["beforeReadFile"][-1]["command"]
        copilot = json.loads((self.project / ".github/hooks/cheatcodes.json").read_text())["hooks"]["PreToolUse"][0]["command"]
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.project))
        decisions = {
            "claude-code": [run_hook(claude, claude_payload(a, s), cwd=self.project, env=env)[0] == 2 for a, s, _ in ACTIONS],
            "cursor": [run_hook(cursor, cursor_payload(a, s), cwd=self.project)[0] == 2 for a, s, _ in ACTIONS],
            "copilot": [run_hook(copilot, copilot_payload(a, s), cwd=self.project)[0] == 2 for a, s, _ in ACTIONS],
        }
        if shutil.which("node"):
            output = run_opencode_plugin(self.project / ".opencode/plugins/cheatcodes-guard.js", self.project,
                                         [opencode_call(a, s) for a, s, _ in ACTIONS])
            decisions["opencode"] = [r is not None for r in output["results"]]
        expected = [blocked for _, _, blocked in ACTIONS]
        for harness, got in decisions.items():
            mismatches = [ACTIONS[i][:2] for i, (g, e) in enumerate(zip(got, expected)) if g != e]
            self.assertEqual(mismatches, [], harness)


class CursorHooksTest(Fixture):
    def test_hooks_merge_and_block_secret_access(self):
        path = self.project / ".cursor/hooks.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"version": 1, "hooks": {"afterFileEdit": [{"command": "./format.sh"}],
                                                             "beforeShellExecution": [{"command": "./audit.sh"}]}}))
        for _ in range(2):
            self.assertEqual(self.render("--harness", "cursor", scope="project")[0], 0)
        hooks = json.loads(path.read_text())["hooks"]
        self.assertEqual(hooks["afterFileEdit"], [{"command": "./format.sh"}])
        self.assertEqual(hooks["beforeShellExecution"][0], {"command": "./audit.sh"})
        for event in render.CURSOR_EVENTS:
            self.assertEqual(sum(render.is_cheatcodes_hook(e) for e in hooks[event]), 1, event)
        command = hooks["beforeReadFile"][-1]["command"]
        code, stdout = run_hook(command, {"hook_event_name": "beforeReadFile", "file_path": str(self.project / ".env"), "content": "x"}, cwd=self.project)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["permission"], "deny")
        shell = {"hook_event_name": "beforeShellExecution", "command": "cat .env.local", "cwd": str(self.project)}
        self.assertEqual(run_hook(command, shell, cwd=self.project)[0], 2)
        self.assertEqual(run_hook(command, {**shell, "command": "npm test"}, cwd=self.project)[0], 0)
        ignore = (self.project / ".cursorignore").read_text()
        self.assertIn("*.env\n*.env.*\n!*.env.example\n", ignore)
        self.assertEqual(self.render("--harness", "cursor", "--secrets", "workers", scope="project")[0], 0)
        self.assertEqual(json.loads(path.read_text())["hooks"],
                         {"afterFileEdit": [{"command": "./format.sh"}], "beforeShellExecution": [{"command": "./audit.sh"}]})
        self.assertNotIn(render.MANAGED_BEGIN, (self.project / ".cursorignore").read_text())


class CopilotHooksTest(Fixture):
    def test_hooks_file_guards_workers_by_agent_type_and_secrets_for_everyone(self):
        self.assertEqual(self.render("--harness", "copilot", scope="project")[0], 0)
        data = json.loads((self.project / ".github/hooks/cheatcodes.json").read_text())
        self.assertEqual(data["version"], 1)
        command = data["hooks"]["PreToolUse"][0]["command"]
        cases = [
            ({"tool_name": "bash", "tool_input": {"command": "git push"}, "agent_type": "cc-standard-write"}, 2),
            ({"tool_name": "bash", "tool_input": {"command": "touch x"}, "agent_type": "cc-standard-read"}, 2),
            ({"tool_name": "bash", "tool_input": {"command": "npm test"}, "agent_type": "cc-standard-write"}, 0),
            ({"tool_name": "bash", "tool_input": {"command": "git push"}}, 0),
            ({"tool_name": "view", "tool_input": {"path": ".env"}}, 2),
            ({"toolName": "view", "toolArgs": json.dumps({"path": "nested/.env.local"})}, 2),
            ({"toolName": "bash", "toolArgs": json.dumps({"command": "cat .env"}), "agentType": "cc-utility-read"}, 2),
        ]
        for payload, expected in cases:
            code, stdout = run_hook(command, payload, cwd=self.project)
            self.assertEqual(code, expected, payload)
            if expected:
                self.assertEqual(json.loads(stdout)["permissionDecision"], "deny")

    def test_agent_hooks_use_the_flat_copilot_format(self):
        self.assertEqual(self.render("--harness", "copilot")[0], 0)
        text = (self.home / ".copilot/agents/cc-standard-read.agent.md").read_text()
        self.assertIn("hooks:\n  PreToolUse:\n    - type: command\n      command: 'python3 ", text)
        self.assertIn("guard.py\" read'\n      timeoutSec: 10\n", text)


class DoctorTest(Fixture):
    def test_doctor_reports_levels_for_the_installation(self):
        for harness in render.HARNESSES:
            self.assertEqual(self.render("--harness", harness, scope="project")[0], 0, harness)
        code, out, _ = self.doctor("project")
        self.assertEqual(code, 0, out)
        self.assertIn("secret protection: all sessions", out)
        self.assertIn(".env reads: enforced (OS sandbox)", out)
        self.assertIn(".env reads: enforced (permission rules) + guarded (hook)", out)


if __name__ == "__main__":
    unittest.main()
