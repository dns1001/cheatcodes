# Benchmarks

Every instruction in cheatcodes has to earn its place by changing results. This folder holds the protocol for checking that.

## Variants

| Variant | Model | Setup |
| --- | --- | --- |
| A | Opus | Vanilla harness, task prompt only |
| B | Sonnet | Vanilla harness, task prompt only |
| C | Opus | Vanilla harness plus [`agents-snippet.md`](agents-snippet.md) appended to the project's `AGENTS.md` / `CLAUDE.md` |
| D | Opus | cheatcodes skills, task prompt starting "Use cc-featuredev for …" |

A is the baseline. B tests how much a cheaper model alone saves, and at what quality. C tests whether the principles alone do the job: if C matches D, `cc-featuredev` does not need to be a skill.

## Tasks

Pick 3–5 tasks from real work, each with a base commit, a task prompt, acceptance criteria, and a reference solution: for example a bug fix, a new component, a change spanning several modules, a refactoring, and an ambiguous feature request.

## Running

- Start every run from the same base commit in a clean worktree, with the variant's model and the same effort and permissions.
- Run each task 3 times per variant; models vary between runs.
- Answer approval and clarification questions with the same prepared replies across variants, and count them.
- In Claude Code, `claude -p --output-format json` reports cost and token usage; continue a headless run with `claude -p --resume <session-id> "<reply>"`.

## Metrics

| Metric | How |
| --- | --- |
| Cost and tokens | Harness usage report, summed over the run and its subagents |
| Acceptance criteria met | Check each criterion against the result |
| Diff size | `git diff --stat` against the base, compared with the reference solution |
| Interventions | Replies needed before the run finished |

Add a metric only when a decision depends on it.
