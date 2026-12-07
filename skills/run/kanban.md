# cpipe: tracking a run on Kanban

Part of `roles.md` in `cpipe:run`, loaded in board mode.

## Choose the mode once

- New `--kanban` runs (including `/cpipe-kanban-parallel`) use **single-card** mode. The coordinating chat owns
  the goal and the only board card. Run every specialist through the direct profile launcher in `roles.md`,
  including plan, QA, independent review and any rework. Keep their configured profiles, separate sessions,
  check and review gates, budgets and notifications. Do not create role, review, retry or lane cards.
- `--kanban --role-cards` (`/cpipe-kanban-cards`, optionally with `--parallel`) uses **role-cards** mode. Named
  roles run on the board dispatcher as below; a role without a profile still runs directly.
- Save `Board mode: single-card` or `Board mode: role-cards` in `## Execution mode` in `now.md`, not in the
  user's instructions. Recover it before dispatching anything on resume. An older run already recorded as
  `--kanban` board mode or already using role cards or a lane board request stays in role-cards mode, even
  before its first role card exists. Do not migrate in-flight runs or use a new flag to reinterpret a saved run.

## Tracking card

The top-level coordinator binds **one tracking card per run or parallel batch** before starting roles. Only it
mutates that card. Prefer native board tools and read back the exact card after every mutation.

1. **Resolve.** If the user supplied a card as the work item, read that exact ID on the specified board (the
   selected board if none was named) before choosing a repository. Use its scope and acceptance criteria as
   task context, not as new approval to publish, merge or deploy. Preserve its title, body and dependencies.
   Never take over a live claim, review handoff, another active cpipe run, or a terminal card. Respect existing
   blockers, schedules and open dependencies. If that card cannot be adopted, do not create a replacement;
   continue only work that does not duplicate an owner or bypass a dependency, and report the exact conflict.
   In single-card mode, adopt an eligible `ready` card using the native atomic manual claim:
   `hermes kanban --board <board> claim <id> --ttl <seconds>`. Set a bounded lease covering the delivery
   budget, not a role's budget. Keep the assignee: unassigning a ready card does not prevent dispatch when
   the board has a default assignee. If the claim loses the race, don't reclaim, launch a competing session,
   or create a replacement. Read the exact card back. Before starting any role, save the lease deadline and
   the active run ID (the open entry in `show --json`'s `runs`) privately. Recover only a claim you can prove
   belongs to this run. Before a new role or write, verify the saved run is still open on the exact card,
   and don't launch work beyond its lease. If the board reclaimed or reassigned it, stop overlapping work
   and preserve the evidence; do not force a transition. A cpipe-created tracker follows step 2 instead.
2. **Bind.** With no existing card, create one unassigned card. Its body explains that cpipe owns it and the
   card is not a dispatch job. Use a stable `<run-key>-tracking` idempotency key. For a CLI fallback:
   `hermes kanban --board <board> create "cpipe: <task>" --body-file <brief> --workspace scratch --initial-status blocked --idempotency-key <run-key>-tracking --json`.
   The new card is parked waiting for the coordinating chat's delivery, not for user input. It must not be
   `ready` (a default assignee can pick it up) or `triage` (auto-decomposition can spawn more cards). The card's
   activity shows the actual phase. Do not post the raw task prompt or private run files as the brief.
   Before creating or claiming, persist the board and key in `## Execution mode` and the exact card ID as soon
   as it is known. If interrupted after creation, recover by that same board and key, never by title or a new
   key. Once an ID is saved, use read-back, not another create. Check the exact card is still parked or still
   holds the saved claim before starting a role on resume; do not adopt a substitute.
3. **Show progress (single-card).** The coordinator posts one short activity comment at each meaningful phase
   change or verified result: e.g. `Build · @builder · round 2 · fixing 1 review finding` or
   `Review · @reviewer · approved at <short head>`. Post when a phase starts and when its result is reconciled;
   a replay or wait tick is not a change. Include the stable run/phase/round/event key in the comment. Read the
   exact card first: if that key is present, do not repost; if the latest cpipe ownership entry has another
   active run's key, do not mutate it. Read back new entries. Do not copy briefs, logs, private paths or secrets
   onto the card. A recoverable comment failure goes in the run log; use the next normal wake to reconcile it,
   not a polling loop. A parallel batch posts dispatch and confirmed lane progress on the same card using lane
   numbers in the keys. Specialist sessions never need board access. The first entry identifies the coordinator
   run key and says that cpipe is working on the card; it is not an instruction to dispatch the card.
4. **Close.** Reconcile the exact card only when the delivery gate and requested publication actions are verified,
   and the final report passes its check. A valid report describing an incomplete delivery does not close the card.
   Submit a compact summary of verified outcomes (and the PR link when applicable) through the native completion
   action. Read back `done` and the result; do not claim completion on a write response alone. Native dependency,
   claim and acceptance gates still apply; never force a transition. Completion may use
   `hermes kanban --board <board> complete <id> --summary <verified-summary>` without `--force`.
   On an actual blocker, leave the card open and record what was verified and what's blocked. On an explicit
   stop, post a stopped note, not a completion.
   If a write fails, record the exact unresolved board action separately from the local delivery evidence.

Single-card runs use the direct launcher plus `continue.md` for process/log recovery. A missing notification is
not a reason to relaunch a live specialist, discard its evidence, or fall back to role cards.

## Board handoff in a role-cards parallel lane

A delegated lane prepares cards and reads board results but does not mutate the board. For card creation or
another necessary mutation, checkpoint the next action and write `<lane dir>/board-request.md` with the board,
action, role and round, assignee, exact worktree and card brief path, runtime, stable idempotency key and any
prior card ID that applies. End the turn with `Board handoff ready` followed by a short description. The parent processes it as `BOARD <n>`
(`parallel.md`, A lane's result); do not retry a mutation or switch to direct role execution from the lane.
On resume read `board-receipt.md`, record confirmed card IDs and rounds in the run before clearing the request
and then the receipt, and proceed with read-only waits. Reconcile a recovered receipt against the recorded cards
before doing any more work. Report an authorization denial as such; don't route around it.

## Role cards (opt-in or existing legacy run only)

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
