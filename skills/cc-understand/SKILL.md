---
name: cc-understand
description: Reach shared understanding of a change through a decision-tree interview. Use when requirements are unclear or the user asks to be interviewed about a plan.
license: MIT, based on Matt Pocock's grilling skill. See LICENSE.
---

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Cover the whole frontier in each round, splitting it into batches when required by the question tool's limits. Give your recommended answer to each question. Then wait for the user's answers before the next round.

Use your native user-question tool when available and permitted in the current mode (for example, `question`, `AskUserQuestion`, or `request_user_input`). Follow its schema and limits. Provide recommended choices where useful, while allowing the user to give a different answer. If no suitable tool is available, ask numbered questions in regular text. Wait for the user's actual answers before resolving decisions or asking dependent questions; submitting a question or receiving an empty result does not settle a decision.

Question whether a requested part must exist only when the answer could materially simplify the solution or resolve conflicting requirements. Recommend the smallest alternative that does the core job and let the user decide. Clear requirements need no additional justification.

Each round the user answers reshapes the tree: settled decisions push the frontier outward and unblock questions that depended on them. Recompute the frontier and ask the next round. A question whose answer depends on another question still open in this round belongs to a _later_ round, not this one.

Finding _facts_ is your job, never the user's. When a frontier question needs a fact from the environment (filesystem, tools, etc.), look it up; don't ask the user for anything you could look up yourself. When the lookup is a broad search, hand it to a sub-agent and don't block on it: a running exploration is an unsettled prerequisite, so only the questions downstream of it wait for the sub-agent to report; ask the rest of the frontier now. The _decisions_ are the user's: put each to them and wait.

The session is done when the frontier is empty: every branch of the design tree visited, nothing left silently assumed. Do not act on it until the user confirms you have reached a shared understanding.
