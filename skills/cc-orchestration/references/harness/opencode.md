# OpenCode

- **Profiles:** `cc-*` agents with `mode: subagent` in `.opencode/agents/` or `~/.config/opencode/agents/`. They appear as `subagent_type` options of the Task tool; `opencode agent list` lists them.
- **Dispatch:** Task tool with `subagent_type` set to the profile name. Omit `task_id` for a fresh context; pass the returned `task_id` to continue a worker.
- **Ask the user:** the `question` tool.
- **Enforcement:** profile permissions are native and per agent — read-only access, bash allow/deny patterns, `.env` read denial, and no MCP or recursive Task dispatch for workers. Bash patterns are guardrails, not a sandbox.
- **LSP:** the `lsp` tool exists only when OpenCode runs with `OPENCODE_EXPERIMENTAL_LSP_TOOL=true`.
- **Models (for cc-setup):** `opencode models` lists available ids as `provider/model`. Reasoning effort maps to `reasoningEffort`. Omit the model to inherit the session model.
- **Discovery check:** `opencode agent list` and `opencode debug skill`.
