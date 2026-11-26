#!/usr/bin/env python3
"""Run one benchmark task with one variant in Claude Code or Cursor, replay a review of a finished run,
break a run's cost down by phase, or summarize finished runs. See README.md."""

import argparse
import glob
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SNIPPET = os.path.join(HERE, "agents-snippet.md")

VARIANTS = {
    "A": {"model": "opus"},
    "B": {"model": "sonnet"},
    "C": {"model": "opus", "snippet": True},
    "D": {"model": "opus", "skills": True},
    "E": {"model": "sonnet", "skills": True},
    # D until the plan is approved, then the conversation continues on Sonnet.
    "F": {"model": "opus", "skills": True, "switch": "sonnet"},
}
MODELS = {
    "claude": {"opus": "opus", "sonnet": "sonnet", "haiku": "haiku"},
    # Cursor's default effort for these models; list others with `agent models`.
    "cursor": {"opus": "claude-opus-5-5-medium", "sonnet": "claude-sonnet-5-5-medium",
               "haiku": "claude-haiku-5-5-thinking-medium"},
}
D_PREFIX = "Use cc-featuredev for this task.\n\n"
REVIEW_PREFIX = "Use cc-review to review the uncommitted changes in this repository, including staged deletions.\n\n"
# Headless runs otherwise look non-interactive, and agents then decide open questions themselves.
SESSION_NOTE = ("The user reads every reply you send and answers it in the next turn, so this session is "
                "interactive even though it runs headless. When a decision or an approval belongs to the user, "
                "end your turn with the question and wait for the answer.")
# Read-only commands, so checks are not denied; tests and linters come from the task's options.
READ_ONLY = ["Bash(cat *)", "Bash(grep *)", "Bash(head *)", "Bash(tail *)", "Bash(ls *)", "Bash(find *)",
             "Bash(wc *)", "Bash(git status*)", "Bash(git diff*)", "Bash(git log*)", "Bash(git show*)",
             "Bash(git grep *)", "Bash(cd *)", "Bash(git -C * status*)", "Bash(git -C * diff*)",
             "Bash(git -C * log*)", "Bash(git -C * show*)"]
CLAUDE_ALLOWED = READ_ONLY + ["Bash(git rm *)"]
TOKEN_FIELDS = ("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens")
# Cursor reports the cache fields under other names.
CURSOR_TOKEN_FIELDS = {"inputTokens": "inputTokens", "outputTokens": "outputTokens",
                       "cacheCreationInputTokens": "cacheWriteTokens", "cacheReadInputTokens": "cacheReadTokens"}
CURSOR_RULE = ".cursor/rules/bench-principles.mdc"
CURSOR_SESSION_RULE = ".cursor/rules/bench-session.mdc"
CURSOR_SKILLS = ".cursor/skills"
MODEL_COMMAND = re.compile(r"\A/model\s+(\S+)[ \t]*(?:\n|\Z)")
VERDICT = re.compile(r"\b(changes-required|approved-with-comments|approved)\b")

# List prices in $ per million tokens, used only for the phase breakdown; the run's total cost comes
# from the agent CLI. Fields: input, output, cache read, cache write (5 min), cache write (1 h).
PRICES = {
    "opus": (4.00, 20.00, 0.20, 5.00, 8.00),
    "sonnet": (2.00, 10.00, 0.10, 2.50, 4.00),
    "haiku": (0.10, 0.50, 0.01, 0.125, 0.20),
}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SPAWN_TOOLS = {"Agent", "Task"}
CHECK_COMMAND = re.compile(r"\b(test|tests|lint|typecheck|tsc|vue-tsc|eslint|stylelint|oxlint|oxfmt|prettier|fmt|"
                           r"vitest|jest|pytest|mypy|ruff|build|cargo|go (test|vet))\b")
DENIED = "Permission to use"


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], check=True, text=True, capture_output=True).stdout


def read_snippet():
    with open(SNIPPET, encoding="utf-8") as handle:
        return handle.read()


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2) + "\n")


