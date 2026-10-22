# GitHub Copilot

- **Profiles:** `cc-*.agent.md` custom agents in `.github/agents/` or `~/.copilot/agents/`. VS Code also reads `.claude/agents/` and `~/.claude/agents/`; avoid installing both Claude Code and Copilot profiles at the same level unless you accept duplicate names.
- **Dispatch:** run the profile as a subagent through the agent tool; the orchestrating session needs that tool enabled. Continuing a worker is not documented: treat every dispatch as fresh and give a replacement worker the current plan, changed paths, and outstanding findings.
- **Ask the user:** the native question tool when available, otherwise numbered questions in text.
- **Enforcement:** the profile's `tools` list omits edit tools for read profiles. An agent-scoped `PreToolUse` hook runs the cheatcodes guard for shell commands and `.env` reads; VS Code ignores Claude-style matchers, so the guard filters by tool input itself. Agent-scoped hooks are best-effort: run `cc-setup` doctor and a tracer task to confirm they fire.
- **Models (for cc-setup):** model names as shown in the Copilot model picker; a preference-ordered list is allowed. Omit the model to inherit. Reasoning effort maps to `reasoning-effort`.
