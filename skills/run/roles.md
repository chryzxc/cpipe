# cpipe: roles

On the full route, applicable Build, QA and Review run in separate sessions: on the profile the roles file names,
else on this chat's own profile and model (Run, below). On the bounded route (`lightweight.md`), the configured builder
(or this chat if none) owns the combined brief, including rendered QA and Clean. The chat still owns Verify and
Report. Apply the routing and escalation criteria in `SKILL.md` before briefing any role.
For the low-risk full-route exception in `delivery.md`, brief the builder once instead of starting a plan session; the independent roles keep their normal assignments.
Plan, design, security and explore get a session only when the roles file names a profile for them.

## The roles file

`<Hermes root>/cpipe.yaml`, or the profile's own (`delivery.md`, Roles), written by the user:

```yaml
budget: <tier>          # optional: unlimited, large, medium or small
roles:
  plan: <profile>       # explores, decides and plans, on its own model (steps 2, 4 and 5)
  build: <profile>      # builds, fixes every finding, cleans (steps 6 and 10); plans too without a plan profile
  design: <profile>     # the design note for a new or changed screen (step 3)
  qa: <profile>         # uses the change like a user would, where it can (step 8)
  review: <profile>     # the reviewer (step 9)
  security: <profile>   # second reviewer when the change touches security-sensitive code (step 9)
  explore: <profile>    # maps the code (step 2), only when no plan or build profile is set
```

Every key is optional. On the full route, a missing `build`, `qa` or `review` runs on this chat's profile and model; a
missing `plan`, `design`, `security` or `explore` is done as the flow says without it. Read the file once in step 1,
write the roles in the run log, and tell the user in one line who does each step:

`Roles: plan → @<profile> (explores too), build → @<profile>, review → this chat's model (own session), …`

Without a roles file, use this chat's model and report which steps run in their own sessions for the chosen route.
This is a notice, not a question: keep going. When the task came from `/cpipe`, its start message already showed the
team: skip this line.

**Budget.** How hard the profiles reason, as the reasoning effort of every profile run: `unlimited` is `max`,
`large` is `xhigh`, `medium` is `high`, `small` is `medium`. A `--budget <tier>` at the start of the task wins
over `budget:` in the file. Write it in the run log and end the roles line with `· budget <tier>`. With neither,
pass no effort: each profile reasons at its own setting. The budget never changes this chat's own reasoning
or any Hermes setting.

**This chat's model.** With `--inherit` at the start of the task, or the user asking in words for the
profiles to use this chat's model for this work, every role still runs on its own profile, with that profile's
skills, rules and tools and in a session of its own, as the flow says, only on this chat's model, provider and
speed (`/fast`; Run, below). It holds for this run alone: the roles file, the profiles and every Hermes setting
stay as they are, and a later run without it uses each profile's own model again. End the roles line with
`· on this chat's model`. Register the run with `active <run dir> --inherit` before any role launch.
Stop on registration failure. If a resume conflicts with the pinned model or provider, preserve the handoff;
never switch models or retry a provider refusal.

## How the work is split

A run costs its replies times the context each one resends. This chat resends its whole history with every reply;
a resumed profile session resends a history the provider has mostly cached, while a new one starts empty and
reads the code again. So the code is explored once, each role keeps one session, and this chat stays small:

- **One reader, one builder.** One session explores, decides and plans (steps 2, 4 and 5): a plan profile, in
  its own session and on its own model, or without one the builder, in the session it builds in. After a plan
  profile, the builder builds from `plan.md` (step 6) and reads only the files and lines it names. Either way
  the builder cleans its own diff and makes every fix verify, QA and review ask for. An explore profile is used
  only when neither is set: a second reader repeats the reading. Steps 2, 4 and 5 are the planner's or the
  builder's, apart from set up's checks and baseline (`steps/setup.md`).
