# cheatcodes

A small set of opinionated engineering skills for coding agents. They add only what a capable agent tends to miss: settling ambiguous requirements before building, choosing the smallest complete change, verifying against acceptance criteria, and getting an independent review. Everything else (exploration, context management, and how helpers and models are started) is left to the harness.

## Skills

| Skill | Purpose |
| --- | --- |
| `cc-featuredev` | Take a ticket, issue, or description to a verified, independently reviewed change, with one approval gate |
| `cc-understand` | Decision-tree interview until the requirements are shared |
| `cc-review` | Independent review of a change against its requirements, with a verdict |

There is no setup step, worker configuration, or workflow state: installing the skills is enough.

## Install

The [skills CLI](https://github.com/vercel-labs/skills) installs for any harness, per project or globally:

```sh
npx skills add dns1001/cheatcodes
```

For a global install in Claude Code or Codex, the plugin lets the harness handle updates:

| Harness | Plugin install |
| --- | --- |
| Claude Code | `/plugin marketplace add dns1001/cheatcodes`, then `/plugin install cheatcodes@cheatcodes` |
| Codex | `codex plugin marketplace add dns1001/cheatcodes`, then install from `/plugins` |
| Cursor | Plugin manifest in `.cursor-plugin/`, not yet in the marketplace; use the skills CLI |

Then ask: "Use cc-featuredev for PROJ-123", or paste a task description.

## Choosing a model

Run the session on a mid-tier model such as Sonnet. The skills send broad searches and app driving to a fast model and the review to a mid-tier one. For a ticket you expect to be hard to pin down, start on the strongest model and switch the conversation to a mid-tier one once you approve the plan (`/model` in Claude Code, the model picker in Cursor). The switch keeps the whole conversation and costs one re-read of it. The [benchmarks](benchmarks/README.md) record the evidence behind this setup and what is still being tested.

## Principles

- **Harness-native first.** Skills never duplicate what the harness already does.
- **One writer.** The session that talks to the user makes every edit. Helpers search, drive the app, and review, each on the least expensive model that does the job; the review runs in a fresh context so it stays independent.
- **Outcomes over process.** Skills state what must be true when a step is done, not how to run it.
- **Empirical.** An instruction stays only if it changes results. See [benchmarks](benchmarks/README.md).

## v1

v1 (commit `2948982`) was an orchestration framework with tiered worker profiles, model routing, workflow state, and a secret-file guard across five harnesses. v2 removes all of it.

## License

MIT. See [LICENSE](LICENSE).

`cc-understand` is based on Matt Pocock's grilling skill, used under the MIT License. See [skills/cc-understand/LICENSE](skills/cc-understand/LICENSE).