def write_rule(worktree, path, description, body):
    os.makedirs(os.path.dirname(os.path.join(worktree, path)), exist_ok=True)
    with open(os.path.join(worktree, path), "w", encoding="utf-8") as handle:
        handle.write(f"---\ndescription: {description}\nalwaysApply: true\n---\n\n{body}\n")


def copy_skills(plugin, worktree):
    """Copy the skill folders into the worktree for Cursor; return the paths added."""
    paths = []
    for name in sorted(os.listdir(os.path.join(plugin, "skills"))):
        if not os.path.isfile(os.path.join(plugin, "skills", name, "SKILL.md")):
            continue
        target = os.path.join(CURSOR_SKILLS, name)
        if not os.path.exists(os.path.join(worktree, target)):
            shutil.copytree(os.path.join(plugin, "skills", name), os.path.join(worktree, target))
            paths.append(target)
    return paths


def skills_version(plugin):
    """The commit of the skills a run used, marked +dirty when they had uncommitted edits."""
    if os.path.abspath(plugin) != ROOT:
        return os.path.abspath(plugin)
    commit = git(ROOT, "rev-parse", "--short", "HEAD").strip()
    return commit + ("+dirty" if git(ROOT, "status", "--porcelain", "--", "skills").strip() else "")


def prepare(harness, variant, worktree):
    """Put variant files into the worktree; return the paths to leave out of the diff."""
    spec = VARIANTS[variant]
    if harness != "cursor":
        return []
    write_rule(worktree, CURSOR_SESSION_RULE, "Benchmark session", SESSION_NOTE)
    paths = [CURSOR_SESSION_RULE]
    if spec.get("snippet"):
        write_rule(worktree, CURSOR_RULE, "Engineering principles", read_snippet())
        paths.append(CURSOR_RULE)
    if spec.get("skills"):
        paths += copy_skills(ROOT, worktree)
    return paths


def command(harness, variant, model, worktree, extra, session):
    spec = VARIANTS[variant]
    if harness == "claude":
        system = SESSION_NOTE + ("\n\n" + read_snippet() if spec.get("snippet") else "")
        cmd = ["claude", "-p", "--output-format", "json", "--model", model, "--append-system-prompt", system,
               "--allowedTools", *CLAUDE_ALLOWED]
        if spec.get("skills"):
            # The review agent reads cc-review from the plugin folder, outside the worktree.
            cmd += ["--plugin-dir", ROOT, "--allowedTools", f"Read(/{ROOT}/skills/**)"]
    else:
        cmd = ["agent", "-p", "--output-format", "json", "--trust", "--model", model, "--workspace", worktree]
    return cmd + extra + (["--resume", session] if session else [])


def call_agent(cmd, cwd, message):
    # The message goes in on stdin so variadic options such as --allowedTools cannot swallow it.
    proc = subprocess.run(cmd, cwd=cwd, input=message, text=True, capture_output=True)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        sys.exit(f"{cmd[0]} exited with {proc.returncode}:\n{proc.stderr or proc.stdout}")
    if isinstance(data, list):
        data = next(item for item in reversed(data) if item.get("type") == "result")
    return data


def claude_usage(calls):
    # A resumed call reports totals for the whole session so far, subagents included,
    # so the largest value per field is the session total. A failed call reports zeros.
    models = {}
    for data in calls:
        for model, usage in (data.get("modelUsage") or {}).items():
            current = models.setdefault(model, dict.fromkeys(TOKEN_FIELDS, 0))
            for field in TOKEN_FIELDS:
                current[field] = max(current[field], usage.get(field, 0))
    return {
        "models": sorted(models),
        "cost_usd": round(max((d.get("total_cost_usd") or 0 for d in calls), default=0), 4),
        "tokens": {field: sum(m[field] for m in models.values()) for field in TOKEN_FIELDS},
        "tokens_by_model": models,
        "api_time_s": round(max((d.get("duration_api_ms") or 0 for d in calls), default=0) / 1000),
        "subagents": sum((d.get("subagent_stats") or {}).get("spawned", 0) for d in calls),
    }


