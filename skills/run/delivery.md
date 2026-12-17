# cpipe: full delivery

Load after the bootstrap selects full delivery, not for lightweight work. The bootstrap’s contract still applies.

## One issue, one delivery

A task that names several issues (issue numbers or links, or a list of unrelated bugs, features or changes) is
several deliveries, never one. Each issue gets its own branch, worktree, run log and commit, and its own pull
request when pull requests are asked for, each branched from the base, not from another delivery. Run them one
after another, each through the whole flow to its report before the next starts. The roles' sessions carry over
from one delivery to the next (`roles.md`, Follow-ups), so a builder reads the codebase once per run, not once per
issue. When the user asks for them in parallel, in their own words or with `--parallel`, they run as lanes
(below), never side by side in this chat. Each run log names the others (`Delivery 2 of 3; others: <branches>`).
No combined or integration branch unless the user asks for one: each delivery is verified, reviewed and merged on
its own, and one whose base moved is updated onto it (`steps/publish.md`, Merge).
Deliver two issues together only when one cannot work without the other (the same root cause or the same lines)
or the user asked for one pull request for all of them in so many words, and record why in Approach. "Create a
PR" or "open PRs" for several issues asks for a pull request per issue, never a combined one.

With `--parallel` at the start of the task, or parallel asked in words (mid-run included), each issue is delivered
in a sub-agent of this chat instead (a lane), up to four at once, one issue included, and this chat is only their
status monitor: it starts them and posts their status and reports, and a delivery it was running becomes a lane:
`skill_view(name='cpipe:run', file_path='parallel.md')`. Single-card batches share one tracking card, and the
lanes launch specialist profiles directly; only the parent chat updates that card. A sub-agent started from a lane's brief follows `lane.md` instead.

## Flow

Track the steps with your todo tool if you have one, one step active at a time.

**Status lines.** The user follows the run from these lines alone, so each one says what happens, who does it
and what came out, in the same shape: `[icon] <n>/11 <Step> · <parts>`, the step name as in the table below (a
fix round is `6/11 Build · fix round 2`, a merge is `11/11 Report`), plain words, no file paths or tool names.
A profile (a bot) is always written with its `@`, `@builder`, never the bare name, in every line, question and
report table you show the user, since the chat links an `@name` to its bot:
- starts, with your next tool call, no icon: `6/11 Build · @builder · tests first, then the change` (who: the
  profile, `this chat's model` for a role session without one, or `this chat`);
- ends: `✅ 6/11 Build · 29 min · 4 files, 3 new tests RED → GREEN`, `✅ 9/11 Review · 12 min · 2 findings to fix`;
- does not apply: `— 3/11 Design · skipped: no screen changes`;
- a problem the run handles (a profile failed, a check would not run, a limit reached): `⚠️ 9/11 Review · @reviewer
  failed to start (provider error) · running it in this chat`;
- results that arrive while other work runs (a reviewer's findings, a check's result): their own step's line,
  `✅ 9/11 Review · @security · 3 findings to fix`, `⚠️ 7/11 Verify · related tests timed out · retrying narrower`;
- several things running at once: one ⏳ line for the step that ends last, naming the others
  (`⏳ 9/11 Review · waiting on @reviewer, @security and the server tests · done by 9:49 PM · resumes on its own`);
- a wait and its progress: the ⏳ lines below.

Every line you post while the run is going, after a compaction too, is one of these: never free text such as
"Related server tests running" or "Security review identified three issues".

Icons mark a state and nothing else: ✅ done, ⏳ waiting, ⚠️ a problem, ❌ failed. No other emoji anywhere the
user reads (status lines, pause message, report), and none for decoration.

