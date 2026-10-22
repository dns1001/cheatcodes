---
name: cc-review
description: Independently review a fixed working-tree snapshot or commit diff against requirements and report evidenced defects and a verdict. Supports uncommitted and new files.
---

# Review change

Review is read-only. Start from the expected behavior and an identified change scope: a commit range, supplied snapshot, or the user's requested working-tree changes. Inspect available context and ask about consequential missing requirements or ambiguous scope. A standalone review needs no workflow state or prebuilt snapshot; establish the diff and include new files, keeping the reviewed content fixed for the review. Return findings in conversation unless an artifact is requested.

1. Verify scope identity before reviewing. For supplied git tree ids, confirm they resolve and read content from the snapshot tree (`git show "<tree>:<path>"`). For a direct working-tree review, capture the scoped diff and new-file contents and record the revision and relevant file identities; account for deletions and pre-existing edits. For commits, resolve the supplied base and head. Read applicable repository constraints.
2. Inspect the full diff and relevant surrounding code. Trace direct consumers of changed exports where regressions are plausible. Distinguish pre-existing behavior from introduced defects.
3. Evaluate each acceptance criterion as met, unmet, or unverified with evidence. Assess logic, integration, edge cases, and verification appropriate to risk. Assess whether added abstractions, options, dependencies, or duplicate helpers are needed to meet the requirements and, when supplied, the plan. Check that minimalism preserves trust-boundary validation, data-loss error handling, security, accessibility, and validation from moved code. Without a plan, assess necessity against the request and repository conventions. If coverage is incomplete, state which files or criteria were not assessed.
4. Return actionable findings with location, problem, impact, and a concrete repair direction. Classify findings by impact:

   - **Critical:** severe correctness, security, or data-loss defects.
   - **Important:** other defects that block acceptance, material deviations from approved scope, unjustified new dependencies, or dropped necessary safeguards.
   - **Minor:** optional improvements, including a smaller solution within approved scope.

   Routine implementation choices, including reuse of installed dependencies, are not scope deviations merely because the plan omitted their details. Separate assumptions that could reverse a verdict from demonstrated defects.

5. Return `approved`, `approved-with-comments`, or `changes-required`, reasoning, criterion results, findings, assumptions, and the reviewed scope and content identity. Unverified required behavior prevents an unqualified approval. Advisory approach preferences alone do not block approval.

Complete when the supplied scope has been assessed and evidence supports the verdict. Never repair code or advance workflow state. If live content changed during review, report the mismatch; do not apply the verdict to the newer content.
