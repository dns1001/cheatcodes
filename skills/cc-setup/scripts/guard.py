#!/usr/bin/env python3
"""cheatcodes guard: a pre-tool-use hook that applies the shared policy.

Usage: guard.py <read|write|auto|secrets> [--secrets] [--policy PATH]

Modes:
  read, write  Check a cheatcodes worker with that access level (hooks scoped to a profile).
  auto         Derive the level from the payload's agent_type: cc-*-read and cc-*-write workers
               are checked; other callers, including the main session, are allowed. With
               --secrets, other callers still get the secret-file rules (hooks in settings
               files, which see every call).
  secrets      Secret-file rules only, for every caller (harnesses whose hooks don't say
               which agent is calling).

Reads one hook payload as JSON on stdin. Understands Claude Code and VS Code (tool_name,
tool_input), Copilot CLI (toolName, toolArgs), Cursor (command or file_path at the top
level), and Codex (tool_input.command or cmd). Exit 0 allows. A block exits 2 with the
reason on stderr and a deny decision on stdout in the shapes those harnesses read.

Shell commands are split on control operators and every segment must be allowed. Secret
files are recognized by path arguments and by mentions in commands. This is a guardrail
that catches direct access; the harness's own permission rules and OS sandbox, which
cc-setup also configures where available, are the boundary for indirect access.
"""
import fnmatch
import json
import os
import re
import sys

