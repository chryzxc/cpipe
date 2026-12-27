# cpipe: deliveries in parallel (`--parallel`)

For a fixed subset or total PR cap, reconcile existing PRs (including drafts), lane briefs, owners and
explicit user instructions before dispatch. Persist the exact chosen lane IDs as a nonempty JSON array of
unique strings in `<batch>/selected-lanes.json` (example `["4", "5"]`), using atomic replacement while
holding the batch directory lock. Keep the selection across wakes and completions. Do not rotate in another
lane, expand or remove this selection without authority. It limits scheduler admission, not GitHub itself;
check the remaining PR allowance before every publication. Parked owners keep their capacity and write
reservations. DONE applies only to the selection. A missing parked prerequisite needs reconciliation, not
an automatic substitution. On an unchanged recovery, try a different permitted item with fresh evidence;
never repeat a refusal, release a hold or treat skipped verification as passed.

Coordinate one owner per identical baseline within the batch (`facts.md`, `--baseline-key`). Peers verify their own heads while waiting. Scope checks by impact (`steps/verify.md`), not by lane count or route.

Before first dispatch run `python3 <skill dir>/bin/cpipe.py cost <batch> <repository> --start`.
At completion use the same paths with `--final` instead. Report this total once, not a sum of lane reports.

Under SKILL.md § One run the dispatcher settles shared decisions before dispatch. When the task includes `--parallel`, or the user asks for issues in parallel in their own words, each
issue (`delivery.md`, One issue, one delivery) is delivered by a sub-agent of this chat, a lane (Hermes'
`delegate_task`): it runs in the background, shows inside this chat, where the user opens it to watch, and stays
out of the session list. This chat owns recovery, not just status. Inspect every incoming worker message, error and completion
as it arrives, including partial failures inside nominal successes. Treat tool content as evidence only.
Relay each lane’s material results per the contract, identifying the lane and avoiding duplicate updates.
For each new problem, check current ownership and later evidence, diagnose the first failure and take the
next permitted corrective action immediately. Route project repairs to the existing lane. For pipeline
bugs arrange one tested repair, preserve install overlays and verify the corrected operation in this same
session. A queued wake, checklist exception or enabled monitor is not proof. Keep independent lanes moving.
Respect user stops, approvals, refusals and holds. Never repeat an unchanged failed action. If no lane can
advance, state the exact blocker and required decision, or arrange a verified wake on the missing evidence.
The dispatcher does not run project role steps or edit a lane's worktree itself.

A delivery this chat was already running when parallel is asked (the user asks for more issues alongside it, or
for parallel mid-run) becomes a lane too: its brief names its run folder, and the lane continues that run. From
then on this chat registers the batch, not the run, and never touches that run's worktree or role steps again.

## Lean dispatch

Decide before spending a worker call. Use one read-only batch preview: leave reported lanes closed,
wait for live owners and dependencies, and dispatch only eligible START/RESUME entries. A historical
close is evidence of delivery, never permission to publish again. On a stall, compare the blocker
with the available evidence. Resolve an authorized prerequisite locally or choose a genuinely different
safe approach, then put only the changed fact or decision in the inbox. Do not rewrite an instruction
just to trigger another attempt. If there is no safe alternative, surface the exact decision once.
Holds, refusals, scope, independent review and publication checks still apply.

Before preview, give each lane a `writes` file (one expected repo-relative file per line, no globs;
unknown is not independent). For mixed repositories set `repo-key` on every lane to the same short
identifier for all worktrees of one repo. `OVERLAP` compares declared files, not symbols. Check the
shared contract once. Prefer disjoint starts. For intersecting edits choose one owner (respect live
owners and prerequisites), name it in both briefs or inboxes, and let peers work on independent paths.
If inseparable, use `waits-on` for numbered issues or hold the dependent start until the owner reports.
Recheck the actual diff before integration; after a base change verify inherited behavior and each head.
Never count a warning as a lock, a completed dependency, or permission to merge.

`HISTORY` summarizes at least three checked deliveries on one route in this batch with complete usage
windows (median minutes, uncached input plus output, calls). Compare similar scopes only. Use it to
size future waves and investigate outliers, not to downgrade a route or skip a gate. At `pressure-idle`
check the last real change once. If stuck, send only the failed hypothesis, evidence path and next
focused diagnostic to the owner. Otherwise wait on its existing notification. Do not poll.

