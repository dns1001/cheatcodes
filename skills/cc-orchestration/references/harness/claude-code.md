# Claude Code

- **Profiles:** `cc-*` subagents in `.claude/agents/` or `~/.claude/agents/`. They are listed as `subagent_type` options of the Agent tool (named Task in older versions); `/agents` shows them.
- **Dispatch:** Agent tool with `subagent_type` set to the profile name. Each call starts a fresh context. To continue a worker, send it a follow-up with `SendMessage`, addressed by the agent id or name the dispatch returned.
- **Ask the user:** `AskUserQuestion`.
- **Enforcement:** read profiles get a tool allowlist without edit or Agent tools; write profiles add Edit and Write. A `PreToolUse` hook in each profile runs the cheatcodes guard, which applies the shared bash allow/deny policy and `.env` read denial; read-only access depends on it, because read profiles keep Bash. Claude Code skips the hooks of project-level profiles until the folder's workspace trust dialog is accepted, which never happens in headless runs, so project scope also registers the guard in `.claude/settings.json`, where it checks only `cc-*` workers by their `agent_type`. Plugin-shipped agents ignore hooks, which is why cc-setup writes regular profiles instead.
- **Models (for cc-setup):** aliases `opus`, `sonnet`, `haiku`, `fable`, a full model id, or `inherit`. Reasoning effort maps to `effort`.
