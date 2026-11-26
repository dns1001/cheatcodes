# Benchmarks

Every instruction in cheatcodes has to earn its place by changing results. This folder holds the protocol for checking that.

## Variants

| Variant | Model | Setup |
| --- | --- | --- |
| A | Opus | Vanilla harness, task prompt only |
| B | Sonnet | Vanilla harness, task prompt only |
| C | Opus | Vanilla harness plus the principles in [`agents-snippet.md`](agents-snippet.md) |
| D | Opus | cheatcodes skills, task prompt starting "Use cc-featuredev for …" |
| E | Sonnet | As D |
| F | Opus, then Sonnet | As D; the reply that approves the plan switches the conversation to Sonnet |

A is the baseline. B tests how much a cheaper model alone saves, and at what quality. C tests whether the principles alone do the job: if C matches D, `cc-featuredev` does not need to be a skill. E tests whether the skills let the cheaper model match D. F tests whether the strongest model is worth its cost only for understanding and planning. Compare variants within one harness; each harness adds its own system prompt and tools, so results across harnesses answer a different question. `skills` in `result.json` records the commit of the skills a run used, so runs before and after a skill change stay apart in the summary.

## Tasks

Pick 3–5 tasks from real work, each with a base commit, a task prompt, acceptance criteria, and a reference solution: for example a bug fix, a new component, a change spanning several modules, a refactoring, and an ambiguous feature request.

Keep tasks and results for a private project outside this repository, in a bench folder next to it (`<repo>-bench/` by default). Write each task as a JSON file there:

```json
{
  "id": "rounding-fix",
  "base": "<commit>",
  "setup": "npm ci",
  "prompt": "The task as you would give it to the agent.",
  "criteria": ["Each acceptance criterion, one per entry."]
}
```

`setup` is optional and runs in the fresh worktree before the agent starts, since ignored files such as `node_modules` are not copied.

## Running

[`run.py`](run.py) runs one task with one variant in Claude Code or Cursor (standard library, Python 3.9+):

```sh
python3 benchmarks/run.py run --repo ~/code/app --task ~/code/app-bench/tasks/rounding-fix.json --harness claude --variant D --run 1 \
  -- --setting-sources project,local --permission-mode acceptEdits --allowedTools "Bash(npm test *)"
python3 benchmarks/run.py run --repo ~/code/app --task ~/code/app-bench/tasks/rounding-fix.json --harness cursor --variant D --run 1 \
  -- --force
```

- It creates a detached worktree of `base` under `<bench>/runs/<task>-<harness>-<variant>-<run>/`, outside both repositories, so no `CLAUDE.md` from this repository leaks into the run.
- It starts the agent headless with the variant's model and setup, prints the agent's reply, and waits for yours. Each reply resumes the session and counts as an intervention; an empty reply ends the run. Every variant is told that you answer its replies: a headless session otherwise looks non-interactive, and agents then settle open decisions themselves.
- A reply whose first line is `/model <name>` (`opus`, `sonnet`, `haiku`, or a model name) continues the conversation on that model, as `/model` or the model picker would in everyday use. For variant F, start the reply that approves the plan with `/model sonnet`.
- It saves `result.json` (cost, tokens, API time, interventions, diff size), `transcript.md`, and `diff.patch`. After checking the result against the criteria, fill in `criteria_met` in `result.json`.
- In Claude Code, `breakdown` in `result.json` splits the cost by phase (explore, edit, check, reply, start helper, and each helper by type and model), by model, and into the share spent on cache writes, at list price from the session logs. `breakdown.denied` also lists tool calls denied inside helpers, which `denied` misses. `python3 benchmarks/run.py breakdown <bench or run folder>` adds it to earlier runs.
- Options after `--` go to the agent CLI for every variant; keep them identical across variants. In Claude Code, `--setting-sources project,local` keeps your user-level skills, plugins, and MCP servers out of the run; `--plugin-dir` still loads cheatcodes for D–F. In Cursor, skills and rules committed to the project load in every variant. Headless runs cannot answer permission prompts. In Claude Code the runner allows read-only commands and `git rm`; allow every other command the agent needs to check its work (tests, lint, type checks), since a denied check leaves criteria verified only by reading. A command line that sets shell variables or writes to a file is denied even when each command in it is allowed. `denied` in `result.json` lists what was still denied.

