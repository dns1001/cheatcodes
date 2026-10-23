---
name: cc-setup
description: Set up or update cheatcodes in this environment — install worker profiles with model routing and permissions for the user's harness, and record the repository's context source, artifacts folder, and verification commands. Use on first install, after updating cheatcodes, or to change harness or models.
disable-model-invocation: true
---

# Set up cheatcodes

Configure two things, in this order: **worker profiles** (one per routing role, with the user's models and the strongest permissions the harness can enforce, plus the harness's secret-file protection) and the repository's **`## cheatcodes` section** (context source, artifacts folder, verification commands). `scripts/render.py` in this skill's directory writes all profile files; never hand-write or hand-edit them. It needs `python3` and only the standard library.

Ask with the native user-question tool when available (for example `question`, `AskUserQuestion`, or `request_user_input`), one round per section below, giving a recommended answer for each question. Otherwise ask numbered questions in text.

## 1. Explore before asking

- Identify the harness you are running in. Note other harnesses that appear configured (`~/.config/opencode`, `~/.claude`, `~/.codex`, `~/.cursor`, `~/.copilot`, and project folders such as `.opencode/`, `.claude/`, `.github/agents/`).
- Run `python3 <this-skill-dir>/scripts/render.py doctor` (and with `--scope project` inside a repository) to find an existing installation. If one exists, offer to re-render it unchanged with `render --from-config`, which is the update path after upgrading cheatcodes, or to change it. Installations recorded before the secret-file scope existed keep workers-only protection; offer all sessions as a change.
- In the repository: `AGENTS.md` and `CLAUDE.md` (and whether one imports the other), an existing `## cheatcodes` section, the git remote, check scripts (`package.json` scripts, `Makefile`, `pyproject.toml`, CI config), and reference patterns in recent branch names and commit messages, such as `PROJ-123` or `#42`.
- Context sources the session can already use: skills, CLIs (`gh`, `glab`, `jira`), or MCP servers for issue trackers or documentation.

## 2. Harness and scope

- **Harness:** recommend the current one; offer the other detected ones. Each harness is rendered separately.
- **Scope:** explain what each option writes, then let the user choose. **User** (recommended): profiles, hooks, and settings go into the harness's user folder, models stay personal, and the profiles appear in every project opened in this harness; the repository only gets the `## cheatcodes` section. **Project**, for teams that commit one shared configuration: profiles, hooks, and `.cheatcodes/` go into the repository, everyone shares the models and provider, and nothing outside the repository changes.

## 3. Models

For each harness, list the available models using the "Models" line of its notes in [cc-orchestration](../cc-orchestration/SKILL.md) (`references/harness/<harness>.md`), for example `opencode models`. Never invent model ids: use listed ids or what the user types.

Recommend one model per tier: **frontier** is the most capable model available (independent review, hard problems), **standard** is a balanced mid-tier model (exploration, implementation), and **utility** is a fast, inexpensive model (bounded extraction). Offer an optional reasoning effort per tier where the harness supports one, and allow `inherit` for any tier. Codex workers always use the parent session's provider; say so if the user expects another.

## 4. Protection

Explain the two kinds of rules in one or two sentences each: worker rules (read-only workers, no commits or history rewrites) come with the profiles; secret-file rules keep `.env` files except `.env.example` away from agents. Then ask:

- **Secret-file scope:** offer **all sessions** (`--secrets session`, the default), which also protects the main session, and **workers only** (`--secrets workers`), which leaves sessions other than cheatcodes workers untouched. State the reach for the chosen scope: in user scope, all sessions means every project opened in this harness, including projects that don't use cheatcodes; in project scope, only sessions in this repository. Recommend all sessions, and workers only when the user wants other projects untouched or their main session needs `.env` access. Tell the user that the guard fails closed: if its installed copy goes missing, every tool call it covers is blocked (in user scope, in every project) until `cc-setup` is rerun or the protection is re-rendered with `--secrets workers`. In project scope, `.cheatcodes/` must be committed together with the harness settings that call it.
- **Claude Code only, OS sandbox:** recommend leaving it off unless the user wants indirect reads (such as `grep -r` over the repository) stopped too. `--claude-sandbox` enables Claude Code's sandbox for shell commands without unsandboxed retries, which also changes how commands are approved and blocks network access the sandbox doesn't allow. On Linux it needs `bubblewrap` and `socat`.

Mention the harness-specific limits that apply: Codex ignores its permission profile when started with `-s`/`--sandbox`, `--full-auto`, or a `sandbox_mode` setting, and loads project config only for trusted projects; Cursor's hooks can't tell workers apart, so its worker shell rules stay advisory. `render.py` merges these protections into the harness's existing settings files and reports conflicts instead of overwriting them; resolve a reported conflict with the user rather than editing around it.

## 5. Context source

Explain that cheatcodes workflows start from a task, and that a context source lets them fetch tickets or issues from a reference instead of the user pasting them. Offer the sources you discovered (for example "the `jira-read` skill for `PROJ-123` keys" or "`gh issue view` for `#42` in this GitHub repository"), plus **none**. If no source is available, recommend none for now, say the workflow will ask for the task to be pasted, and suggest installing a skill or MCP server for the team's tracker later. Record the reference pattern the source handles.

## 6. Repository conventions

- **Artifacts folder:** recommend `.agents/cheatcodes-artifacts/`, gitignored. Teams that want workflow history reviewed can commit it.
- **Verification commands:** propose the lint, type-check, and test commands you found; the user confirms or edits them.

## 7. Confirm, then write

1. Show a draft of everything that will change, grouped into files inside the repository and files outside it: the `render.py render ... --dry-run` file list with models per tier, the settings files it merges protections into, and the `## cheatcodes` section below. Wait for explicit confirmation.
2. Render each harness, for example:
   `python3 <this-skill-dir>/scripts/render.py render --harness opencode --scope user --model frontier=<id> --model standard=<id> --model utility=<id> --effort standard=medium --secrets session`
   Add `--project-dir <repo>` for project scope; for Claude Code this also merges the guard hook into `.claude/settings.json`, keeping existing settings. If the script reports skipped files that the user edited, show the difference and ask before rerunning with `--force`.
3. Write the section into the repository's agent instructions. Edit the file that already exists; if `CLAUDE.md` only imports `AGENTS.md`, edit `AGENTS.md`; if neither exists, ask which to create. Replace an existing `## cheatcodes` section instead of adding a second one. Add the artifacts folder to `.gitignore` when chosen.

```markdown
## cheatcodes

Settings for cheatcodes workflow skills. Edit freely; run `cc-setup` to change harness or models.

- **Context source:** Use the `<skill, CLI, or MCP server>` for references matching `<pattern>`. (Or: None configured; ask the user to paste the task.)
- **Artifacts:** `.agents/cheatcodes-artifacts/` (gitignored)
- **Verification commands:** `<lint>`, `<type-check>`, `<test>`
```

## 8. Check and report

Run `render.py doctor` for the chosen scope. Report the profiles written, the models per tier, and the enforcement levels it prints, distinguishing what is enforced by the harness or the OS sandbox, what is guarded by the cheatcodes hook (direct access only), and what is advisory in this harness. Tell the user to restart the harness so it discovers the new profiles, and suggest a small tracer task (for example `cc-featuredev` on a trivial change) to confirm that exploration, implementation, and review dispatch to the expected profiles.

Complete when the profiles pass doctor, the section is written, and the user knows which protections are enforced and which are advisory.