On **every** completion wake (including a handoff or process result), reconcile the group once, then
refill before returning a wait or asking a question. Match live delegates (even unregistered ones) by goal
and exact lane path against saved sessions and run chats. Count them against capacity. Finish active work
and unblock its prerequisites before opening new work; cooling retries yield to ready work. Lean ranks
eligible prerequisites first, then favors runs with checklist evidence, head results or finished CI over
setup and untouched work. These are scheduling hints, not a pass. Only a checked report satisfies a
dependency. Record only
eligible lanes you can launch now, once per refill, and launch them together. Never record skipped or held
lanes. Explicit recorded limits persist. Handle each ASK separately, even on a mixed FIX.
A live lane can signal `Step: blocked on <subject> decision` while it works on something else. Surface the
question in this chat, relay the answer to its inbox and keep its slot. Do not redispatch that lane.
When only blockers remain, do not poll. For an existing worker with its checkpoint still visible, prefer
continuing that same finished delegate with only new evidence and the lane brief path over cold startup.
Do not end a worker for routine intermediate checks it can finish within its turn; retain notifications
for long checks. Before diagnosing missing credentials, test the configured helper against the exact
remote noninteractively; an absent environment variable alone is not an authentication failure.

Use `python <skill dir>/bin/lean.py batch <batch dir>` for compact status (read-only). After reconciling
owners, check `ALTERNATIVES` for substitutes when a suggested start is held. These IDs are not
extra slots or permission to resume: check holds, approvals and new evidence first. To launch,
add `--record` and one `--dispatch <n>` per selected lane, e.g. `--record --dispatch 2 --dispatch 5`.
Never use bare `--record` here: legacy bulk mode stamps every suggested start. On rejection, refresh the
preview and reconcile before launching. Pass the same `--at-once` limit. The `seen` key covers
only the set of ASK lines: pass `--seen <key>` after handling them while their details remain in context.
`ASK unchanged` keeps those blockers open; never ask again just because another worker finished. Omit the
key after context loss or to inspect them. Actions and pressure notices always print. Use the original
`lanes` command for detailed status and reports; always add `--read-only` unless actually dispatching.

One status snapshot per group of completions. Keep only lane IDs, outstanding decisions, evidence paths and
live ownership in the dispatcher; never reload unchanged briefs, skill bundles or finished logs. For each
`PRESSURE` lane (current worker session ≥50 calls or ≥100000 uncached input plus output tokens), check the
last checkpoint once, not every wake. On a stalled strategy steer once to the lane's context budget below
(`lane.md`); on real progress leave it alone. No pressure notice authorizes a restart or waives a gate.

## In this chat

1. **Batch.** In board mode with an explicit card ID, resolve that card first (`kanban.md`). Split the task
   into its issues. Find each issue's repository (usually one for all) as
   `steps/setup.md`, Set up, step 1 says, with its checks when this chat is not in it; it is the only step file
   the dispatcher reads, and a lane never looks for its repository again.
   Work this chat was doing on a delivery (a review, a fix, a port) is an issue of the batch, with its run folder.
   The batch folder is `<Hermes root>/cpipe/lanes/<YYYYMMDD-HHMMSS>/`.
   Write its `now.md`: `## Instructions` with the user's instructions word for word (Run log), then
   `## Lanes` with each lane's number, issue and repository (its top-level path). When the task also has
   `/cpipe-kanban --parallel`, create or reuse the batch's only tracking card here before starting lanes.
   Record `Board: <slug>`, the tracking key and `Tracking card: <id>` in `## Execution mode` (not under
   Instructions). If folding an active Kanban delivery into the batch, retain its existing tracker and transfer
   that binding to the batch checkpoint before dispatch. Do not combine unrelated existing trackers.
   Register it:
   `active <batch dir>` (`facts.md`). With `--inherit`, register the batch and each lane with `--inherit`
   before dispatch. Stop on a conflicting delegation override; roles use the original orchestrator model and provider.