Run each task 3 times per variant, since models vary between runs, and give the same answers to the same questions across variants: write the answers to the decisions a task leaves open before the first run. Remove finished worktrees with `git -C <repo> worktree remove --force <path>`, but keep the ones you replay reviews on.

`python3 benchmarks/run.py summary ~/code/app-bench` prints the mean per task, harness, variant, and skills commit, including the cost per accepted run (total cost divided by the runs that met every criterion), followed by a table of review replays.

### Review replays

A finished run's worktree holds a change with known defects, which makes it a fixed test for `cc-review`: no answers from you, a few minutes, and $0.05–0.80 per review in our runs.

```sh
python3 benchmarks/run.py review ~/code/app-bench/runs/rounding-fix-claude-E-1 --model sonnet \
  -- --setting-sources project,local --permission-mode auto --allowedTools "Bash(npm test *)"
```

Use `--permission-mode auto` for replays where your account has it. With only an allowlist, headless reviews lose the command lines they build to check the base version, and then guess; in our replays two of three such guesses were wrong. Auto mode let both reviews through with nothing denied, and the worktree stayed unchanged.

- Write `review-brief.md` in the run folder: the request, the user's decisions, and the criteria, as `cc-featuredev` would hand them over. Leave the implementer's reasoning out.
- List the defects you know of in `known-defects.json`, each with a name and a regular expression that a report naming it would match: `[{"name": "lint errors from the change", "pattern": "no-unused-components"}]`. The match is a first pass; read the report before counting a hit.
- `--skills <folder>` reviews with a copy of the plugin folder, so a skill edit can be tested before it lands; `--tag` labels the configuration, for example `low-effort` with `-- --effort low`.
- The review runs with read-only commands plus the options after `--`. It saves `reviews/<harness>-<model>[-<tag>]-<n>.json` with cost, verdict, the defects found, and the report.

### Harness differences

