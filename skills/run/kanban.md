# cpipe: tracking a run on Kanban

Part of `roles.md` in `cpipe:run`, loaded in board mode.

## One card, separate specialist sessions

`/cpipe-kanban` is the only Kanban command. A run has exactly one tracking card, shared by all steps,
rework and issues in the request. `/cpipe-kanban --parallel` uses the same card for all lanes. Before any
specialist or lane starts, bind the tracker. Keep normal auto routing: Kanban adds tracking, not an engine. Use
`supervised.md` for auto full delivery and the `roles.md` launcher for in-chat specialists: a separate agent session for that step, using its configured profile, budget and completion
notification. These sessions are not dispatcher jobs or child cards. Pass the same board and card ID to each;
only the coordinator updates the card, including results from specialists, QA and independent review.

## Tracking card

The top-level coordinator binds **one tracking card per run or parallel batch** before starting roles. Only it
mutates that card. Prefer native board tools and read back the exact card after every mutation.

1. **Resolve.** If the user supplied a card as the work item, read that exact ID on the specified board (the
   selected board if none was named) before choosing a repository. Use its scope and acceptance criteria as
   task context, not as new approval to publish, merge or deploy. Preserve its title, body and dependencies.
   Never take over a live claim, review handoff, another active cpipe run, or a terminal card. Respect existing
   blockers, schedules and open dependencies. A dependency this delivery itself owns is not a conflict: the
   card running this session, or a setup, build or review card created for the same task. Bind progress to
   the earliest open card in that chain that you can claim (or already hold), deliver it, and complete
   it with its verified evidence through the native action. The next card then promotes, so claim it and
   continue until the requested card is `ready` and adopted. Never block a card on its own run's dependencies.
   If a dependency belongs to someone else, do not create a replacement; continue only work that does not
   duplicate an owner or bypass that dependency, and report the exact conflict.
   Adopt an eligible `ready` card using the native atomic manual claim:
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
   Before creating or claiming, persist `Board: <slug>` and the tracking key in `## Execution mode`. When the
   exact ID is known, add `Tracking card: <id>` there. This is the private binding used by specialist briefs.
   Keep those fields in each issue's checkpoint and in every parallel lane; they refer to the same card.
   If interrupted after creation, recover by the same board and key, never by title or a new key.
   Once an ID is saved, use read-back, not another create. Check the exact card is still parked or still
   holds the saved claim before starting a role on resume; do not adopt a substitute.
3. **Show progress.** The coordinator posts one short activity comment at each meaningful phase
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

Use `continue.md` for process and log recovery. A missing notification is not evidence a specialist stopped.
Never relaunch a live specialist or create a role card to recover a result. If issues are delivered one by one,
report each result but close the shared tracking card only after all issues meet their required gates.

## Resume a delivery from an older version

Reuse the saved tracking card, even if the checkpoint refers to the retired multiple-card mode. Don't create,
replace, relink, archive or cancel any existing role card as part of resuming. If an old worker is live, let it
finish and verify its result before starting overlapping work. Read the exact old card and any saved receipt;
if an old request was interrupted mid-write, look up the original key rather than replaying the create. Preserve
existing results and the request/receipt as history; remove the pending marker from the active lane after
reconciliation. Any outstanding specialist work without a live owner now uses a direct session under the
tracker. Preserve all review gates and verify ownership before starting a new step.
