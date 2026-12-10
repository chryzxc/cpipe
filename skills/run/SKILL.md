---
name: run
description: "Deliver a code task unattended: plan, test, build, review."
version: 4.66.1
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
- Use real evidence on the relevant revision, not a role's claim. Never skip, disable or weaken a required
  check, claim an unverified result passed, or substitute self-review for required independent review.
  Hosted CI is advisory unless explicitly required; remote merge protections still apply.

## Route from the request and the actual scope

Inspect only enough to verify the repository, target, controlling rules and scope. Choose without a keyword:

| Observed scope | Next read |
|---|---|
| An explanation, lookup or factual inspection; no edit, external write, or independent gate | `lightweight.md` → Inspect |
| One issue this chat can finish and prove with focused checks: a bug fix or contained feature, auth, permission, data or UI included | `lightweight.md` → Bounded edit |
| Several issues, unresolved requirements, a large cross-cutting change (a new shared contract, a schema migration, many modules), or an explicit request for a spec, parallel lanes, a Kanban card, independent review or a named bot | `delivery.md` → Full delivery |

Apply stricter user or project requirements. Bounded is the default for code work: this chat does it the way
an ordinary prompt would, without specialist sessions, so it costs about what that prompt costs. A configured
roster, an auth or data touch, a ready or merge request, or the word "security" is not by itself a reason for
full delivery; a release is. When routing is uncertain, start bounded and escalate on evidence. A single
Kanban tracking card is not a reason to add specialists: load `kanban.md`,
resolve the exact card first and preserve its saved ownership, dependencies and acceptance. On `--parallel`,
load `parallel.md` too; separate issues retain separate deliveries. For `--spec`, load `spec.md` before work.
Record the route and why in `now.md` and `run.md`. Recheck it on new instructions and against the actual diff;
if scope grows, escalate before editing further or publishing. Carry forward only evidence still applicable.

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
progress timers, or duplicate launch. On failure or rework load `recovery.md`; a new attempt needs a different
check, finding, revision or repair, not another restatement. Explicit stop closes this run and its own jobs.

Read the live gate before claiming delivery. `implemented` stays open; `not-verified` is an explicit exception,
not a pass. Load `steps/publish.md` only for commits or authorized publication that need its procedure. Full
delivery reporting uses `steps/report.md`; lightweight reports use `lightweight.md`. Freeze usage with
`cost --final` only at final reporting, not on interim updates. Reports are checked against current proof;
only valid completed delivery closes a tracking card. Never silently change profile settings or reuse old
publication approval on a new task.
