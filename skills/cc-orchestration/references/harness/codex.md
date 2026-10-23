# Codex

- **Profiles:** `cc-*.toml` role files in `.codex/agents/` or `~/.codex/agents/` (`$CODEX_HOME/agents/`). Some versions require `[features] multi_agent = true` in `~/.codex/config.toml`.
- **Dispatch:** `spawn_agent` with `agent_type` set to the profile name and `fork_turns: "none"` for a clean context; the default copies the whole transcript. Continue a worker with `followup_task`; wait with `wait_agent` and check status with `list_agents`.
- **Fallback dispatch:** without profiles, set both `model` and `reasoning_effort` on `spawn_agent`; setting only the model resets effort to that model's default. Use only models from the current spawn allowlist.
- **Ask the user:** `request_user_input`.
- **Enforcement:** profiles set model, effort, and instructions only. Sandbox mode, approval policy, model provider, and MCP servers are inherited from the parent session, so read-only access and the bash policy are advisory instructions in this harness. Run the parent session with the sandbox and approval policy you want workers to have.
- **Secret files:** the `cheatcodes` permission profile, the default when `cc-setup` protects all sessions, denies `.env` files (except `.env.example`) to every sandboxed command at the OS level. Codex ignores it when a session starts with `-s`/`--sandbox`, `--full-auto`, or `sandbox_mode`; project config loads only for trusted projects. A `Permission denied` on such a file is the policy, not an error to work around.
- **Read-only inspection:** Expect workers to use read-only shell inspection and search when loading assigned skills or inspecting current files, including untracked source.
- **Models (for cc-setup):** model names available to the parent session's provider; cross-provider routing is not possible. Reasoning effort maps to `model_reasoning_effort`.