A clock time is the user's local time on a 12-hour clock with AM or PM (`9:25 PM`), without a time zone. Post
each line once: a turn that resumes after a wait never repeats the ⏳ line it ended on. Each step's
instructions are a file in this skill: load it with
`skill_view(name='cpipe:run', file_path='steps/<name>.md')` when you reach a step you do in this chat, not
before; a step a profile does needs only `roles.md` here, and the profile loads its own file. Never work a step
from memory, and never load a file whose text is still in the context: load it again only when its text is gone
(a follow-up, or a compaction that dropped it), and then only the current step's file. When `skill_view` answers
that the content is unchanged without returning it, or this chat has no `skill_view`, read the file itself with your
file tool from this skill's directory (the start message names its `SKILL.md`). Every report is written from
`steps/report.md` loaded right before it.

| Step | Do | File | Role |
|---|---|---|---|
| 1. Set up | Find the repo and base, create the worktree, start the run log, remove merged worktrees, find the checks, start the installs and the baseline in its own worktree. | `steps/setup.md` | |
| 2. Explore | Read the instructions, map every entrance, exit and guard of the code, reproduce a bug. | `steps/plan.md` | plan, else build, else explore |
| 3. Design | The user-facing side: states, flow, copy, accessibility, edge cases. | `steps/design.md` | design (a new or changed screen), else whoever plans |
| 4. Decide | Settle open questions and record them as assumptions. Never ask. | `steps/plan.md` | plan, else build |
| 5. Plan | Goal, kind, scope, acceptance, checks with baseline, assumptions. No approval wait. | `steps/plan.md` | plan, else build |
| 6. Build | Tests first, then the change, following the playbook; it builds before it is handed back. | `steps/build.md` | build |
| 7. Verify | Run the plan's checks with honest states; completion gate. | `steps/verify.md` | |
| 8. QA | Use the change on the real surface, try to break it, check the broader suite. Runs alongside 9. | `steps/qa.md` | qa |
| 9. Review | Independent review in a fresh context; act on findings; delta-only after the initial review. Runs alongside 8. | `steps/review.md` | review, security |
| 10. Clean | The builder's cleanup of its own diff, then the last verify on the final tree. | `steps/build.md` | build |
| 11. Report | Commit, a draft pull request and a merge only if asked, the report. | `steps/publish.md`, then `steps/report.md` | |

