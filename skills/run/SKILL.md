---
name: run
description: "Deliver a code task unattended: plan, test, build, review."
version: 5.2.0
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
  Two stages, in order. First the whole local pipeline (build, verify, review, security when triggered, the full
  suite) on one head; hosted CI is never local proof and is not read before then. Then, once that head is on a PR,
  the CI stage: `hosted` judges it against the base branch; a `NEW` failure goes back to the builder and the whole
  local pipeline runs again before CI is read again. Report verified out-of-scope baseline failures once;
  continue unrelated work and normal delivery without overriding repository rules (`steps/publish.md`).

## Route from the request and the actual scope

Size the task from the code, never from a keyword or the user's adjective. Verify the repository, target and
controlling rules, then trace once: find the code that owns the behavior, its callers and the change it needs
(a few searches and reads, the same ones the work itself needs, so nothing is read twice). **Trace through the
code index, never by walking the tree.** First run `sh <skill dir>/bin/index.sh <checkout>` (the checkout you
trace in, and again on the run's worktree once it exists): it installs and sets up the index when missing,
never stops the run, and prints one `index:` line, which goes first under `## Trace`. Query it
(`codegraph explore "<behavior>"`, `callers`, `impact <symbol>`, each with `-p <checkout>`) and read only the
lines it names; only when the line says `none` do searches stand in. Also reuse what is already known, in the
same batch: earlier runs' traces (`grep -A8 '^## Trace' <git common dir>/worktrees/*/cpipe/spec.md`) and one
`session_search` for the repository and area (past root causes, decisions, the user's corrections). Put what
still holds under `## Trace` with its source, so the roles get it too, and confirm it against today's code
before relying on it. On a full route, then run `context <run dir> <worktree> <the trace's files and symbols>`:
it writes the run's shared code map (`context.md`, symbols and line numbers from the index), every brief names
it, and `step.sh` starts no specialist without it. Rerun it with `--base <base>` before review so the changed
files are mapped. The task is **big** when any of these is observed:

- several independent issues or outcomes, each needing its own proof;
- a requirement the request, code and product leave open, which changes what gets built;
- new behavior across layers (an endpoint, its data and its screen), or a new or changed shared contract: API
  shape, schema or migration, shared component, style tokens, or a function other callers rely on as it is;
- a root cause still unknown after the trace, so the blast radius is unknown;
- a new screen or user flow that needs design;
- an expected diff one focused set of tests cannot prove (as a guide: beyond ~8 source files or ~300 lines);
- a release, or the user asking for a spec, parallel lanes, a Kanban card, independent review or a named bot.

| Observed scope | Next read |
|---|---|
| An explanation, lookup or factual inspection; no edit, external write, or independent gate | `lightweight.md` → Inspect |
| A code change with none of the big signals: a bug fix or contained feature, auth, permission, data or UI included | `lightweight.md` → Bounded edit |
| Any big signal | `delivery.md` → Full delivery (plan, build, QA, review and the other applicable roles) |

Apply stricter user or project requirements. Bounded work is done in this chat the way an ordinary prompt
would, without specialist sessions, so it costs about what that prompt costs. A configured roster, an auth or
data touch, a ready or merge request, or the word "security" is not by itself a big signal. Tell the user the
size in one line from what `route` prints. **The route is decided by `cpipe.py route`, never typed:** the policy
(tiers and signals) lives in one table there, so every run routes the same way. After the trace run `route <run
dir>` (bounded), `route <run dir> --inspect`, or `route <run dir> --signal <name>=<what you observed>` for each
judged big signal (`route --help` lists them; an unknown or bare one is refused). It writes the `Route:` line to
`now.md`, logs the decision in `run.md` and prints the next read. Without a big signal `step.sh` starts no
specialist session. Save the trace (owner, callers, the change, the signal) under `## Trace` in
`spec.md`: either route starts from it and nobody explores that ground again. When unsure, start bounded: the
same signals are rechecked against the actual diff with `route <run dir> --diff <worktree> <base>` after the
first edit and before any commit or push; an `ESCALATE:` line moves the run up without restarting it. A route
never steps down once a specialist session ran. A
Kanban tracking card is not a reason to add specialists: load `kanban.md`,
resolve the exact card first and preserve its saved ownership, dependencies and acceptance. On `--parallel`,
load `parallel.md` too (a lane, whose brief names a lane folder, loads `lane.md` instead); separate issues retain separate deliveries. For `--spec`, load `spec.md` before work.
Rerun `route` on new instructions and against the actual diff; if scope grows, escalate before editing further
or publishing. Carry forward only evidence still applicable.

## Work, wait, close

Register with `active`; capture usage with `cost --start` before work (`facts.md` for syntax). Track acceptance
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
