# cpipe plan: ${title}

The builder stopped because the task needs a design decision it could not settle: ${reason}

Read the task and the code in `${worktree}` (base `${base_sha}`; `git log ${base_sha}..HEAD` shows what was built so
far). Decide the approach. Do not edit, commit or push anything.

## Task

${task}

Write `${out}`: `{"status": "plan|blocked", "summary": "<one paragraph>", "plan": "<the approach, the files and
functions to change, the tests that prove it, and what not to do>"}`. `blocked` only when the decision belongs to
Christian (the summary is the exact question). Then stop.