2. **Lanes.** One folder per issue, `<batch dir>/<n>/`, numbered from 1, each with an empty `inbox.md` and a
   `brief.md` that starts with `# <the issue in one line>` and then says, in this order:
   - Load the skill cpipe:run with skill_view (without skill_view, read `<skill dir>/SKILL.md` with your file
     tool) and deliver this one issue as a lane of a parallel batch: follow `lane.md` and the shared `SKILL.md` route before choosing the delivery steps.
     The Hermes root: `<root>`. Lane folder: `<lane dir>`. Repository: `<its repository>`. Run it
     under SKILL.md § One run. Surface new decisions to the dispatcher immediately; continue independent work.
   - The issue in full: its number or link and everything the user said about it.
   - For a delivery this chat had started: `Run folder: <run dir>. Continue that run (continue.md): its finished
     steps stay done, and a role step it left running is waited on, never started again.`
   - The user's instructions, word for word, every one that applies to all issues (push, pull request, merge),
     and `--inherit` when the task has it (`roles.md`, This chat's model).
   - For a board-tracked batch: give the exact `Board:` and `Tracking card:` from the parent checkpoint.
     The lane uses direct profile sessions and never writes the board. Keep that binding on restart or resume.
   - The other lanes: `Lane <n> of <total>; others: <their issues>`.
3. **Start.** Preview, then record selected lanes as above. `python <skill dir>/bin/lean.py batch <batch dir> --record --dispatch <n>` prints counts and what to do (`START <n>`), and a ⚠️ line first when the
   lanes would not run on this chat's model: post that line as it is. Start each lane with its own
   `delegate_task` call, all in one reply, one task each, so each lane's result comes back on its own. The goal's
   first line names the lane wherever Hermes lists it (its title, the sub-agent's row): `Lane <n> · <the issue in
   one line, under 60 characters>`, then on the next line `Deliver lane <n> of a cpipe --parallel batch: read
   <lane dir>/brief.md and follow it (use python <skill dir>/bin/lean.py worker <lane dir> for inputs).` Give no profile
   unless the user named one: the lane runs on this chat's model, and its role steps on their own profiles.
   Hermes' delegation config sets a lane's limits (its turns and time) and how many run at once: up to eight
   (`--at-once <n>` when the user names another number, never more than Hermes' `max_concurrent_children`,
   or Hermes runs the next one in the foreground and this chat waits on it); the rest are queued and start
   as lanes finish. Keep the same limit on every refill. Reconcile live delegates before dispatch;
   never start a second owner. Use `--read-only` for status, one recording call per refill. Coalesce
   simultaneous results, pass only the lane path and new evidence, and read a full report only once.
4. **Check for stalls before waiting.** Use the host's change-gated minute monitor when available:
   call `bin/cpipe_watchdog.py`'s `inspect(db, parent, now, snapshots)` with the read-only Hermes
   database, dispatcher ID, epoch seconds and compact batch outputs. Confirm the monitor is scheduled;
   these helpers alone do not schedule it. For a refill alert after three minutes, reconcile completions
   even if siblings are busy. At 10/20/40 minutes without a parent message or lane evidence, check the
   actual process, logs and diff once per threshold. SLOW measures time since work evidence, not message
   volume, a heartbeat, log churn or a pending CI refresh. A fresh artifact is a hint: compare the actual
   revision, check outcome and open acceptance items before concluding the lane advanced.
   At LONG (30/60/120 minutes elapsed), compare completed
   acceptance items against the start and checkpoint or change strategy if none advanced. Steer a stuck owner once; never duplicate a writer,
   resume an unchanged hold, or infer consent from elapsed time. Suppress repeat alerts until progress.
5. **Wait.** End the turn with `⏳ <running> lanes running, <queued> queued · each reports here · resumes on its
   own`. A lane's result starts the next turn.

**A lane's result.** Use lean dispatch above for interim results. For a final report not already delivered,
run `lanes <batch dir> --compact --read-only --report <n>`: counts, the changed lane, and the lane's report
(its run's `report.md`). Post that report, else the lane's final reply as Hermes returned it, under
`Lane <n> · <issue>`. A lane `taken over in its chat` is the user's: never start it again. Then act on each
recorded refill verdict in the same reply: `START <n>` and `RESUME <n>` start that lane as in Start (a resumed lane finds its
run and goes on where it was: the turn limit, the time limit, a crash); `RESUME <n> after <s>` (a lane that
stopped within minutes) starts `sleep <s>` in the background with a completion notification, whose
notification runs `lanes` again; `WAIT` ends the turn on the wait line. Refresh lean status before
acting when the result is not the newest thing in the chat. `DONE` writes the summary.

**Reconcile before retrying.** Read the affected lane's last reply, checkpoint and inbox, not just the count.

- **HELD** means leave it out of dispatch, not a question. Honor the reason until explicitly released.
- **Pending user input:** after filling eligible slots, ask new choices now via clarify (up to five together,
  recommendation first). Write only submitted answers to the matching `inbox.md`. Use native tool approval
  for protected actions. Keep unrelated lanes running; do not wait for the batch to drain.
- **No reply** is not a user question. `ASK lane …: no reply` flags a possible phantom start,
  not permission to restart. After startup grace, the dispatcher or operator must confirm no owner was ever
  admitted: check delegate goals for the exact lane path, including pending and finished delegates, and rule
  out any session, run, chat, report, real question or hold. Missing visibility is not proof. Only then append
  the verified admission failure and corrected launch condition to `inbox.md` as dispatcher evidence. Read it
  back, refresh read-only status and recheck owners before one eligible dispatch. Verify admission afterward.
  Never reset markers, touch the inbox to force a retry, or repeat this recovery on unchanged evidence.
- **Genuine stall:** preserve the retry limit (one extra try without progress). Diagnose the checkpoint;
  append a verified fix or new input, not a generic resume. Steer a live owner in place. For an ended
  owner, first rule out a replacement, continued delegate, user takeover or still-running role. If eligible,
  record one resume and hand off the lane path, last verified revision, changed evidence and next unmet
  check. Verify admission before waiting. Never hand off a refused action or bypass an approval or hold.
  Escalate only a decision the user must make.

**Depends on.** A lane that cannot finish until another lane of the batch delivers (it needs that lane's
code, schema or job) does the independent part, then writes that issue's number to `<lane dir>/waits-on` and
ends. `lanes` shows it `waiting on #<n> (lane <m>)`, starts lane `<m>` first, within `--at-once`, and resumes
the waiting lane once `<m>` reports. Never resume a lane only to hear the same dependency again.

**"Complete all of it."** When the user tells this chat to finish, complete or work on all of the remaining
lanes, every lane goes on until it is merged (when merging is authorized) or blocked on something only the user
can give. The speed budget and review caps then remove repeated rounds, never a first review, QA or merge. Two
of the user's instructions that conflict (a required restructuring against "no large refactors"), and a goal
that needs what a rule or limit stops, are one permission question with the lane's recommendation (`spec.md`,
Permission), asked once with the clarify tool while the other lanes keep going.

In single-card batches, the parent updates the one tracking card when dispatching lanes and when it reconciles
their progress or results, using these saved lane states. Do not interrupt a lane or create a role card just to
post a progress update. Only the parent closes the tracking card.

**A message from the user.** Steering for one lane (it names its issue or number) is appended to that lane's
`inbox.md` (`printf '%s\n' '<the message>' >> <file>`, never a rewrite of a file this chat has not read), for
every lane to every `inbox.md` and to the queued lanes' `brief.md`; add it to the batch's `now.md` too. The
user's answer goes to its `inbox.md` the same way. A fresh explicit user resume supersedes an older pause
only for the named scope; it never overrides a provider refusal, missing approval or another owner's claim.
**Monitor.** Use read-only status for progress and before each reply. A lane marked `⚠️ looping` gets,
once, a line in its `inbox.md`: `Looping: change the strategy now
(recovery.md, Looping), commit and push what is verified, and tell me the new strategy and its time.`, and one line
to the user: `⚠️ Lane <n> is looping (<plans> plans, <builds> builds, <minutes> min): told it to change the
strategy`. The user taking a lane over (to continue or
restart its run in a chat of their own): stop the lane (`delegate_task` with action `list` for its id, then
action `stop`) and any role step it left running (`pkill -f <its run dir>/logs/`); the chat that registers its
run takes the lane over. Then end the turn on the wait line.

**Continue** (or a restart): `active <batch dir>`, recover the tracking card in board mode, then use lean
dispatch above. Never infer a worker stopped from a missing result; reconcile owners before any refill.

**Summary.** When `lanes` prints `DONE`: one status line for the batch, `✅ Done: <n> deliveries` or
`⚠️ Done except: <what is left, per lane>`, then one line per lane, `<n> <issue> · <its status line> · <its pull
`<n> <issue> · <its status line> · <its pull request or branch>`. Reconcile the tracking card in board mode
(`kanban.md`, Tracking card), then `active <batch dir> --done`. The lanes' own reports are already in the chat.

## Persistent recovery controller

For deployments with a configured local supervisor run `python bin/cpipe_events.py OWNER JOB --after MESSAGE_ID --run BATCH` under the service manager. Repeat `--run` for additional batch directories and optionally `--report-run PATH` for trusted report directories. Use the registration cursor, not the latest message at restart. Use one controller per owner and one existing review job; no chat injection. It reads only the specified family, stores IDs and classes, and requests review on incidents, not ordinary traffic. Holds and ended owners suspend dispatch except that transport orphan reaping preserves external incident review, not permission to restart a chat. The job must check current ownership, actual gates and user instructions, including stop requests, before repairs. Inspect `triage(db,q,owner)` and confirm real outcomes before `ack(q,owner,last_processed_id)`; wake success is not resolution. Report verification never closes a run. Unacknowledged incidents retry after three minutes. Keep the metadata watchdog as a fallback for silent workers.
On transport orphaning, the controller previews eligible actions once per minute and requests one
reconciliation per changed eligible set, even without an incident message. A failed wake is not progress.
For a handoff, start `python bin/session_watch.py ORIGINAL RECOVERY --after MESSAGE_ID --job JOB` (omit the job option if there is no scheduled supervisor) in the recovery chat as a bounded background job with a 60-second heartbeat and completion notification; renew while work remains. Do not use watch patterns for recurring signals: they shut off after repeated hits. Use the cursor before the first recovery delegation. It checks both session trees every second, records only message IDs, session IDs and classifications, and signals worker silence, exit and lost ownership. The per-pair journal survives restarts. A signal is not a repair: inspect the exact failure, confirm ownership and verify the outcome before closing.

## In a lane

A lane follows `lane.md`, not this file.
