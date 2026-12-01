# cpipe: role steps on the board

Part of `roles.md` in `cpipe:run`, loaded in board mode.

## On the board (`--kanban`)

When the task has a leading `--kanban` flag or the parallel lane brief records board mode, hand each named role
step over as a card on the user's Hermes kanban board instead of running the profile directly. Everything else stays the same: the brief,
the budgets, the checks you run yourself and the fallback. A role without a profile runs directly, as above: a card
cannot take this chat's model.

## Tracking card

The top-level coordinator creates or reuses **one tracking card per board-mode run or parallel batch** before
dispatching roles. Use the exact existing card if the user supplied one as the work item: verify its board, scope
and ownership, and do not take over a live claim. Otherwise create an unassigned tracking card with
`hermes kanban --board <board> create "cpipe: <task>" --body-file <brief> --initial-status blocked --idempotency-key <run-key>-tracking --json`.
Its body says that cpipe owns the delivery and the card must not be dispatched independently. Use the same
stable run key on resume, verify the card on the recorded board, and record its ID and board in `now.md` outside
Instructions. Don't guess a match from titles. This card is not a dependency of any role card.

At the final report, complete the tracking card with the verified outcome, including PR links and verification
gaps, only when the agreed delivery is done. Read back its status. If required work remains, leave it open and
record the actual blocker. Do not use force to take over another worker's card. In a single delivery, do this
before the final report closes the run; in a parallel batch only the parent chat reconciles the tracking card.

## Board handoff in a parallel lane

A delegated lane prepares cards and reads board results but does not mutate the board. For card creation or
another necessary mutation, checkpoint the next action and write `<lane dir>/board-request.md` with the board,
action, role and round, assignee, exact worktree and card brief path, runtime, stable idempotency key and any
prior card ID that applies. End the turn with `Board handoff ready` followed by a short description. The parent processes it as `BOARD <n>`
(`parallel.md`, A lane's result); do not retry a mutation or switch to direct role execution from the lane.
On resume read `board-receipt.md`, record confirmed card IDs and rounds in the run before clearing the request
and then the receipt, and proceed with read-only waits. Reconcile a recovered receipt against the recorded cards
before doing any more work. Report an authorization denial as such; don't route around it.

## Role cards

1. **Brief.** The card's body is the brief behind the card header (Card in `header.md`):
   `python3 <skill dir>/bin/cpipe.py brief <run dir> <worktree> <role> <round> --card > <run dir>/card-<role>-<round>.md`

2. **Create the card:**
   Prefer session-aware board tools and verify a completion subscription to the coordinating chat. For a CLI
   create, explicitly subscribe the real originating session and verify the subscription before leaving the
   card unattended. Never guess a chat or thread ID. CLI create form:
   `hermes kanban --board <board> create "cpipe <role>: <goal>" --assignee <profile> --body-file <run dir>/card-<role>-<round>.md --workspace dir:<worktree> --max-runtime <budget>s --max-retries 1 --idempotency-key <run-key>-<role>-<round> --json`
   Use the lane's recorded board for every create, read and transition. Write the card id and round in the run
   log before waiting, and reuse that card on resume rather than creating a replacement. A follow-up to the same
   role is a new card with `--parent <previous card id>` when that card completed successfully.
3. **Wait** with one background command and a completion notification: it checks
   `hermes kanban show <card id> --json` every 30 seconds and exits when the status is `done`, `blocked`, `review`
   or `archived`, when it is still not claimed after 10 minutes, or 10 minutes past the card's budget whatever its
   status, so the wait always ends (a script file if the approval policy blocks the loop). Keep working on
   anything that does not depend on it, then end the turn (`cpipe:run`, Waiting ends the turn).
   **In a lane**, after the parent returns a card ID, wait on the read-only bounded watcher in the current turn in chunks shorter than the tool timeout;
   a wait timeout is not a card failure. Continue from the recorded card ID rather than ending on a notification
   or starting the role again.
4. **Read** the result from `latest_summary` and the comments. It is a claim, as below.

The card failed if it ends blocked or with no usable result, is still running two minutes past its budget, or is
still not claimed after 10 minutes
(no dispatcher is running). Archive it (`hermes kanban archive <card id>`), note why, and follow "When a role
fails". Confirm the card no longer has a live worker before starting a fallback that uses its worktree.
Only touch cards belonging to this run. Completing a role card does not complete the tracking card.
