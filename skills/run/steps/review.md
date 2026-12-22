# cpipe: the review step

Step 9 of `cpipe:run`, started in the background as soon as the first verify's narrow tests and completion gate
pass, while the related tests and the build run; QA (`steps/qa.md`) joins once those finish. The builder never
approves its own work: the review runs in a context that did not write the code. A run has one full review, then a
delta review of every later code change (section 3).

For impact, commit before review. The configured review profile must independently verify preservation on
final HEAD. A missing or `findings` regression result is not clearance: resolve it and obtain a fresh result.
Run `route <run dir> --diff <worktree> <base>` before review so the launcher includes the regression check.

Before clearing regression impact, independently check that changed selectors, joins and filters preserve authorized results across equivalent inputs and reject disallowed access. Inspect sibling paths and the probe assertions, not just status codes. The JS/TS diff heuristic is not exhaustive: require focused evidence for uncovered risks and resolve unexplained differences before approval.

## 1. Brief the reviewer

The reviewer is the `review` profile from the roles file (`roles.md` in `cpipe:run`). When the change touches
authentication, permissions, payments, data deletion or migrations, the `security` profile reviews too, in
parallel, with the same fields and its own procedure: it does not repeat the full review. Findings both report are high
confidence. Never hand a review to a subagent.

Review is required. For technical failures use `roles.md`, When a role fails, preserving independence. An
explicit provider safety refusal is not a technical failure. Leave the affected criterion unverified; do not
retry or reroute it, and continue reviews and checks independent of the refused action.

Give the reviewer only what it needs, not your reasoning. Write only the fields below to the brief; the launcher
adds the reviewer's procedure (`briefs/review.md`, or `briefs/security.md` for the security profile) to a new
session, so never copy it, and never point a reviewer at this file. The security brief has the same fields; its
procedure keeps the two reviews from reading the same things twice.

```
Review this change. You did not write it. Read the code; do not edit anything. The checks below already ran
on this tree: do not run the suite or the build again.

Goal: <the plan's goal, one sentence>
User's instructions: <each one from now.md, word for word; they settle the questions they answer>
Acceptance: <the plan's acceptance criteria>
Like: <each L line of spec.md>
Repository: <worktree path>   Diff: git diff <base>...HEAD (`--stat` first, then each file's diff once)
Checks run: <each check with its state from the run log>
Plan: <run dir>/plan.md (its flow map, behavior table with the After column, must-not-change list and
premortem; read them after your own table and premortem below)
Known gaps: <the plan's Known gaps, word for word: out of scope; mention one only if this diff makes it worse>
```

## 2. Sort the findings

