# Contributing to cheatcodes

This repository ships skills, not an application. Everything a user installs lives in `skills/`; plugin manifests only point at it.

## Principles

- **Skills are harness-neutral.** Never name a harness-specific tool, path, or config in a capability or workflow skill. Harness details go in `skills/cc-orchestration/references/harness/<harness>.md` (runtime) or `skills/cc-setup/scripts/render.py` (installation).
- **Knowledge lives in skills; profiles only route.** Worker profiles carry a model, permissions, and a short generic instruction. Never put workflow knowledge in them.
- **Profiles are generated.** Change `skills/cc-setup/spec/profiles.json`, `spec/policy.json`, or a renderer in `render.py`; never commit hand-written profiles.
- **Skills are self-contained folders.** Installers copy each skill folder on its own, so a skill may link only to sibling skills (`../cc-orchestration/...`) and its own files. Scripts are resolved relative to the skill directory, never from a repository root.
- **Naming:** every skill and profile uses the `cc-` prefix. Capabilities are verbs (`cc-plan`), workflows are nouns (`cc-featuredev`).

## Adding a workflow (for example `cc-bugfix`)

1. Create `skills/cc-<workflow>/SKILL.md` with its own routing table (phase → role → context policy) and sequence.
2. Reuse capability skills; add a new capability skill only for an activity none of them covers.
3. Load `cc-orchestration` for intake, routing, delegation, state, and snapshots; set `workflow` in `state.json` to the skill name.
4. Add it to the tables in `README.md`.

## Adding a harness

1. Add a renderer and its target folders to `render.py`, plus its row in `ENFORCEMENT`.
2. Add `skills/cc-orchestration/references/harness/<harness>.md`: profile discovery, dispatch, continuation, asking the user, enforcement, and model listing.
3. Add the harness to the routing reference list in `cc-orchestration/SKILL.md`, to the README tables, and add a plugin manifest if the harness has a plugin system.
4. Extend `tests/test_render.py`.

## Checks

- `python3 -m unittest discover tests` (standard library only, Python 3.11+; PyYAML enables the frontmatter tests).
- `CHEATCODES_E2E=1 python3 -m unittest tests.test_claude_code_e2e` after changing Claude Code rendering, the guard, or the policy. It calls models.
- Bump `version` in every plugin manifest together.
