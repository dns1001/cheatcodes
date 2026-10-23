# GitHub Copilot

- **Profiles:** `cc-*.agent.md` custom agents in `.github/agents/` or `~/.copilot/agents/`. VS Code also reads `.claude/agents/` and `~/.claude/agents/`; avoid installing both Claude Code and Copilot profiles at the same level unless you accept duplicate names.
- **Dispatch:** run the profile as a subagent through the agent tool; the orchestrating session needs that tool enabled. Continuing a worker is not documented: treat every dispatch as fresh and give a replacement worker the current plan, changed paths, and outstanding findings.
- **Ask the user:** the native question tool when available, otherwise numbered questions in text.
- **Enforcement:** the profile's `tools` list omits edit tools for read profiles. A `cheatcodes.json` hooks file (`.github/hooks/` or `~/.copilot/hooks/`) runs the guard before every tool call: it applies the worker rules to `cc-*` workers by their `agent_type` and, with session-wide protection, the secret-file rules to every agent. Each profile also carries an agent-scoped hook, which VS Code drops for plugin-provided agents. Run `cc-setup` doctor and a tracer task to confirm the hooks fire.
- **Models (for cc-setup):** model names as shown in the Copilot model picker; a preference-ordered list is allowed. Omit the model to inherit. Reasoning effort maps to `reasoning-effort`.
