---
name: cc-review
description: Review a code change against its requirements and report evidenced defects with a verdict. Use for uncommitted work, a branch, or a commit range, and as the independent review step of cc-featuredev.
---

# Review change

Review is read-only: report findings and leave the fixes to the caller.

1. **Scope.** Establish the expected behaviour and the change: the supplied commit range or paths, otherwise the uncommitted changes including untracked files. Read the repository's agent instructions. Ask when ambiguous requirements or scope could change the verdict.
2. **Inspect** the full diff and the code around it. Trace consumers of changed exports where a regression is plausible. Separate defects the change introduced from pre-existing behaviour. A failing check counts against the change until the same check, run on the base version without changing the working tree, fails there too; which lines it flags does not settle this.
3. **Assess:**
   - Each acceptance criterion as met, unmet, or unverified, with evidence. A supplied verification log holds the author's claims: re-run or inspect the entries a verdict rests on, and name the ones you accepted unchecked.
   - Logic, integration, and edge cases, in proportion to the risk.
   - Necessity: every added abstraction, option, dependency, or helper earns its place against the requirements; a duplicate of an existing helper is a finding.
   - Safeguards: trust-boundary validation, data-loss error handling, security, and accessibility survive the change, including in moved code.
4. **Report** each finding with location, problem, impact, and a repair direction, classified as:
   - **Critical:** correctness, security, or data-loss defects.
   - **Important:** other defects that block acceptance, deviations from the agreed scope, unjustified dependencies, dropped safeguards.
   - **Minor:** optional improvements, including a smaller solution.

   Separate demonstrated defects from assumptions that could reverse a finding.
5. **Verdict:** `approved`, `approved-with-comments`, or `changes-required`. Unverified required behaviour rules out a plain `approved`; style preferences alone never block.

Done when every changed file and every criterion is assessed, or listed in the report as not assessed.
