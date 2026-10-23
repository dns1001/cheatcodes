import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, "skills", "cc-setup", "scripts", "guard.py")
POLICY = os.path.join(ROOT, "skills", "cc-setup", "spec", "policy.json")


def guard(access, tool_name, **tool_input):
    payload = json.dumps({"tool_name": tool_name, "tool_input": tool_input})
    result = subprocess.run([sys.executable, GUARD, access, "--policy", POLICY], input=payload, text=True, capture_output=True)
    return result.returncode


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


if __name__ == "__main__":
    unittest.main()
