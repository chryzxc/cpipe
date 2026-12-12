# cpipe: lightweight work

Use only after the bootstrap establishes a factual inspection or a bounded edit. A single tracking card can
track either route: resolve it first, obey dependencies and ownership from `kanban.md`, and leave it open if
the actual acceptance is unmet. No separate role cards. The user's explicit requirement for a specialist,
independent evidence or a stricter check wins. A configured roster alone is not such a requirement.

## A small record, kept from start to finish

Decide the route with `route <run dir> --inspect` or `route <run dir>` (`SKILL.md`, Route); it writes the
`Route:` line under `## Execution mode` in `now.md` and logs it in `run.md`; preserve board fields. Use the same private run record as full delivery:
`now.md`, `run.md`, and the tracked acceptance items, with no artifact in the repository's tracked files.
Register with `active`, then capture `cost --start`. Reopen a frozen window only for a new follow-up, not a
resume. Keep the user's words verbatim; track each instruction and outcome. Keep the current step and next
action in `now.md`. No user-facing announcement for skipped orchestration; one meaningful progress line
when work starts, changes phase or waits. Use `lifecycle.md` only for actual waits, steering or a turn limit.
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

1. Confirm the exact repository, clean delivery worktree, base and intended target before editing. Use the
   project's worktree convention and reuse an eligible worktree. Create a worktree if the current checkout
   isn't suitable; never touch unrelated changes. When necessary, read only Repository/base and Worktree in
   `steps/setup.md`. Don't sweep old worktrees, spin up a second install, or start a full baseline build by default.
2. Trace the actual owner, affected callers and preservation case through the code index (`SKILL.md`, Route:
   `bin/index.sh` on the worktree, then `codegraph` queries). Record the scope, unchanged behavior, and
   acceptance examples in a short `spec.md`; trace applicable R/C/D/L rows to the checklist. Escalate only on
   a big signal in `SKILL.md`, observed in the trace or in `git diff --stat` against the base after the first
   edit and before each commit. An auth, permission or data change stays here with an allowed and a
   denied example, each proved; a shared function stays here once every caller is traced and none relies on
   what changes; a UI change stays here with a rendered check.
3. This chat is the one owner for explore, plan, edit, focused QA and cleanup, as an ordinary prompt would do
   it: no specialist session, sub-agent or role card unless the user asked for one. Read only what the change
   touches. Start with
   the failing example for changed behavior and prove the same example passes. On a visual change, render the
   real component at relevant desktop and mobile sizes and exercise adjacent/interactive states; capture any
   requested evidence. If not verified, keep it explicit; never substitute a build for a rendered check.
4. The coordinator checks the actual diff against the route and the spec, runs the focused checks on the final
   tree and saves real runner records (`facts.md`, `steps/verify.md` only for the relevant comparison procedure).
   Establish a focused base comparison when needed, on the base before editing or an isolated base worktree;
   never invent it. Required project checks, verification and any requested durable local save still apply. If a
   required check or independent role needs more work, keep the evidence and escalate; do not call it advisory.
5. Use the same gate, scoped commit rules, and required publication receipts as full delivery. Load
   `steps/publish.md` only for the actual action, ready and merge included; never infer permission to push or
   open a PR. Load full delivery only for a release. Freeze usage after the final evidence (`cost --final`). Fill the compact `report`
   skeleton: the outcome, runnable evidence where useful, unresolved risks or exceptions, the receipt and the
   exact revision. Verify via `report --check`; if tracked, reconcile the exact card via `kanban.md`.

## Escalate without restarting

Before any commit or push run `route <run dir> --diff <worktree> <base>`. If it prints `ESCALATE:`, or new
instructions or repository rules add a big signal (`route <run dir> --signal <name>=<evidence>`), load
`delivery.md`. Keep the delivery ID, worktree where appropriate, and
tracking card. Carry forward still-valid evidence naming its exact revision/scope and recheck affected areas.
Add the required independent role, focused baseline, or broader evidence before declaring completion; do not
repeat design, screenshots or handoffs already verified for an unaffected area. Never use a route change to
retry a provider refusal. If routing is uncertain at the start, stay bounded and escalate on evidence.
