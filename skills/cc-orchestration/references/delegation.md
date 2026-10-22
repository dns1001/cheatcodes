# Delegation

Delegate at phase boundaries, not for individual searches, commands, or skill loads. Perform small lookups directly. Keep one code writer active at a time. Workers load supporting skills in their own context and return to the orchestrator without recursive delegation.

- **Task packet.** Give each worker a self-contained packet: objective, skill to load, relevant requirements and decisions, starting paths, permitted changes, and completion criteria. Include plan approval for implementation. Inline essential facts, point to larger artifacts, and omit unrelated conversation history. Ask for the skill's natural output with evidence and open questions.
- **Fresh versus continued context.** Apply the workflow's context policy using the harness's mechanism (see the harness notes). Clarifications and fixes for the same approved change continue that worker. If the harness cannot continue a worker, or its context is unavailable, create a replacement and give it the current plan, changed paths, and outstanding findings.
- **Check before advancing.** Check returned evidence against the skill's completion criteria before advancing state. A finished verification can report failures; a finished review can require changes. Inspect partial changes before reassigning work.
- **Blocked workers.** Supplement the packet when context was missing and continue the assignment. If it remains blocked, report the evidence and the needed decision instead of repeatedly redispatching it.
- **Authority.** Tool access does not authorize unrelated changes, commits, pushes, or external actions. Commits and pushes require a separate user request.
