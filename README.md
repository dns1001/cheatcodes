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

1. **Get the skills.** Choose where they live. This is separate from where `cc-setup` puts profiles in the next step.

   - **Project:** the skills go into the repository's skill folders (for example `.claude/skills/` or `.agents/skills/`) and only work there. Commit them to give the team the same version, or ignore them to keep them local.
   - **Global:** the skills go into your home folder, work in every project, and leave the repository untouched.

   The [skills CLI](https://github.com/vercel-labs/skills) supports both for every harness: run `npx skills add dns1001/cheatcodes` and it asks which harnesses to install for and whether to install for the project or globally. For a global install in Claude Code or Codex, the plugin is the simpler option, because the harness then handles updates:

   | Harness | Global install |
   | --- | --- |
   | Claude Code | Plugin: `/plugin marketplace add dns1001/cheatcodes`, then `/plugin install cheatcodes@cheatcodes` |
   | Codex | Plugin: `codex plugin marketplace add dns1001/cheatcodes`, then install from `/plugins` |
   | Cursor | Skills CLI; a plugin manifest (`.cursor-plugin/`) is included but not yet in the marketplace |
   | OpenCode, GitHub Copilot | Skills CLI |

2. **Run setup.** In your harness, ask: "Use the cc-setup skill." It asks which harness and models you use, which context source provides your tickets, and which checks verify a change. It also asks where to install:

   - **User scope** (default): profiles, hooks, and settings go into your home folder and apply to every project you open in that harness. The repository only gets a `## cheatcodes` section in `AGENTS.md` or `CLAUDE.md`, plus a `.gitignore` entry if you choose an artifacts folder.
   - **Project scope:** profiles, hooks, and `.cheatcodes/` go into the repository for the team to commit, and everyone shares the models. Nothing outside the repository changes.

   Teammates can use different harnesses: in user scope each runs setup in their own harness; in project scope, run setup once per harness. Setup lists every file it will change, inside and outside the repository, and waits for your confirmation.

3. **Use it.** "Use cc-featuredev for PROJ-123", or paste a task description.

After updating cheatcodes, run `cc-setup` again; it re-renders your saved configuration and never overwrites profiles you edited without asking.

## Model routing and permissions

Workflows route to roles, not models: `cc-frontier-*`, `cc-standard-*`, and `cc-utility-*`, each as a read-only and a write profile. `cc-setup` renders these from [`profiles.json`](skills/cc-setup/spec/profiles.json) and [`policy.json`](skills/cc-setup/spec/policy.json) into each harness's native format with the models you choose. Profiles live in your user folder by default, so models stay personal; teams can opt into project scope and commit a shared configuration.

Plugins don't ship the profiles because plugin agents can't carry per-user models, and some harnesses ignore permission hooks on plugin agents.

## Protections

Two kinds of rules apply. **Worker rules** keep `cc-*-read` workers read-only and stop `cc-*-write` workers from committing, pushing, or rewriting history. **Secret-file rules** keep `.env`, `.env.*`, and `*.env` files (except `.env.example`) out of reach. By default `cc-setup` applies the secret-file rules to every session, including your main one; `--secrets workers` limits them to the workers. In user scope, every session means every project you open in that harness, including projects that don't use cheatcodes, so setup asks which you want.

Each harness gets the strongest layer it supports (`python3 skills/cc-setup/scripts/render.py matrix`):

| | OpenCode | Claude Code | Codex | Cursor | Copilot |
| --- | --- | --- | --- | --- | --- |
| Model per profile | yes | yes | yes, parent's provider | yes, may fall back | yes |
| Read-only workers | enforced | guarded (hook) | advisory | enforced | enforced (tools) |
| Worker shell policy | enforced | guarded (hook) | advisory | advisory | guarded (hook) |
| Secret files | enforced (permissions) + guarded (plugin) | enforced (permission rules) + guarded (hook); OS sandbox opt-in | enforced (OS sandbox) | guarded (hooks) + `.cursorignore` | guarded (hook) |
| Continue a worker | yes | yes | yes | yes | fresh only |

- **enforced** means the harness's own permission system or the operating system's sandbox.
- **guarded** means the cheatcodes guard runs before each tool call. It blocks paths and command text that name a protected file, including `git show HEAD:.env`, `cat config/.env{,.local}`, globs like `*.env`, and searches filtered to them. It cannot see a program that finds the file on its own, such as `grep -r KEY .`.
- **advisory** means profile instructions only.

What each harness gets:

- **OpenCode:** worker permissions deny protected paths and shell commands that name a `.env` file as a path (`cat .env`, `HEAD:.env`, `--file=.env`); these patterns can't express the exception, so `.env.example` is blocked in worker shell commands too. OpenCode can't run hook commands, so a small plugin in `plugins/` passes every tool call to the same `guard.py` and blocks it when the guard does, or when the guard can't run.
- **Claude Code:** `Read` deny rules in settings cover the file tools and recognized shell file commands; the guard hook covers the rest of the command text and the worker rules. `--claude-sandbox` also turns on the OS sandbox with no unsandboxed retries, which stops indirect reads too (it changes how shell commands run, so it is opt-in).
- **Codex:** a `cheatcodes` permission profile becomes the default and denies the files to every sandboxed command at the OS level, including recursive searches. Codex ignores it when started with `-s`/`--sandbox`, `--full-auto`, or a `sandbox_mode` setting; project config only loads for trusted projects; on Linux and Windows, files deeper than six directories are not covered.
- **Cursor:** `beforeShellExecution`, `beforeReadFile`, and `preToolUse` hooks, plus `.cursorignore` entries in project scope. Cursor's hooks don't say which subagent is calling, so worker shell rules stay advisory.
- **Copilot:** a hooks file runs the guard for every tool call; it identifies workers by `agent_type`, so the worker rules apply even where agent-scoped hooks are dropped.

Shared configuration files (`settings.json`, `config.toml`, `hooks.json`, `.cursorignore`) are merged: cheatcodes adds, replaces, or removes only its own entries and reports a conflict instead of overwriting one. Without profiles, workflows still run: they pick models by tier where the harness allows it and remind you once to run `cc-setup`.

The guard fails closed: if its installed copy (in `.cheatcodes/` or the user state folder) is missing, every tool call it covers is blocked, which with `--secrets session` includes the main session, and in user scope every project. Rerun `cc-setup`, or `render.py render --from-config` from a terminal, to restore it; `--secrets workers` limits the hooks to workers. In project scope, commit `.cheatcodes/` together with the harness settings that call it. `--from-config` keeps installations recorded before `--secrets` existed at workers-only protection.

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
CHEATCODES_E2E=1 python3 -m unittest tests.test_codex_e2e         # real Codex run, calls models
```

Use Python 3.11+ to run all TOML checks. The offline suite renders every harness, compares the OpenCode output with a known-good setup, and executes the rendered Claude Code hook commands against the guard. `test_guard.py` covers the bypasses the guard closes and every harness's payload format; `test_protections.py` merges each harness's protection into existing configuration, removes it again, runs the guard commands with Cursor and Copilot payloads, runs the OpenCode plugin under Node, checks that Claude Code, Cursor, Copilot, and OpenCode reach the same decision for the same actions, and, when the Codex CLI is installed, runs commands under the real Codex sandbox with the rendered profile. The Codex CLI checks also discover and install the plugin in a temporary Codex home. None of these call a model.

The Claude Code end-to-end test loads this repository as a plugin with `claude -p`, dispatches the read and write utility profiles in project and user scope, and checks the effects: discovered agents and skills, the model each worker ran on, blocked commands, `.env` denial for workers and the main session, the `.env.example` exception, and what changed on disk. A third run enables the OS sandbox (macOS, or Linux with bubblewrap and socat) and checks that a recursive `grep` cannot read secret files. It costs a few short haiku and sonnet sessions; `CHEATCODES_E2E_MAIN_MODEL` and `CHEATCODES_E2E_WORKER_MODEL` change the models.

The Codex end-to-end test uses `codex exec` in disposable repositories and isolated Codex homes for both scopes. It copies the current login and model cache, installs the plugin, and checks actual child-session logs and files: skill discovery and loading, custom utility profile model and effort, fresh context, continuation, untracked source inspection, and a scoped code fix. It checks observed compliance with read-only, commit, and environment-file restrictions, including repository-wide searches with synthetic secrets in root, nested, hidden, and ignored files; these restrictions remain advisory in Codex. The parent and workers share `workspace-write`, with no sandbox bypass. Because the run passes `-s workspace-write`, Codex ignores the cheatcodes permission profile there; the OS-level secret protection is covered by the offline `codex sandbox` test. `CHEATCODES_CODEX_MAIN_MODEL` and `CHEATCODES_CODEX_WORKER_MODEL` select models (defaults: `gpt-6.1-sol` and `gpt-6-luna`); the corresponding `CHEATCODES_CODEX_MAIN_EFFORT` and `CHEATCODES_CODEX_WORKER_EFFORT` select effort. These runs call models and require an existing Codex login. A failed session fails the test rather than being skipped.

## Status

| Harness | Checked |
| --- | --- |
| OpenCode | Rendered profiles match a working setup byte for byte |
| OpenCode plugin | Run under Node, delegating to the guard; not yet loaded by OpenCode itself |
| Claude Code | End-to-end with the CLI: plugin and profile discovery, model routing, read-only and write guards, secret files for workers and the main session, OS sandbox, project and user scope |
| Codex | End-to-end with the CLI: plugin skills, custom utility profiles, model and effort routing, clean context and continuation, skill loading, source inspection, editing, observed advisory restrictions, project and user scope |
| Codex permission profile | Rendered profile run under the real Codex sandbox on Linux; selected by `codex exec` as the default |
| Cursor, Copilot | Hook commands run with documented payloads; need a tracer run in the harness |

The Cursor plugin manifest remains untested.

## License

MIT. See [LICENSE](LICENSE).

`cc-understand` is based on Matt Pocock's grilling skill, used under the MIT License. See [skills/cc-understand/LICENSE](skills/cc-understand/LICENSE).
