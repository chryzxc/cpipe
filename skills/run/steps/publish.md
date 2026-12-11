# cpipe: commit, pull request and merge

Step 11 of `cpipe:run`, loaded before the commit, and again for an early draft
(Early draft) or a merge. The report itself is `steps/report.md`.

Before writing the commit or the pull request, find the user's own skill for commit messages or pull-request
content among all the skills in this Hermes install, whichever profile this chat is (`cpipe:run`, The user's own
skills come first, has the command), and load it. If one exists, it decides the title, body, template and any lint
script to run before `gh pr create` or `gh pr edit`; the sections below are the fallback.

## Commit

Commit on the delivery branch in the worktree. Use the project's commit convention; otherwise Conventional
Commits: `<type>(<scope>): <imperative summary>`, a truthful type, and a body that says what changed and why.
Only the scoped work, no AI attribution, no secrets. Follow the project's hooks; if a hook fails, fix the cause
rather than skipping it.

## Pull request (only when asked)

Only if the user asked for one in this task: push the branch and open a **draft** pull request against the plan's
base, one per delivery (`cpipe:run`, One issue, one delivery). Title in the commit style. Body: any verified GitHub
issue it resolves in the project's linking style (`Closes #123`), what changed and why, how it was verified (each check with its state),
anything not run here and how to check it, open findings. No local paths, internal tool names or chat details.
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

Hosted CI is not a prerequisite for local completion. If useful for the report, take one read-only snapshot:
`python3 <skill dir>/bin/cpipe.py ci <run dir> <number>`. Report relevant failed, skipped, pending or unavailable
checks separately; never wait for incidental checks, change unrelated jobs, or count a skipped check as proof.
An explicitly requested check remains a separate acceptance item with its actual evidence. Required remote
checks are enforced by the hosting service, not inferred from its status rollup.

## Early draft (when asked)

When the user asks for a draft pull request on the first commit, early or first, or for incremental commits
pushed as the work goes, do not wait for this step. As
soon as the first verify passes its completion gate (step 7), commit as above, push, and open the draft with the
body above, its verification marked in progress. Then QA and the review go on as usual; each later round is a
new commit pushed to the same branch. Here, the last commit is pushed and the body updated to the final state. A
push or draft that fails early is noted and tried again here; it never holds the flow.

Asked later in the run, it opens at once when nothing runs in the worktree, otherwise as soon as what runs there
ends (a build round once its verify passes), before the next thing starts. Never pause, stop or signal a running
profile for it, and never park it on a command that was blocked: say when in the reply,
`⏳ 11/11 Report · draft pull request after this round's verify · by <clock time>`, and open it then.

## Merge or mark ready (only when asked)

