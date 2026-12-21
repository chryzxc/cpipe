# Once a delivery ends or resumes

## After the report

The report ends the run. A plain message after it, even about the same work, is the user's own request, not the
run's: do it directly in the worktree the way the chat would without cpipe (the change, its narrow test, the commits
and pushes the user asked for), with no run steps, roles, briefs or reviews. Only `/cpipe` reopens the run (a
follow-up with `/cpipe <what to change>`, or `/cpipe-feedback <what they found>`). For a `/cpipe` follow-up, reuse
the worktree and the run log (or, if it was removed after its merge, a new worktree from the base), open a
new usage window with `cost --start --reopen` before work if that run has a frozen receipt, record the miss
and its learning (`learning.md`, Feedback), apply `SKILL.md` Route to the follow-up, and report again. Only full delivery
needs build, verification, QA and delta review sessions. Reproduce what the user describes before answering. If it can mean two things,
check both and answer with what you found; do not ask which one they meant. A different task starts a new run. "Fix
it" after a report that said something could not be fixed reopens the loop: never answer again that it cannot be
done with nothing changed. Take an approach not tried yet, at least the one in `steps/review.md` (When fixes fight),
and loop until the goal is met.

## Continue

A "continue" (or `--continue`), a `--restart` or a chat restarted mid-run: load
`skill_view(name='cpipe:run', file_path='continue.md')` and do what it says. A notification mid-run resumes the
run as Unattended says.