COMMAND_KEYS = ("command", "cmd")
PATH_KEYS = ("file_path", "filePath", "path", "paths", "notebook_path", "target_file", "file", "filename", "uri")
FILTER_KEYS = ("glob", "include", "includePattern", "file_pattern")
PATCH_KEYS = ("patchText", "patch", "input")
PATCH_FILE = re.compile(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", re.M)
LISTING_TOOLS = ("glob", "ls", "list", "list_dir", "file_search")
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")
WORKER = re.compile(r"(?:^|:)cc-(?:frontier|standard|utility)-(read|write)$")
# Candidate path tokens in a command: runs of path characters. Quotes, operators, '=' and
# ':' separate them, so `--include=*.env` and `HEAD:.env` yield `*.env` and `.env`.
# Brace alternatives such as `.{env,local}` are expanded first.
TOKEN = re.compile(r"[^\s'\"`=:;|&<>(){}\[\],]+")
BRACES = re.compile(r"\{([^{}]*,[^{}]*)\}")


def expand_braces(word, limit=64):
    words, done = [word], []
    while words and len(done) + len(words) <= limit:
        current = words.pop()
        match = BRACES.search(current)
        if not match:
            done.append(current)
            continue
        words += [current[:match.start()] + option + current[match.end():] for option in match.group(1).split(",")]
    return done + words


def candidate_tokens(text):
    for word in text.split():
        for expanded in expand_braces(word):
            yield from TOKEN.findall(expanded)


class Blocked(Exception):
    pass


def load_policy(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def decide(rules, subject, default="deny"):
    verdict = default
    for pattern, action in rules:
        if fnmatch.fnmatchcase(subject, pattern):
            verdict = action
    return verdict


# ---------------------------------------------------------------- secret files

def normalize(path):
    path = path.strip().strip("'\"").replace("\\", "/")
    if path.startswith("file://"):
        path = path[len("file://"):]
    return path.rstrip("/") or path


def is_secret_path(policy, path):
    path = normalize(path)
    if not path:
        return False
    return decide(policy["read_files"], path, "allow") == "deny" or \
        decide(policy["read_files"], os.path.basename(path), "allow") == "deny"


def secret_wildcard(policy, pattern):
    """A shell-style wildcard that can expand to a secret file. Like the shell, only a
    pattern that starts with a dot matches dot-files such as .env."""
    samples = [("prod.env", ".env" in pattern)]
    if pattern.startswith("."):
        samples += [(".env", True), (".env.local", True)]
    return any(enabled and fnmatch.fnmatchcase(sample, pattern) and is_secret_path(policy, sample)
               for sample, enabled in samples)


def secret_token(policy, token, cwd):
    """A command token that names a secret file, or a wildcard that can expand to one."""
    token = normalize(token)
    base = os.path.basename(token)
    if not base:
        return False
    if any(ch in base for ch in "*?["):
        return secret_wildcard(policy, base)
    if not is_secret_path(policy, token):
        return False
    # Dot-files such as .env.local are always secret. A name like prod.env is a secret
    # only if it exists, so mentions such as `process.env.PORT` stay usable.
    if base.startswith("."):
        return True
    return os.path.exists(os.path.join(cwd, token) if cwd else token)


def check_secret_command(policy, command, cwd):
    for token in candidate_tokens(command):
        if secret_token(policy, token, cwd):
            raise Blocked(f"the command refers to the protected file '{os.path.basename(normalize(token))}'")


def check_secret_paths(policy, tool_name, tool_input):
    tool = tool_name.lower()
    if any(word == tool or tool.endswith(word) for word in LISTING_TOOLS):
        return  # listings return names, not contents
    for key in PATH_KEYS:
        values = tool_input.get(key)
        for value in values if isinstance(values, list) else [values]:
            if isinstance(value, str) and is_secret_path(policy, value):
                raise Blocked(f"access to the protected file '{os.path.basename(normalize(value))}' is not allowed")
    for key in PATCH_KEYS:
        value = tool_input.get(key)
        for path in PATCH_FILE.findall(value) if isinstance(value, str) else []:
            if is_secret_path(policy, path):
                raise Blocked(f"patching the protected file '{os.path.basename(normalize(path))}' is not allowed")
    for key in FILTER_KEYS:
        value = tool_input.get(key)
        if not isinstance(value, str):
            continue
        for part in (p for word in expand_braces(value) for p in re.split(r"[,\s]+", word)):
            base = os.path.basename(normalize(part))
            if base and (is_secret_path(policy, base) or (any(c in base for c in "*?[") and secret_wildcard(policy, base))):
                raise Blocked(f"searching protected files ('{value}') is not allowed")


# ---------------------------------------------------------------- shell policy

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


def check_worker_command(policy, access, command):
    segments, flags = split_command(command)
    if access == "read":
        if flags["substitution"]:
            raise Blocked("command substitution is not allowed for read-only workers")
        if flags["redirect"]:
            raise Blocked("output redirection is not allowed for read-only workers")
    for segment in segments:
        if decide(policy["bash"][access], segment) != "allow":
            raise Blocked(f"'{segment}' is not allowed for {access} workers")


# ---------------------------------------------------------------- payloads

def parse_payload(payload):
    """Return (tool_name, tool_input, cwd, agent_type) from any supported payload shape."""
    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "")
    tool_input = payload.get("tool_input")
    if tool_input is None:
        tool_input = payload.get("toolArgs")
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except json.JSONDecodeError:
            tool_input = {"command": tool_input}
    if not isinstance(tool_input, dict):
        tool_input = {}
    # Cursor's beforeShellExecution and beforeReadFile put the subject at the top level.
    for key in ("command", "file_path"):
        if key not in tool_input and isinstance(payload.get(key), str):
            tool_input[key] = payload[key]
            tool_name = tool_name or ("Shell" if key == "command" else "Read")
    agent_type = str(payload.get("agent_type") or payload.get("agentType") or "")
    return tool_name, tool_input, str(payload.get("cwd") or ""), agent_type


def evaluate(policy, mode, payload, secrets_for_all=False):
    """Return None to allow or a reason to block."""
    tool_name, tool_input, cwd, agent_type = parse_payload(payload)
    access = mode if mode in ("read", "write") else None
    if mode == "auto":
        match = WORKER.search(agent_type)
        if match:
            access = match.group(1)
        elif not secrets_for_all:
            return None
    try:
        command = next((tool_input[k] for k in COMMAND_KEYS if isinstance(tool_input.get(k), str) and tool_input[k].strip()), None)
        if command is not None:
            check_secret_command(policy, command, cwd)
            if access:
                check_worker_command(policy, access, command)
            return None
        check_secret_paths(policy, tool_name, tool_input)
    except Blocked as blocked:
        return str(blocked)
    return None


def deny_output(reason):
    # Exit code 2 blocks everywhere; these fields carry the reason in Cursor and Copilot.
    return {
        "permission": "deny",
        "user_message": reason,
        "agent_message": reason,
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }


def main(argv):
    if not argv or argv[0] not in ("read", "write", "auto", "secrets"):
        print("usage: guard.py <read|write|auto|secrets> [--secrets] [--policy PATH]", file=sys.stderr)
        return 2
    mode = argv[0]
    policy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.json")
    if "--policy" in argv:
        policy_path = argv[argv.index("--policy") + 1]
    try:
        policy = load_policy(policy_path)
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("payload is not a JSON object")
    except (OSError, ValueError) as error:
        reason = f"cheatcodes guard could not evaluate the call: {error}"
        print(json.dumps(deny_output(reason)))
        print(reason, file=sys.stderr)
        return 2
    reason = evaluate(policy, mode, payload, secrets_for_all=mode == "secrets" or "--secrets" in argv)
    if reason:
        message = f"Blocked by cheatcodes policy: {reason}. Report the blocker to the caller instead of working around it."
        print(json.dumps(deny_output(message)))
        print(message, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
