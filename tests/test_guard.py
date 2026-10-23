import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, "skills", "cc-setup", "scripts", "guard.py")
POLICY = os.path.join(ROOT, "skills", "cc-setup", "spec", "policy.json")


def guard(access, tool_name, **tool_input):
    return run_guard(access.split(), {"tool_name": tool_name, "tool_input": tool_input})[0]


def run_guard(args, payload, cwd=None):
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    result = subprocess.run([sys.executable, GUARD, *args, "--policy", POLICY], input=raw, text=True,
                            capture_output=True, cwd=cwd)
    return result.returncode, result.stdout


class GuardTest(unittest.TestCase):
    def test_read_workers_run_only_inspection_commands(self):
        for command in ("git diff HEAD", "git status --short", "git log -5 2>&1", "git show S:a.ts 2>/dev/null", "FOO=1 git ls-files"):
            self.assertEqual(guard("read", "Bash", command=command), 0, command)
        for command in ("cat a.ts", "git diff && rm -rf /", "git log > out.txt", "git diff $(rm x)", "git diff --output=x", "git difftool"):
            self.assertEqual(guard("read", "Bash", command=command), 2, command)

    def test_write_workers_cannot_commit_or_rewrite_history(self):
        for command in ("npm test", "npx vitest run a.spec.ts > log.txt", 'echo "a && git push"'):
            self.assertEqual(guard("write", "Bash", command=command), 0, command)
        for command in ("git commit -m x", "npm run lint && git push", "CI=1 git reset --hard", "rm -rf dist", "git checkout main"):
            self.assertEqual(guard("write", "Bash", command=command), 2, command)

    def test_env_files_are_not_readable(self):
        self.assertEqual(guard("read", "Read", file_path="/repo/.env"), 2)
        self.assertEqual(guard("write", "Read", file_path="/repo/.env.local"), 2)
        self.assertEqual(guard("read", "Read", file_path="/repo/.env.example"), 0)
        self.assertEqual(guard("read", "read_file", filePath="/repo/src/a.ts"), 0)

    def test_unparseable_payload_is_blocked(self):
        result = subprocess.run([sys.executable, GUARD, "read", "--policy", POLICY], input="not json", text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)


class SecretBypassTest(unittest.TestCase):
    """Indirect routes to protected files that the guard closes."""

    def test_read_workers_cannot_print_secrets_through_git(self):
        for command in ("git diff --no-index /dev/null .env", "git show HEAD:.env", "git show :config/.env.local",
                        "git log -p -- .env.production"):
            self.assertEqual(guard("read", "Bash", command=command), 2, command)

    def test_write_workers_cannot_name_secrets_in_any_command(self):
        for command in ("cat .env", "head -1 ./config/.env.local", "python3 -c \"print(open('.env').read())\"",
                        "rg --hidden -g '*.env' KEY", "grep -r --include=.env* KEY .", "cat .e*", "cp .env /tmp/x", "cat .{env,x}",
                        "cat config/.env{,.local}"):
            self.assertEqual(guard("write", "Bash", command=command), 2, command)

    def test_ordinary_commands_that_look_similar_stay_allowed(self):
        for command in ("grep -rn process.env src", "cat .env.example", "node -e 'console.log(process.env.PORT)'",
                        "grep foo *", "ls -la", "cat src/environment.ts", "direnv allow .envrc"):
            self.assertEqual(guard("write", "Bash", command=command), 0, command)

    def test_named_secret_files_are_protected_only_when_they_exist(self):
        with tempfile.TemporaryDirectory() as cwd:
            payload = {"tool_name": "Bash", "tool_input": {"command": "cat credentials.env"}, "cwd": cwd}
            self.assertEqual(run_guard(["write"], payload)[0], 0)
            open(os.path.join(cwd, "credentials.env"), "w").close()
            self.assertEqual(run_guard(["write"], payload)[0], 2)

    def test_file_tools_cannot_reach_secrets(self):
        self.assertEqual(guard("read", "Grep", pattern="KEY", path="/repo/.env"), 2)
        self.assertEqual(guard("read", "Grep", pattern="KEY", path="src", glob="*.env*"), 2)
        self.assertEqual(guard("read", "Grep", pattern="KEY", path="src", glob="*.{ts,env}"), 2)
        self.assertEqual(guard("read", "Grep", pattern="KEY", path="src", glob="*.ts"), 0)
        self.assertEqual(guard("write", "Edit", file_path="/repo/.env", old_string="a", new_string="b"), 2)
        self.assertEqual(guard("write", "NotebookEdit", notebook_path="/repo/analysis.ipynb"), 0)
        self.assertEqual(guard("read", "Glob", pattern="**/.env*"), 0)  # names only, no contents


class ModeTest(unittest.TestCase):
    def test_auto_checks_workers_and_lets_other_callers_through(self):
        worker = {"tool_name": "Bash", "tool_input": {"command": "git push"}, "agent_type": "cc-standard-write"}
        self.assertEqual(run_guard(["auto"], worker)[0], 2)
        self.assertEqual(run_guard(["auto"], {**worker, "agent_type": "cheatcodes:cc-standard-write"})[0], 2)
        self.assertEqual(run_guard(["auto"], {**worker, "agent_type": "Explore"})[0], 0)
        main = {"tool_name": "Bash", "tool_input": {"command": "cat .env"}}
        self.assertEqual(run_guard(["auto"], main)[0], 0)
        self.assertEqual(run_guard(["auto", "--secrets"], main)[0], 2)
        self.assertEqual(run_guard(["auto", "--secrets"], {**main, "tool_input": {"command": "git push"}})[0], 0)

    def test_secrets_mode_applies_only_secret_rules(self):
        self.assertEqual(run_guard(["secrets"], {"tool_name": "Bash", "tool_input": {"command": "git push --force"}})[0], 0)
        self.assertEqual(run_guard(["secrets"], {"tool_name": "Bash", "tool_input": {"command": "cat .env"}})[0], 2)


class PayloadFormatTest(unittest.TestCase):
    def test_every_harness_payload_shape_is_understood(self):
        shapes = [
            {"tool_name": "Read", "tool_input": {"file_path": "/r/.env"}},                       # Claude Code, VS Code
            {"toolName": "view", "toolArgs": json.dumps({"path": "/r/.env"})},                   # Copilot CLI
            {"hook_event_name": "beforeReadFile", "file_path": "/r/.env", "content": "x"},       # Cursor
            {"hook_event_name": "beforeShellExecution", "command": "cat .env", "cwd": "/r"},     # Cursor
            {"tool_name": "Bash", "tool_input": {"command": "cat .env"}},                        # Codex, Claude Code
            {"tool_name": "exec_command", "tool_input": {"cmd": "cat .env"}},                    # Codex unified exec
        ]
        for payload in shapes:
            code, stdout = run_guard(["secrets"], payload)
            self.assertEqual(code, 2, payload)
            decision = json.loads(stdout)
            self.assertEqual(decision["permission"], "deny")                                    # Cursor
            self.assertEqual(decision["permissionDecision"], "deny")                            # Copilot

    def test_unparseable_or_non_object_payloads_are_blocked(self):
        for raw in ("not json", "[]", ""):
            self.assertEqual(run_guard(["secrets"], raw)[0], 2, raw)


if __name__ == "__main__":
    unittest.main()