When independent review applies, it only reads the code, so it never waits for the tests: start it in the background as soon as the
first verify's narrow tests, light checks and completion gate pass, then start the related tests and the build. QA
runs the change, so it starts once those finish (one heavy job at a time). Nobody edits the worktree while they
read it: for a look change with a mockup, the design profile checks QA's after shots against it as soon as QA
replies (`steps/design.md`, Design check). Wait for all of them, then fix everything in one round (new failures,
findings, QA failures, the design check's fixes), verify, and re-run only the QA items that failed together with
the delta review.

When the user asks for a draft pull request first, early or on the first commit, it opens from the run's first
change: the plan's failing test, or the first build round once its narrow tests pass, never after a verify. Each
later round is committed and pushed as its narrow tests pass, and the body always matches the pushed head
(`steps/publish.md`, Early draft); step 11 finishes it. Asked later, it opens at once from what is finished, never
by pausing a profile.

Every step is accounted for. A step that does not apply is skipped with a one-line reason and no profile.
Steps 7 and 11 are always yours: the checks and the final word are never handed off. Steps one session does in
one brief share one start line.

### Choose the route before handing off

Every brief starts from `## Trace` in `spec.md` (`SKILL.md`, Route): the planner or builder confirms it and
goes past it, never re-explores what it already settled. Use a separate planning handoff when the big signal
is planning work: open requirements, an unknown root cause, a new flow or design, several issues, a new
shared contract, or a spec or board run, or when explicitly required. When the trace already settles the
approach and the signal is only the size of the change, give the builder Decide, Plan and Build in one brief.
This changes ownership, not which checks apply: independent QA and review, final verification and publication
gates stay as above.

The lightweight routes and their escalation rules are in `lightweight.md`. When switching to this full route,
keep the same worktree and tracking card, and retain recorded evidence only for unchanged, unaffected work.

## The user's own skills come first

cpipe sets the order of the steps; the user's own skills say how a step is done, whichever profile this chat is. At
the start of each step you do in this chat, find the skill that covers that step's work (writing a pull request or
commit message, code review, security review, UI design, testing a web app, a project's conventions) among all the
skills in this Hermes install, not only your own list: the user's skill for it can live in another profile. One
command lists them by description, each skill once (here with the words for a pull request):

```sh
find <Hermes root>/skills <Hermes root>/profiles -maxdepth 5 -path '*/skills/*' -not -path '*/skills/.*' \
  -name SKILL.md -exec grep -E -m1 -H '^description:.*([Pp]ull[- ]?[Rr]equest|\bPRs?\b)' {} + 2>/dev/null \
  | sort -t: -k2 -u
```

Take the one about that work itself (a skill for pull-request content over one that runs a whole workflow or drives
a tool) and load it with `skill_view` when it is in your list, otherwise read its `SKILL.md` with your file tool.
Once per run: note each loaded skill in `now.md` (Run log) with the rules from it that apply to this task, one line
each, and work from those lines afterwards, also after a compaction; never load it again. Never load one before the
step that uses it or for a step a profile does: that profile uses its own skills, and a skill loaded early is resent
with every reply until the report. Running profiles and processes needs no skill; `roles.md` has the commands. Where
it and a cpipe step differ on how to do the work, follow the user's skill, including its scripts and checks. cpipe
still decides the flow and the guard rails: a user skill never authorizes a push, merge or message the task did not
ask for. Take from a user skill how the work is done, not a different flow: skip its parts about task boards, cards
or handing work to other agents. Note in the run log which user skills you used.

Every role, configured or not, gets the same minimum quality contract from its step and its own section of
`header.md`. Brief it with the outcome, scope, acceptance examples, must-not-change behavior and evidence to
return. Profile skills add techniques, architecture guidance and stricter applicable checks; they cannot remove
these outcomes. With no suitable skill use the step itself (and `guides/ui.md` for screen design). The coordinator
checks the returned evidence, not the profile's name. Resume the existing session for missing evidence; do not
start another reader or builder merely to repeat the brief.

## Playbooks

Pick the kind in step 2 and load its playbook with
`skill_view(name='cpipe:run', file_path='playbooks/<kind>.md')`:

| Kind | When | Playbook |
|---|---|---|
| bug | Something that worked, or should work, is broken | `bug.md` |
| review | Review an existing change or pull request, no new work asked | `review.md` |
| feature | New or changed behavior | `feature.md` |
| refactor | Structure changes, behavior must not | `refactor.md` |
| chore | Docs, config, dependency bumps, renames | `chore.md` |
| port | Bring a change from another branch, commit or repository | `port.md` |
| hotfix | The task says hotfix, urgent, or production is broken now | `hotfix.md` |

A task that mixes kinds uses the stricter playbook (bug or feature over refactor or chore). A port or hotfix also
loads the playbook of the change it carries, for its proof.

## Roles

**The Hermes root** is the folder all the user's profiles share, so every chat runs with the same roles, budget,
learnings and skills: two levels above `$HERMES_HOME` when that is a profile's folder (`…/profiles/<name>`), else
`$HERMES_HOME`, else `~/.hermes`. The start message names it. The roles file is `<Hermes root>/cpipe.yaml`, or
`$HERMES_HOME/cpipe.yaml` when this profile has one of its own.

If the roles file exists, it names a Hermes profile for some of the roles in the flow table. Hand those steps to the
named profiles as `skill_view(name='cpipe:run', file_path='roles.md')` describes. On the full route, applicable
Build, QA and Review run in their own sessions, on this chat's profile and model when unnamed. Other roles
the file does not name are done as the flow says without them. Either way, tell the user once at the start who does
each step. For `/cpipe-kanban` or a board-tracked lane, load `kanban.md` and keep every specialist session under the
same tracker. The coordinator binds the exact card even when there are no named roles or several issues.
On serial issue delivery, carry its binding into every issue's checkpoint and do not close it on an interim report. A `--budget <tier>` at the start of the task, or `budget:` in the file, sets how hard the
profiles reason (`roles.md`, Budget), and `--inherit` runs each profile on this chat's model for this run
only (`roles.md`, This chat's model). A plan profile explores and plans in its own session and the builder
builds from its plan; without one, the builder does the reading and planning too. The coordinator avoids rereading files already traced by its roles; it runs the checks and the facts.

## Run log

One log per run at `$(git rev-parse --git-dir)/cpipe/run.md`, run inside the delivery worktree. Never committed;
it survives a restart. Append, never rewrite, and start each row with the clock time (`HH:MM`), which the run
graph is drawn from (`steps/report.md`, Run graph):

- the task and every instruction from the user, word for word, the roles, the base and the worktree, and every
  card id when on the board;
- the baseline and the base worktree's path, and the paths of the plan (it holds the flow map) and the design note;
- one row per round: what changed, why, the check results;
- every workaround and everything you could not verify, with the reason;
- QA results, review findings and what you did with each;
- the misses and learnings written.

The plan has its own file beside it, `plan.md`, so a builder reads the plan and not the whole log. Beside both is
`now.md`, rewritten as the run moves: at most 25 lines, plus the instructions. Its first section is
`## Instructions`: the user's instructions word for word, one per line as `- [ ] <their words>` (not yet) or
`- [x] <their words>` (met); the run text `/cpipe` puts before the task is cpipe's, not theirs. Then `## `
sections for the
current step and its next action; the processes running (process id, log or reply file); the roles line; the rules
taken from user skills; and the open items. Every reply that ends a turn (a wait, a pause, the report) first
writes its line in `now.md`'s current step: that write is what lets the run's gate check the turn's end.
Rewrite it once per step, as one patch in the same reply as the step's first tool call, and in the reply that
ends a turn; a process that starts or finishes in between goes in at the next of those, never in a write of its
own (each write is a reply that resends this whole chat). It is what you read to resume, instead of the whole log.

## Facts

Use `python3 <skill dir>/bin/cpipe.py <command> …` from the worktree for exact answers, never judgment.
Load `facts.md` **before first using a helper whose syntax or evidence rules are not in context**, not at startup.
`active` registers the run and pins its rules and instructions; `cost --start` captures usage before role work.
`results` reads runner output; `compare` classifies every failure by name; `track` records conditions and proof.
`gate` says FIX (do the work), WAIT (a running job), SPEC/ASK (spec questions), NEEDS-USER (their action) or PASS
(the checklist is settled). `ci` waits outside the model; `report --check` verifies the filled report and closes
the run. `brief`, `rounds`, `port` and `lanes` supply role queries, counts, parity and parallel-run facts.

Every user instruction and Done when goes on the checklist. `implemented` means code exists but proof is still
owed: it stays open. `done` means the outcome was verified, not just its implementation. `not-verified` needs
`machine: <what this machine cannot run>` and appears as an exception in the report, never a successful proof.
`skip` is only `n/a:` or legacy `machine:`; never drop an instruction or weaken a test. `user` is only for an
action reserved for them, with evidence; unresolved behavior questions stay work or use the sourced spec procedure.
Long checks use `bin/check.sh`: it saves full output and returns the actual exit status, with a short tail.
Never pipe a check into a display filter and mistake the filter's exit code for the check's.

## After a compaction

When the chat is compacted, the step files and skills loaded so far are dropped, and the compaction notice may ask
you to reload every skill this chat ever loaded. Do not: that refills the context and brings the next compaction
within minutes. The run's rules, the user's instructions and the open checklist items stay in the system prompt
(Facts, `active`). Read `now.md`, reload only the bootstrap and the active step’s file (from the plugin's directory when
`skill_view` returns no text, Flow), and continue. The roles, the plan's questions from the learnings and every
file you read are in the run log or the plan. Read a file again only for the lines the next action needs.

## Learning

cpipe learns from every miss: a learning is one line that adds a check, a place to look or how the user wants
something done, kept under the Hermes root. Where they live, how they are read, written and retired, and feedback:
`skill_view(name='cpipe:run', file_path='learning.md')`, loaded when explore reads them, when a miss is found and
at the report, never before.

## After the report and Continue

After reporting, or when a user resumes a delivery, load `follow-up.md` for the matching procedure. A new request never inherits prior publication authority.

## Limits

On the first failing check, repeated miss, replan or stalled run, load `recovery.md` and follow its limits. Keep the one-builder default, independent review, failed-example tracking and final evidence gates. A retry changes the diagnostic or fix, never the approval boundary. Unchanged work is not another attempt.

## Guard rails

**Scope**
- Work only in the delivery worktree. Never edit the user's own checkout, other branches or other worktrees; the
  exceptions are the base worktree set up adds for the baseline and removing cpipe's own merged worktrees there
  (`steps/setup.md`).
- Stick to the scope: change only what the plan's scope names. If the scope must grow, say so in one line and note
  it in the run log. A scope or "smallest fix" bounds what changes beside the goal, never the goal: what the goal
  needs is in scope. A large refactor the goal does not need is a recommended follow-up in the report; one the
  goal needs is asked with your recommendation, never dropped (`steps/review.md`, A large refactor is asked).
- Format and lint-fix only the lines the change touches. Never reformat files or the repository, even when the
  formatter's baseline is red, unless the task asks for it.

**Safety**
- Never merge, push, open a pull request, deploy or message anyone unless the user asked for it in this work.
  When they did, do it once its condition holds (`steps/publish.md`).
- Never put credentials, tokens or secrets in code, commits, logs, briefs or the report. Never print `.env`
  contents.
- Never run destructive commands outside the worktree (deleting data, resetting branches, dropping databases),
  apart from the set-up tidy-up and removing the base worktree.
- Never add AI attribution to commits or pull requests.

**Honesty**
- Never report a check as passed that you did not run and read on the current tree.
- Never skip, weaken, delete or mark as expected-failure a test to make a check pass.
- A profile's "done" is a claim until you have checked it yourself.

**Cost**
- Consume the completion reply already returned; read a narrow reply file only when it points there. Do not
  reload logs, `now.md` or the plan just to acknowledge it. Update state at the actual step transition (Run log).
- With a build profile, this chat reads only the code needed to choose or recheck the route, and reads `plan.md` only by the sections it
  needs: the planner or the builder explores it once per run (`roles.md`, How the work is split). Without one,
  read once, in explore; after it, read code only as the diff and the lines a finding or a failure names.
- One session per role per worktree: every follow-up, the next delivery and a later run there resume it (`roles.md`,
  Follow-ups).
- Code is handed back only when it builds: the builder runs the build or typecheck and the narrow tests before
  it replies (`steps/build.md`).
- Review and QA rounds are capped (Limits); the checks, not another round, prove fixes for checks, compile
  errors, conflicts and the cleanup.
- The project's own commands for checks: no scripts, harnesses, receipts or manifests of your own around them,
  and no test runs on other trees (`steps/verify.md`).
- Narrow tests while building; every verify runs the task’s required local checks. Hosted CI is not local proof: it is checked as its own stage once local work is done (`steps/publish.md`). Rebuild only after build inputs change (`steps/verify.md`, Fast checks).
- A profile's result is its output or its reply file (`roles.md`); never search its session history for it.
- A step that does not apply, or mechanical work (format, commit, pull request body, a rebase without
  conflicts), gets no profile (`roles.md`).
- Long output to a file, the tail in the chat (Run log). Each user skill loaded once per run, at the step that
  uses it. Git output that grows with the repository (worktrees, branches) is filtered before it reaches the chat.
- The baseline runs in its own worktree, so the build never waits for it; every background job has a time limit
  (`steps/setup.md`).
- After the context is compacted, reload only the bootstrap and the current step’s file, never the list of skills the
  compaction notice gives (After a compaction).
- The roles file and the learnings are read once, in steps 1 and 2; their content is in the run log and the plan.