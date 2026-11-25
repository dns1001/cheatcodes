# Contributing to cheatcodes

This repository ships skills, not an application. Everything a user installs lives in `skills/`; plugin manifests only point at it.

## Principles

- **Every line changes behaviour.** Add an instruction only when it changes what a capable agent does by default, and prefer evidence from a [benchmark](benchmarks/README.md) run over reasoning about it. Delete sentences that fail this test.
- **Harness-neutral.** Skills name no harness-specific tool, path, config, or frontmatter field; they describe the outcome and let each harness use its own mechanism.
- **Harness-native first.** Exploration, delegation, model choice, task tracking, and persistence belong to the harness. A skill delegates only where a fresh context is the point, as in independent review.
- **Self-contained folders.** Installers copy each skill folder on its own, so a skill links only to sibling skills (`../cc-review/SKILL.md`) and its own files.
- **Naming:** every skill uses the `cc-` prefix. Activities are verbs (`cc-review`), workflows are nouns (`cc-featuredev`).

## Adding a skill

1. Show the gap first: a recurring failure of the vanilla agent, or of the existing skills, in benchmark runs or real work.
2. Create `skills/cc-<name>/SKILL.md`, and add it to the skills table in `README.md`.
3. Run the benchmark tasks the skill affects and keep it only if results improve.

## Checks

- `python3 -m unittest discover tests` (standard library only).
- Bump `version` in every plugin manifest together.
