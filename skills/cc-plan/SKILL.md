---
name: cc-plan
description: Plan a software change from requirements and code evidence, including affected areas, implementation steps, risks, and verification. Use without starting implementation.
---

# Plan change

Start from the requested change, known requirements, and available code evidence. Gather missing evidence and ask about consequential ambiguities rather than requiring pre-existing workflow artifacts. Return the proposal in conversation unless an artifact is requested.

1. Reconcile requirements with source-backed exploration. Identify missing evidence before selecting an approach.
2. Choose the smallest complete change: the first option that fully meets the requirements, in this order: skip what the need does not require; reuse a helper, component, or pattern already in the codebase; use a platform or standard-library feature; use an installed dependency; otherwise write the minimum new code. Keep the codebase's existing layers and conventions. For a bug, trace relevant callers and plan a root-cause fix in the owning module; use an existing shared implementation when the defect affects multiple consumers. Explain material tradeoffs where alternatives affect behavior, maintenance, or risk; when an option smaller than the request exists, name it and let the user pick.
3. Produce a plan with goal, acceptance criteria references, approach, affected paths, ordered work items, relevant edge cases, verification mapped to criteria, and a one-line list of what is deliberately left out. Affected paths cover every place the change reaches: callers, tests, fixtures, config, and exports. Name what the change could break for users, such as data destroyed or exposed, or callers that stop working. Mark uncertain write scope explicitly.
4. Surface decisions the user must resolve. Return the plan as a proposal; drafting it does not authorize implementation.

Complete when the plan is actionable, verification is concrete, and any remaining decision is explicit. Present the proposal and stop unless implementation is separately requested. A calling workflow owns any approval and persistence steps.
