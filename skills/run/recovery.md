# Recovery on a failed check, repeated miss or stalled run

## Limits

These recovery rules never apply to an explicitly provider-refused action. Keep the affected criterion open;
do not retry, rephrase or reroute the action. Work on unrelated permitted criteria (`roles.md`, When a role fails).

**An approval block is not a provider refusal.** Hermes' `BLOCKED: … single-query run (-q) was started by a
Hermes turn, not by a user present to approve it` (or `pending approval` in an unattended role session) means
no one was there to approve under the profile's settings at the time. When that profile's
`approvals.single_query_mode` (or `unattended_mode`) is now `approve` (`hermes -p <profile> config get
approvals`), run the same command once more, unchanged: the user's setting is the approval. A `deny` rule, a
model's own refusal and a block that repeats under `approve` stay final.

Count failed attempts against the **same observable example**, not the number of briefs for the whole task.
After each distinct failed fix, `track <run dir> miss <item-id> <attempt-id> "<observed result>"`. Repeated notifications for the same attempt use the same ID. Reference the item ID in the follow-up. After two misses, trace the real entry point and test a different explanation before editing again. Do not relaunch an unchanged brief. Independent examples and scope added by the user do not count as retries. A read-only investigation may finish with an inconclusive result and no code; never manufacture a fix to complete the flow.

The run loops until the goal is met: fix, verify, check the goal and every instruction in `now.md`, and go
round again while anything is unmet. Only what the user alone may do (Unattended rules) or what this machine
cannot run ends a loop early. The limits below keep one approach from grinding, never the run from its goal:
reaching one means change the approach and loop again, not report. Each round changes something; an attempt
that already failed is never repeated.

**Speed budget.** A run is meant to be fast. When `rounds` prints `OVER BUDGET` (more than 10 role launches,
or 90 minutes from the first launch to the latest), handing work back and forth has stopped paying: brief no
new build, plan, QA or full review round. Cut to the smallest change the user's words need (findings that do
not trace to them go to the report), make it in this chat, run the required local checks, and send one delta
review of the final diff to the reviewer who already reviewed it. That review's findings are fixed in this chat
and their checks rerun; only a finding that traces to the user's words or a regression of this change reopens
anything. Independent review and the honesty rules still hold; the budget removes rounds, never a required
gate or a check.

- A failing check: three fix attempts, each from a Cause line (`steps/build.md`, Root cause) with a different idea;
  then write the Cause again from scratch and change the approach (another design, the builder on another profile,
  the fix in this chat) and loop again.
- QA: a fix round for failed criteria and a rerun only of affected checks. Before any additional QA, build,
  plan or review handoff, reconcile the last result, original criterion, frozen revision and actual evidence
  (`roles.md`, Retry line). A fresh round number, restated prompt or changed role profile is not progress.
  Continue with the smallest materially different verification route, fix or diagnostic. An independent gate
  remains open until its exact uncovered proof arrives; never replace it with self-review, a skipped check,
  or a new attempt at a provider-refused action.
- Review: one full review and one delta for its fixes. A later code edit (a fix of the delta's findings, a
  conflict, cleanup) gets a delta review of exactly its diff before the run reports, is marked ready or merges;
  `step.sh` allows it past the cap and `gate` blocks on unreviewed code (steps/review.md, Every change is reviewed).
- A reply that offers less than the goal (part of it, a gap left open and disclosed, "not feasible within
  the constraint") is not a result, and neither is no progress for three rounds in a row. Step back to the
  user's words in `now.md`: every constraint, test and Done when in the way names the instruction it serves,
  and one that none carries is the run's own (a limit you inferred, a test stricter than the instruction
  asks). It gives way: drop it or rewrite the test to what the instruction says, and log why. Then re-plan
  (`steps/plan.md`, step 5, on the plan profile) from those words, the obstacle and every approach tried,
  taking the simplest design that meets them, and loop again. A brief asks for the goal, never offers a way
  out ("otherwise explain the obstacle"). Only the user ends a goal short: when what stays in the way is the
  user's own limit or something the run may not do alone (a large refactor), ask it as a permission with your
  advice (`spec.md`, Permission) and keep working on the rest.
- When what is in the way is the user's own words, two of their lines that cannot both hold (a smallest fix
  with no new setup, against a guarantee only a new setup gives), no re-plan can meet both: that is a spec
  question (`spec.md`, Reconcile, Conflict), asked once with the recommended answer. Ask it the first time a
  re-plan hits that obstacle, keep working on everything else, and wait on it only when nothing else is left
  (`gate` says ASK). A behavior the base branch has too is not a regression of this change: closing it is the
  goal only when an instruction asks for it.
- A gap a builder or re-plan discloses counts as the goal unmet only when it traces to the user's words; one that
  traces to a finding's own "should" is **consider** (`steps/review.md`, A finding is not a requirement). A
  re-plan never grows the design past what the user asked: no new subsystem the goal did not name. The same
  holds for what a builder reports as remaining: each item is sorted like a review finding before it becomes a
  brief, and one that traces neither to the user's words nor to the change's own regressions goes to the report,
  not into another round. A brief never asks to "reconcile other paths" the goal does not name.
- Each round closes more than it opens. A round whose fix led to new findings, twice in a row, or a fix that
  breaks working behavior: go back to the last green tree and take the narrower approach (`steps/review.md`,
  When fixes fight). Looping is for the goal, not for every finding a reviewer can raise beside it.
- **Rounds.** `step.sh` reports attempt counts, not completion. A limit stops repetitions of the same approach, not work on an uncovered requirement. Build at 3 (since the last plan or review): the approach is not closing, so re-plan
  (`steps/plan.md`, step 5) before another build brief, unless all that is left is a failing check or compile
  error of the last round. Full review at 2 and security at 3 count over the whole run, and `step.sh` refuses a launch past them
  (`cpipe.py cap`, exit 3, no session started); a third plan and, past 20 role launches, a new plan, build or QA
  round are refused the same way. A refusal is final for this run: do the work in this chat, never relaunch under
  another round number or profile. Every new code delta after review automatically goes back for independent review,
  even past the budget or full-round cap. For both review and security, launch missing coverage automatically (`CPIPE_REVIEW_GAP`, steps/review.md);
  no grant is needed. Never repeat covered work. A first review, security or QA round is never refused. A
  re-plan starts a new build count only and does not expand scope.
- **Looping.** Re-plans that keep the same strategy are the loop itself: `rounds` says `LOOPING` after the
  third. Knowing it is looping, stop the small rounds and think as an engineer would whose last hours went
  nowhere: what did every round have in common (the same files, the same obstacle, the same kind of brief), and
  which strategy for the whole job removes that (start again from a clean base instead of patching a tangled
  tree, take the source change whole and adapt it instead of reconciling it piece by piece, do it in this chat
  instead of briefing again, or cut the scope to what the user's words need). Commit and push what is already
  verified when the user asked for pushes, write `Decided: <the new strategy> · because <what the loop had in
  common>`, and post it to the user in one line with the time it needs. Then go on with that strategy. A
  stalled strategy is not a finished delivery. Keep the checklist open, change the implementation or verification
  route, and run the gate again. Only a checked report closes the run. If the host refuses continuation or the
  recovery budget is exhausted without a change to the gate or checklist, pause automatic wakes, not the run.
  When the user next speaks, interpret the message in context and act on any new direction or evidence in
  that turn, without requiring particular wording or restarting the same automatic retry loop.

## When a gate is stuck

Read the actual open checklist IDs and the latest receipts. Separate work the agent can do, work running or owned elsewhere, and work that truly requires a human. An unmet gate is a work item, not a reason to stop. Separate mixed instructions into prerequisite and transition receipts without changing the user's words or marking either done early.

- Fix what the gate names before giving a status update. Work from the current acceptance criteria, not the
  length of the artifact list: map each evidence gap to a required outcome and the exact base/head it needs.
  Reconcile historical attempts against their same-scope, revision-specific replacements; keep old records as
  history, not current proof. If a required result has no valid replacement, obtain fresh permitted evidence.
  A passing neighboring check does not close the gap. If the user explicitly narrows scope, record their exact
  direction, revise the dependent acceptance and transition items, and disclose what was excluded or unverified.
  An excluded or refused action never counts as passed, and a scope change never overrides safety or branch protection.
- Do the independent work in the current turn. If a worker or tool could not finish, diagnose why and use a supported, authorized alternative for that work. Do not reroute an explicitly refused action, reuse partial review as full approval, or revisit settled policy. If an independent review is required, obtain it through the workflow on the exact revision; do not substitute self-review.
- Before repeating a recovery pass, select one unfinished requirement and name the new action that will change its evidence. A fresh status read, clean merge preview, or rewritten checkpoint is not evidence for a missing behavior or review. When another owner is working, verify its state and use the existing completion notification instead of repeatedly checking it.
- If no permitted action remains, state each unmet requirement, its owner, the specific obstacle and what you tried, what it prevents, and the one action only the user can take if there is one. A wake, budget or tool failure is an operational pause, not a completed delivery or a request for the user to do agent work.