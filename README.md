# cheatcodes

Composable skills for AI-assisted development that work across coding harnesses. Workflows like `cc-featuredev` take a task from ticket to an independently reviewed change, routing each phase to a worker with the right model and permissions.

## Workflows

| Workflow | What it does |
| --- | --- |
| `cc-featuredev` | Intake → shared understanding → exploration → approved plan → implementation → verification → independent review with a fix loop |
| `cc-bugfix` | Planned, not yet available; will reuse some of the capability skills |

Each workflow is a thin orchestrator. The knowledge lives in capability skills that also work on their own:

| Skill | Purpose |
| --- | --- |
| `cc-understand` | Decision-tree interview until requirements are shared |
| `cc-explore` | Source-backed codebase investigation |
| `cc-plan` | Smallest complete change, with verification mapped to criteria |
| `cc-implement` | Bounded implementation within owned paths |
| `cc-verify` | Acceptance criteria mapped to observed check results |
| `cc-review` | Independent review of a fixed snapshot with a verdict |
| `cc-orchestration` | Shared mechanics for workflows: intake, routing, delegation, state, snapshots, harness notes |
| `cc-setup` | Installs worker profiles and records repository conventions |

## Install

1. **Get the skills.** Either use your harness's plugin system or the [skills CLI](https://github.com/vercel-labs/skills), which works for every harness below:

   ```sh
   npx skills add dns1001/cheatcodes
   ```

   | Harness | Plugin install |
   | --- | --- |
   | Claude Code | `/plugin marketplace add dns1001/cheatcodes`, then `/plugin install cheatcodes@cheatcodes` |
   | Codex | `codex plugin marketplace add dns1001/cheatcodes`, then install from `/plugins` |
   | Cursor | Manifest included (`.cursor-plugin/`); until it is listed in the marketplace, use the skills CLI |
   | OpenCode, GitHub Copilot | Use the skills CLI |

2. **Run setup.** In your harness, ask: "Use the cc-setup skill." It asks which harness and models you use, which context source provides your tickets, and which checks verify a change. It then writes the six worker profiles and a `## cheatcodes` section in your `AGENTS.md` or `CLAUDE.md`.

3. **Use it.** "Use cc-featuredev for PROJ-123", or paste a task description.

After updating cheatcodes, run `cc-setup` again; it re-renders your saved configuration and never overwrites profiles you edited without asking.

## Model routing and permissions

Workflows route to roles, not models: `cc-frontier-*`, `cc-standard-*`, and `cc-utility-*`, each as a read-only and a write profile. `cc-setup` renders these from [`profiles.json`](skills/cc-setup/spec/profiles.json) and [`policy.json`](skills/cc-setup/spec/policy.json) into each harness's native format with the models you choose. Profiles live in your user folder by default, so models stay personal; teams can opt into project scope and commit a shared configuration.

Plugins don't ship the profiles because plugin agents can't carry per-user models, and some harnesses ignore permission hooks on plugin agents.

Harnesses differ in what they can enforce (`python3 skills/cc-setup/scripts/render.py matrix`):

| | OpenCode | Claude Code | Codex | Cursor | Copilot |
| --- | --- | --- | --- | --- | --- |
| Model per profile | yes | yes | yes, parent's provider | yes, may fall back | yes |
| Read-only workers | enforced | enforced | advisory | enforced | enforced (tools) |
| Shell allow/deny policy | enforced | enforced (hook) | advisory | advisory | best-effort (hook) |
| `.env` read denial | enforced | enforced (hook) | advisory | advisory | best-effort (hook) |
| Continue a worker | yes | yes | yes | yes | fresh only |

Where a harness can't enforce a rule, the rule becomes part of the profile's instructions. Shell patterns are guardrails, not a sandbox. Without profiles, workflows still run: they pick models by tier where the harness allows it and remind you once to run `cc-setup`.

## Repository layout

```
skills/                    harness-neutral skills (the product)
  cc-<capability>/         capability skills
  cc-<workflow>/           workflow orchestrators
  cc-orchestration/        shared workflow mechanics and per-harness notes
  cc-setup/                setup skill, spec/, render.py, guard.py
.claude-plugin/            Claude Code plugin + marketplace
.codex-plugin/             Codex plugin (marketplace in .agents/plugins/)
.cursor-plugin/            Cursor plugin
tests/                     see Tests below
```

## Tests

```sh
python3 -m unittest discover tests                    # offline, standard library (PyYAML optional)
CHEATCODES_E2E=1 python3 -m unittest tests.test_claude_code_e2e   # real Claude Code run, calls models
```

The offline suite renders every harness, compares the OpenCode output with a known-good setup, and executes the rendered Claude Code hook commands against the guard. The end-to-end test loads this repository as a plugin with `claude -p`, dispatches the read and write utility profiles in project and user scope, and checks the effects: discovered agents and skills, the model each worker ran on, blocked commands, `.env` denial, and what changed on disk. It costs a few short haiku and sonnet sessions; `CHEATCODES_E2E_MAIN_MODEL` and `CHEATCODES_E2E_WORKER_MODEL` change the models.

## Status

| Harness | Checked |
| --- | --- |
| OpenCode | Rendered profiles match a working setup byte for byte |
| Claude Code | End-to-end with the CLI: plugin and profile discovery, model routing, read-only and write guards, `.env` denial, project and user scope |
| Codex, Cursor, Copilot | Follow current documentation; need a tracer run in the harness |

The Codex and Cursor plugin manifests are untested as well.
