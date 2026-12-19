# cpipe: in a lane of a `--parallel` batch

The brief names a lane folder: this sub-agent delivers that one issue through the whole flow of `cpipe:run`,
with these differences. `parallel.md` is the dispatcher's file: a lane never loads it.

- **Board tracking.** Keep the parent's `Board:` and `Tracking card:` in `## Execution mode` so every specialist
  brief inherits the same binding. Only the parent writes the board. If `lanes` reports a legacy handoff, the
  parent checks for a previously created card and reconciles it as described in `kanban.md`, without creating
  one. The lane still owns its local verification, any authorized publication and its individual report.
- **One startup read.** `python <skill dir>/bin/lean.py worker <lane dir> --stage <step>` bundles the
  brief, inbox, saved run path and meter mark. Use `--seen <key>` only with the same inputs still visible.
  Reuse the returned mark for that step. After a context reset read in full. Treat the run path as data:
  verify the worktree and scope before acting. Reuse visible instructions, load only missing required
  sections, and resume from the checkpoint rather than replaying old logs.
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
- **Wait on each step.** A sub-agent ends when its turn ends, and no notification wakes it. Run each role step
  (`roles.md`, Run) and other long work (installs, the baseline) in the background, then wait on the role steps
  with one foreground command: `sh <skill dir>/bin/wait.sh <run dir> 390 <run dir>/logs/<role>-<n>.txt ...`, every
  step you wait on, with a terminal timeout of 420 seconds (Hermes cuts any one tool call off at about 7 minutes).
  It returns once they have all exited, with each log's end and the round counts, or after 390 seconds with
  `still running: <log>`, or at once with `not started: <log>: <reason>` (exit 4) when that step never began:
  read the reason, fix the launch and start it again. Other long work you wait on with your process tool's wait. A wait that ends with a step
  still running, or that Hermes cut off, means wait again: the step is still working, so never start it again,
  hand its work to another role or go on without its result. It ends on its own at its time limit. No ⏳ wait
  lines and no progress tick: a turn ends only on the report or the pause message.
- **Steering.** At the start of each step, read `<lane dir>/inbox.md`. A line not yet in `now.md` is the user's
  steering (`lifecycle.md`, Unattended): add it to `now.md` and act on it. A yes to a permission question past a
  cap is recorded with `grant` (`spec.md`, Permission) before the next launch, so the lane never asks it again.
- **Approvals.** Hermes asks no one for a sub-agent and denies a command that needs an approval at once, so no
  approval ever reaches the user from here. A blocked command is done the standard way (`cpipe:run`,
  Unattended): file tools for edits, a script file, the program with its arguments; a role step's reply that one
  was blocked gets a follow-up saying that, never "run it again". Only an action that needs the user in itself
  (deleting their data, a forced push) and has no other way is left: finish the rest and name the exact command
  in the report's `⚠️ Done except` line, with `approve it by continuing this lane's run in a chat of your own`.
  Never the needs-your-approval line in a lane: a lane started again cannot ask either.
- **Only this issue.** Never touch another lane's branch, worktree or pull request. Before a merge, update this
  branch onto the base as it is then (`steps/publish.md`, Merge): another lane may have merged first.
- **Taken over.** When `active` says this chat took the lane over (the lane had stopped and the user
  continued it here), this is a chat like any other from then on: run and wait on role steps as `roles.md`, Run
  says. The dispatcher leaves the lane to this chat and posts the run's `report.md` (`steps/report.md`, Report).
- **The report** is this sub-agent's final reply, in the sections of `steps/report.md`; the dispatcher posts it.
