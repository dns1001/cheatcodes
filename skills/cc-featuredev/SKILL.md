---
name: cc-featuredev
description: Orchestrate feature development from a ticket, issue, or description through an approved plan, implementation, verification, and independent review. Use individual cc-* capability skills for standalone activities.
---

# Feature development

Run in the current session using its selected model. Own the conversation, decisions, task packets, and workflow state. Load only the capability needed for the current step; capability skills stay model-agnostic and routing lives here.

Before starting or resuming, load [cc-orchestration](../cc-orchestration/SKILL.md) and read its state, routing, and delegation references plus the notes for the current harness.

## Routing

This table owns phase routing. Roles resolve to worker profiles as described in the routing reference; main-session work uses the model selected for the session.

| Phase | Executor | Context |
| --- | --- | --- |
| Intake, understanding, planning, approval, workspace preparation | Main session | Current |
| Exploration requiring delegation | `cc-standard-read` | Fresh per coherent investigation; continue for follow-up questions |
| Implementation | `cc-standard-write` | Fresh for the approved change |
| Verification | Main session | Current |
| Independent review | `cc-frontier-read` | Fresh every review round |
| Implementation fixes | `cc-standard-write` | Continue the implementation context |
| Final report and user decisions | Main session | Current |

Delegate exploration when answering the question requires tracing multiple related code paths and returning a consolidated evidence report; batch related questions into one assignment. All delegated exploration uses the table's role, without complexity-based model selection. Utility roles remain available for explicitly assigned, substantial extraction or mechanical work; they have no mandatory phase in this workflow. Keep this routing fixed unless the user explicitly overrides it.

## Sequence

1. **Intake.** Follow the intake reference. Reuse a matching workflow only when its identity is clear. Initialize or reconcile state with `workflow: cc-featuredev` and capture the workspace baseline.
2. **Understand and explore.** Use [cc-understand](../cc-understand/SKILL.md) and [cc-explore](../cc-explore/SKILL.md), applying the routing above. Iterate when evidence changes the requirements. Persist `understanding.md` and useful `exploration.md` findings.
3. **Plan.** Use [cc-plan](../cc-plan/SKILL.md). Save and present `plan.md`, then wait for explicit user approval of that revision. Record the approval evidence and plan hash. A draft file or worker response never implies approval.
4. **Prepare workspace.** Reuse a suitable task branch. On a base branch, create a task branch following repository and user conventions. Resolve ambiguous branch ownership or overlapping pre-existing edits before writing. Record the branch. Branch creation does not require a commit.
5. **Implement.** Assign [cc-implement](../cc-implement/SKILL.md) the approved plan and owned paths. Material scope or approach changes return to planning and approval; routine details within the approved scope can proceed.
6. **Verify.** Use [cc-verify](../cc-verify/SKILL.md) to map acceptance criteria to observed results, using the verification commands from the repository's `## cheatcodes` section when present. Reuse recorded implementation checks when the relevant content and check conditions are unchanged; run missing or invalidated checks. Save `verification.md` and capture the review snapshot tree. Return needed source fixes to the implementation worker and resolve relevant failures before review; explicitly report checks blocked by the environment.
7. **Review.** Dispatch [cc-review](../cc-review/SKILL.md) according to the routing table. Supply requirements, plan, baseline and snapshot tree ids, owned paths, and verification evidence, without the implementer's reasoning transcript. Save `review-N.md` with the snapshot tree id.
8. **Fix loop.** For `changes-required`, address evidenced defects with cc-implement, repeat affected verification, capture a new snapshot, and dispatch a fresh review. Clarify assumptions that could reverse a finding before fixing. Advisory comments do not force changes. Stop after three review rounds with unresolved blockers and ask the user how to proceed; keep state blocked, not complete.
9. **Done.** Confirm accepted review and verification still match current content. Report acceptance criteria, checks and gaps, review outcome, and remaining caveats. If a user explicitly accepts unresolved issues, record `accepted-with-caveats` rather than claiming all criteria passed.

Only the orchestrator advances state after checking evidence. Keep updates concise and ask questions when missing information affects correctness. Commits and pushes require a separate user request; neither is a workflow prerequisite.
