# cpipe: commit, pull request and merge

Step 11 of `cpipe:run`, loaded before the commit, and again for an early draft
(Early draft) or a merge. The report itself is `steps/report.md`.

Before writing the commit or the pull request, find the user's own skill for commit messages or pull-request
content among all the skills in this Hermes install, whichever profile this chat is (`delivery.md`, The user's own
skills come first, has the command), and load it. If one exists, it decides the title, body, template and any lint
script to run before `gh pr create` or `gh pr edit`; the sections below are the fallback.

## Branch promotion (not routine feature merges)

Declare the `promotion` signal at setup. Fetch the intended refs and build a local, resolved two-parent merge
in an isolated worktree, target first. Never push to create a candidate. Run
`route <run dir> --diff <worktree> <target-ref> --promote <incoming-ref>` using named tracking refs.
Compare `promotion-history.json` incoming-only commits to the intended PR list. Reconcile target-only
hotfixes against incoming behavior (including cherry-picks); record missing backports and their owner in
the report. Do not silently discard or automatically publish a backport. Compare the resolved diff against
**each** parent, including clean merges; run combined lint, build, affected suites, role paths and production
consumer smoke on this candidate. Bind a distinct integration case showing preservation of both sides.

Fetch again immediately before any approved publication. Gate the clean pinned SHA, not a parent.
Moved refs, a recreated merge, edits or conflict fixes require rerouting and fresh evidence. Stop if the
host will regenerate the merge without verifying its actual SHA. This gate checks local refs, not remote
freshness or branch protection; an external deployment must enforce its own candidate check. Ordinary
package publication is not a branch promotion; do not use this signal for a package-only task.

## Commit

Commit on the delivery branch in the worktree. Use the project's commit convention; otherwise Conventional
Commits: `<type>(<scope>): <imperative summary>`, a truthful type, and a body that says what changed and why.
Only the scoped work, no AI attribution, no secrets. Follow the project's hooks; if a hook fails, fix the cause
rather than skipping it.

## Pull request (only when asked)

Only if the user asked for one in this task: push the branch and open a **draft** pull request against the plan's
base, one per delivery (`delivery.md`, One issue, one delivery). Title in the commit style. Body: any verified GitHub
issue it resolves in the project's linking style (`Closes #123`), what changed and why, how it was verified (each check with its state),
anything not run here and how to check it, open findings. No local paths, internal tool names or chat details.
Write it for the pull request's goal, the same whether draft or ready: open with the problem it solves and the
change it makes, stated directly. The draft flag already says it is not ready, so the body never narrates draft or
progress state ("this draft", "current status", "in progress", "not yet pushed", "preliminary", "outstanding",
"remaining work"). Marking it ready never needs a rewrite.
Never merge, mark ready or request reviewers unless asked. If the push or the pull request fails, report the
error and the exact command to retry; the work stays committed locally.

Use `Closes`, `Fixes` or `Resolves` only for a GitHub issue whose repository and number were explicitly provided
as an issue or independently verified against the requested work. Never infer an issue number from a task, backlog,
card, lane or audit identifier. If no matching issue is verified, omit the closing reference; never invent or
substitute one. After publishing or editing, read back the body and inspect its closing keywords against those
verified issues, even if `closingIssuesReferences` is empty on a non-default base. A syntax linter cannot verify
issue identity; correct unintended references when authorized.

Only attach screenshots for an actual UI change, not just because a component file changed or QA captured a diagnostic image. For UI changes include images when useful to review, or when the task or repository requires them. Otherwise omit the section entirely; never add a “Screenshots not attached” disclaimer. If including images, capture, inspect and redact them, then use the approved uploader and check each renders in the PR.

Before ready, merge or final report, from the delivery worktree run:
`python3 <skill dir>/bin/cpipe.py pr-proof <run dir> <PR URL> <final-body.md> <public-qa.md> [upload-result.json] [--require-screenshots]`.
Put the public QA summary, including unverified behavior, verbatim in the final body and read it back after publication. If including images, pass the actual upload result (`images: [{file, markdown}], missing: []`) covering the images you publish. If screenshots are required, always pass `--require-screenshots`; a failed or missing required upload is a blocker, not something to omit silently. Recheck each PR after new QA or a push, even if it was opened earlier.

