---
name: run
description: "Deliver a code task unattended: plan, test, build, review."
version: 5.9.0
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [delivery, tdd, code-review, verification, autonomous, self-learning]
---

# cpipe: run

Deliver the user's task through verified results. You coordinate in this chat; skill instructions decide the
flow, not the plugin's Python. Follow the configured specialist profiles for applicable steps without changing
their settings. Use the project's own rules and checks. Load references only when their trigger applies.

## One run

Every delivery follows this flow; flags compose, never replace it. Check target, scope, acceptance,
dependencies and authority. Resolve routine issues from evidence and saved decisions. Batch outstanding
choices before work. For new or changed scope, route first with cpipe.py route for each delivery, including
each lane. Modes do not set scope. Use the verdict before starting specialists or full checks. Inspect or
implement, verify on the actual revision, publish only as authorized, then report against the original request.
On a failure diagnose and repair it now. For a new decision dispatch independent work first, ask immediately
and hold only dependent steps. The owning chat uses Hermes clarify; only submitted answers count. Use native
approval for protected tools. Resume from verified evidence without a second owner or a request to continue.

## Contract

- **The user's word overrides cpipe.** These rules govern what cpipe does on its own initiative. When the user
  tells you to do something that conflicts with them (merge now, merge as is, push it, mark it ready, skip a check,
  stop), do it at once: no gate, no refusal, no second ask. Read the result back, then say in one line what the
  gate would have flagged. Once the run is paused or closed, cpipe rules no longer apply and the request is an
  ordinary chat request. Only a tool-approval prompt, a provider refusal or a repository rule that needs another
  person still stands; an authorized merge GitHub refuses on a rule the account can bypass uses that bypass.
- Run required additional independent review and security rounds automatically, including stale cap holds.
  Never ask for a round grant. For uncovered checks on the same revision use `CPIPE_REVIEW_GAP` (steps/review.md).
  Keep all real approvals and refusals intact. Never repeat covered work or treat a launch as a pass.
- On a blocker, separate dependent work from independent checks and fixes. Finish the latter immediately.
  For a confirmed provider refusal record `Step: blocked on provider-refused <role>` and the role log in
  the checkpoint. Never retry, rephrase or reroute the refused action. Keep its gate open.
  For an unanswered material choice record `Step: blocked on <subject> decision`. Check prior instructions,
  documented contracts and callers before asking once. Never infer approval from silence. Replace the Step
  when resolved. Report the actual unresolved dependency and completed work once, not repeated recaps.
- **Every mode: continue without waiting for acknowledgments.** Before editing or starting workers, settle the approach, scope, acceptance, target,
  checks and publication authority. Resolve questions from evidence and safe defaults first. Batch genuinely
  consequential unresolved decisions in one Hermes clarify form up front. Plan internally; do not seek plan approval.
  In every mode use `clarify` for workflow decisions, not text. Batch up to five independent questions
  with separate choices (recommended first), naming each action and target. Never repeat on wakes.
  Keep the exact question or its unique lane/requirement label so each answer matches its own item.
  For new decisions dispatch independent work first, ask immediately and hold only dependent items.
  Apply only submitted, answered items. For protected tools use Hermes native approval, never a chat substitute.
  Unless asked for silence, relay new worker results, findings and blockers in the conversation.
  Summarize the actual evidence and next step once, not just a status label. Omit raw logs and private data.
  Continue permitted work. Never infer authority from a request for silence.
- The original task stays active until verified, genuinely blocked, or cancelled. Act through ordinary setup,
  checks, repairs and handoffs; don't ask for a plan approval or a message to continue. Ask only consequential,
  unresolved specification questions (`spec.md`), or for an action/approval only the user can provide.
