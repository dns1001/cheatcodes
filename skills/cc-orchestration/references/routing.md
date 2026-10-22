# Routing

Workflow skills route phases to **roles** named by tier and access:

| Role | Use |
| --- | --- |
| `cc-frontier-read` / `cc-frontier-write` | Deep reasoning: independent review, hard investigation or repair |
| `cc-standard-read` / `cc-standard-write` | Moderate work: exploration, implementation, fixes |
| `cc-utility-read` / `cc-utility-write` | Bounded extraction or mechanical edits |

Read roles are read-only; write roles may edit and run commands but never commit, push, or rewrite history. `cc-setup` installs one worker profile per role with the user's chosen model and the strongest permission enforcement the harness supports.

## Resolving a role

1. Check whether the harness exposes a worker profile with the role's name (see the harness notes for how profiles are listed and addressed). Use the profile when it exists; its model and permissions are the source of truth.
2. **Fallback when profiles are missing:** if the harness's dispatch tool accepts a model or effort parameter, pick the most capable available model for frontier roles, a mid-tier model for standard roles, and a fast, inexpensive model for utility roles; otherwise inherit the session model. State the role's access in the task packet ("read-only: do not edit files or run state-changing commands"). Tell the user once that routing is not configured and that `cc-setup` installs the profiles; do not repeat the notice for every dispatch.
3. Never substitute a different profile or model silently. On provider or model failure, report the exact error and ask how to proceed.

Before each handoff, announce the phase, role, resolved profile or fallback model, and whether the worker context is new or continued.
