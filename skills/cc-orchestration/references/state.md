# Workflow state and review scope

## Storage and resumption

Store each task under the artifacts directory named in the repository's `## cheatcodes` section, defaulting to `.agents/cheatcodes-artifacts/`. Name the task directory `<REFERENCE>_<short-slug>` when the task has a ticket or issue reference (for example `PROJ-1234_short-slug` or `GH-42_short-slug`), otherwise `NO-REF_<short-slug>`. Reuse a matching directory only after reconciling its request and workspace; ask if multiple matches are plausible. Only the orchestrator writes `state.json`; workers return findings or write explicitly assigned artifacts.

Persist these fields as JSON:

- `workflow`: the workflow skill name, for example `cc-featuredev`.
- `task`: reference, slug, goal, and source provenance; `branch`.
- `baseline`: HEAD and tree id at intake.
- `step`: the workflow's current step name.
- `status`: pending, running, awaiting-approval, blocked, complete, or accepted-with-caveats.
- `approval`: null, or the `git hash-object plan.md` id plus the approving user message and time.
- `owned_paths`: explicitly assigned task paths.
- `review`: round, snapshot tree id, and verdict.

Save before dispatch and after accepting results. On resume, compare the plan hash and current tree with the recorded ids; file existence alone never marks a step complete.

Requirement changes invalidate dependent plan approval and downstream results. Editing the approved plan clears approval. Source changes invalidate affected verification and review. Keep prior review artifacts for traceability.

## Tree snapshots

`scripts/tree.sh` in the cc-orchestration skill directory, run from the repository root, prints a git tree id for the whole working tree, including untracked files and excluding ignored ones, without touching the real index. Below, `tree.sh` means that script. A tree id is content-addressed, so it is an immutable snapshot. Trees are unreferenced objects that `git gc` may prune after about two weeks.

- **Baseline:** at intake, record HEAD and the tree id `B`. Pre-existing user edits are part of `B`, so diffs from `B` show only task changes.
- **Ownership:** default to owned paths that are clean at intake and leave unrelated edits untouched. Before writing to an already-dirty path, confirm with the user that the task owns further changes. If ownership is unclear, return blocked rather than staging, stashing, or committing user edits.
- **Review snapshot:** after verification, with the writer idle, record the tree id `S`. The review scope is `git diff -M B S -- <owned-path>...`; the reviewer reads content with `git show "S:<path>"`. Reconcile out-of-scope changes from `git diff --name-only B S -- . ':!<owned-path>'` before completion.
- **Check:** immediately before dispatching review and after it returns, run `git diff --name-only S "$(sh <cc-orchestration-dir>/scripts/tree.sh)"`. Empty output means the verdict applies to current content. Changes to owned paths or to files the review relied on void the verdict: reverify and capture the next round.

Read-only workers cannot run `tree.sh`; capture and check snapshots in the orchestrator.