- **A thin chat.** With a build profile, read source or test files only to decide or check the route. Leave bug
  reproduction and inspecting findings to the role. Read the replies (the launcher prints each one without its
  tool panes; reuse that output. For a missing detail use `python3 <skill dir>/bin/cpipe.py reply <log> --match 'finding ID'`
  for literal matches with adjacent lines, not the raw log. Omit `--match` for the full reply when needed.
  Never infer clearance from an excerpt), the `<role>-reply.md` a reply names, `git status --short`, `git diff --stat`
  and `--name-only`, the output of the
  completion gate's searches, the result lines of the checks, and the sections of `plan.md` a check, a brief or
  the report needs: find them by heading (`grep -n '^\(#\|- \*\*\)' plan.md`) and read those line ranges, never
  the whole plan. A step a profile does needs no step file and none of your skills in this chat: the profile
  loads its own. Work that needs the code goes to the builder.
- **One session per role per worktree.** Every later piece of work for a role resumes its session, the next
  delivery's and a later run's in the same worktree included (Follow-ups).
- **Only where it pays.** Design only for a new or changed screen (`steps/design.md`), QA only where its profile
  can use the change (`steps/qa.md`), security only for the areas `steps/review.md` names. Mechanical work is
  never handed over: formatting, a commit, a commit message or pull request body, a rerun of a check, a rebase
  without conflicts. Note each step you kept in the run log with its reason.

## Handing a step to a role

You stay in charge: the flow, the checks, the run log and every decision are yours. A role does the work of its
step and reports back. This file has every command you need to run a profile: do not load other skills or help
pages to learn the command line.

