# cpipe: lightweight work

Use only after the bootstrap establishes a factual inspection or a bounded edit. A single tracking card can
track either route: resolve it first, obey dependencies and ownership from `kanban.md`, and leave it open if
the actual acceptance is unmet. No separate role cards. The user's explicit requirement for a specialist,
independent evidence or a stricter check wins. A configured roster alone is not such a requirement.

## A small record, kept from start to finish

Reuse the bootstrap route and trace without repeating them. The route command wrote the
`Route:` line under `## Execution mode` in `now.md` and logs it in `run.md`; preserve board fields. Use the same private run record as full delivery:
`now.md`, `run.md`, and the tracked acceptance items, with no artifact in the repository's tracked files.
Register with `active`, then capture `cost --start`. Reopen a frozen window only for a new follow-up, not a
resume. Keep the user's words verbatim; track each instruction and outcome. Keep the current step and next
action in `now.md`. Keep progress private. Use `lifecycle.md` only for actual waits, steering or a turn limit.
Every tool call resends the whole chat, so write the record in as few calls as it allows: one shell call can
create the folder, `now.md` and `spec.md`, run every `track add`, register and start `cost`; batch independent
reads and checks the same way.

## Inspect

1. Confirm the repository, revision and target; note if your answer includes a dirty worktree or a live observation.
   Use the existing checkout and a private run directory. Do not create a worktree or branch, install packages,
   edit code, publish findings, or run a build merely to answer a question. Use read-only checks that actually
   distinguish the possible answers. A request for an independent formal review is not this route.
2. Work directly in this chat. For each observation add an `inspect` checklist item. Close it with an exact source,
   revision and observation; note gaps rather than deriving a pass from an assumption. Preserve all general
   instruction items. If any edit is now required, do not do it under an inspection verdict; reconcile authority
   and switch to bounded or full with the same task and tracker.
3. Run `gate`. Before final reporting, freeze usage (`cost --final`), fill the compact `report` skeleton with the
   answer and evidence, then run `report --check`. If all asked for was a source lookup, the summary and proof
   are the answer; no workflow diagram or section suggesting the reader has to test an unchanged app.

## Bounded edit

**One pass, one owner in this chat.** Do not start a supervisor or split ordinary work into sessions.
For `impact` only, keep implementation here and launch the configured independent reviewer via `step.sh`
(`roles.md`, `steps/review.md`, including applicable security). Review the frozen commit and preservation
cases while other checks run; reconcile findings and verify deltas. No self-approval. Use the verified trace in `spec.md` as the plan: add the
preservation case and acceptance checks there, linked to the tracker. Confirm a clean worktree on the intended
base; reuse it or follow the project's worktree convention. Recheck the trace only if the revision differs.

Use the existing checkpoints (trace, edit, checks) to compare elapsed time with the work left. On a stall
or repeated error, inspect the last useful output, isolate the cause and change strategy in this session.
Reuse valid results, never retry unchanged work or interrupt a healthy check merely for being slow.

Reproduce the failure, fix the owner and prove the same example passes. Check affected callers. Prove both
allowed and denied cases for permission or data changes. For visual changes render the actual component at
desktop and mobile sizes and exercise relevant states. A build is not rendered proof. Check scope after the
first edit (below). Inspect the diff and run focused and required checks on the final tree, batching independent
checks. Save runner records and real base comparisons where needed. Reuse valid results on the same tree;
never replace required independent evidence with self-review.

Use `gate` and the same scoped commit and publication receipts as full delivery (`steps/publish.md` only for
those actions). Never infer permission to publish. Freeze usage with `cost --final`, fill the compact `report`
with outcome, revision, evidence, receipt and gaps, then run `report --check` and reconcile any tracking card.

## Escalate without restarting

Stage only intended new files so the worktree diff includes them. After the first edit and before committing or pushing run `route <run dir> --diff <worktree> <base>`. If it prints `ESCALATE:`, or new
instructions or repository rules add a big signal (`route <run dir> --signal <name>=<evidence>`), load
`delivery.md`. Keep the delivery ID, worktree where appropriate, and
tracking card. Carry forward still-valid evidence naming its exact revision/scope and recheck affected areas.
Add the required independent role, focused baseline, or broader evidence before declaring completion; do not
repeat design, screenshots or handoffs already verified for an unaffected area. Never use a route change to
retry a provider refusal. If routing is uncertain at the start, stay bounded and escalate on evidence.