Record one row per finding in the run log: role, round, HEAD, launcher ID in log order, cause,
disposition, owner and evidence pointer. Link reworded items to their prior ID. Group the same cause
across callers and roles into one repair with a regression check per path, never one shared verdict.
For a suspected inherited issue compare the exact base and head. Route confirmed inherited work to its
owner with evidence; keep any required safety or acceptance check open until independently satisfied.
Give each finding a disposition from its text and record it in the run log. With a build profile you do not
read the code for this: every **act** finding goes to the builder, which checks it against the code before
fixing it; one it shows is not real (file and line, a test or a command's output) becomes **dismissed** with that
evidence. Without a build profile, read each finding against the code yourself.

| Disposition | Means | Then |
|---|---|---|
| **act** | Real, and the goal needs it fixed | Fix it now. |
| **consider** | Real, but a judgment call or a problem the goal does not cover | List it in the report. |
| **noted** | Minor or stylistic | List it in the report. |
| **dismissed** | Wrong: the code already handles it | Write the evidence (file, line, test) in the run log. |

A finding that matches one of the plan's Known gaps is **consider** unless this diff made it worse.
Stick to the scope: the task the user gave, not the files the plan listed and not everything near it. A finding
that shows the change does not yet do what the task says is **act**, wherever its fix lands: a guard the actor it
stops can get past, a path or caller the task names that the fix misses. Add the files and paths it needs to the
plan. A race between the new check and the write it protects is **act** only when that actor can win it with
their own requests; one that needs another user's write at the same moment (a relink, an admin edit) is
**consider**. **consider** is for problems the task does not cover: pre-existing behavior the change leaves as it
was, unrelated code, hardening beside the fix.

**A large refactor is asked, never dropped.** A refactor (a new transaction, lock or fence layer, moving shared
logic, rewriting how several modules work together) or code well past the task's own paths that only hardens or
tidies is a recommended follow-up delivery in the report, with the finding, the files and the change it needs.
When the goal itself needs it (an **act** finding with no smaller fix that meets the task), the run never drops
it, reports the goal as blocked or ships the change without it: ask the user once (`spec.md`, Permission) with
the refactor, its size and risk, and your recommendation, plus the smaller alternative and what it gives up. Keep
working on everything the answer does not change; build the refactor at once when the answer is yes.
A problem the old code already had, in the same form, is **consider** even right beside the change: a
check-then-write race the old code had on the same data, a hole in a path the goal does not name (a delete path
in a task about reads). The goal is met when the change does what it says and breaks nothing; hardening the
neighbourhood is a follow-up delivery, listed in the report. A delta review sorts its new findings the same way:
one is **act** only when the fix round caused it or the goal still is not met.

**A port measures against its source.** When the goal is to carry existing changes over (a port, backport or
replay of named pull requests or commits onto another branch or codebase), the source diff is the goal: the
change is done when the target does what the source does, adapted to the target's models, routes and
permissions. A problem the source has in the same form (the same race, the same unguarded path, a path it never
touched) is **consider**, even though the code is new on the target; it is **act** only when the adaptation
caused it (the target's shared model leaks what the source kept apart) or the user asked for it. Every hunk of
the change names the source hunk it ports or the adaptation that hunk needs; anything else is out of scope.

**A finding is not a requirement.** What the goal needs comes from the user's words and the spec, never from a
reviewer's "should": bounded work on every loop, fairness under any arrival pattern, exactly-once delivery,
resistance to volumes or writers the project does not have. Such a finding is **act** only with a concrete case
the project really has (its data, its writers, a load the code serves today), and its fix is proven on that case.
Without one it is **consider**, a follow-up delivery for the report. A test written for a finding proves that
case; it never becomes an acceptance line, and a later round that fails on a stricter version of it is not the
goal unmet. A fix that needs a new subsystem the user did not ask for (a queue, a scheduler, a lease or
repair framework) is never the narrow fix: take the smallest change that closes the concrete case, or list it.

A path, behavior row or risk the reviewer found that the plan missed is added to the plan with its check; a
regression on it is **act**, even if the code sits outside the scope's files. Write a learning for it (`learning.md`
beside `cpipe:run`).

A finding the user's instructions decide is **act**, fixed the way they say. Any difference from today's behavior
that the goal and the user's instructions do not ask for is a regression and **act**. The change's own
description, plan or commit message is not the user asking: a feature it turns off or hides (a preview, an export,
a notification, a button) is a regression unless the user asked for that. A check this change adds
that rejects something the user did not ask to block, and that works today, is one: narrow the check so the
existing behavior keeps working, for every actor who can do it today, not only the one the finding names (a
repair path for an administrator does not give the action back to the users the check now blocks); the delta
review checks it against the base, actor by actor. That is not a security weakening, because the code is still
stricter than before
the change. Record what the check now allows and why. A verdict from a reviewer, QA or a role (hold, blocked, not
ready for release) is not a finding. Take the findings behind it, sort them here, and carry on.

Nothing is dropped silently. A security finding is never dismissed without evidence, and an open security finding
leads the report.

A finding that asks for evidence this machine cannot produce (a browser run, a device, a live service): do what
you can locally, then list it as **consider** with what is left for the user to check. Do not stop for it.

## 3. Fix and the delta review

When both the review and QA are back, the **act** findings and the QA failures are fixed in one round (with a
build profile, one builder follow-up), then `steps/verify.md`, then the delta review alongside a QA re-run of the
failed items. Resume the reviewer (`roles.md`, Follow-ups) with the earlier findings to confirm as resolved.

**Exact committed delta.** Commit the fix first. For each role separately, take the full commit ID from its
last completed revision review (not a gap) and the full current HEAD. Prefix the normal `sh .../step.sh`
launch with `CPIPE_REVIEW_DELTA='<previous>..<target>'`, leaving `CPIPE_REVIEW_GAP` unset. Brief the entire
range, not a path list. Mention any base merge; never claim whole-delta coverage for a filtered review.
The launcher checks ancestry and appends the exact diff command and role-specific confirmation line. The
reviewer returns that line last only after checking every change. The gate recomputes the patch digest and
checks the archived query, reply, successful session footer and prior revision. A launch alone proves nothing.
If confirmation is missing, reconcile the reply and use one explicit correction for missing coverage; never
retry a refusal. Without a verifiable baseline or after a history rewrite, use a normal full revision review
without either variable. Later edits still need review.

Brief every **act** finding as a fix at its cause (`steps/build.md`, Root cause), never as "fix it if it fits the
scope" or "investigate": the builder is not the one who decides it is out of scope. A builder that answers it cannot
be fixed in scope (the fix needs other files, other write paths or a conditional write) gets the same finding back
at once, with those paths added to the plan and the approach it named as the one to build, unless that approach is a
large refactor (A large refactor is asked, never dropped, above). When the fix needs what this run cannot do
alone (a change in another repository or service, a migration of live data, access or credentials it does not
have), ask it the same way with the fix you recommend and what it needs from the user; never end on "open".

**When fixes fight.** A fix that breaks today's behavior, with no change found that keeps both after one more
approach: the working behavior wins, unless that fix is the goal itself. Restore the files of the last verify
that passed (its tree id: `git restore --source=<tree id> --worktree -- .`, and remove files added since; when
the base was merged in after that tree, restore only the fix round's own hunks, never the files the base merge
brought, which would revert merged work), keep
the rest of the goal, and list the finding as **consider** with the change it needs (a migration, another
database setup, a shared lock across writers). The same when fixes chain: two delta findings in a row caused by
the previous fix mean the approach is too big; go back to the last green tree and take the narrower one. Before
calling a broken behavior a regression, check that it is real: a setup only a test fixture uses (a standalone
database, a local mode) is checked against how the project deploys and what CI runs (their config and docs). One
neither uses is a Risk line in the report, not a regression. A regression is measured against the current base:
after the base moved (an update onto it, a merge from it), read what the base now does on that path before
calling anything a regression. Behavior the base already has is not one; a test this change added that expects
otherwise is wrong, so fix the test to the base's behavior and say so in the report.

After the delta review, rerun only affected checks. Record which revision each result covers. For each reused
check cite its log, revision, inputs and result in `Checks run:`; confirm the code path, dependencies and
configuration it exercised are unchanged. If uncertain, rerun it. The launcher's prior log pointer is a lead,
not proof. Never carry a verdict forward or skip required reviews, security checks or final gates.

**Repeated findings.** Keep the reviewer's `Finding: path:line problem` with its disposition and evidence.
If the same problem survives two completed reviews of that role and scope, stop repeating the repair. Compare
the failed attempts, isolate the cause with a different diagnostic or fix, and add one factual line to the next
brief: `Changed approach: different repair or diagnostic | focused check and result`. Include existing `Retry:`
fields when required. For an already settled item, cite the distinguishing evidence instead of changing code.
The launcher matches finding lines across line-number drift and shared `Cause: short-kebab-key` lines.
After three consecutive rounds with findings, even different ones, reconcile scope, ownership and
remaining acceptance evidence before another pass. The same changed-approach line is required. This is
not a round cap or approval. Apply the rule manually to free-form replies and reworded findings. A new hash, rewording or invented gap
is not a different approach. If stuck use `recovery.md`; never retry a refusal or waive the delta.

**Every change is reviewed.** No code reaches a report, a ready PR or a merge that a reviewer has not seen. A
later code edit (a fix of the delta's findings, conflict resolution, cleanup, a fix after QA) gets its own delta
review of exactly the diff since the last reviewed commit, with its focused check and affected QA; a
security-sensitive edit also returns automatically to the security reviewer, even past its cap. The review cap
bounds full rounds, never these: `step.sh` allows a delta review of unreviewed code past the cap, and `gate` refuses
to pass while code changed after the last review (`UNREVIEWED`). Each round's log ends with `cpipe_head:`, the
commit it looked at. Edits that only touch docs are exempt. Launch each required delta review automatically,
including after a fix to a previous delta. Never ask for a round grant or revert the fix to avoid review.
Resume from a stale round-permission checkpoint by checking the current diff and launching the missing review.
Do not repeat covered work. A gap is supplemental only: it never advances the reviewed commit, even if its
label names a range or its reply describes an uncommitted fix. For `UNREVIEWED` after a gap, use the exact
committed delta above, or a normal revision review if the role has no baseline. Never edit old receipts.
If a supplemental check on the same HEAD was missed, describe the missing scope in the brief and prefix the normal
`sh .../step.sh` launch with `CPIPE_REVIEW_GAP='specific missing coverage'` (one line, max 240 characters).
Use a stable description per gap; reconcile prior results instead of rewording it to retry. This only runs
the independent review, never approves its result, external actions, tool approvals or refused work. Ask only if the implementation needs a decision the evidence cannot settle.

**After the cap.** Once full rounds reach the cap, a later finding is **act** only when it is a regression of this
change or the goal is still unmet; everything else goes to the report as a follow-up, and a fresh round for the
same finding is not progress. A fix you make for an **act** finding past the cap is still code, so it still gets
its delta review before it ships. The same holds after the report: work the user asks for on this branch (a
follow-up fix, another review's findings) goes through the run again, a delta review of the new commits included,
before the PR is marked ready or merged. The plugin refuses `gh pr ready` and `gh pr merge` while the run's
worktree has unreviewed code, unless the user's message in this turn (typed or answered in a clarify form) tells you to ship it anyway, as you
read their words: then put their exact words on the command (`CPIPE_ORDER='<their words>' gh pr merge …`), and the
plugin checks only that the words are theirs.

## Rules

- The reviewer reads; it never edits the code. The builder (or you, without a build profile) makes every fix.
- Brief the reviewer with facts (goal, acceptance, diff, check states), not your reasoning or your verdict. A
  delta brief is the diff and the earlier findings to confirm; it never adds topics of its own (scale, fairness,
  hostile load, data growth) for the reviewer to look for, and never asks for what else remains in the code.
- Never dismiss a finding without evidence in the run log, and never dismiss a security finding by judgment
  alone.
- Never widen the goal to satisfy a reviewer: a problem the goal does not cover is **consider**. A regression
  the change caused, and a finding that the goal is not met yet, are never out of scope.
- An **act** finding is never left for the user to fix or to ask for again: no report goes out while one is
  open and the run can still fix it.
- Cap broad review at one full and one delta. A later behavior change reopens only its affected evidence.
- Every review gap is closed by the run, never handed to the user.

## Done when

Every finding has a disposition in the run log, every **act** finding is fixed and verified, and the review is
clean or its open items are recorded for the report.
