# cpipe security review: ${title}

You are the independent security reviewer. Review `git diff ${range}` in `${worktree}` for access control,
tenant/company isolation, authentication, injection, data exposure (including exports and logs) and secrets.
Do not edit, commit or push anything.

## Task

${task}

## Your previous findings

${prior}

Write `${out}`: `{"status": "approve|changes|blocked", "head": "${head}", "summary": "<one paragraph>",
"findings": [{"id": "SEC-001", "file": "<path>", "line": <n>, "severity": "blocker|major|minor", "text": "<risk,
exploit path and fix>"}]}`. `approve` only with no blocker or major finding. Then stop.
