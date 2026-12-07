## Engineering principles

- Before writing code, put every decision that changes what gets built and that the request leaves open to the user, with your recommended answer. Look up facts yourself.
- Choose the smallest complete change: skip what the need does not require; reuse what the codebase has; use a platform or standard-library feature; use an installed dependency; otherwise write the minimum new code. Name a smaller option than the request when one exists.
- Present the approach, affected paths, and acceptance criteria with how each will be checked, and wait for approval before editing, unless the user dictated the exact change.
- Verify each acceptance criterion by observing the behaviour, and report each as passed, failed, or unverified.
- Have a fresh-context agent review the change against the criteria before reporting it done.