Before final verification and again before waiting on hosted checks, fetch the target and run
`route <run dir> --diff <worktree> origin/<base>` with the original signals. On `REFRESH:` integrate as below
when updating the branch is in scope, then verify the new head. Never mutate a review-only target.
Draft the PR body and report during independent waits. Reuse evidence only for identical revision, scope,
inputs and environment. Batch final readbacks; do not repeat unchanged checks for reporting.

**The CI stage comes after local work.** Hosted CI is not local verification: never read it while building,
verifying or reviewing, and never count it as proof of a local check. When the selected route’s local checks have passed on
one head and that head is on the PR, check its CI as the next stage with `hosted <run dir> <pr>` (below). A `NEW`
failure goes back to the owner; repeat the route’s local checks (focused for bounded; verify, review, security when
triggered and impact-scoped verification for full delivery; all mandatory checks for either) before CI is read again. Report the CI stage on its own line, never inside local proof;
never change unrelated jobs or count a skipped check as proof. Required remote checks are enforced by the hosting
service, not inferred from its status rollup.

**Skipped hosted CI is non-blocking by design.** A skipped job or step does not block readiness or merge.
Do not wait, rerun, request a waiver or add local work solely because of a skip. Required local checks
still apply. A `hosted` verdict of `PASS` can include skips:
it means no new hosted failure was found, not that every test ran. Report skips separately from any `NEW`
failure or host-enforced merge requirement.

## Early draft (when asked)

When the user asks for a draft pull request first, early or on the first commit, or for incremental commits
pushed as the work goes, the draft is the run's first deliverable, not a late one. Open it from the run's first
change, before any build round or verify:
- the failing test the plan reproduced (`steps/plan.md`, Reproduce) is that first change: commit only the files
  the plan wrote (`git commit -- <paths>`, a `test(...)` message), push, and open the draft at once;
- with no reproduction, it is the first build round's files, committed as soon as its narrow tests pass, without
  waiting for verify.
Never an empty or placeholder commit.

The body is complete from the first push, with the sections above, written for the goal (Pull request). Even
when only the failing test is pushed, it describes the whole pull request as it will read when ready, never what is
done so far ("Adds regression coverage. The fix is in progress." is wrong): the
problem and the cause the plan proved, with its RED evidence; the change the pull request makes; the references the
user gave (an earlier pull request it builds on, a finding). Verification lists only checks observed on the pushed
head; a check on local work waits until that work is pushed, and an unrun check is left out rather than listed as
pending. Every later push refreshes the body so it matches the pushed head.

Incremental commits: each build or fix round is committed and pushed as soon as its narrow tests pass, one
commit per round in the commit style, and the body updated; verify and review read the same tree, so they never
wait for this. Here, the last commit is pushed and the body updated to the final state. A push or draft that fails
early is noted and tried again at the next round; it never holds the flow.

Asked later in the run, open it at once from what is already finished in the worktree: a finished step's files
(the plan's test, a finished round) are committed by path even while a profile edits other files. Only when every
change is in files a running round is still editing, open it the moment that round's narrow tests pass, not after
its verify. Never pause, stop or signal a running profile for it, and never park it on a command that was blocked:
say when in the reply, `⏳ 11/11 Report · draft pull request after this round's narrow tests · by <clock time>`,
and open it then.

## Merge or mark ready (only when asked)

**A direct order is not a conditional merge.** "Merge it now", "just merge it", "merge it as is" or "merge it for
now" means merge the pushed head immediately, with no gate and no other condition: pause the run's own work, merge
with the repository's method, read back the merged state, and then say in one line what is not in it (uncommitted
work, a failing check). Respect repository protections even on an explicit merge order.