1. **Brief.** Write the role's part (below) to a new file next to the run log, `brief-<role>-<round>.md` with the
   round you start it with, so no brief overwrites another. The launcher puts
   the header in front of it (`header.md` beside this file, filled in by `cpipe.py brief` with the user's
   instructions from `now.md`), so never write the header or its rules into the brief yourself: they keep the
   role from reading the code again and again, and a role cannot ask for them later.

   A step file named below is loaded with `skill_view(name='cpipe:run', file_path='steps/<name>.md')`; `<skill dir>`
   is the directory of this skill's `SKILL.md`, so a profile without `skill_view` finds it too. What is already in a
   file (`plan.md`, the design note) is given by its path, not copied; never the whole run log. Roles that start
   together (QA, review, security) get their briefs written in one reply. Write it in plain sentences, with
   everything the role needs now: a profile cannot receive anything later, so start it only once its inputs are
   ready, and never tell it to wait for a result or that something will be provided.

   Add one `Retry: <checklist IDs separated by spaces> | <frozen revision or diff identity> | <specific check or evidence>`
   line for the work the role will cover, including the initial handoff. Use stable checklist IDs and name the
   differentiating command, fixture, failing example, or result, not an attempt counter or a rephrasing. For
   multiple distinct checks, add one line per check. Before launching a role again on checklist items it
   already had (a retry), reconcile the last result and use `recovery.md`: the same scope, revision and evidence does
   not earn another handoff. The next role in the flow (review after a build) is not a retry.

   Then the role's part:
   - **plan:** the request, the worktree, the base commit, the check commands from set up, the path
     `<run dir>/plan.md` to write the plan to, and the design note's path when there is one. Ask it to follow
     `steps/plan.md` steps 2, 4 and 5 (explore, decide, plan; set up's checks and baseline are given, so it skips
     them), the plan gate included, with the plan at most 14,000 characters. It changes no project code: the only
     file it writes in the worktree is a bug's reproducing test. Ask for this reply: the kind; the plan's step
     count and its assumptions; the RED output when it reproduced a bug; anything left.
   - **build**, a delivery's first brief: the request, the worktree, the base commit, the check commands from set
     up, the path `<run dir>/plan.md`, and the design note's path when there is one. For a screen change, also the
     mockup's paths and the user's UI design skill, else `<skill dir>/guides/ui.md`: ask it to load that and build
     to the mockup's values, then screenshot its page at the mockup's widths and fix what differs before it
     replies. After a plan profile, ask it to read the plan and the playbook it names (`playbooks/<kind>.md`), then
     follow `steps/build.md` step 6, reading only the files and lines the plan names. Without one, ask it to follow
     `steps/plan.md` steps 2, 4 and 5 first (explore, decide, plan; set up's checks and baseline are given, so it
     skips them) and write the plan to that path. Step 6 ends with the build or typecheck, the narrow tests and the
     cleanup of its own diff. Ask for this reply: the kind and the plan's step count and assumptions, when it
     planned; each plan step done or corrected (what and why); the build or typecheck and the narrow tests it ran,
     with their results; anything left. You write those rows in the run log. It does not read or write the run log,
     and does not run the related tests or the production build: verify does. Start it as soon as the plan is in:
     the baseline runs in its own worktree, so the build never waits for it.
   - **plan** and **build** both: give the current delivery install log, job and deadline, or say why no
     install is needed. Read and trace immediately; gate only commands that need those dependencies.
   - **design:** the request, the worktree and the steps of `steps/design.md`. Ask for the design note in
     `<run dir>/design.md`.
   - **design check** (`steps/design.md`, Design check): resume the design session with QA's after shots' paths.
     Ask it, without editing anything, for each difference from its mockup as shot, what is off and the fix as
     values, at most 10, or `matches`. Budget 600.
   - **qa:** the acceptance criteria (`plan.md`), the design note and its mockup, how to start the app, and
     verify's broader suite result for this tree (start QA once verify has it). Ask it to follow `steps/qa.md`
     without editing the repository and reply with each item's result and evidence, a passed item in one line.
   - **review** and **security:** the fields from `steps/review.md`, Brief the reviewer; the launcher adds each one's
     procedure from `briefs/` to a new session.
   - **plan review** (`steps/plan.md`, Second opinion): the review profile in a session of its own, so the code
     review later still reads the diff fresh. The brief gives the request, the worktree and `plan.md`'s path,
     and asks, without editing anything, for what the plan misses: a writer of guarded data that Writers does
     not list; a guarantee in Enforcement that a race, a retry or another writer gets past; a runtime need the
     project's setups do not provide; stored shapes (legacy, missing or null fields) the behavior table skips;
     an entrance, consumer or guard; an edge or sequence from the premortem lenses with no rule; a rule whose
     test does not start at an entrance; a step that cannot work as written. Each as one line with file and
     line, at most 10. Budget 600.
   - **explore** (no plan or build profile): the request and the worktree. Ask for a read-only map: the
     instructions that apply, the files to change, the flow map as `steps/plan.md` step 2 describes, helpers to
     reuse. Paths and line numbers, no edits.

   QA, review and security never edit the repository. Before starting them, save `git status --porcelain` and
   `git diff` beside the run log, and compare after: a file they changed or added means the role failed. Undo only
   their edits, back to the saved state, and follow "When a role fails".

