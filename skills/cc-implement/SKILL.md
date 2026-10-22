---
name: cc-implement
description: Implement a bounded change or fix from an authorized work item, preserving existing edits and returning verification evidence and deviations.
---

# Implement change

Start from the authorized change request or assigned work item and the available workspace context. Establish expected behavior and edit scope before writing; ask the user, or return to the caller when delegated, if consequential information is missing. A standalone request does not require workflow state or a formal plan unless an approval gate was explicitly established.

1. Check applicable repository instructions, the supplied scope, and existing edits. For a workflow with plan approval, verify that approval refers to the supplied revision; return to the caller if it is missing or stale.
2. Build the smallest complete change within owned paths:

   - Reuse what the codebase already has and write only the code the assigned behavior needs. Keep values, layers, and conventions in the form the surrounding code uses.
   - For a bug, trace relevant callers before editing and fix the root cause in the owning module. Use an existing shared implementation when the defect affects multiple consumers.
   - Finish every part the change reaches, including callers, tests, fixtures, config, and exports.
   - Preserve trust-boundary validation, data-loss error handling, security, and accessibility. Moved or merged code keeps its validation and error handling.
   - Verify changed behavior with focused existing or new tests; add coverage where meaningful behavior is otherwise untested. Load relevant domain or testing skills when their task applies.

3. If new evidence requires a material scope/approach change or overlapping user edits prevent safe ownership, stop before that change and return the evidence and needed decision.
4. Run appropriate focused checks. Report exact commands, results, changed paths, deviations, deliberately skipped items, and remaining gaps. Leave commits and pushes to a separate user request.

Complete when the assigned criteria are implemented and the verification evidence or environmental blockers are explicit. Do not claim broader workflow verification or review passed merely because local checks passed.