When the user asked for a merge that waits on the work ("merge it once done", "merge it if there are no
regressions"), merge each delivery once these hold, each one an item in `track.json` (`facts.md`) and `gate <run dir> --before-merge` says `READY`. The
same conditions decide an instruction to mark a pull request ready, undraft it or get it ready to merge ("undraft
the ones that are okay to merge"): mark each one ready once they hold, and leave the merge to the user. Use `gate <run dir> --before-ready` for that transition.
Order: check the draft report; an instruction whose only part left, as you read the user's words, is the action
itself is set `implemented` with evidence for its other parts and `--after merge` (or `--after ready`), run the gate, do the action and read it back, set that instruction `done`, then write and post the
final report with the action's outcome. The gate never asks for what comes after the action. The conditions:
- every check is pass or baseline on the committed tree (`compare` for each check: no new name, no rerun left);
- every must-not-change item has its proof;
- no open **act** finding and no failing QA item;
- every condition the user named (`now.md`, Instructions).

A machine-only exception can finish a report, not a required acceptance check for readiness. Obtain equivalent evidence on the same revision. Truly inapplicable checks are `n/a:`. When the action-specific gate
says `READY`, perform only the authorized transition and read back its remote state before closing its checklist row: no extra review,
comparison or readiness pass first. `FIX` is work, `WAIT` a wait line, `ASK` a Hermes clarify form,
`NEEDS-USER` the `⚠️ Done except` line.

"No new failing test" is the last verify's by-name comparison with the baseline on the committed tree. When the
base branch moved since, update the delivery branch on it (Updating a pushed branch, below), run the last
verify once more on that tree, and compare by name again. A conflict goes to that delivery's builder as a
follow-up (without a build profile, you resolve it), keeping what both sides meant; that verify is its proof,
with affected QA if conflict resolution changes behavior, and a delta review of the resolution's code, past the
review cap too (steps/review.md, Every change is reviewed). Several deliveries merge one after another, each
updated on what the previous merge left. That is the whole proof: no extra suites on other trees, harnesses or
environment patches, and a passing isolated rerun needs its original group checked (`steps/verify.md`). Run only the local checks required by the task and project. The later CI stage never replaces them.

Never use a final `PASS` as a prerequisite to record the action that earns it. If a mixed checklist row includes a precondition, verify that clause independently; do not classify the whole row as a bare ready/merge action. Use the checked-draft workflow in `steps/report.md` for a report prerequisite.

Mark the draft ready (`gh pr ready`) only when authorized and the action gate holds. For an authorized merge,
use the method the repository uses (`gh pr merge --squash`, `--merge` or `--rebase`), then read back its state.
Hosted CI is judged against its base branch, never as a bare red or green: run `hosted <run dir> <pr>` once local
work is done and the checks finish. `PASS` and `BASELINE` mean the change adds no hosted failure; `WAIVED` means the user said not to wait for or be held by
hosted CI, recorded with `grant <run dir> ci "<their words>"` once you read their words that way (they are quoted): merge as soon as the gate says `READY`, without waiting for running checks; `NEW` names the only failures this
change owns (fix those, in scope, and nothing else); `RERUN` gives the one rerun of a cancelled job; `WAIT` is a
wait line. Only a verified, out-of-scope match to the current base is advisory. Never treat a common
step, a matching count, an old failure, a missing log, or an unknown result as proof. For mixed results
fix only the added or in-scope diagnostics; do not reformat unrelated files. If CI stopped early, run
remaining required checks independently; skipped work is not a pass.

**Baseline-only required checks.** Report the inherited failure once. Continue review, ready and normal
merge as authorized. If the host refuses, queue authorized auto-merge if available, verify it, and move
on to eligible work. Never bypass protections or report a queued or refused merge as merged.

Updating a pushed branch: merge the fetched base (`git merge origin/<base>`) into it, as the hosting service's
update button does; only a branch never pushed is rebased. Never rebase a pushed branch and then merge its old
history back to avoid a force push: every commit is then in it twice, and the pull request shows another merged
pull request's changes as its own. A pull request's change is `git diff origin/<base>...HEAD`, never one
against the base commit the hosting service last stored (it can lag behind). Files changed by work already
merged into the base are never restored to an older base to shrink the diff: merging the pull request then
reverts that work. A branch that holds its commits twice gets its one clean history back (the rebased copy),
pushed with `--force-with-lease` to this delivery's own branch. A merge the
repository's rules refuse until a person acts (a required approving review, a code owner) is never forced:
no administrative override or other bypass. Turn on auto-merge when the repository allows it (`gh pr merge --auto` with the
method), and report `⚠️ Done except` that approval.

## Rules

- Commit only the plan's scope: check `git status` and the staged diff before committing; never `git add` files
  you did not mean to change.
- Never push, open a pull request, merge or message anyone unless the user asked for it in this work; when they
  did, do it (Merge).
- Never write a pull request or commit message by hand when the user has a skill for it.
- No secrets, local paths or chat details in the commit message or pull request.