When the user asked for a merge, with or without a condition ("merge it if there are no regressions"), merge
each delivery once these hold, each one an item in `track.json` (`cpipe:run`, Facts) and `gate <run dir> --before-merge` says `READY`. The
same conditions decide an instruction to mark a pull request ready, undraft it or get it ready to merge ("undraft
the ones that are okay to merge"): mark each one ready once they hold, and leave the merge to the user. Use `gate <run dir> --before-ready` for that transition.
Order: check the draft report, set an instruction that ends in the action `implemented` with evidence for its
other parts, run the gate, do the action and read it back, set that instruction `done`, then write and post the
final report with the action's outcome. The gate never asks for what comes after the action. The conditions:
- every check is pass or baseline on the committed tree (`compare` for each check: no new name, no rerun left);
- every must-not-change item has its proof;
- no open **act** finding and no failing QA item;
- every condition the user named (`now.md`, Instructions).

A machine-only exception can finish a report, not a required acceptance check for readiness. Obtain equivalent evidence on the same revision. Truly inapplicable checks are `n/a:`. When the action-specific gate
says `READY`, perform only the authorized transition and read back its remote state before closing its checklist row: no extra review,
comparison or readiness pass first. `FIX` is work, `WAIT` a wait line, `ASK` a clarify call with the ❓ waiting lines,
`NEEDS-USER` the `⚠️ Done except` line.

"No new failing test" is the last verify's by-name comparison with the baseline on the committed tree. When the
base branch moved since, update the delivery branch on it (Updating a pushed branch, below), run the last
verify once more on that tree, and compare by name again. A conflict goes to that delivery's builder as a
follow-up (without a build profile, you resolve it), keeping what both sides meant; that verify is its proof,
with affected QA if conflict resolution changes behavior, and the delta review only while review is under its cap
(else the files go under Changed after review in the report). Several deliveries merge one after another, each
updated on what the previous merge left. That is the whole proof: no extra suites on other trees, harnesses or
environment patches, and a passing isolated rerun needs its original group checked (`steps/verify.md`). Run only the local checks required by the task and project. An advisory CI snapshot never replaces them.

Never use a final `PASS` as a prerequisite to record the action that earns it. If a mixed checklist row includes a precondition, verify that clause independently; do not classify the whole row as a bare ready/merge action. Use the checked-draft workflow in `steps/report.md` for a report prerequisite.

Mark the draft ready (`gh pr ready`) only when authorized and the action gate holds. For an authorized merge,
use the method the repository uses (`gh pr merge --squash`, `--merge` or `--rebase`), then read back its state.
Hosted CI is judged against its base branch, never as a bare red or green: run `hosted <run dir> <pr>` once the
checks finish. `PASS` and `BASELINE` mean the change adds no hosted failure; `WAIVED` means the user said not to wait for or be held by
hosted CI (their words are quoted): merge as soon as the gate says `READY`, without waiting for running checks; `NEW` names the only failures this
change owns (fix those, in scope, and nothing else); `RERUN` gives the one rerun of a cancelled job; `WAIT` is a
wait line. A failure the base branch already has is never this delivery's problem: do not diagnose it, fix it,
reproduce it locally, or hold the report, PR or merge for it. Say it once in the report as a baseline failure on
the base branch.

**Baseline-only or waived required checks.** When the merge is authorized, the action gate says `READY`, `hosted`
says `BASELINE` or `WAIVED`, and GitHub refuses the merge only because that required check is red, merge with the repository's
method and `--admin` (`gh pr merge <n> --squash --admin`), then read back `state: MERGED`. That is the merge the
user asked for, not a bypass of anything the change failed. If the account cannot bypass, turn on auto-merge and
report `⚠️ Done except` the base branch's red check. `--admin` is never used for a `NEW` failure the user did not waive, a conflict, a
required approving or code-owner review, or unresolved review threads. If repository-supported auto-merge is
authorized and available otherwise, queue it and verify that it is queued; never call a queued or refused merge
complete.

Updating a pushed branch: merge the fetched base (`git merge origin/<base>`) into it, as the hosting service's
update button does; only a branch never pushed is rebased. Never rebase a pushed branch and then merge its old
history back to avoid a force push: every commit is then in it twice, and the pull request shows another merged
pull request's changes as its own. A pull request's change is `git diff origin/<base>...HEAD`, never one
against the base commit the hosting service last stored (it can lag behind). Files changed by work already
merged into the base are never restored to an older base to shrink the diff: merging the pull request then
reverts that work. A branch that holds its commits twice gets its one clean history back (the rebased copy),
pushed with `--force-with-lease` to this delivery's own branch. A merge the
repository's rules refuse until a person acts (a required approving review, a code owner) is never forced:
no `--admin` or other bypass (the only `--admin` merge is Baseline-only required checks, above). Turn on auto-merge when the repository allows it (`gh pr merge --auto` with the
method), and report `⚠️ Done except` that approval.

## Rules

- Commit only the plan's scope: check `git status` and the staged diff before committing; never `git add` files
  you did not mean to change.
- Never push, open a pull request, merge or message anyone unless the user asked for it in this work; when they
  did, do it (Merge).
- Never write a pull request or commit message by hand when the user has a skill for it.
- No secrets, local paths or chat details in the commit message or pull request.
