---
name: cc-verify
description: Verify changed behavior against acceptance criteria using appropriate existing checks and focused tests, reporting failures and unverified cases.
---

# Verify change

Start from the requested behavior and identified changes. Inspect the workspace to establish relevant scope; ask the user, or return to the caller when delegated, if requirements or change ownership are unclear. Report results in conversation unless an artifact is requested. A standalone check does not require a workflow plan or state file.

1. Inspect requirements, changed paths, and project check scripts. Select checks proportional to the behavioral risk and verification plan when supplied.
2. Inspect recorded results for the selected checks when supplied. Reuse them only when the command, working directory, exit status, relevant content identity, and check conditions establish that they still apply; run missing or invalidated checks. Capture command, working directory, exit status, and useful failure details. Distinguish pre-existing failures from regressions only when evidence supports the distinction.
3. Map each acceptance criterion to evidence or an explicit gap. Separate passed, failed, and not-run checks; an unavailable environment is not a pass.
4. Return verification results for the specified content revision. Do not silently repair source code during verification; return needed fixes to the writer. Report generated-file changes if commands produce them.

Complete when planned checks have observed outcomes or documented blockers and every criterion has evidence or a gap. Make any gaps that prevent accepting the change explicit to the user or caller. Source changes after checking invalidate affected results.
