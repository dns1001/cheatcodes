# Cursor

- **Profiles:** `cc-*` subagents in `.cursor/agents/` or `~/.cursor/agents/`. Cursor also reads `.claude/agents/` and `.codex/agents/`; `.cursor/` takes precedence on name conflicts.
- **Dispatch:** the subagent (Task) tool with the profile name. Each execution returns an agent id; pass it to resume the worker with its context.
- **Ask the user:** the native question tool when available, otherwise numbered questions in text.
- **Enforcement:** `readonly: true` on read profiles blocks file edits and state-changing shell commands. Workers inherit the parent's tools, including MCP; the bash policy and the no-MCP rule are advisory instructions.
- **Secret files:** `beforeShellExecution`, `beforeReadFile`, and `preToolUse` hooks run the guard for every agent, and project scope adds `.cursorignore` entries. The hooks don't identify subagents, so worker shell rules stay advisory.
- **Model fallback:** Cursor may silently fall back to another model when the configured one is blocked or unavailable. Ask workers to state the model they ran on when the harness exposes it, and report mismatches.
- **Models (for cc-setup):** model ids as shown in Cursor's model settings, or `inherit`. Effort is appended in brackets, for example `<model>[effort=high]`.