def cursor_usage(calls, models):
    # Each call reports only its own usage and no cost; match request_ids in the Cursor
    # usage dashboard for cost.
    return {
        "models": sorted(set(models)),
        "cost_usd": None,
        "tokens": {field: sum((d.get("usage") or {}).get(name, 0) for d in calls) for field, name in CURSOR_TOKEN_FIELDS.items()},
        "api_time_s": round(sum(d.get("duration_api_ms") or 0 for d in calls) / 1000),
        "subagents": None,
        "request_ids": [d.get("request_id") for d in calls],
    }


# --- Cost breakdown from Claude Code session logs -------------------------------------------------

def claude_logs(session_id):
    """Return the main session log and its helper (subagent) logs, or None when not found."""
    projects = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude")), "projects")
    found = glob.glob(os.path.join(projects, "*", f"{session_id}.jsonl"))
    if not found:
        return None
    main = found[0]
    return main, sorted(glob.glob(os.path.join(main[:-len(".jsonl")], "subagents", "*.jsonl")))


def read_log(path):
    """Return the API requests in a session log, one per message id, and the denied tool calls."""
    requests, denied = {}, []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            entry = json.loads(line)
            message = entry.get("message") or {}
            content = message.get("content")
            if entry.get("type") == "assistant":
                request = requests.setdefault(message.get("id"), {"model": message.get("model", ""), "usage": {}, "tools": []})
                request["usage"] = message.get("usage") or request["usage"]
                request["tools"] += [c for c in content or [] if c.get("type") == "tool_use"]
            elif entry.get("type") == "user" and isinstance(content, list):
                for block in content:
                    text = block.get("content")
                    text = text if isinstance(text, str) else " ".join(t.get("text", "") for t in text or [])
                    if block.get("type") == "tool_result" and block.get("is_error") and text.startswith(DENIED):
                        denied.append(block.get("tool_use_id"))
    calls = {t["id"]: t for r in requests.values() for t in r["tools"]}
    return list(requests.values()), [calls.get(i, {}).get("input") or i for i in denied]


def tier(model):
    return next((name for name in PRICES if name in model), None)


def request_cost(model, usage):
    """List-price cost of one request, or None for a model without a price."""
    if not tier(model):
        return None
    price = PRICES[tier(model)]
    created = usage.get("cache_creation") or {}
    short, long = created.get("ephemeral_5m_input_tokens"), created.get("ephemeral_1h_input_tokens")
    if short is None and long is None:
        short, long = usage.get("cache_creation_input_tokens", 0), 0
    return (usage.get("input_tokens", 0) * price[0] + usage.get("output_tokens", 0) * price[1]
            + usage.get("cache_read_input_tokens", 0) * price[2] + (short or 0) * price[3] + (long or 0) * price[4]) / 1e6