2. **Run** it in the worktree with the direct launcher. Use the launcher
   beside this file, in the background with a completion notification (in a `--parallel` lane, waited on instead:
   `lane.md`):
   `sh <skill dir>/bin/step.sh <run dir> <worktree> <role> <round> <run budget> <limit> <who> [--reasoning <effort>]`
   It runs `hermes chat` from `<run dir>/brief-<role>-<round>.md` with the role's turns (build 150, plan 120,
   the rest 60),
   under the time limit (`steps/setup.md`, Time limit), its output in `<run dir>/logs/<role>-<round>.txt`, and
   prints the log's end, so the notification carries the reply and the session id and no reply goes to reading
   them. Never type the `hermes chat` command yourself. `<who>` is `hermes -p <profile> chat`, written out so the
   chat's UI shows the handoff to that profile, or for a role without one, the output of
   `python3 <skill dir>/bin/cpipe.py chat` (this chat's profile, model and provider, so a step never runs on a
   weaker model). With this chat's model asked for (This chat's model, above), a role with a profile gets the
   output of `python3 <skill dir>/bin/cpipe.py chat <profile>` instead, on every run and resume. The launcher
   sets `CPIPE_RUN` and `CPIPE_STEP`, which pin the run's rules, the user's
   instructions and the open checklist items in the session's system prompt, so they hold through a compaction
   there too (in a profile with the cpipe plugin enabled; elsewhere the brief is the only copy).
   `--reasoning` only when a budget is set (Budget, above), on every run and resume. Run budgets in seconds: a
   delivery's first build brief 3600, a build follow-up 1500; plan 1800; design 900, explore 600; review, security
   and qa 900. These are fixed: never raise one for a slow suite or a large change; a profile at its budget
   replies with what it finished. The limit is the budget plus 300, so a profile that hangs still ends and its
   notification still comes. Write its process id and log in the run log and `now.md`, and once it ends, the
   session id it prints last (`session_id: …`): the profile keeps running when this chat restarts, a continue reads
   its result instead of starting it again, and every follow-up resumes that session. Then wait the way `cpipe:run`
   says (Waiting ends the turn). A log ending in `exit 124` timed out: treat the role as failed; a log that ends
   with no reply and no session id means the session never started: launch it again once, then "When a role fails".

   The result is what the notification carried (after a restart, the end of the log), or `<role>-reply.md` when it
   points there. Never search the profile's session history or transcripts for it: when neither holds a result,
   the role failed.

