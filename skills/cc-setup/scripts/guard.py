#!/usr/bin/env python3
"""cheatcodes worker guard: a PreToolUse hook that applies the shared policy.

Usage: guard.py <read|write|auto> [--policy PATH]

Reads the hook payload (JSON with tool_name and tool_input) from stdin. Exits 0 to
allow and 2 with a reason on stderr to block, which Claude Code and VS Code both
feed back to the model. Shell commands are split on control operators and every
segment must be allowed. This is a guardrail, not a sandbox.

`auto` derives the access level from the payload's agent_type, for hooks registered
in settings files that see every tool call: cc-*-read and cc-*-write workers are
checked, every other caller (including the main session) is allowed.
"""
import fnmatch
import json
import os
import re
import sys

COMMAND_KEYS = ("command", "cmd")
PATH_KEYS = ("file_path", "filePath", "path", "notebook_path")
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")
WORKER = re.compile(r"(?:^|:)cc-(?:frontier|standard|utility)-(read|write)$")


def load_policy(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def decide(rules, subject):
    verdict = "deny"
    for pattern, action in rules:
        if fnmatch.fnmatchcase(subject, pattern):
            verdict = action
    return verdict


def split_command(command):
    """Split on ; & | && || and newlines outside quotes. Returns (segments, flags)."""
    segments, current = [], []
    flags = {"substitution": False, "redirect": False}
    quote = None
    i = 0
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(command):
                current.append(command[i:i + 2])
                i += 2
                continue
            if ch == quote:
                quote = None
            elif quote == '"' and (ch == "`" or command.startswith("$(", i)):
                flags["substitution"] = True
            current.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            current.append(ch)
        elif ch == "\\" and i + 1 < len(command):
            current.append(command[i:i + 2])
            i += 2
            continue
        elif ch in ";|&\n":
            segments.append("".join(current))
            current = []
        elif ch == "`" or command.startswith("$(", i) or command.startswith("<(", i):
            flags["substitution"] = True
            current.append(ch)
        elif ch == ">":
            j = i + 1
            if j < len(command) and command[j] in ">&":
                j += 1
            while j < len(command) and command[j] == " ":
                j += 1
            target = re.match(r"[^\s;|&<>]*", command[j:]).group(0)
            if not (target == "/dev/null" or target.isdigit() or target == "-"):
                flags["redirect"] = True
            current.append(command[i:j + len(target)])
            i = j + len(target)
            continue
        else:
            current.append(ch)
        i += 1
    segments.append("".join(current))
    cleaned = []
    for segment in segments:
        words = segment.strip().split()
        while words and ENV_ASSIGNMENT.match(words[0]):
            words.pop(0)
        if words:
            cleaned.append(" ".join(words))
    return cleaned, flags


def check_command(policy, access, command):
    segments, flags = split_command(command)
    if access == "read":
        if flags["substitution"]:
            return "command substitution is not allowed for read-only workers"
        if flags["redirect"]:
            return "output redirection is not allowed for read-only workers"
    rules = policy["bash"][access]
    for segment in segments:
        if decide(rules, segment) != "allow":
            return f"'{segment}' is not allowed for {access} workers"
    return None


def check_path(policy, path):
    if decide(policy["read_files"], path) != "allow":
        return f"reading '{os.path.basename(path)}' is not allowed for workers"
    return None


def evaluate(policy, access, payload):
    tool_input = payload.get("tool_input") or payload.get("toolArgs") or {}
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except json.JSONDecodeError:
            tool_input = {}
    if not isinstance(tool_input, dict):
        return None
    for key in COMMAND_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return check_command(policy, access, value)
    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "").lower()
    is_edit = any(word in tool_name for word in ("edit", "write", "create"))
    for key in PATH_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value and not is_edit:
            return check_path(policy, value)
    return None


def main(argv):
    if not argv or argv[0] not in ("read", "write", "auto"):
        print("usage: guard.py <read|write|auto> [--policy PATH]", file=sys.stderr)
        return 2
    access = argv[0]
    policy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.json")
    if "--policy" in argv:
        policy_path = argv[argv.index("--policy") + 1]
    try:
        policy = load_policy(policy_path)
        payload = json.load(sys.stdin)
    except (OSError, json.JSONDecodeError) as error:
        print(f"cheatcodes guard could not evaluate the call: {error}", file=sys.stderr)
        return 2
    if access == "auto":
        match = WORKER.search(str(payload.get("agent_type") or ""))
        if not match:
            return 0
        access = match.group(1)
    reason = evaluate(policy, access, payload)
    if reason:
        print(f"Blocked by cheatcodes policy: {reason}. Report the blocker to the caller instead of working around it.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
