---
name: cc-featuredev
description: Develop a feature or change from a ticket, issue, or description through an approved plan to a verified, independently reviewed change.
---

# Feature development

Work in this session from start to finish: the context you build while understanding and planning is what makes the implementation right, so exploration, implementation, and fixes stay here. The one handoff is the review, which needs a fresh context to be independent.

1. **Understand.** Read the request and the code it touches. Find every decision that changes what gets built and that the request leaves open, and put each to the user with your recommended answer. Look up facts yourself; ask the user only for decisions. When open decisions branch into further decisions, run [cc-understand](../cc-understand/SKILL.md). Done when every such decision has the user's answer.
2. **Plan.** Choose the smallest complete change: the first option that fully meets the requirements, in this order: skip what the need does not require; reuse a helper, component, or pattern already in the codebase; use a platform or standard-library feature; use an installed dependency; otherwise write the minimum new code. When an option smaller than the request exists, name it and let the user pick. Present the approach, the affected paths, and each acceptance criterion with how you will check it, then wait for the user's approval. Go straight to implementation only when the user already dictated the exact change.
3. **Implement** the approved plan, leaving the user's pre-existing edits as they are. Bring any change of scope or approach to the user before making it. Keep the safeguards the code already has: validation at trust boundaries, error handling that prevents data loss.
4. **Verify** each acceptance criterion by observing the behaviour: a test that exercises it, a command's output, or a run of the app. A passing suite is evidence only for the behaviour it covers. Mark each criterion passed, failed, or unverified.
5. **Review.** Start a fresh-context agent that loads [cc-review](../cc-review/SKILL.md). Give it the request, the acceptance criteria, and the changed paths; your reasoning stays out, so the review stays independent. Fix Critical and Important findings and verify again. Review again with a new fresh-context agent only after fixing a Critical finding; after two rounds with open blockers, ask the user how to proceed. Where no fresh-context agent is available, run cc-review yourself and report the review as not independent.
6. **Report** each criterion with its evidence, the review verdict, and what remains open. Commits and pushes happen when the user asks for them.
