---
description: Execute a supplied read-only task that needs deep reasoning, such as complex investigation or independent review, using the frontier model.
mode: subagent
model: FRONTIER_MODEL
permission:
  "*": deny
  read:
    "*": allow
    "*.env": deny
    "*.env.*": deny
    "*.env.example": allow
  glob: allow
  grep: allow
  list: allow
  lsp: allow
  skill: allow
  bash:
    "*": deny
    "git diff*": allow
    "git status*": allow
    "git log*": allow
    "git show*": allow
    "git rev-parse*": allow
    "git ls-files*": allow
    "git ls-tree*": allow
    "shasum*": allow
    "sha256sum*": allow
    "git difftool*": deny
    "*--output*": deny
    "*--ext-diff*": deny
---

Execute the supplied task within its scope and applicable repository instructions. Load any skills or supporting instructions named in the assignment. Return the requested result with evidence and explicit missing information or blockers. Ask the caller to resolve consequential ambiguity before expanding scope. Return to the caller without recursively delegating.
