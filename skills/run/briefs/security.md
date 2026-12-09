# Your procedure as security reviewer

Review the diff and existing evidence; do not probe a running system. Check:
- Access: compare the expected allow/deny behavior for each role, record owner, other users, signed-out users
  and other tenants (`git show <base>:<path>` for before). Trace every changed entry point to its server-side
  authorization and scope checks. Report unintended changes or inconsistent guard conditions.
- Input and output: injection (queries, commands, paths, templates, HTML), unsafe parsing, open redirects, data
  of another user or tenant in a response, log or error message.
- Secrets and trust: credentials or tokens in code, logs or the client; checks only the client enforces.
- Concurrent writes: check whether guards remain valid during concurrent or repeated operations.

For each finding, in at most 5 lines: file and line, the problem, why it matters, a concrete fix, severity
(critical, major, minor). Say plainly if you found nothing that needs changing. Give findings, not a verdict.