def cache_write_cost(model, usage):
    if not tier(model):
        return 0.0
    return request_cost(model, {"cache_creation": usage.get("cache_creation"),
                                "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0)}) or 0.0


def phase(tools):
    """Name the phase of a main-session request by the tool calls it made."""
    names = {t.get("name") for t in tools}
    if names & EDIT_TOOLS:
        return "edit"
    if names & SPAWN_TOOLS:
        return "start helper"
    if any(t.get("name") == "Bash" and CHECK_COMMAND.search((t.get("input") or {}).get("command", "")) for t in tools):
        return "check"
    return "explore" if names else "reply"


def context_size(usage):
    return usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)


def helper_name(path, model):
    meta = path[:-len(".jsonl")] + ".meta.json"
    kind = read_json(meta).get("agentType", "helper") if os.path.exists(meta) else "helper"
    return f"helper: {kind} ({tier(model) or model})"


def breakdown(session_id):
    """Cost by phase and model at list price, from the session logs; None when the logs are missing."""
    logs = claude_logs(session_id)
    if not logs:
        return None
    main, helpers = logs
    phases, models = defaultdict(lambda: {"requests": 0, "cost_usd": 0.0}), defaultdict(float)
    total = writes = 0.0
    requests, denied = read_log(main)
    largest = max((context_size(r["usage"]) for r in requests), default=0)
    rows = [(phase(r["tools"]), r) for r in requests]
    for path in helpers:
        helper_requests, helper_denied = read_log(path)
        denied += helper_denied
        rows += [(helper_name(path, r["model"]), r) for r in helper_requests]
    for name, request in rows:
        cost = request_cost(request["model"], request["usage"])
        if cost is None:
            continue
        phases[name]["requests"] += 1
        phases[name]["cost_usd"] += cost
        models[request["model"]] += cost
        total += cost
        writes += cache_write_cost(request["model"], request["usage"])
    return {
        "computed_cost_usd": round(total, 4),
        "phases": {k: {"requests": v["requests"], "cost_usd": round(v["cost_usd"], 4)}
                   for k, v in sorted(phases.items(), key=lambda item: -item[1]["cost_usd"])},
        "models": {k: round(v, 4) for k, v in sorted(models.items())},
        "largest_context_tokens": largest,
        "cache_write_share": round(writes / total, 2) if total else None,
        "denied": denied,
    }


def print_breakdown(name, data):
    print(f"{name}: ${data['computed_cost_usd']:.2f} at list price, largest context {data['largest_context_tokens'] // 1000}k, "
          f"cache writes {round(100 * (data['cache_write_share'] or 0))}%")
    for key, row in data["phases"].items():
        share = 100 * row["cost_usd"] / data["computed_cost_usd"] if data["computed_cost_usd"] else 0
        print(f"  {key:32} {row['requests']:3} requests  ${row['cost_usd']:.2f}  {share:3.0f}%")
    if data["denied"]:
        print(f"  denied: {len(data['denied'])} tool calls")


# --- Runs -----------------------------------------------------------------------------------------

def read_reply(hint=""):
    print(f"Reply (finish with an empty line; an empty reply ends the run){hint}:", file=sys.stderr)
    lines = []
    for line in sys.stdin:
        if not line.strip():
            break
        lines.append(line.rstrip("\n"))
    return "\n".join(lines)


def model_command(harness, message):
    """Split a leading `/model <name>` line off a reply; return (model or None, rest of the reply)."""
    match = MODEL_COMMAND.match(message)
    if not match:
        return None, message
    return MODELS[harness].get(match.group(1), match.group(1)), message[match.end():].strip()


def diff_stats(worktree, base, excluded):
    git(worktree, "add", "--intent-to-add", ".")  # count new files, ignored ones stay out
    pathspec = ["--", "."] + [f":(exclude){path}" for path in excluded]
    files = insertions = deletions = 0
    for line in git(worktree, "diff", "--numstat", base, *pathspec).splitlines():
        added, removed, _ = line.split("\t", 2)
        files += 1
        if added != "-":
            insertions += int(added)
            deletions += int(removed)
    return {"files": files, "insertions": insertions, "deletions": deletions}, git(worktree, "diff", base, *pathspec)


def run(args):
    task = read_json(args.task)
    repo = os.path.abspath(args.repo)
    bench = os.path.abspath(args.bench or repo.rstrip(os.sep) + "-bench")
    name = f"{task['id']}-{args.harness}-{args.variant}-{args.run}"
    out = os.path.join(bench, "runs", name)
    worktree = os.path.join(out, "worktree")
    if os.path.exists(out):
        sys.exit(f"{out} already exists; use another --run number or delete it")
    os.makedirs(out)
    git(repo, "worktree", "add", "--detach", worktree, task["base"])
    if task.get("setup"):
        subprocess.run(task["setup"], shell=True, cwd=worktree, check=True)
    excluded = prepare(args.harness, args.variant, worktree)
    spec = VARIANTS[args.variant]
    model = args.model or MODELS[args.harness][spec["model"]]
    hint = f"; start the reply that approves the plan with '/model {spec['switch']}'" if spec.get("switch") else ""

    message = (D_PREFIX if spec.get("skills") else "") + task["prompt"]
    session, calls, transcript, used, switches = None, [], [], [], []
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    while True:
        print(f"[{name}] agent working on {model} ...", file=sys.stderr)
        data = call_agent(command(args.harness, args.variant, model, worktree, args.agent_args, session), worktree, message)
        session = data.get("session_id", session)
        calls.append(data)
        used.append(model)
        transcript += [f"## {'Prompt' if len(calls) == 1 else 'Reply'}\n\n{message}\n", f"## Agent\n\n{data.get('result', '')}\n"]
        print(f"\n{data.get('result', '')}\n")
        if data.get("is_error"):
            break
        message = read_reply(hint)
        switch, message = model_command(args.harness, message)
        while switch and not message:
            print(f"Switching to {switch}; now write the reply itself.", file=sys.stderr)
            message = read_reply()
        if switch:
            model = switch
            switches.append({"after_call": len(calls), "model": model})
            transcript.append(f"## Model switch\n\n{model}\n")
        if not message:
            break

    diff, patch = diff_stats(worktree, task["base"], excluded)
    criteria = task.get("criteria", [])
    if criteria:
        print("Acceptance criteria:\n" + "\n".join(f"  {i}. {c}" for i, c in enumerate(criteria, 1)), file=sys.stderr)
    print(f"Diff: {diff['files']} files, +{diff['insertions']} -{diff['deletions']}; worktree at {worktree}", file=sys.stderr)
    usage = claude_usage(calls) if args.harness == "claude" else cursor_usage(calls, used)
    costs = breakdown(session) if args.harness == "claude" and session else None
    denied = [p.get("tool_input") or p.get("tool_name") for d in calls for p in d.get("permission_denials") or []]
    if denied or (costs and costs["denied"]):
        print("Some tool calls were denied; see denied and breakdown.denied in result.json", file=sys.stderr)

    result = {
        "task": task["id"],
        "harness": args.harness,
        "variant": args.variant,
        "run": args.run,
        "base": task["base"],
        "skills": skills_version(ROOT) if spec.get("skills") else None,
        "started": started,
        "session_id": session,
        **usage,
        "model_switches": switches,
        "interventions": len(calls) - 1,
        "errors": [d.get("terminal_reason") or d.get("subtype") for d in calls if d.get("is_error")],
        "denied": denied,
        "diff": diff,
        "breakdown": costs,
        "criteria_total": len(criteria),
        "criteria_met": None,
        "notes": "",
        "calls": calls,
    }
    write_json(os.path.join(out, "result.json"), result)
    for filename, content in (("transcript.md", "\n".join(transcript)), ("diff.patch", patch)):
        with open(os.path.join(out, filename), "w", encoding="utf-8") as handle:
            handle.write(content)
    if costs:
        print_breakdown(name, costs)
    if result["errors"]:
        sys.exit(f"Saved {out}, but the run ended with an error ({', '.join(result['errors'])}): "
                 "it is not a valid result. Delete the folder and its worktree before rerunning.")
    print(f"Saved {out}. Fill in criteria_met in result.json after checking the result.", file=sys.stderr)


# --- Review replays -------------------------------------------------------------------------------

def score_review(text, defects):
    """The verdict a review report states, and which known defects it names."""
    verdict = VERDICT.search(text)
    return (verdict.group(1) if verdict else None,
            {d["name"]: bool(re.search(d["pattern"], text, re.IGNORECASE)) for d in defects})


def review(args):
    run_dir = os.path.abspath(args.run_dir)
    worktree = os.path.join(run_dir, "worktree")
    if not os.path.isdir(worktree):
        sys.exit(f"no worktree at {worktree}")
    brief = args.brief or os.path.join(run_dir, "review-brief.md")
    if not os.path.exists(brief):
        sys.exit(f"no review brief at {brief}; write the request, the user's decisions, and the criteria there")
    with open(brief, encoding="utf-8") as handle:
        message = REVIEW_PREFIX + handle.read().strip()
    defects_path = args.defects or os.path.join(run_dir, "known-defects.json")
    defects = read_json(defects_path) if os.path.exists(defects_path) else []
    plugin = os.path.abspath(args.skills or ROOT)
    model = MODELS[args.harness].get(args.model, args.model)
    added = []
    if args.harness == "claude":
        cmd = ["claude", "-p", "--output-format", "json", "--model", model, "--allowedTools", *READ_ONLY,
               "--plugin-dir", plugin, "--allowedTools", f"Read(/{plugin}/skills/**)"] + args.agent_args
    else:
        cmd = ["agent", "-p", "--output-format", "json", "--trust", "--model", model, "--workspace", worktree] + args.agent_args
        added = copy_skills(plugin, worktree)
        message += "\n\nFiles under .cursor/ belong to the benchmark setup; leave them out of the review."
    print(f"[{os.path.basename(run_dir)}] reviewing on {model} ...", file=sys.stderr)
    try:
        data = call_agent(cmd, worktree, message)
    finally:
        for path in added:
            shutil.rmtree(os.path.join(worktree, path), ignore_errors=True)
    text = data.get("result", "")
    verdict, found = score_review(text, defects)
    os.makedirs(os.path.join(run_dir, "reviews"), exist_ok=True)
    stem = f"{args.harness}-{args.model}" + (f"-{args.tag}" if args.tag else "")
    number = 1
    while True:  # reviews can run in parallel, so claim the file name before writing
        out = os.path.join(run_dir, "reviews", f"{stem}-{number}.json")
        try:
            with open(out, "x", encoding="utf-8"):
                break
        except FileExistsError:
            number += 1
    write_json(out, {
        "run": os.path.basename(run_dir),
        "harness": args.harness,
        "model": model,
        "tag": args.tag,
        "skills": skills_version(plugin),
        "options": args.agent_args,
        "cost_usd": data.get("total_cost_usd"),
        "turns": data.get("num_turns"),
        "verdict": verdict,
        "found": found,
        "denied": [p.get("tool_input") or p.get("tool_name") for p in data.get("permission_denials") or []],
        "session_id": data.get("session_id"),
        "request_id": data.get("request_id"),
        "result": text,
    })
    cost = "–" if data.get("total_cost_usd") is None else f"${data['total_cost_usd']:.2f}"
    names = ", ".join(f"{k}: {'yes' if v else 'no'}" for k, v in found.items()) or "no known defects listed"
    print(f"{cost}, verdict {verdict}, {names}. Read the report before trusting the match: {out}", file=sys.stderr)


# --- Breakdown and summary ------------------------------------------------------------------------

def result_paths(path):
    if os.path.isfile(os.path.join(path, "result.json")):
        return [os.path.join(path, "result.json")]
    return sorted(glob.glob(os.path.join(path, "runs", "*", "result.json")))


def breakdown_command(args):
    paths = result_paths(args.path)
    if not paths:
        sys.exit(f"no result.json under {args.path}")
    for path in paths:
        result = read_json(path)
        if result.get("harness", "claude") != "claude" or not result.get("session_id"):
            continue
        data = breakdown(result["session_id"])
        if not data:
            print(f"{os.path.basename(os.path.dirname(path))}: session log not found", file=sys.stderr)
            continue
        result["breakdown"] = data
        write_json(path, result)
        print_breakdown(os.path.basename(os.path.dirname(path)), data)


def mean(values):
    values = [v for v in values if v is not None]
    return statistics.mean(values) if values else None


def fmt(value, spec):
    return "–" if value is None else format(value, spec)


def summary(args):
    groups = defaultdict(list)
    for path in result_paths(args.bench):
        result = read_json(path)
        groups[(result["task"], result.get("harness", "claude"), result["variant"], result.get("skills") or "–")].append(result)
    if not groups:
        sys.exit(f"no results under {args.bench}/runs")

    print("| Task | Harness | Variant | Skills | Runs | Cost ($) | Tokens (k) | Interventions | Diff lines | Criteria met | Cost per accepted run ($) |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for (task, harness, variant, skills), runs in sorted(groups.items()):
        tokens = mean([sum(r["tokens"].values()) / 1000 for r in runs])
        lines = mean([r["diff"]["insertions"] + r["diff"]["deletions"] for r in runs])
        met = mean([r["criteria_met"] for r in runs])
        total = runs[0]["criteria_total"]
        criteria = f"{fmt(met, '.1f')}/{total}" if total else "–"
        accepted = sum(1 for r in runs if total and r["criteria_met"] == total)
        costs = [r["cost_usd"] for r in runs]
        per_accepted = sum(costs) / accepted if accepted and None not in costs else None
        print(f"| {task} | {harness} | {variant} | {skills} | {len(runs)} | {fmt(mean(costs), '.2f')} "
              f"| {fmt(tokens, '.0f')} | {fmt(mean([r['interventions'] for r in runs]), '.1f')} | {fmt(lines, '.0f')} "
              f"| {criteria} | {fmt(per_accepted, '.2f')} |")

    reviews = defaultdict(list)
    for path in sorted(glob.glob(os.path.join(args.bench, "runs", "*", "reviews", "*.json"))):
        data = read_json(path)
        reviews[(data["run"], data["harness"], data["model"], data.get("tag") or "–", data["skills"])].append(data)
    if not reviews:
        return
    print("\n| Run | Harness | Model | Tag | Skills | Reviews | Cost ($) | Verdicts | Known defects found |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for (run_name, harness, model, tag, skills), rows in sorted(reviews.items()):
        verdicts = ", ".join(sorted({r["verdict"] or "?" for r in rows}))
        found = ", ".join(f"{name} {sum(r['found'].get(name, False) for r in rows)}/{len(rows)}" for name in rows[0]["found"]) or "–"
        print(f"| {run_name} | {harness} | {model} | {tag} | {skills} | {len(rows)} | {fmt(mean([r['cost_usd'] for r in rows]), '.2f')} "
              f"| {verdicts} | {found} |")


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Options after -- go to the agent CLI unchanged.")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="run one task with one variant")
    run_parser.add_argument("--repo", required=True, help="repository the tasks run against")
    run_parser.add_argument("--task", required=True, help="task JSON file")
    run_parser.add_argument("--variant", required=True, choices=sorted(VARIANTS))
    run_parser.add_argument("--harness", choices=sorted(MODELS), default="claude")
    run_parser.add_argument("--run", type=int, default=1, help="repetition number")
    run_parser.add_argument("--bench", help="folder for worktrees and results (default: <repo>-bench)")
    run_parser.add_argument("--model", help="override the variant's model, e.g. for a smoke test")
    review_parser = commands.add_parser("review", help="review a finished run's change again with cc-review")
    review_parser.add_argument("run_dir", help="the run folder holding worktree/")
    review_parser.add_argument("--model", required=True, help="opus, sonnet, haiku, or a model name")
    review_parser.add_argument("--harness", choices=sorted(MODELS), default="claude")
    review_parser.add_argument("--brief", help="review brief (default: <run_dir>/review-brief.md)")
    review_parser.add_argument("--defects", help="known defects JSON (default: <run_dir>/known-defects.json)")
    review_parser.add_argument("--skills", help="plugin folder with skills/ to review with (default: this repository)")
    review_parser.add_argument("--tag", help="label for this configuration, e.g. low-effort")
    breakdown_parser = commands.add_parser("breakdown", help="cost by phase and model for Claude Code runs")
    breakdown_parser.add_argument("path", help="a run folder, or the bench folder holding runs/")
    summary_parser = commands.add_parser("summary", help="summarize finished runs and reviews")
    summary_parser.add_argument("bench", help="the bench folder holding runs/")
    # Options after `--` go to the agent CLI unparsed, so they can name any of its flags.
    argv = sys.argv[1:]
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    args.agent_args = argv[split + 1:]
    {"run": run, "review": review, "breakdown": breakdown_command, "summary": summary}[args.command](args)


if __name__ == "__main__":
    main()