3. **Follow-ups.** For a fix, send only the checklist ID and exact example, what the last attempt established, and the new discriminating check. Include a path to prior evidence instead of repeating logs or the plan. If nothing changed, don't launch the same investigation again. On a resume, confirm the actual checkout and base before trusting earlier file references.

   Before sending work when the user specifies a model or provider, compare that requirement with the target session's saved model and provider. Profile defaults alone do not prove what a resumed session will restore. If they differ or the saved route cannot be verified, do not send the brief or claim the requested model ran. Record the mismatch and continue unrelated permitted checks; never use a model change to retry a provider-refused action.

   Each role has one session per worktree (the plan review has its own). Every later piece of
   work for that role resumes it: a fix round, a correction, a conflict, a QA re-run, the delta review, the next
   delivery of the run, and a later run in the same worktree (a `/cpipe` follow-up, or a new task on the same
   branch). A later run finds the ids in the earlier run's log (its `## Roles` or the `session_id:` its role logs
   end with), writes them in its own run log, and gives the resumed session its new run dir in the brief, which
   holds only the new request and what changed since. With deliveries in parallel, each lane has its own sessions.
   `sh <skill dir>/bin/step.sh <run dir> <worktree> <role> <round> <run budget> <limit> <who> --resume last [--reasoning <effort>]`
   (`last` is this run's newest session of that role and profile; never copy a session id by hand. An id from
   another run is checked before the launch, and a mistyped one is refused without costing a round.)
   Before a resumed role works in this run, run `cost <run dir> <worktree> --start` (Facts): it adds missing
   baselines without replacing existing ones. The launcher records the profile and resume identity beside
   the session footer, so reporting does not guess ownership from a working directory.
   A resumed session keeps the run budget it started with (the script leaves the flag off), so the limit (the
   follow-up's budget plus 300) is what holds it to its own budget.
   A new session reads the code again from nothing, tens of replies; start one only when the resume fails, the next
   delivery is in another repository, the launcher printed that the session compacted, or the session ended at
   its turns or budget with work left: a session that long is past its best (each compaction drops the files it
   read, which it then reads again, and carries a long summary into every later reply), so the next one starts fresh from a handoff (the role part, then what its reply says it
   finished and what is left, and the files it changed). Note why in the run log. A follow-up brief holds only
   what is new: the launcher puts the header's working rules (Lean in `header.md`) in front of it again, as the
   session's copy can be older or lost to a compaction, and the session already has the rest and the step files,
   so the brief never names a step file again. The next delivery's brief is that delivery's role part with its
   own worktree, base commit and run dir. A fix round's brief lists each item itself: the file and line, what is wrong, the expected
   behavior and the check that shows it, as the finding or the failing check gave them. Never the paths of review,
   QA or probe files for the builder to read.

## On the board (`--kanban`)

Load `skill_view(name='cpipe:run', file_path='kanban.md')` for board-tracked work. Spawn specialists using the
same direct launcher. The brief gets the tracker binding from `now.md`; the coordinator verifies ownership and
posts updates to that exact card. The specialist never creates, claims, or updates cards. Board tracking does
not change required evidence or independent reviews.

## What comes back is a claim

The checks decide, not a reply, and with a build profile you check without reading the code:

- After build: `git status --short`, `git diff --stat` and `git diff --name-only` in the worktree, then
  `steps/verify.md`. Its states are the truth, not the reply. A file outside the plan's Scope goes back to the
  builder to undo, unless the reply gives its reason.
- After explore, design or plan from a profile: the builder works from it and corrects what the code
  contradicts. Without a build profile, read only the lines around each place it cites before you rely on it.
- After QA: each failure goes to the builder, which reproduces it with a failing test before fixing it. One it
  cannot reproduce comes back with what it ran and is listed in the report as not reproduced.
- After review: sort the findings by their text as `steps/review.md` says; the builder checks each one against
  the code before fixing it.
- A verdict (approved, blocked, hold, not ready for release) decides nothing. Take the findings behind it and
  decide with the user's instructions.

## When a role fails

First separate an explicit provider safety refusal from a timeout or launch error, even if the role command
exited successfully. A local tool approval prompt, a denied or timed-out approval, or a command the host blocked
is not a provider refusal: it is a technical failure. Resume the same session with a delta brief that uses the
project's own commands instead of the blocked one (no inline scripts), or do that step in this chat. A command the
guard calls too long or complex is split into smaller commands it can read, as its message says, never
moved into a file to get past the check; a worker writing "the guard refused …" or "approval needed" is reporting
this kind of block.
For a provider refusal, record the refused action and affected criterion as unverified. Never resend it with a
shorter brief, resume it in a different session, or hand it to another profile, model or tool. Continue only
work independent of the refusal. If only the refusal and its dependent steps remain, use the saved pause in
`continue.md`. The launch and fallback rules below apply to technical failures only.

First distinguish delivery from execution. A session id in the log proves a session started, not that the task
completed: its outcome may be unknown. Resume it with a delta brief, never send the whole task into a second
session because the transport reply was lost. With
no session id and a command error, correct the invocation; with a gateway/provider error and no session id,
retry the launch once only. A retry is not a new build/review round. Never spend watcher turns repeating the
same failed launch or shortening a brief to treat an infrastructure failure.

The profile does not exist, the command errors, it returns nothing usable, or it broke a rule in the brief: try once
more with a shorter role part (the header is the launcher's), then run it on this chat's own profile and model (Run,
above), and only when that fails too, do the step yourself in this chat. If it timed out, do not retry: go to the
next of these right away. Only its log ending in `exit 124` is a timeout; a tool call that Hermes cut off while
waiting on the step is not, the step still runs: wait on it again.
Tell the user in one ⚠️ status line (`⚠️ 2/11 Explore · @planner failed (provider error) · @builder plans it`),
the moment it happens, before the next brief. In the run log, write one line for it, kept through every compaction:
`Problem: <step> · <role> @<profile> · <each attempt's first error line and exit code> · done by
<who instead>`. The report's Needs attention has a row for every `Problem:` line. A failed plan profile's steps go
to the build profile when there is one: its first brief explores and plans as it does without a plan profile, and
this chat still never reads the code. A role failing is never a reason to stop the run.

For a transport failure, that retry is the single retry above, not another pair. A failed fallback goes directly
to work in this chat (or the builder for a failed planner), keeping the same acceptance contract and all QA and
independent review requirements. Do not change model/provider settings or retry a session that is still running.
