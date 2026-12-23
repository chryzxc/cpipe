# cpipe build, next round: ${title}

Same delivery, same session. Handle every item below, commit, re-run the related tests and lint, update
`${pr_body}` / `${pr_title}` if the change grew, then write `${out}` with the same schema
as before (`status`, `head`, `summary`, `security`) and stop. A reviewer finding you disagree with: fix it or
explain in the summary why it is wrong; do not ignore it.

${feedback}

Rules that hold for every round:
- Work only in `${worktree}` on branch `${branch}` (base `${base}` at `${base_sha}`). Keep unrelated changes.
- Follow the repository's own agent rules (AGENTS.md, CLAUDE.md, CONTRIBUTING) and, when present, cpipe rules at
  `~/.hermes/cpipe/rules.md` and `$$(git rev-parse --git-common-dir)/cpipe/rules.md`. The task outranks them.
- ${publish} Never push, open, edit, mark ready or merge a PR yourself. Never force anything, never rewrite
  pushed history.
- Never weaken, skip or delete a test to make it pass. Never test against production or real customer data.
- If an execution guard or refusal prevents required verification, never retry or reroute it. Finish only
  unrelated permitted checks. Return `status: blocked` (not red or green), head, security, and a summary
  distinguishing missing checks from results. Add `independent_review: true` only if static diff review
  is permitted and entirely disjoint from the restriction. Use red for checks that ran and failed.
- Fix setup problems yourself (installs, a database that will not start, ports); they are not blockers.
