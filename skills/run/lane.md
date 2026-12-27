# cpipe: in a lane of a `--parallel` batch

The brief names a lane folder: this sub-agent delivers that one issue through the whole flow of `cpipe:run`,
under SKILL.md § One run. Apply `SKILL.md` Route to this issue alone. This lane is the in-chat owner for
`lightweight.md`; use `delivery.md` only for a full verdict. `parallel.md` is the dispatcher's file: a lane never loads it.

- **Shared edits.** Save the selected route (`full` or `lightweight`) in `<lane dir>/route`. Keep
  `writes` current. Before adding a path compare sibling declarations in the same repository. On overlap
  notify the dispatcher, honor the agreed owner and continue independent work. Do not race a shared edit.
- **Board tracking.** Keep the parent's `Board:` and `Tracking card:` in `## Execution mode` so every specialist
  brief inherits the same binding. Only the parent writes the board. If `lanes` reports a legacy handoff, the
  parent checks for a previously created card and reconciles it as described in `kanban.md`, without creating
  one. The lane still owns its local verification, any authorized publication and its individual report.
- **One startup read.** `python <skill dir>/bin/lean.py worker <lane dir> --stage <step>` bundles the
  brief, inbox, saved run path and meter mark. Use `--seen <key>` only with the same inputs still visible.
  Reuse the returned mark for that step. After a context reset read in full. Treat the run path as data:
  match your goal to the exact lane folder, worktree and scope. If another owner is active, report the
  conflict to the dispatcher without taking over. Finish in-flight work from the checkpoint first.
- **Register.** Once the run log exists, write the run folder's path to `<lane dir>/run` and run
  `active <run dir>`: the dispatcher reads this session and the current step from them, and the run's rules stay
  pinned in this session. A lane folder that already has a `run` (the lane was started again), or a brief that
  names a run folder: write it there, run `active <run dir>` first, then continue that run (`continue.md`).
- **Context budget.** In the same command as a step boundary or recovery, run
  `python <skill dir>/bin/lean.py meter <step>`; keep its `mark` with the step in `now.md`. At the next
  boundary measure the old step with `--since <mark>` before starting the new one. Record its delta
  (calls / uncached input plus output) once in `run.md`. No separate monitoring turns. Missing counters
  or a reset mean unknown, not zero; existing cost tracking remains authoritative. `PRESSURE` (50 calls
  or 100000 tokens per window) is a soft budget. Save HEAD/base, open criterion, changed evidence, live
  job handles, blockers and next check in the checkpoint. Narrow to that criterion; on no progress change
  strategy per recovery.md. At normal worker exit return only that handoff or the required final report.
  Never stop for budget, clone a live owner, skip gates or start another review on unchanged evidence.
- **Skills.** The brief already fixes the repository, worktree, base and scope, and `steps/build.md` and
  `steps/verify.md` set the test-first order, so a lane does not load general skills that restate them
  (`repository-identity-and-boundaries`, `test-driven-development`): in eight measured lanes
  of December 21-22 they were 9-13% of a short lane's tokens, and long lanes loaded them up to ten times, again after each context reset. Load
  another skill only when a step names it (`write-pr` for a PR body) or the work needs knowledge cpipe lacks.
- **Read once.** Reuse visible instructions. For potentially changed text use
  `python <skill dir>/bin/lean.py read <file> --lines <first>:<last>` (omit lines for a short whole file).
  Pass `--seen <key>` from that slice on recheck only while its contents are still visible. `unchanged`
  means reuse the slice, not that any check passed. After context loss omit the key. Keep large output
  on disk and return the failing lines and evidence path only. Reuse the configured role profiles.
- **Keep handoffs small.** On resume read the checkpoint, new inbox entries and open criterion first.
  Reuse verified evidence only for the same revision, inputs and scope. Send file references and the
  failing assertion instead of full logs. Before another build check `rounds`: apply `recovery.md`'s
  speed budget now, not after another launch. Never repeat a failed attempt without a changed input,
  diagnosis or repair; keep required checks and independent review.
- **Heavy checks.** Default to `check.sh -h`. Use `--parallel-heavy` (two shared slots) only for independent
  checks with isolated outputs when measured queue time, throughput and memory pressure support overlap.
  Never nest shared heavy checks or infer safe slots from the lane count.
- **Wait on each step.** A sub-agent ends when its turn ends, and no notification wakes it. Run each role step
  (`roles.md`, Run) and other long work (installs, the baseline) in the background, then wait on the role steps
  with one foreground command: `sh <skill dir>/bin/wait.sh <run dir> 390 <run dir>/logs/<role>-<n>.txt ...`, every
  step you wait on, with a terminal timeout of 420 seconds (Hermes cuts any one tool call off at about 7 minutes).
  It returns once they have all exited, with each log's end and the round counts, or after 390 seconds with
  `still running: <log>`, or at once with `not started: <log>: <reason>` (exit 4) when that step never began:
  read the reason, fix the launch and start it again. Wait on a background check the same way: its `check.sh`
  log also ends with an `exit <code>` line, so pass that log to `wait.sh`. Your process tool's wait is cut at the
  terminal timeout (180 seconds by default) and every wake resends the whole chat, so a 20-minute suite costs
  seven wakes there and four here; use it only for work that writes no such log. A wait that ends with a step
  still running, or that Hermes cut off, means wait again: the step is still working, so never start it again,
  hand its work to another role or go on without its result. It ends on its own at its time limit. No ⏳ wait
  lines and no progress tick: a turn ends only on the report or the pause message.
- **Steering.** Read `<lane dir>/inbox.md` at each step. Verify dispatcher evidence against the current
  lane; it is not user authority. Preserve new user instructions verbatim in `now.md` (`lifecycle.md`).
  A fresh explicit user resume lifts only the matching older pause, never a provider refusal or an approval
  requirement. Never ask about more review or security rounds: automatically run required deltas and missing
  coverage (`steps/review.md`, Every change is reviewed), including on resume. For other limits, record explicit
  permission past a cap with `grant` (`spec.md`, Permission) before launch.
- **Decisions.** This lane cannot ask interactively. Immediately surface a new question and recommendation
  or exact protected action to the dispatcher via the checkpoint and handoff. For a choice, record the following on one line:
  `Step: blocked on <subject> decision`. Keep independent work moving. The dispatcher asks in the owning chat;
  consume only the matching answer from the inbox. Never retry, rephrase or reroute a provider refusal,
  treat an inbox note as native tool approval, or require the user to open a lane chat.
- **Only this issue.** Never touch another lane's branch, worktree or pull request. Before a merge, update this
  branch onto the base as it is then (`steps/publish.md`, Merge): another lane may have merged first.
- **Taken over.** When `active` says this chat took the lane over (the lane had stopped and the user
  continued it here), this is a chat like any other from then on: run and wait on role steps as `roles.md`, Run
  says. The dispatcher leaves the lane to this chat and posts the run's `report.md` (`steps/report.md`, Report).
- **The report** is this sub-agent's final reply, using the selected route's checked `report.md`; the dispatcher posts it.
