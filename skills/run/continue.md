# cpipe: continue and restart

Re-enter SKILL.md § One run on continue, restart or recovery. Keep the recorded owner, flags, tracker and decisions.
For a supervised owner reconcile `run.json` via `supervised.md`; do not also register a chat run. The wait line is in
`lifecycle.md`, the facts commands in `facts.md` and the run log in `delivery.md`, Run log. Read the saved route in `now.md`; use `lightweight.md` or `delivery.md` only as needed. A resume does not
open a new usage window.

## Continue

A direct request to continue or finish calls for execution, not another explanation of the previous result.
Use the current gate to choose the next permitted action; preserve evidence for work already done. A provider
refusal is not an invitation to switch models or routes for the refused action. Finish independent permitted
items first, then identify any remaining blocked criterion precisely. When only a provider-refused action and
its dependent steps remain, keep a separate `Blocker: provider-refused` field under `## Current`
in `now.md`, even when updating the handoff prose, with a `Refusal evidence: <role log>` line naming the log that shows
the provider's own refusal. A worker reporting that "the guard refused" a command, an approval prompt or any `BLOCKED:` host
message is not that evidence: cpipe rejects such a blocker and the run goes on. Look for independently permitted outcomes (for example, verify unaffected behavior locally or prepare a handoff from already collected evidence). Do not treat provider enrollment as necessary for those outcomes. Reconcile outstanding checklist IDs against their evidence: finish independent work, record the dependency for each blocked item, then report the blocker once. Do not schedule another attempt at the refused action. New independent work or new admissible
evidence can replace this current checkpoint; the pause itself never satisfies a checklist item. Never close it on a recap.

When the user says "continue" (or `--continue`), a notification arrives mid-run, or the chat restarted mid-run: read `now.md`, run
`active <run dir>`, `track <run dir> open` and `gate <run dir>` (Facts), read the run log only where they point, check `git status` and the last
check results in the worktree, and pick up at the first unfinished step. Do not redo finished steps. A run started
before these files existed is brought up to them first: `now.md` gets its `## Instructions` section with the user's
instructions word for word, `track.json` the Done when of each step left and every instruction, and `results/` the
base and delivery results of each check, so the gate decides from facts. Sometimes a report left an instruction
unmet, and then the user says "continue" or repeats the instruction. That is the same task: do what is unmet, never
only report again that it is not done. A "continue" after an approval this chat asked, refused or timed out, is
the user's answer to it: run that command again here, so the approval asks again, and go on from there; never
hand it to a role step, which cannot ask. A restart ends this chat's
turn, but not the profiles and checks it started: before starting one again, check its process (the pid in `now.md`)
and its log or reply file, and wait for it or use its result. A "continue" while what the run waits on still runs:
do any step that does not need its result, else end the turn with the wait line (`lifecycle.md`, Waiting ends the turn) and ` · <m> min in` after the
step; never read its partial output or start it again. With several deliveries, finish the unfinished one first,
then start the next one its run log names.

For a Kanban run or batch, load `kanban.md` and recover the board, tracking key and exact card before any
board action. Resume existing specialist sessions. Read back pending progress or completion before writing it
again. Reconcile old role cards as previously started evidence, not as permission to launch more.

**Restart.** `--restart [<step>]` redoes the run from that step (Explore when none is named), on the
roles this run sets and with new role sessions, whoever did it before. Before a restart at Explore through Build,
save the worktree's changes from the base as `<run dir>/restart-<n>.patch`, then put the worktree back on the base
(reset, and remove the files the run added). Mark that step and every later one unfinished in `now.md` and
`track.json`, write `Restart: from <step> · <the user's reason>` in the run log, and go on from that step. The
steps before it keep their results; a restart at Verify or later keeps the code.