| | Claude Code (`claude`) | Cursor (`agent`) |
| --- | --- | --- |
| Models | `opus`, `sonnet`, `haiku` | `claude-opus-5-5-medium`, `claude-sonnet-5-5-medium`, `claude-haiku-5-5-thinking-medium` (Cursor's default effort); change `MODELS` in `run.py` for others |
| Variant C | `--append-system-prompt` | Always-applied rule written to `.cursor/rules/bench-principles.mdc` in the worktree |
| Variants D–F, review replays | `--plugin-dir` with this repository | Skill folders copied to `.cursor/skills/` in the worktree (for a replay, only while it runs) |
| Cost | Session total, subagents included | Not reported; `result.json` lists `request_ids` to look up in the Cursor usage dashboard |
| Tokens | Session total, subagents included | Sum of the calls; whether subagent usage is included is unverified, so check one variant D run against the dashboard |
| Session note | `--append-system-prompt` | Always-applied rule `.cursor/rules/bench-session.mdc` |
| Permissions | Read-only commands, plus your `--allowedTools` | `--force` allows commands unless denied |

Files the runner adds to the worktree are left out of the diff.

## Metrics

| Metric | How |
| --- | --- |
| Cost and tokens | Reported by the agent CLI; see harness differences |
| Cost by phase | `breakdown` in `result.json`, Claude Code only |
| Acceptance criteria met | Check each criterion against the result |
| Cost per accepted run | Total cost divided by the runs that met every criterion |
| Diff size | Lines changed against the base, compared with the reference solution |
| Interventions | Replies needed before the run finished |

Add a metric only when a decision depends on it.

## Evidence so far

One ambiguous ticket in a private Vue repository, one run per variant, Claude Code, skills before the model-tier change:

| Variant | Cost | Result |
| --- | --- | --- |
| A, Opus | $0.51 | Asked nothing, built a narrower scope, missed two criteria |
| C, Opus + principles | $1.90 | Asked, full scope, best result |
| D, Opus + skills | $1.91 | Asked, full scope; its Opus review missed a heading still hidden on mobile |
| E, Sonnet + skills | $0.46 | Asked the same questions as D; called 7 lint errors its change caused pre-existing |

In D, exploring took 33% of the cost, the review helper 29%, edits 20%, and checks 10%. Cache writes made up 40–55% of every run's cost, so what gets read, and by which model, matters more than the number of turns.

Review replays on the finished D and E changes (one or two reviews per row):

| Reviewer | D: hidden heading | E: lint errors blamed on the change | Cost per review |
| --- | --- | --- | --- |
| Opus | found | yes, after linting the base version | $0.80 |
| Sonnet | found | no, "probably pre-existing" | $0.22 |
| Sonnet with the base-version rule | found, 2 of 2 | yes in 5 of 7: all 4 times it could lint the base version, 1 of 3 times permissions blocked that | $0.17–0.28 |
| Haiku | found | no | $0.04 |
| Haiku with the base-version rule | not run | 1 of 2, by guessing | $0.05 |

This is why the review goes to a mid-tier model, why both skills carry the base-version rule, and why the main session runs checks itself instead of handing them to a fast helper. The rule's wording changed slightly between these replays; the two auto-mode replays used the current one.

The same ticket with the current skills (commit `bf380be`), `--permission-mode auto`, 3 runs per variant, and the same answers in every run. A had 4 runs, one of them under the older permission setup:

| Variant | Mean cost | Criteria met | Runs meeting all | Cost per accepted run |
| --- | --- | --- | --- | --- |
| A, Opus | $0.66 | 3/5 | 0 of 4 | – |
| D, Opus + skills | $1.52 | 5/5 | 3 of 3 | $1.52 |
| E, Sonnet + skills | $0.57 | 4.7/5 | 2 of 3 | $0.86 |
| F, Opus until approval, then Sonnet | $1.03 | 5/5 | 3 of 3 | $1.03 |

- A never asked, and built the cash widget only every time.
- D, E, and F all asked about scope and built it for every widget. Every D and F run also showed the funding-products heading on mobile. Two E runs kept every mobile heading hidden, as they had recommended.
- Review helpers ran on Sonnet for $0.09–0.17, against $0.43–0.62 for the Opus reviews before the change. One caught the 7 lint errors in D-3 before the report.
- E's miss: E-2 shipped the 7 lint errors as pre-existing without a base check. It also told its reviewer they were pre-existing, so the review missed them too.
- All three E runs skipped the plan-approval step and started building once the decisions were answered.
- D and F checked the change in the running app (Storybook at mobile width, through a Haiku helper) in 3 of 6 runs, and a fourth was blocked by a missing private package; E never tried.

After that, cc-featuredev changed in two places (commit `2eb496d`):
- It presents the plan only once every decision is answered, and treats those answers as no approval.
- The reviewer gets only the request, the decisions, the criteria, and the changed paths.

Three more E runs, same setup and answers:

| Variant | Mean cost | Criteria met | Runs meeting all | Cost per accepted run |
| --- | --- | --- | --- | --- |
| E, Sonnet + skills (`2eb496d`) | $0.62 | 5/5 | 3 of 3 | $0.62 |

- All three waited for plan approval (none had before).
- E-7 hit the same 7 lint errors, checked them, and fixed them.
- Two of the three checked the cash widget in Storybook at mobile width.
- Two of the three review briefs carried no conclusions. The third still called the type-check errors pre-existing, which was true here.
- Two runs left the funding-products heading hidden on mobile while showing the inputs title. No criterion covers it.

Still open, in this order:

1. A harder ambiguous ticket, to test whether Opus understands and plans better than Sonnet.
2. Variant E in Cursor, to check that the helpers start on the tiers the skills name.
3. A ticket whose criteria can only be checked in the running app, with a browser available in both harnesses.
