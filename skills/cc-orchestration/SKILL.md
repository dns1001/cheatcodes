---
name: cc-orchestration
description: Shared orchestration rules for cheatcodes workflows such as cc-featuredev — intake, worker routing, delegation, workflow state, and tree snapshots. Load when a cheatcodes workflow skill directs you to.
---

# Workflow orchestration

Mechanics shared by every cheatcodes workflow. The workflow skill owns its sequence and routing table; this skill owns how those are carried out. Read the references the workflow names before the step that needs them:

- [Intake](references/intake.md): how to obtain the task from a configured context source or the user.
- [Routing](references/routing.md): how workflow roles map to this harness's worker profiles, and the fallback when they are not installed.
- [Delegation](references/delegation.md): task packets, fresh versus continued worker contexts, and checking returned evidence.
- [State and review scope](references/state.md): `state.json`, resumption, ownership, and tree snapshots.
- Harness notes: read only the file for the harness you are running in — [OpenCode](references/harness/opencode.md), [Claude Code](references/harness/claude-code.md), [Codex](references/harness/codex.md), [Cursor](references/harness/cursor.md), [GitHub Copilot](references/harness/copilot.md). If none matches, apply the generic rules and state which capabilities you could not confirm.

`scripts/tree.sh` lives in this skill's directory. Run it with the repository root as the working directory, for example `sh <this-skill-dir>/scripts/tree.sh`.
