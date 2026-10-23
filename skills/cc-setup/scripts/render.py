#!/usr/bin/env python3
"""Render cheatcodes worker profiles for a harness, and check an installation.

  render.py render --harness opencode --scope user --model frontier=<id> --model standard=<id> \
      --model utility=<id> [--effort standard=medium] [--project-dir DIR] [--dry-run] [--force]
      [--secrets session|workers] [--claude-sandbox]
  render.py render --from-config [--scope user|project] [--project-dir DIR]
  render.py doctor [--scope user|project] [--project-dir DIR]
  render.py matrix

Standard library only. Profiles and permissions come from ../spec/. Generated files are
recorded with their hashes so later renders never overwrite files a user edited unless
--force is given. Unset tiers inherit the session model.

Besides the profiles, each harness gets the strongest secret-file protection it supports
(--secrets session, the default, protects every session; --secrets workers only the
cc-* workers): Claude Code permission deny rules and a settings hook, a Codex permission
profile enforced by the OS sandbox, an OpenCode plugin, Cursor hooks and .cursorignore,
and a Copilot hooks file. Shared configuration files are merged: only the entries
cheatcodes manages are added, replaced, or removed.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_DIR = os.path.join(SKILL_DIR, "spec")
SCRIPTS_DIR = os.path.join(SKILL_DIR, "scripts")
HARNESSES = ("opencode", "claude-code", "codex", "cursor", "copilot")
INHERIT = "inherit"

# What each harness can enforce, with session-wide secret protection installed. Shown by
# `matrix`; `doctor` reports the levels of the actual installation. "enforced" means the
# harness's permission system or the OS sandbox; "guarded" means a cheatcodes hook, which
# matches paths and command text and so catches direct but not indirect access;
# "advisory" means profile instructions only.
ENFORCEMENT = {
    "opencode": {"model": "per profile", "read-only": "enforced", "shell policy": "enforced", ".env reads": "enforced (permissions) + guarded (plugin)", "no MCP": "enforced", "continue worker": "task_id"},
    "claude-code": {"model": "per profile", "read-only": "guarded (hook)", "shell policy": "guarded (hook)", ".env reads": "enforced (permission rules) + guarded (hook)", "no MCP": "enforced", "continue worker": "SendMessage"},
    "codex": {"model": "per profile, parent's provider", "read-only": "advisory", "shell policy": "advisory", ".env reads": "enforced (OS sandbox)", "no MCP": "advisory", "continue worker": "followup_task"},
    "cursor": {"model": "per profile, may fall back", "read-only": "enforced", "shell policy": "advisory", ".env reads": "guarded (hooks) + .cursorignore", "no MCP": "advisory", "continue worker": "agent id"},
    "copilot": {"model": "per profile", "read-only": "enforced (tools)", "shell policy": "guarded (hook)", ".env reads": "guarded (hook)", "no MCP": "enforced (tools)", "continue worker": "fresh only"},
}
# Levels when a protection is missing or switched off.
FALLBACK = {
    "opencode": {".env reads": "enforced (worker permissions)"},
    "claude-code": {".env reads": "guarded (worker hooks)"},
    "codex": {".env reads": "advisory"},
    "cursor": {".env reads": "advisory"},
    "copilot": {".env reads": "guarded (worker hooks)"},
}


def load_json(name):
    with open(os.path.join(SPEC_DIR, name), encoding="utf-8") as handle:
        return json.load(handle)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- locations

class Locations:
    def __init__(self, scope, project_dir, home):
        self.scope = scope
        self.project_dir = os.path.abspath(project_dir) if project_dir else os.getcwd()
        self.home = os.path.abspath(home) if home else os.path.expanduser("~")
        self.isolated = bool(home)

    def _env(self, name, fallback):
        value = None if self.isolated else os.environ.get(name)
        return value or fallback

    def xdg_config(self):
        return self._env("XDG_CONFIG_HOME", os.path.join(self.home, ".config"))

    def claude_config_dir(self):
        return self._env("CLAUDE_CONFIG_DIR", os.path.join(self.home, ".claude"))

    def codex_home(self):
        return self._env("CODEX_HOME", os.path.join(self.home, ".codex"))

    def copilot_home(self):
        return self._env("COPILOT_HOME", os.path.join(self.home, ".copilot"))

    def state_dir(self):
        if self.scope == "project":
            return os.path.join(self.project_dir, ".cheatcodes")
        return os.path.join(self.xdg_config(), "cheatcodes")

    def agents_dir(self, harness):
        if self.scope == "project":
            return os.path.join(self.project_dir, {
                "opencode": ".opencode/agents",
                "claude-code": ".claude/agents",
                "codex": ".codex/agents",
                "cursor": ".cursor/agents",
                "copilot": ".github/agents",
            }[harness])
        return {
            "opencode": os.path.join(self.xdg_config(), "opencode", "agents"),
            "claude-code": os.path.join(self.claude_config_dir(), "agents"),
            "codex": os.path.join(self.codex_home(), "agents"),
            "cursor": os.path.join(self.home, ".cursor", "agents"),
            "copilot": os.path.join(self.copilot_home(), "agents"),
        }[harness]

    def guard_command(self, mode, harness):
        """Shell command that runs the installed guard; mode is e.g. `read` or `auto --secrets`."""
        if self.scope == "project":
            base = "$CLAUDE_PROJECT_DIR/.cheatcodes" if harness == "claude-code" else ".cheatcodes"
            return f'python3 "{base}/guard.py" {mode}'
        return f'python3 "{os.path.join(self.state_dir(), "guard.py")}" {mode}'


# ---------------------------------------------------------------- formatting helpers

def yaml_key(key):
    return key if key.replace("_", "").isalpha() else json.dumps(key)


def yaml_scalar(value):
    unsafe = (": " in value or " #" in value or value[:1] in "!&*[]{}|>'\"%@`#,?-:" or value != value.strip())
    return json.dumps(value) if unsafe else value


def yaml_single(value):
    return "'" + value.replace("'", "''") + "'"


def frontmatter(lines, body):
    return "---\n" + "\n".join(lines) + "\n---\n\n" + body + "\n"


def stripped(pattern):
    return pattern.rstrip("*").strip()


def advisory(policy, access, shell=True, files=True, mcp=True):
    """Plain-language policy for harnesses that cannot enforce it."""
    rules = policy["bash"][access]
    parts = []
    if access == "read":
        parts.append("Access: read-only. Do not create, edit, move, or delete files, and do not run state-changing commands.")
        if shell:
            allowed = ", ".join(f"`{stripped(p)}`" for p, a in rules if a == "allow")
            denied = ", ".join(f"`{p.strip('*')}`" for p, a in rules if a == "deny" and p != "*")
            parts.append(f"Shell use is limited to {allowed}; never use {denied}, output redirection, or command substitution.")
    else:
        if shell:
            denied = ", ".join(f"`{stripped(p)}`" for p, a in rules if a == "deny" and p != "*")
            parts.append(f"Never run {denied}.")
    if files:
        parts.append("Do not read `.env` files other than `.env.example`.")
    if mcp:
        parts.append("Do not use MCP tools or dispatch other agents.")
    return "\n\n" + " ".join(parts) if parts else ""


# ---------------------------------------------------------------- renderers

def render_opencode(profile, model, effort, policy, body, locations):
    access = profile["access"]
    lines = [f"description: {yaml_scalar(profile['description'])}", "mode: subagent"]
    if model != INHERIT:
        lines.append(f"model: {model}")
    if effort:
        lines.append(f"reasoningEffort: {effort}")
    lines += ["permission:", '  "*": deny']
    for tool in policy["tools"][access]:
        if tool == "read":
            lines.append("  read:")
            lines += [f"    {yaml_key(p)}: {a}" for p, a in policy["read_files"]]
        elif tool == "bash":
            lines.append("  bash:")
            lines += [f"    {yaml_key(p)}: {a}" for p, a in policy["bash"][access] + secret_command_rules(policy)]
        else:
            lines.append(f"  {tool}: allow")
    return frontmatter(lines, body)


def render_claude_code(profile, model, effort, policy, body, locations):
    access = profile["access"]
    tools = ["Read", "Glob", "Grep", "Bash", "Skill"] + (["Edit", "Write"] if access == "write" else [])
    lines = [
        f"name: {profile['name']}",
        f"description: {yaml_scalar(profile['description'])}",
        f"model: {model}",
    ]
    if effort:
        lines.append(f"effort: {effort}")
    lines += [
        f"tools: {', '.join(tools)}",
        "hooks:",
        "  PreToolUse:",
        f'    - matcher: "{CLAUDE_HOOK_MATCHER}"',
        "      hooks:",
        "        - type: command",
        f"          command: {yaml_single(locations.guard_command(access, 'claude-code'))}",
    ]
    return frontmatter(lines, body)


def render_codex(profile, model, effort, policy, body, locations):
    access = profile["access"]
    # Codex reads files and skill instructions through the shell; the Git-only
    # allowlist used with native file tools would prevent those read-only tasks.
    instructions = body + advisory(policy, access, shell=access != "read", files=False)
    denied_files = ", ".join(f"`{p}`" for p, action in policy["read_files"] if action == "deny")
    file_exceptions = ", ".join(f"`{p}`" for p, action in policy["read_files"] if action == "allow" and p != "*")
    instructions += (
        f" Do not read files matching {denied_files}, except {file_exceptions}."
        " Exclude those protected files from all content searches, including recursive searches"
        " and searches of hidden or ignored files."
        " For broad searches, use exclusion-only globs so ordinary files remain in scope;"
        " inspect allowed exception files separately when needed."
    )
    if access == "read":
        denied_commands = ", ".join(f"`{p.strip('*')}`" for p, action in policy["bash"][access] if action == "deny" and p != "*")
        instructions += (
            " Use local read-only shell inspection and search to load assigned skills and inspect current"
            " working-tree files, including untracked files."
            f" Never use {denied_commands}, output redirection, or command substitution."
            " Do not make network requests (for example with `curl` or `wget`), or run builds, tests,"
            " package managers, or other commands that may write caches or artifacts."
        )
    lines = [f"name = {json.dumps(profile['name'])}", f"description = {json.dumps(profile['description'])}"]
    if model != INHERIT:
        lines.append(f"model = {json.dumps(model)}")
    if effort:
        lines.append(f"model_reasoning_effort = {json.dumps(effort)}")
    lines.append("developer_instructions = '''\n" + instructions + "\n'''")
    return "\n".join(lines) + "\n"


def render_cursor(profile, model, effort, policy, body, locations):
    access = profile["access"]
    model_value = model if model == INHERIT or not effort else f"{model}[effort={effort}]"
    lines = [
        f"name: {profile['name']}",
        f"description: {yaml_scalar(profile['description'])}",
        f"model: {yaml_scalar(model_value)}",
        f"readonly: {'true' if access == 'read' else 'false'}",
    ]
    return frontmatter(lines, body + advisory(policy, access, files=True, mcp=True))


def render_copilot(profile, model, effort, policy, body, locations):
    access = profile["access"]
    tools = ["read", "search", "execute"] + (["edit"] if access == "write" else [])
    lines = [f"name: {profile['name']}", f"description: {yaml_scalar(profile['description'])}"]
    if model != INHERIT:
        lines.append(f"model: {yaml_scalar(model)}")
    if effort:
        lines.append(f"reasoning-effort: {effort}")
    lines += [
        "tools: [" + ", ".join(f"'{t}'" for t in tools) + "]",
        "user-invocable: false",
        "hooks:",
        "  PreToolUse:",
        "    - type: command",
        f"      command: {yaml_single(locations.guard_command(access, 'copilot'))}",
        "      timeoutSec: 10",
    ]
    return frontmatter(lines, body + advisory(policy, access, mcp=False))


RENDERERS = {
    "opencode": (render_opencode, ".md"),
    "claude-code": (render_claude_code, ".md"),
    "codex": (render_codex, ".toml"),
    "cursor": (render_cursor, ".md"),
    "copilot": (render_copilot, ".agent.md"),
}


# ---------------------------------------------------------------- secret protection

CLAUDE_HOOK_MATCHER = "Bash|Read|Grep|Glob|Edit|Write|MultiEdit|NotebookEdit"
CURSOR_EVENTS = ("beforeShellExecution", "beforeReadFile", "preToolUse")
MANAGED_BEGIN = "# >>> cheatcodes (managed by cc-setup; rerun cc-setup to change)"
MANAGED_END = "# <<< cheatcodes"
MANAGED_LINE = "# managed by cheatcodes"
# Linux and Windows enumerate `**` deny globs when each sandboxed process starts; this caps
# the depth of that scan (macOS matches natively). Secrets deeper in the tree stay
# readable there, so raise it for deeply nested repositories.
CODEX_GLOB_DEPTH = 6
# Options of installations recorded before they existed; the CLI defaults to --secrets session.
DEFAULT_OPTIONS = {"secrets": "workers", "claude_sandbox": False}
# Characters that precede a file name in a command: `cat .env`, `./.env`, `HEAD:.env`, `--file=.env`, quotes.
PATH_PREFIXES = (" ", "/", ":", "=", "'", '"')


def secret_rules(policy):
    return [(pattern, action) for pattern, action in policy["read_files"] if pattern != "*"]


def secret_command_rules(policy):
    """OpenCode shell patterns that deny commands naming a protected dot-file.

    Only names that start a path count, so `process.env` stays usable; the patterns
    cannot carve out exceptions, so `.env.example` is blocked in commands too.
    """
    rules = []
    for pattern, action in secret_rules(policy):
        if action != "deny":
            continue
        for prefix in PATH_PREFIXES:
            rule = "*" + prefix + pattern.lstrip("*").rstrip("*") + "*"
            if not any(fnmatch.fnmatchcase(rule, existing) for existing, _ in rules):
                rules.append([rule, "deny"])
    return rules


def claude_read_rules(policy):
    """Claude Code deny rules; a gitignore negation re-allows exceptions such as .env.example.

    The explicit `**/` matters: Claude Code also turns Read deny rules into sandbox read
    denies, and only the `**/` form reaches nested files there.
    """
    return [f"Read(**/{p})" if a == "deny" else f"Read(!**/{p})" for p, a in secret_rules(policy)]


def claude_sandbox_paths(policy):
    """Project-relative sandbox read rules. The sandbox ignores rule negations, so the
    exception is re-opened with allowRead, which wins as the narrower path."""
    rules = secret_rules(policy)
    return ([f"./**/{p}" for p, a in rules if a == "deny"], [f"./**/{p}" for p, a in rules if a == "allow"])


def codex_deny_globs(policy):
    """Deny-only globs for a Codex permission profile.

    Codex globs can only deny, so an exception like `*.env.example` inside `*.env.*` is
    expressed by denying every name that diverges from it: `*.env.[!e]*`, `*.env.e`,
    `*.env.e[!x]*`, and so on, plus longer names such as `*.env.example.bak`.
    """
    rules = secret_rules(policy)
    globs = []
    for pattern, action in rules:
        if action != "deny":
            continue
        exceptions = [e for e, a in rules if a == "allow" and fnmatch.fnmatchcase(e, pattern)]
        prefix = pattern[:-1]
        literal = exceptions[0][len(prefix):] if len(exceptions) == 1 and exceptions[0].startswith(prefix) else None
        if not pattern.endswith("*") or not literal or any(c in literal for c in "*?[]"):
            globs.append("**/" + pattern)  # no exception to carve out, or one we cannot express: deny all
            continue
        for i in range(len(literal)):
            globs.append(f"**/{prefix}{literal[:i]}")
            globs.append(f"**/{prefix}{literal[:i]}[!{literal[i]}]*")
        globs.append(f"**/{prefix}{literal}?*")
    return globs


def gitignore_lines(policy):
    return [p if a == "deny" else "!" + p for p, a in secret_rules(policy)]


def strip_managed(text):
    lines, inside = [], False
    for line in (text or "").splitlines():
        if line.strip() == MANAGED_BEGIN:
            inside = True
        elif line.strip() == MANAGED_END and inside:
            inside = False
        elif not inside and not line.rstrip().endswith(MANAGED_LINE):
            lines.append(line)
    return "\n".join(lines).strip("\n")


def append_block(base, block_lines):
    block = "\n".join([MANAGED_BEGIN, *block_lines, MANAGED_END])
    return (base + "\n\n" if base else "") + block + "\n"


def parse_json_object(text):
    if text is None or not text.strip():
        return {}, None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return None, f"not valid JSON ({error})"
    return (data, None) if isinstance(data, dict) else (None, "not a JSON object")


def is_cheatcodes_hook(entry):
    """A hook entry (Claude group, Cursor or Copilot command) that runs the cheatcodes guard."""
    commands = [entry.get("command", "")] + [h.get("command", "") for h in entry.get("hooks", []) if isinstance(h, dict)]
    return any("cheatcodes/guard.py" in str(c) for c in commands)


class Merge:
    """A shared configuration file that cheatcodes merges managed entries into.

    build(text, previous) returns (new_text, managed, problem): new_text None means
    leave the file alone; managed is recorded in the state file for the next render.
    check(text) returns a problem or None.
    """

    def __init__(self, path, build, check):
        self.path, self.build, self.check = path, build, check


def claude_settings_merge(locations, options, policy):
    if locations.scope == "project":
        path = os.path.join(locations.project_dir, ".claude", "settings.json")
    else:
        path = os.path.join(locations.claude_config_dir(), "settings.json")
    session = options["secrets"] == "session"
    rules = claude_read_rules(policy) if session else []
    # Project profiles' frontmatter hooks only run in trusted folders, so project scope
    # always registers the guard in settings; `--secrets` extends it to every caller.
    need_hook = session or locations.scope == "project"
    command = locations.guard_command("auto --secrets" if session else "auto", "claude-code")
    hook = {"matcher": CLAUDE_HOOK_MATCHER, "hooks": [{"type": "command", "command": command}]}
    sandbox = bool(options.get("claude_sandbox"))
    # Relative sandbox paths resolve against the settings file, so they only work for project
    # settings; in user settings the converted Read rules apply (without the exception).
    paths = {}
    if sandbox and session and locations.scope == "project":
        paths["denyRead"], paths["allowRead"] = claude_sandbox_paths(policy)

    def build(text, previous):
        data, error = parse_json_object(text)
        if error:
            return None, previous, f"{error}; merge the cheatcodes entries by hand"
        before = json.dumps(data, sort_keys=True)
        permissions = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
        old = set(previous.get("deny", [])) | set(rules)
        deny = [r for r in permissions.get("deny", []) if r not in old] + rules
        if deny:
            permissions["deny"] = deny
        else:
            permissions.pop("deny", None)
        if permissions:
            data["permissions"] = permissions
        else:
            data.pop("permissions", None)
        hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
        entries = [e for e in hooks.get("PreToolUse", []) if not is_cheatcodes_hook(e)] + ([hook] if need_hook else [])
        if entries:
            hooks["PreToolUse"] = entries
        else:
            hooks.pop("PreToolUse", None)
        if hooks:
            data["hooks"] = hooks
        else:
            data.pop("hooks", None)
        box = data.get("sandbox") if isinstance(data.get("sandbox"), dict) else {}
        filesystem = box.get("filesystem") if isinstance(box.get("filesystem"), dict) else {}
        for key in ("denyRead", "allowRead"):
            old_paths = set(previous.get(key, [])) | set(paths.get(key, []))
            kept = [p for p in filesystem.get(key, []) if p not in old_paths] + paths.get(key, [])
            if kept:
                filesystem[key] = kept
            else:
                filesystem.pop(key, None)
        if filesystem:
            box["filesystem"] = filesystem
        else:
            box.pop("filesystem", None)
        if sandbox:
            box.update({"enabled": True, "allowUnsandboxedCommands": False})
        elif previous.get("sandbox"):
            for key, value in (("enabled", True), ("allowUnsandboxedCommands", False)):
                if box.get(key) == value:
                    box.pop(key)
        if box:
            data["sandbox"] = box
        else:
            data.pop("sandbox", None)
        managed = {"deny": rules, "sandbox": sandbox, **paths}
        if json.dumps(data, sort_keys=True) == before and text is not None:
            return text, managed, None
        if not data and text is None:
            return None, managed, None
        return json.dumps(data, indent=2) + "\n", managed, None

    def check(text):
        data, error = parse_json_object(text)
        if error:
            return error
        missing = [r for r in rules if r not in data.get("permissions", {}).get("deny", [])]
        if missing:
            return "permission deny rules missing: " + ", ".join(missing)
        if need_hook and not any(is_cheatcodes_hook(e) for e in data.get("hooks", {}).get("PreToolUse", [])):
            return "guard hook missing" + ("; project profile hooks only run after the folder is trusted" if locations.scope == "project" else "")
        if sandbox and not (data.get("sandbox", {}).get("enabled") is True and data["sandbox"].get("allowUnsandboxedCommands") is False):
            return "sandbox settings missing"
        return None

    return [Merge(path, build, check)]


def codex_config_merge(locations, options, policy):
    path = os.path.join(locations.project_dir, ".codex", "config.toml") if locations.scope == "project" \
        else os.path.join(locations.codex_home(), "config.toml")
    session = options["secrets"] == "session"
    block = [
        "[permissions.cheatcodes]",
        'description = "Workspace access without protected secret files"',
        'extends = ":workspace"',
        "",
        "[permissions.cheatcodes.filesystem]",
        f"glob_scan_max_depth = {CODEX_GLOB_DEPTH}",
        "",
        '[permissions.cheatcodes.filesystem.":workspace_roots"]',
        *[f'"{glob}" = "deny"' for glob in codex_deny_globs(policy)],
    ]
    top = f'default_permissions = "cheatcodes"  {MANAGED_LINE}'

    def conflict(base):
        top_level = re.split(r"(?m)^\s*\[", base, maxsplit=1)[0]  # keys inside [profiles.x] tables don't apply by default
        if re.search(r"(?m)^\s*sandbox_mode\s*=", top_level):
            return "sets sandbox_mode, so Codex would ignore permission profiles; remove it to enable the cheatcodes profile"
        if re.search(r"(?m)^\s*default_permissions\s*=", top_level):
            return "already selects a permission profile; add the cheatcodes deny globs to that profile by hand"
        return None

    def build(text, previous):
        base = strip_managed(text)
        if not session:
            return (None if text is None else (base + "\n" if base else "")), {}, None
        problem = conflict(base)
        if problem:
            return None, previous, problem
        return top + "\n" + append_block(base, block), {"profile": "cheatcodes"}, None

    def check(text):
        if not session:
            return None
        if text is None or top not in text or MANAGED_BEGIN not in text:
            return "permission profile missing"
        return conflict(strip_managed(text))

    return [Merge(path, build, check)]


def cursor_merges(locations, options, policy):
    session = options["secrets"] == "session"
    hooks_path = os.path.join(locations.project_dir if locations.scope == "project" else locations.home, ".cursor", "hooks.json")
    command = locations.guard_command("secrets", "cursor")

    def build_hooks(text, previous):
        data, error = parse_json_object(text)
        if error:
            return None, previous, f"{error}; merge the cheatcodes hooks by hand"
        installed = any(is_cheatcodes_hook(e) for event in CURSOR_EVENTS for e in data.get("hooks", {}).get(event, []))
        if not session and not installed:
            return text, {}, None
        data.setdefault("version", 1)
        hooks = data.setdefault("hooks", {})
        for event in CURSOR_EVENTS:
            entries = [e for e in hooks.get(event, []) if not is_cheatcodes_hook(e)] + ([{"command": command}] if session else [])
            if entries:
                hooks[event] = entries
            else:
                hooks.pop(event, None)
        return json.dumps(data, indent=2) + "\n", {}, None

    def check_hooks(text):
        if not session:
            return None
        data, error = parse_json_object(text)
        if error:
            return error
        missing = [e for e in CURSOR_EVENTS if not any(is_cheatcodes_hook(h) for h in data.get("hooks", {}).get(e, []))]
        return ("guard hooks missing for " + ", ".join(missing)) if missing else None

    merges = [Merge(hooks_path, build_hooks, check_hooks)]
    if locations.scope == "project":
        ignore_path = os.path.join(locations.project_dir, ".cursorignore")
        lines = gitignore_lines(policy)

        def build_ignore(text, previous):
            base = strip_managed(text)
            if not session:
                return (None if text is None else (base + "\n" if base else "")), {}, None
            return append_block(base, lines), {}, None

        def check_ignore(text):
            return None if not session or (text and MANAGED_BEGIN in text) else ".cursorignore entries missing"

        merges.append(Merge(ignore_path, build_ignore, check_ignore))
    return merges


MERGES = {
    "claude-code": claude_settings_merge,
    "codex": codex_config_merge,
    "cursor": cursor_merges,
}


def owned_extras(harness, locations, options, policy):
    """Whole files cheatcodes owns besides the profiles: {path: content}."""
    if harness == "copilot":
        root = os.path.join(locations.project_dir, ".github") if locations.scope == "project" else locations.copilot_home()
        mode = "auto --secrets" if options["secrets"] == "session" else "auto"
        hooks = {"version": 1, "hooks": {"PreToolUse": [
            {"type": "command", "command": locations.guard_command(mode, "copilot"), "timeoutSec": 10}]}}
        return {os.path.join(root, "hooks", "cheatcodes.json"): json.dumps(hooks, indent=2) + "\n"}
    if harness == "opencode" and options["secrets"] == "session":
        root = os.path.join(locations.project_dir, ".opencode") if locations.scope == "project" \
            else os.path.join(locations.xdg_config(), "opencode")
        return {os.path.join(root, "plugins", "cheatcodes-guard.js"): opencode_plugin(locations)}
    return {}


def opencode_plugin(locations):
    """OpenCode only intercepts tools through JS plugins; this one delegates to guard.py."""
    with open(os.path.join(SCRIPTS_DIR, "opencode-guard.js"), encoding="utf-8") as handle:
        template = handle.read()
    # Project scope resolves the guard from the project directory OpenCode passes in.
    guard = "null" if locations.scope == "project" else json.dumps(os.path.join(locations.state_dir(), "guard.py"))
    return template.replace("__GUARD__", guard)


def harness_options(choice):
    options = dict(DEFAULT_OPTIONS)
    options.update({k: choice[k] for k in DEFAULT_OPTIONS if k in choice})
    return options


def plan_files(harness, models, efforts, locations, options=None):
    """Return {absolute_path: content} for the profiles and other files cheatcodes owns."""
    spec, policy = load_json("profiles.json"), load_json("policy.json")
    render, ext = RENDERERS[harness]
    target = locations.agents_dir(harness)
    files = {}
    for profile in spec["profiles"]:
        tier = profile["tier"]
        model = models.get(tier) or INHERIT
        effort = efforts.get(tier)
        body = spec["instructions"][profile["access"]]
        files[os.path.join(target, profile["name"] + ext)] = render(profile, model, effort, policy, body, locations)
    files.update(owned_extras(harness, locations, options or dict(DEFAULT_OPTIONS), policy))
    return files


def plan_merges(harness, locations, options):
    factory = MERGES.get(harness)
    return factory(locations, options, load_json("policy.json")) if factory else []


# ---------------------------------------------------------------- state

def read_state(locations):
    path = os.path.join(locations.state_dir(), "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    return {"version": 1, "harnesses": {}, "files": {}}


def write_state(locations, state):
    os.makedirs(locations.state_dir(), exist_ok=True)
    with open(os.path.join(locations.state_dir(), "config.json"), "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, sort_keys=True)
        handle.write("\n")


def state_key(locations, path):
    return os.path.relpath(path, locations.project_dir) if locations.scope == "project" else path


def read_text(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write_text(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def install_guard(locations, dry_run):
    destination = locations.state_dir()
    if dry_run:
        print(f"would install guard.py and policy.json into {destination}")
        return
    os.makedirs(destination, exist_ok=True)
    shutil.copyfile(os.path.join(SCRIPTS_DIR, "guard.py"), os.path.join(destination, "guard.py"))
    shutil.copyfile(os.path.join(SPEC_DIR, "policy.json"), os.path.join(destination, "policy.json"))


def parse_pairs(pairs, label):
    result = {}
    for pair in pairs or []:
        tier, sep, value = pair.partition("=")
        if not sep or tier not in ("frontier", "standard", "utility") or not value:
            raise SystemExit(f"invalid --{label} '{pair}': expected frontier|standard|utility=<value>")
        result[tier] = value
    return result


def enforcement(harness, options, problems):
    """Enforcement levels for an installation; problems maps a merge path to its problem."""
    levels = dict(ENFORCEMENT[harness])
    if options["secrets"] != "session" or problems:
        levels.update(FALLBACK[harness])
    if harness == "claude-code" and options.get("claude_sandbox") and not problems:
        levels[".env reads"] = "enforced (permission rules, OS sandbox) + guarded (hook)"
    levels["secret protection"] = "all sessions" if options["secrets"] == "session" else "workers only"
    return levels


# ---------------------------------------------------------------- commands

def cmd_render(args):
    locations = Locations(args.scope, args.project_dir, args.home)
    state = read_state(locations)
    if args.from_config:
        jobs = state.get("harnesses", {})
        if not jobs:
            raise SystemExit(f"no saved configuration in {locations.state_dir()}; run render with --harness first")
    else:
        if not args.harness:
            raise SystemExit("--harness is required unless --from-config is given")
        models, efforts = parse_pairs(args.model, "model"), parse_pairs(args.effort, "effort")
        jobs = {h: {"models": models, "efforts": efforts, "secrets": args.secrets, "claude_sandbox": args.claude_sandbox}
                for h in args.harness}

    recorded = state.setdefault("files", {})
    managed = state.setdefault("managed", {})
    skipped, problems = [], []
    for harness, choice in jobs.items():
        options = harness_options(choice)
        files = plan_files(harness, choice.get("models", {}), choice.get("efforts", {}), locations, options)
        for path, content in files.items():
            key = state_key(locations, path)
            current = read_text(path)
            if current is not None and not args.force and current != content and sha256(current) != recorded.get(key):
                skipped.append(path)
                continue
            if args.dry_run:
                print(f"--- {path}\n{content}")
                continue
            write_text(path, content)
            recorded[key] = sha256(content)
            print(f"wrote {path}")
        for extra in owned_extras(harness, locations, {**options, "secrets": "session"}, load_json("policy.json")):
            # Files a previous render owned but the current options don't need.
            key = state_key(locations, extra)
            current = read_text(extra)
            if extra not in files and current is not None and sha256(current) == recorded.get(key):
                if args.dry_run:
                    print(f"would remove {extra}")
                else:
                    os.remove(extra)
                    recorded.pop(key, None)
                    print(f"removed {extra}")
        for merge in plan_merges(harness, locations, options):
            key = state_key(locations, merge.path)
            current = read_text(merge.path)
            new, entries, problem = merge.build(current, managed.get(key, {}))
            if problem:
                problems.append(f"{merge.path}: {problem}")
                continue
            managed[key] = entries
            if new is None or new == current:
                continue
            if args.dry_run:
                print(f"--- {merge.path} (merged)\n{new}")
                continue
            write_text(merge.path, new)
            print(f"updated {merge.path}")
        state["harnesses"][harness] = {"models": choice.get("models", {}), "efforts": choice.get("efforts", {}),
                                       **{k: options[k] for k in DEFAULT_OPTIONS}}

    install_guard(locations, args.dry_run)
    if not args.dry_run:
        state["scope"] = locations.scope
        write_state(locations, state)
    for path in skipped:
        print(f"skipped {path}: edited since cheatcodes generated it (rerun with --force to overwrite)", file=sys.stderr)
    for problem in problems:
        print(f"skipped {problem}", file=sys.stderr)
    return 1 if skipped or problems else 0


def cmd_doctor(args):
    locations = Locations(args.scope, args.project_dir, args.home)
    state = read_state(locations)
    harnesses = args.harness or list(state.get("harnesses", {}))
    if not harnesses:
        print(f"No cheatcodes configuration in {locations.state_dir()}. Run cc-setup first.")
        return 1
    problems = 0
    if shutil.which("python3") is None:
        print("! python3 is not on PATH; guard hooks cannot run")
        problems += 1
    guard = os.path.join(locations.state_dir(), "guard.py")
    if not os.path.exists(guard):
        print(f"! guard not installed at {guard}")
        problems += 1
    for harness in harnesses:
        choice = state.get("harnesses", {}).get(harness, {})
        options = harness_options(choice)
        files = plan_files(harness, choice.get("models", {}), choice.get("efforts", {}), locations, options)
        print(f"\n{harness} ({locations.scope}) -> {locations.agents_dir(harness)}")
        for path, content in files.items():
            name = os.path.basename(path)
            current = read_text(path)
            if current is None:
                print(f"  ! missing {name}")
                problems += 1
                continue
            print(f"  {'ok' if current == content else '~ edited'} {name}")
        merge_problems = {}
        for merge in plan_merges(harness, locations, options):
            current = read_text(merge.path)
            problem = merge.check(current)
            if problem:
                merge_problems[merge.path] = problem
                print(f"  ! {merge.path}: {problem}")
                problems += 1
            elif current is not None:
                print(f"  ok {merge.path}")
        models = choice.get("models", {})
        print("  models: " + ", ".join(f"{t}={models.get(t, INHERIT)}" for t in ("frontier", "standard", "utility")))
        for capability, level in enforcement(harness, options, merge_problems).items():
            print(f"  {capability}: {level}")
        if harness == "codex" and options["secrets"] == "session":
            print("  note: Codex applies the cheatcodes permission profile only without --sandbox/-s, --full-auto, or sandbox_mode"
                  + ("; project config loads only for trusted projects" if locations.scope == "project" else ""))
    if "claude-code" in harnesses and "copilot" in harnesses:
        print("\nnote: VS Code Copilot also reads Claude Code agent folders, so cc-* profiles may appear twice there.")
    if "cursor" in harnesses and ("claude-code" in harnesses or "codex" in harnesses):
        print("\nnote: Cursor also reads Claude Code and Codex agent folders; its own .cursor profiles take precedence.")
    print("\nRestart the harness so it picks up new profiles and hooks, then run a small tracer task to confirm routing.")
    return 1 if problems else 0


def cmd_matrix(args):
    rows = {h: enforcement(h, {**DEFAULT_OPTIONS, "secrets": "session"}, {}) for h in HARNESSES}
    capabilities = list(rows["opencode"])
    width = max(len(c) for c in capabilities) + 2
    column = max(len(v) for r in rows.values() for v in r.values()) + 2
    print("".ljust(width) + "".join(h.ljust(column) for h in HARNESSES))
    for capability in capabilities:
        print(capability.ljust(width) + "".join(rows[h][capability].ljust(column) for h in HARNESSES))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render and check cheatcodes worker profiles.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("render", "doctor"):
        p = sub.add_parser(name)
        p.add_argument("--harness", action="append", choices=HARNESSES)
        p.add_argument("--scope", choices=("user", "project"), default="user")
        p.add_argument("--project-dir")
        p.add_argument("--home", help=argparse.SUPPRESS)
    render = sub.choices["render"]
    render.add_argument("--model", action="append", metavar="TIER=ID")
    render.add_argument("--effort", action="append", metavar="TIER=LEVEL")
    render.add_argument("--secrets", choices=("session", "workers"), default="session",
                        help="protect secret files in every session (default) or only in cc-* workers")
    render.add_argument("--claude-sandbox", action="store_true",
                        help="also enable Claude Code's OS sandbox for shell commands, without unsandboxed retries")
    render.add_argument("--from-config", action="store_true")
    render.add_argument("--dry-run", action="store_true")
    render.add_argument("--force", action="store_true")
    sub.add_parser("matrix")
    args = parser.parse_args(argv)
    return {"render": cmd_render, "doctor": cmd_doctor, "matrix": cmd_matrix}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
