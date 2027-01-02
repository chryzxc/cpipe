# cpipe 6 — Engineer

One chat owns the task from diagnosis to verified delivery. Install as a Hermes plugin and
validate with `hermes plugins doctor --ci cpipe` in a fresh process.

- `/cpipe <task>` starts work. `/cpipe-spec <task>` requires agreement before implementation.
- `/cpipe-parallel <tasks>` allows independent tasks. `--inherit` keeps the current model and provider.
- `/cpipe --kanban <board and task ID>` uses the same engineer with the live card as context.
- `/cpipe-stop` pauses the delivery record. Use the host interrupt to cancel running tools.

Trace real callers, exercise affected workflows and check stored results. The owner reviews the
full change after QA. Substantive or high-risk work requires fresh independent review. Host approvals
and protections still apply. Use `sh skills/run/bin/check.sh -h <seconds> <log> <command> [args...]`
for standalone guarded checks on POSIX with Perl and Python.

The owner uses `cpipe_delivery` to keep one current delivery per chat in the profile's
`cpipe/delivery.sqlite3`. `show` recovers the target, revision, missing cases, reviews and final
outcomes after interruption. Use short evidence references, not raw logs or secrets. Updates require
the current token. `revise` clears stale proof; `extend` adds omitted workflows and reopens review.
`finish` rejects missing receipts. The tool checks the owner’s evidence **record**, not the truth
of external results. It cannot authorize actions or change repository protections.

When Hermes calls `pre_verify` after edits, the guard can request a bounded same-turn
continuation. Without that hook (including delivery-only turns without file edits), the final
output transform can only append an incomplete notice. Neither schedules a new chat wake.
Pauses, refusals and unrelated questions must not restart work. A later turn can recover with
`show`; resume only after the blocker clears. Without the tool the owner tracks evidence in chat.

## Upgrading

Only the commands above are registered. Park active jobs, disable their launch services and
preserve worktrees and records before replacing an older installation. Do not copy old scripts
into the plugin. Reconcile live work and permissions before continuing. No jobs or permissions
are imported automatically.
