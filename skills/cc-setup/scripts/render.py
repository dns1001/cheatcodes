#!/usr/bin/env python3
"""Render cheatcodes worker profiles for a harness, and check an installation.

  render.py render --harness opencode --scope user --model frontier=<id> --model standard=<id> \
      --model utility=<id> [--effort standard=medium] [--project-dir DIR] [--dry-run] [--force]
  render.py render --from-config [--scope user|project] [--project-dir DIR]
  render.py doctor [--scope user|project] [--project-dir DIR]
  render.py matrix

Standard library only. Profiles and permissions come from ../spec/. Generated files are
recorded with their hashes so later renders never overwrite files a user edited unless
--force is given. Unset tiers inherit the session model.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_DIR = os.path.join(SKILL_DIR, "spec")
SCRIPTS_DIR = os.path.join(SKILL_DIR, "scripts")
HARNESSES = ("opencode", "claude-code", "codex", "cursor", "copilot")
INHERIT = "inherit"

# What each harness can enforce for worker profiles. Shown by `matrix` and `doctor`.
ENFORCEMENT = {
    "opencode": {"model": "per profile", "read-only": "enforced", "shell policy": "enforced", ".env reads": "enforced", "no MCP": "enforced", "continue worker": "task_id"},
    "claude-code": {"model": "per profile", "read-only": "enforced", "shell policy": "enforced (hook)", ".env reads": "enforced (hook)", "no MCP": "enforced", "continue worker": "SendMessage"},
    "codex": {"model": "per profile, parent's provider", "read-only": "advisory", "shell policy": "advisory", ".env reads": "advisory", "no MCP": "advisory", "continue worker": "followup_task"},
    "cursor": {"model": "per profile, may fall back", "read-only": "enforced", "shell policy": "advisory", ".env reads": "advisory", "no MCP": "advisory", "continue worker": "agent id"},
    "copilot": {"model": "per profile", "read-only": "enforced (tools)", "shell policy": "best-effort (hook)", ".env reads": "best-effort (hook)", "no MCP": "enforced (tools)", "continue worker": "fresh only"},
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
            "codex": os.path.join(self._env("CODEX_HOME", os.path.join(self.home, ".codex")), "agents"),
            "cursor": os.path.join(self.home, ".cursor", "agents"),
            "copilot": os.path.join(self.home, ".copilot", "agents"),
        }[harness]

    def guard_command(self, access, harness):
        if self.scope == "project":
            base = "$CLAUDE_PROJECT_DIR/.cheatcodes" if harness == "claude-code" else ".cheatcodes"
            return f'python3 "{base}/guard.py" {access}'
        return f'python3 "{os.path.join(self.state_dir(), "guard.py")}" {access}'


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
            lines += [f"    {yaml_key(p)}: {a}" for p, a in policy["bash"][access]]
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
        '    - matcher: "Bash|Read"',
        "      hooks:",
        "        - type: command",
        f"          command: {yaml_single(locations.guard_command(access, 'claude-code'))}",
    ]
    return frontmatter(lines, body)


def render_codex(profile, model, effort, policy, body, locations):
    instructions = body + advisory(policy, profile["access"])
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
        "    - hooks:",
        "        - type: command",
        f"          command: {yaml_single(locations.guard_command(access, 'copilot'))}",
    ]
    return frontmatter(lines, body + advisory(policy, access, mcp=False))


RENDERERS = {
    "opencode": (render_opencode, ".md"),
    "claude-code": (render_claude_code, ".md"),
    "codex": (render_codex, ".toml"),
    "cursor": (render_cursor, ".md"),
    "copilot": (render_copilot, ".agent.md"),
}


CLAUDE_SETTINGS_HOOK = {
    "matcher": "Bash|Read",
    "hooks": [{"type": "command", "command": 'python3 "$CLAUDE_PROJECT_DIR/.cheatcodes/guard.py" auto'}],
}


def is_cheatcodes_hook(entry):
    return any("cheatcodes/guard.py" in str(h.get("command", "")) for h in entry.get("hooks", []))


def merge_claude_settings(locations, dry_run):
    """Register the guard in .claude/settings.json for project scope.

    Claude Code skips frontmatter hooks of project agents until the folder's workspace
    trust dialog is accepted, which never happens in headless runs. A settings hook in
    `auto` mode keeps workers guarded either way. Other settings and hooks are preserved.
    """
    path = os.path.join(locations.project_dir, ".claude", "settings.json")
    settings = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as handle:
                settings = json.load(handle)
        except json.JSONDecodeError as error:
            print(f"skipped {path}: not valid JSON ({error}); add the cheatcodes guard hook by hand", file=sys.stderr)
            return False
    entries = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    entries[:] = [e for e in entries if not is_cheatcodes_hook(e)] + [CLAUDE_SETTINGS_HOOK]
    content = json.dumps(settings, indent=2) + "\n"
    if dry_run:
        print(f"--- {path} (merged)\n{content}")
        return True
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    print(f"updated {path}")
    return True


def claude_settings_hook_installed(locations):
    path = os.path.join(locations.project_dir, ".claude", "settings.json")
    try:
        with open(path, encoding="utf-8") as handle:
            entries = json.load(handle).get("hooks", {}).get("PreToolUse", [])
    except (OSError, json.JSONDecodeError, AttributeError):
        return False
    return any(is_cheatcodes_hook(e) for e in entries)


def plan_files(harness, models, efforts, locations):
    """Return {absolute_path: content} for one harness."""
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
    return files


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
        jobs = {h: {"models": models, "efforts": efforts} for h in args.harness}

    recorded = state.setdefault("files", {})
    skipped = []
    for harness, choice in jobs.items():
        files = plan_files(harness, choice.get("models", {}), choice.get("efforts", {}), locations)
        for path, content in files.items():
            key = os.path.relpath(path, locations.project_dir) if locations.scope == "project" else path
            if os.path.exists(path) and not args.force:
                with open(path, encoding="utf-8") as handle:
                    current = handle.read()
                if current != content and sha256(current) != recorded.get(key):
                    skipped.append(path)
                    continue
            if args.dry_run:
                print(f"--- {path}\n{content}")
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
            recorded[key] = sha256(content)
            print(f"wrote {path}")
        if harness == "claude-code" and locations.scope == "project" and not merge_claude_settings(locations, args.dry_run):
            skipped.append(os.path.join(locations.project_dir, ".claude", "settings.json"))
        state["harnesses"][harness] = {"models": choice.get("models", {}), "efforts": choice.get("efforts", {})}

    install_guard(locations, args.dry_run)
    if not args.dry_run:
        state["scope"] = locations.scope
        write_state(locations, state)
    for path in skipped:
        print(f"skipped {path}: edited since cheatcodes generated it (rerun with --force to overwrite)", file=sys.stderr)
    return 1 if skipped else 0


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
        files = plan_files(harness, choice.get("models", {}), choice.get("efforts", {}), locations)
        print(f"\n{harness} ({locations.scope}) -> {locations.agents_dir(harness)}")
        for path, content in files.items():
            name = os.path.basename(path)
            if not os.path.exists(path):
                print(f"  ! missing {name}")
                problems += 1
                continue
            with open(path, encoding="utf-8") as handle:
                current = handle.read()
            print(f"  {'ok' if current == content else '~ edited'} {name}")
        if harness == "claude-code" and locations.scope == "project":
            if claude_settings_hook_installed(locations):
                print("  ok guard hook in .claude/settings.json")
            else:
                print("  ! guard hook missing from .claude/settings.json; profile hooks only run after the folder is trusted")
                problems += 1
        models = choice.get("models", {})
        print("  models: " + ", ".join(f"{t}={models.get(t, INHERIT)}" for t in ("frontier", "standard", "utility")))
        for capability, level in ENFORCEMENT[harness].items():
            print(f"  {capability}: {level}")
    if "claude-code" in harnesses and "copilot" in harnesses:
        print("\nnote: VS Code Copilot also reads Claude Code agent folders, so cc-* profiles may appear twice there.")
    if "cursor" in harnesses and ("claude-code" in harnesses or "codex" in harnesses):
        print("\nnote: Cursor also reads Claude Code and Codex agent folders; its own .cursor profiles take precedence.")
    print("\nRestart the harness so it picks up new profiles, then run a small tracer task to confirm routing.")
    return 1 if problems else 0


def cmd_matrix(args):
    capabilities = list(ENFORCEMENT["opencode"])
    width = max(len(c) for c in capabilities) + 2
    print("".ljust(width) + "".join(h.ljust(30) for h in HARNESSES))
    for capability in capabilities:
        print(capability.ljust(width) + "".join(ENFORCEMENT[h][capability].ljust(30) for h in HARNESSES))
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
    render.add_argument("--from-config", action="store_true")
    render.add_argument("--dry-run", action="store_true")
    render.add_argument("--force", action="store_true")
    sub.add_parser("matrix")
    args = parser.parse_args(argv)
    return {"render": cmd_render, "doctor": cmd_doctor, "matrix": cmd_matrix}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