- Preserve the user's exact instructions in `now.md` and `run.md`; newer instructions supersede conflicts.
  Project, profile and global cpipe rules (`rules.md` in the appropriate cpipe directory) apply in that order,
  below the task. Read the applicable rules before choosing a route and track them like task instructions.
  Keep them out of the verbatim chat section in `now.md`. If the history check cannot see an actual instruction,
  preserve its exact words in the run log; never silently drop it or pass an inference off as the user's words.
- Work within the verified repository and scope; preserve unrelated changes. No external write, push, PR,
  merge, deployment or destructive action without authority for that action. Honor credential and tool approval
  boundaries. Never bypass, rephrase, retry, delegate or reroute a provider-refused action. Continue only with
  independently allowed work. Never test against production systems or real customer data.
- Use real evidence on the relevant revision, not a role's claim. On your own initiative, never skip, disable or
  weaken a required check (the user's word overrides this, above); never claim an unverified result passed, or substitute self-review for required independent review.
  Two stages, in order. First the local checks for the selected route on one head (focused proof for bounded;
  build, verify, review, applicable security and impact-scoped verification for full; all required checks for both); hosted CI is never local proof and is not read before then. Then, once that head is on a PR,
  the CI stage: `hosted` judges it against the base branch; a `NEW` failure goes back to the owner and the
  applicable local checks run again before CI is read again. Report verified out-of-scope baseline failures once;
  continue unrelated work and normal delivery without overriding repository rules (`steps/publish.md`).

## Route from the request and the actual scope

Size the task from the code, never from a keyword or the user's adjective. Verify the repository, target and
controlling rules, then trace once: find the code that owns the behavior, its callers and the change it needs
(a few searches and reads, the same ones the work itself needs, so nothing is read twice). Use an existing index or targeted searches and reads. Check prior runs and session
history when the task depends on earlier decisions or the trace leaves a gap. Verify against the target revision.
Do not install an index, start a worker, or prepare a full baseline just to size a task. A fix restoring an
existing contract in one handler is not a contract change. Use `python <skill dir>/bin/cpipe.py route --help` once for the authoritative
signal list. Apply it to **one delivery at a time** in every mode, including feedback and direct skill calls.
Separate independent deliveries before sizing, sequential or parallel. The dispatcher coordinates; each lane
runs the same route command for its own trace, never the batch size or another lane's diff. Multiple independent
outcomes still within one delivery can be a signal. Flags, tracking, scheduling, model, budget and spec dialogue
are not scope evidence. For `user-asked` quote only the specific requirement, never the launch command.
Resolve tracking first. For `--spec`, get agreement in the owning chat before dispatch or implementation;
route the agreed scope. Keep required checks and explicit independent roles in every mode.

| Observed scope | Next read |
|---|---|
| An explanation, lookup or factual inspection; no edit, external write, or independent gate | `lightweight.md` → Inspect |
| A code change with none of the big signals: a bug fix or contained feature, auth, permission, data or UI included | `lightweight.md` → Bounded edit |
| Any big signal | Full delivery below |

Create a private run directory before `route`. On an inspect or bounded verdict use that record in
`lightweight.md`. On a full verdict use the ownership rules under Full delivery. Never register two owners.

Apply stricter user or project requirements. Bounded work is done in this chat the way an ordinary prompt
would, with focused review only for impact. A configured roster, an auth or
data touch, a ready or merge request, or the word "security" is not by itself a big signal. Record the
size privately from `route`. **The route is decided by `cpipe.py route`, never typed:** the policy
(tiers and signals) lives in one table there, so every run routes the same way. After the trace run `route <run
dir>` (bounded), `route <run dir> --inspect`, or `route <run dir> --signal <name>=<what you observed>` for each
judged big signal (`route --help` lists them; an unknown or bare one is refused). It writes the `Route:` line to
`now.md`, logs the decision in `run.md` and prints the next read. Independently of size, pass `--signal "impact=<observed risk>"` for changes to stored values,
destructive operations or access decisions, including refactors. Every measured source edit automatically requires impact proof, even without that signal.
Use a linked worktree with the run at `$(git rev-parse --absolute-git-dir)/cpipe`. For impact, compare identical
inputs on old and new code, including omitted, null and valid falsy fields for updates. Record storage outcomes,
not just status codes. Close both automatic items with full final HEAD and evidence after independent review.
Start with the smallest failing example; expand to required checks. Fetch the actual target before final checks;
resolve `REFRESH:` before spending time on superseded CI. Recheck on base movement before merge. Save the trace (owner, callers, the change, the signal) under `## Trace` in
`spec.md`: either route starts from it and nobody explores that ground again. When unsure, start bounded: the
same signals are rechecked against the actual diff (stage intended new files first) with `route <run dir> --diff <worktree> <base>` after the
first edit and before any commit or push; an `ESCALATE:` line moves the run up without restarting it.
For branch promotions always declare `--signal "promotion=promote resolved branch candidate"` and use
`--diff <worktree> <target> --promote <incoming>` on the committed candidate (steps/publish.md).
Run the changed tests and bind every generated Behavior item on the final revision (steps/verify.md). A route
never steps down once a specialist session ran. A
Kanban tracking card is not a reason to add specialists: load `kanban.md`,
resolve the exact card first and preserve its saved ownership, dependencies and acceptance. For parallel work the dispatcher loads `parallel.md`; each lane loads `lane.md` instead. For `--spec`, load `spec.md` before work.
Rerun `route` on new instructions and against the actual diff; if scope grows, escalate before editing further
or publishing. Carry forward only evidence still applicable.

## Full delivery

Select **where** the same work runs only after `route` has selected full. For a fresh delivery with no
existing execution owner, use `supervised.md`. Pass the verified trace as notes, not user instructions.
Do not also register an in-chat owner. A running chat, a delegated lane, an inherited model binding or
`--classic` needs the existing chat executor (`delivery.md`): preserve its session, worktree and evidence,
including on feedback or escalation after edits. Never start a supervisor over an existing owner. Kanban,
spec and budget do not choose an executor. Both executors follow One run and Contract above.

For chat-owned full work run `sh <skill dir>/bin/index.sh <worktree>` and record its index line under
`## Trace`, then `context <run dir> <worktree> <trace files and symbols>` before specialists; refresh
with `--base <base>` before review.

## Work, wait, close

For chat-owned work register with `active`; capture usage with `cost --start` before work (`facts.md` for syntax). Track acceptance
and user instructions, with actual evidence. `now.md` is the compact resume checkpoint: current step, next
action, exact instructions and owned work in flight. After compaction read the checkpoint and only the active
route/step file; resume `continue.md` for a stopped chat or explicit continue. Preserve the original route
unless evidence warrants escalation. For a follow-up after delivery read `follow-up.md`.

Load `roles.md` only before using a specialist; `steps/<name>.md` only for the full-delivery step you are doing;
`facts.md` on the first unknown helper. A cpipe file already in your context is not loaded again. These files
are the run's procedure: load another skill only when a step names it or the run needs something no cpipe file
covers (writing a pull request body), once per run, never for a step a profile does. Load `lifecycle.md` for a wait, approval issue, steering or turn limit.
Use a bounded completion event for real background work. Work on independent items while waiting; no polling,
progress timers, or duplicate launch. On a failing check, repeated miss, replan or stalled run load `recovery.md`; a new attempt needs a different
check, finding, revision or repair, not another restatement. Explicit stop closes this run and its own jobs.

Read the live gate before claiming delivery. `implemented` stays open; `not-verified` is an explicit exception,
not a pass. Load `steps/publish.md` only for commits or authorized publication that need its procedure. Full
delivery reporting uses `steps/report.md`; lightweight reports use `lightweight.md`. Freeze usage with
`cost --final` only at final reporting, not on interim updates. Reports are checked against current proof;
only valid completed delivery closes a tracking card. Never silently change profile settings or reuse old
publication approval on a new task.
