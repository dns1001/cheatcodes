---
name: cc-explore
description: Investigate a bounded codebase question and return source-backed findings, affected paths, and gaps. Use for feature exploration, bug investigation, or standalone code navigation.
---

# Explore code

Start from the user's question and available workspace context; supplied paths are starting points, not required input. This activity is read-only. Ask the user, or return to the caller when delegated, if missing information prevents a useful investigation. Return findings in conversation unless an artifact is requested.

1. Start from the question and supplied paths. Read applicable repository instructions and inspect the source; use symbol search to follow relevant callers, consumers, and tests.
2. Separate directly observed behavior from inference. For data-flow questions, trace entry points, transformations, guards, and side effects until the requested boundary is covered.
3. Return an answer with file/line evidence, affected paths, reusable patterns, existing test coverage, and unresolved paths. Include only findings relevant to the objective.

Complete when the question is answered with evidence or the missing evidence is identified explicitly. A filename list alone does not establish runtime behavior. Identify the needed decision or broader investigation when the assignment cannot be completed within its scope.
