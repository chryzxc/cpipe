<div align="center">

# cpipe

**One coding agent owns the task, from diagnosis through verification.**

A delivery workflow for [Hermes Agent](https://hermes-agent.nousresearch.com).

[![Hermes Agent plugin](https://img.shields.io/badge/Hermes_Agent-plugin-6E56CF)](https://hermes-agent.nousresearch.com)
[![Self-learning](https://img.shields.io/badge/self--learning-yes-F59E0B)](#learning-loop)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-lightgrey)](#requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Core concepts](#core-concepts) ·
[Configuration](#configuration) · [The report](#the-report) · [FAQ](#faq)

</div>

---

## Engineer v2 (default)

`/cpipe` includes the engineering instructions in the task itself. It needs a functioning host,
model and appropriate project tools, not named profiles or skill lookup. Use `/cpipe` rather than
`/cpipe:run` if the skill catalog is unavailable. Workers receive the workflow in their brief.
Missing delegation means sequential work; an independent generic reviewer can replace a missing
optional specialist, never a required one. Missing mandatory review or QA means local progress only, not verified delivery.
These are instructions to the agent, not a sandbox or a programmatic merge lock. Classic still
requires its own files and setup.

The owner uses `cpipe_delivery` to keep one current delivery per chat in the profile's
`cpipe/delivery.sqlite3`. `show` recovers the target, revision, missing cases, reviews and final
outcomes after interruption. Use short evidence references, not raw logs or secrets. Updates require
the current token. `revise` clears stale proof; `extend` adds omitted workflows and reopens review.
`finish` rejects missing receipts. The tool checks the owner’s evidence **record**, not the truth
of external results. It cannot authorize actions or change repository protections.

When Hermes calls `pre_verify` after edits, the guard can request a bounded same-turn
continuation. Without that hook (including delivery-only turns without file edits), the final
output transform can only append an incomplete notice. Neither schedules a new chat wake.
Pauses, refusals and unrelated questions must not restart work. A later turn can recover with
`show`; resume only after the blocker clears. Without the tool the owner tracks evidence in chat.

Use `/cpipe fix the empty search result and verify keyboard navigation` in a fresh chat.
The current agent investigates, plans, tests, implements, exercises the actual behavior and reports
what passed. No separate planner, builder, supervisor, role profiles or watcher are required.
After functional checks, the same engineer reviews the full diff and callers against the request.
Substantive or high-risk changes and requests for independence also require read-only review.
The owner fixes defects and repeats affected checks. A changed base or candidate requires another
review, including a fresh independent verdict when required. Project checks and approvals still apply.

- `/cpipe-spec` waits for agreement before implementation. `/cpipe-parallel` can delegate independent
  tasks to separate owners. `--inherit` keeps helpers on the same model and provider.
- Steer or interrupt through normal chat controls. This path has no persistent run registry, crash
  recovery, automatic lessons or progress polling. After interruption, recheck the working tree.
- For staged execution use `/cpipe --classic <task>`. Kanban, explicit `--budget`, feedback and
  legacy continuation use Classic. `/cpipe-stop` also parks an Engineer ledger without waking it;
  interrupt running tools separately. Use separate chats for Classic and open Engineer work.

## Classic reference

The following staged workflow, supervisor, commands and examples describe the compatibility path.
Use `--classic` explicitly for examples that show a bare `/cpipe` invocation.

## Contents

- [Highlights](#highlights)
- [Quick start](#quick-start)
- [What a run looks like](#what-a-run-looks-like)
- [How it works](#how-it-works)
- [Core concepts](#core-concepts)
  - [Graph engineering](#graph-engineering) · [Loop engineering](#loop-engineering) ·
    [Context engineering](#context-engineering) · [Cost engineering](#cost-engineering)
  - [Evidence over claims](#evidence-over-claims) · [Proof by playbook](#proof-by-playbook) ·
    [Blast-radius mapping](#blast-radius-mapping)
  - [Decide, don't ask](#decide-dont-ask) · [Independent review](#independent-review) ·
    [Supervised runs](#supervised-runs) · [Durable state and recovery](#durable-state-and-recovery) ·
    [Learning loop](#learning-loop)
- [Steps](#steps) · [Playbooks](#playbooks)
- [Configuration](#configuration)
- [The report](#the-report)
- [Files and state](#files-and-state)
- [Guard rails](#guard-rails)
- [How it is built](#how-it-is-built)
- [FAQ](#faq)
- [Contributing](#contributing)

## Highlights

- **Unattended, end to end.** The task is the last message you send. No plan approval. Open
  questions that change the outcome are batched before work starts. Otherwise the default command reports only the result or a genuine blocker.
- **Scope first.** `/cpipe <task>` traces the owner and callers. A contained fix stays in chat for one pass:
  reproduce, edit, verify and report. Required checks still apply. Larger tasks go to a supervisor that runs
  outside the gateway (launchd on macOS, systemd on Linux). It drives build, review, security and the full suite
  to the end, survives gateway restarts and reboots, and writes back to the chat only when it needs you or is done.
- **A coordinator for stuck runs.** The supervisor records elapsed time and asks for diagnosis on a failed
  build round before another blind retry, unless the round added commits and reports something new (at most twice in
  a row). Corrections go back to the builder. When the fixed rules run out (a check that keeps vanishing, no green after three
  rounds, a suite cut off before it compares, head and base that cannot be compared, the review cap, repeated CI
  failures), a coordinator agent reads the whole run, reproduces what it needs and decides: fix the check setup
  and rerun, give the builder the real cause, show the failures are the base's, re-plan, or ask you one question
  that already carries its diagnosis.
- **A completion loop, not a partial report.** On both the standard Hermes loop and Codex app-server, cpipe
  checks the registered run as the turn finishes. If work is still open, it queues the next turn with the gate's
  evidence; a “Done” line or a missing chat history cannot close the run. It changes approach when stuck and
  explicitly pauses the still-open run if recovery makes no progress. It does not queue more work after a stop,
  a checked report, a genuine user-only decision, or a wait already armed to wake the run.
- **Like the rest of the project.** For each thing a change outputs or does (a message or email, a date or time,
  a page, an endpoint, a job), explore finds the existing feature of the same kind and the spec names it in an
  L line: the fields it carries, its template, whose time zone and locale it uses. `gate` stays at FIX until the
  spec has one, and each is proven by a test and a QA step that show both outputs side by side, field by field,
  in a non-UTC zone. The review checks the same on its own.
- **Spec questions that never block.** Each run writes `spec.md`: every requirement and constraint quoting your
  words, checked against the code. Batch decisions up front. If a new question comes up, start independent
  work and ask immediately. Only dependent work waits. A confirmed delivery failure allows one retry;
  silence is never approval. Protected commands use Hermes approval.
- **Interrupted turns.** On reload or session open, cpipe checks the registered owner and checkpoint.
  If the old process is gone and the same chat can receive work, it requests reconciliation, not a replay
  of the last command. Stopped runs, unresolved approvals and unknown outcomes stay protected.
- **Memory pressure.** A batch temporarily admits at most one concurrent lane under macOS pressure or
  low Linux memory headroom. Existing workers keep their slots. The configured limit returns on recovery.
  Plan first however you like (your host's plan mode, or a conversation) and
  then start cpipe: that plan becomes the spec, the planner turns it into the builder's steps, and each spec
  line is proven and listed with its proof in the report. `/cpipe-spec` lets the chat work out the
  spec with you first, its questions put to you as choices to
  pick, after it shows you the related features it found and where the change would go; then the run delivers it
  on its own. A change people see is placed where the same kind of thing already shows, in its format, or where
  your screenshot shows, and that placement is a spec line the run proves on the screen.
- **Your instructions are the contract.** Every instruction you give, in the task or later, is kept word for word
  in the run's state, joins its checklist the moment it arrives, settles the questions it answers and wins over
  cpipe's defaults. The gate holds while one is not on the checklist, and the run is done when each one is met
  (a merge when there are no regressions included), not when the steps have run once. Each line is
  checked against what you wrote in the chat, so the run's own reading of an answer never passes as yours, and an
  answer that rules out one fix narrows how the goal is met, never the goal.
- **Tests first, proof per kind.** A bug is reproduced with a failing test before the plan is written; a feature
  shows new tests red then green; a refactor keeps the same checks green before and after. Acceptance is written
  as `When <trigger>, <result>` rules, edges and user sequences (retry, cancel and reopen) included, and each
  rule's test starts where the user does. Verify takes the fix out and checks every new test fails without it.
- **The project's own checks.** Lint, typecheck, tests and build run with the commands the project and its CI
  use, inside the delivery worktree, with honest states: pass, fail, baseline or not run here.
- **Today's behavior is the spec.** Before planning, the run records what each role, caller and kind of stored
  data gets today, on both sides of each boundary. Only what you asked for may change; everything else must
  keep working.
- **Independent review.** A reviewer that did not write the code reads the diff and hunts for regressions the
  plan missed; a second reviewer joins for security-sensitive changes.
- **A look designed before it is built.** For a new screen or a redesign, design picks one visual direction with
  your UI design skill and renders it as a mockup from the project's own fonts, tokens and components, with the
  values to match at each width. The plan makes those values acceptance rules, the builder ports the mockup and
  screenshots its page against it, QA compares its shots with it, and the design profile checks QA's shots once.
- **QA on the real surface.** The change is used the way a user would use it: the page, the endpoint, the CLI.
  It starts the app and signs in the way your own skills and notes say (a name the app runs under, the address a
  saved login fills on) before the project's defaults.
  UI changes are screenshotted before and after, at desktop and phone width, and judged by eye, including the
  pages that must not change. Whatever QA could not verify goes to the report's Test it list, never silently
  passed, and a missing sign-in or credential is named every run with the command that provides it. A pull
  request for a visible change carries the screenshots when they can be attached, and goes out without them
  when they cannot.
- **Self-learning.** Every miss teaches your install: a problem review, QA or you catch after the fact becomes a
  one-line learning for the step that should have caught it, and the report's confidence shows the measured
  record. Learnings only add to cpipe's rules and never override them, so updating cpipe keeps its fixes.
- **A graph, not a script.** Steps, gates, fork and join, bounded loops and re-entry, all written as skill text
  and run by the model.
- **Lean on tokens.** The code is explored once per run, each role resumes one session so its history stays
  cached, the chat stays thin, review and QA rounds are capped, instructions load only when a step starts, checks
  are narrowed while building, and results are reused while the tree is unchanged.
- **Your setup comes first.** Your own skills for commits, pull requests, review or UI design override cpipe's
  defaults; your Hermes profiles can take over any role.
- **As good as your Hermes agent.** cpipe sets the flow and the bar for done; the work itself is done by your
  Hermes setup. The quality of each step follows the profile that does it: its model, its persona (`SOUL.md`) and
  its skills. A designer profile with a UI design skill gives better screens, a reviewer on a strong model finds
  more, a builder that knows your stack writes code that fits. Without profiles, every step runs on the chat's own
  model and skills.
- **A floor under a thin setup.** With no skills, personas or profiles of your own, every step still has cpipe's
  defaults: a full procedure per step (plan, build, review, security, QA, commit, pull request), a stance for a
  role with no profile of yours (how a senior builder, reviewer, tester or designer works), a built-in UI design
  guide, and a headless-browser fallback for QA. A role you give a profile works by that profile's persona and
  skills alone, and your own skills win over cpipe's defaults wherever they cover a step. The report's Needs
  attention names each gap the run hit, with the profile line, kind of skill or toolset that would close it.
- **Safe by default.** One worktree per delivery, your checkout untouched, no push, pull request, merge or
  message unless you ask for it.

## Quick start

A well-defined, low-risk change uses one builder brief for exploration, planning and implementation. Independent QA and review still apply. For reported bugs, the first brief uses the actual sequence, not a simpler substitute.

### Requirements

- [Hermes Agent](https://hermes-agent.nousresearch.com) with plugin support (developed against 0.22).
- `git`. The [GitHub CLI](https://cli.github.com) (`gh`) for pull requests and for tidying up merged worktrees.
- The project's own toolchain (its package manager, test runner and build), as its CI uses it.
- Optional: Hermes profiles for the roles, and a Kanban board for `/cpipe-kanban`. Specialist sessions do not need the Kanban dispatcher.

cpipe has no Python dependencies and needs no configuration.

### Install

```sh
git clone https://github.com/chryzxc/cpipe ~/.hermes/plugins/cpipe
hermes plugins enable cpipe
```

Update with `git -C ~/.hermes/plugins/cpipe pull`. Check the manifest with
`hermes plugins validate ~/.hermes/plugins/cpipe`.

### Use

In any Hermes chat, inside or near the repository:

```
/cpipe fix the discount that disappears when an invoice is edited
```

| Command | Does |
|---|---|
| `/cpipe <task>` | One pass in chat for contained fixes; supervised delivery for larger tasks |
| `/cpipe merge\|push\|ready\|reopen\|skip <gate>\|pause\|resume\|stop\|status\|note <text>` | Your order to this chat's supervised run, carried out at once without a model |
| `/cpipe --classic <task>` | Keep execution in the chat under the same run contract |
| `/cpipe-parallel <issues>` | Each issue delivered in its own background session, up to eight at once, each reporting back here |
| `/cpipe-kanban [--parallel] <task>` | One Kanban tracking card for the entire run, with separate specialist sessions under it |
| `/cpipe-inherit <task>` | The same, with every profile inheriting this chat's model and provider for this run only |
| `/cpipe-spec <task>` | The chat works out the spec with you first, its questions shown as choices to pick; then the run delivers it unattended |
| `/cpipe-budget [<tier>\|off]` | Shows the default budget, or saves or clears it in `cpipe.yaml` |
| `/cpipe-continue [<note>]` | Picks up a run that stopped, at its first unfinished step; **continue** in the chat does the same |
| `/cpipe-restart [<step>]` | Redoes the run from that step (Explore by default) on its own roles, in the same chat |
| `/cpipe-stop` | Ends the run in this chat now: its background steps stop and your next messages are plain chat work. Saying "stop" or "don't use cpipe" does the same |
| `/cpipe-feedback <what you found>` | A problem you found after the report: reproduced, recorded as a miss and a learning, fixed as a follow-up |
| `/cpipe-learnings` | What cpipe has learned from your runs, and the problems that reached you per step |
| `/cpipe-rules [<what to change>]` | Shows your own rules for cpipe runs, or changes them in words: every run, one profile or one repository (Your rules, below) |
| `/cpipe:run <task>` | The skill itself, for chats where the command is not available |

Ask for anything that leaves your machine in the task or a later message: `… and open a draft pull request`,
`merge it if there are no regressions`.

### One run, composable options

[SKILL.md § One run](skills/run/SKILL.md#one-run) defines the workflow. The plugin inserts that section
into every delivery command, including continue and restart. Direct skill calls and individual lanes read
it there too. Change the shared section, not the aliases. `tests/test_budget.py` checks every combination.

For example, `/cpipe-kanban --parallel --inherit --spec <issues>` and `/cpipe --kanban --parallel --inherit
--spec <issues>` start the same run. Agree on the spec first, use one tracker, schedule independent issues
as lanes and keep the originating model and provider for every role. A budget only changes reasoning effort.
Each delivery uses the same evidence-based `cpipe.py route` and verification rules. A supervisor or an
existing chat can own execution, never both. A resume reconciles the existing owner rather than starting over.

The coordinator fixes routine problems directly. It asks outstanding questions before work and newly
discovered questions in the owning chat as they arise. Only work that depends on the answer waits.
No response grants permission. Status, stop and configuration commands do not create deliveries.

## What a run looks like

`/cpipe` answers with the task, the flow, a table of who runs each step and how many learnings apply.
Then the run posts one line as each step starts and ends, a progress line every 10 minutes of a long wait, and a
single report at the end:

> **cpipe** · fix the discount that disappears when an invoice is edited
>
> plan → tests → build → verify → QA + review → commit
>
> | Step | Runs on |
> |---|---|
> | plan | @planner |
> | build | @builder |
> | review | @reviewer |
> | everything else | this chat's model |
>
> - **Budget:** each profile's own setting · `/cpipe-budget <tier>` sets one
> - **Your rules:** 1 standing rule · `/cpipe-rules`
> - **Learned:** 4 rules from past runs, added to this one · `/cpipe-learnings`
>
> Runs on its own and reports here. Open questions are decided and listed in the report;
> nothing is pushed unless you asked.
>
> ✅ done · ⏳ waiting, resumes on its own · ⚠️ problem, handled
>
> A running step wakes the run when it finishes. You do not need to send a follow-up.

```
1/11 Set up · this chat · worktree, dependencies, baseline
✅ 1/11 Set up · 3 min · fix/invoice-discount, baseline: 412 tests pass
2/11 Explore · @planner · callers of updateInvoice(), the invoice API and its consumers
— 3/11 Design · skipped: no screen changes
✅ 5/11 Plan · 11 min · 4 build steps, 1 assumption, 2 learnings applied
6/11 Build · @builder · tests first, then the change
⏳ 6/11 Build · waiting on @builder · done by 2:40 PM · resumes on its own
✅ 6/11 Build · 14 min · 2 files, 3 new tests RED → GREEN
✅ 7/11 Verify · 6 min · lint, types, 415 tests, build pass
⚠️ 9/11 Review · @reviewer failed to start (provider error) · running it in this chat
✅ 8/11 QA · 9 min · 5 scenarios pass, screenshots before and after
✅ 9/11 Review · 12 min · 1 finding fixed
✅ 10/11 Clean · 4 min · last verify passes
11/11 Report · this chat · commit and report
```

The report that follows is shown in [The report](#the-report).

## How it works

Parallel batches flag overlapping file edits and favor independent work. Reviewers group related
findings across callers. Repeated defects or three consecutive rounds with findings require a new
repair or diagnostic and focused evidence, not another identical review. Quality gates still apply.

```mermaid
flowchart TD
    T(["/cpipe task"]) --> S1["1 · Set up<br/>worktree, dependencies, baseline"]
    S1 --> S2["2 · Explore<br/>flow map, premortem"]
    S2 --> S3["3 · Design<br/>states, flow, copy, mockup"]
    S3 --> S4["4 · Decide<br/>open questions become assumptions"]
    S4 --> S5["5 · Plan<br/>numbered build steps"]
    S5 -->|plan gate| S6["6 · Build<br/>tests first, one change at a time"]
    S6 --> S7["7 · Verify<br/>the project's checks"]
    S7 -->|a check fails| S6
    S7 -->|completion gate| FORK{{"side by side"}}
    FORK --> S8["8 · QA<br/>the real surface"]
    FORK --> S9["9 · Review<br/>independent reviewer"]
    S8 --> JOIN{{"findings join"}}
    S9 --> JOIN
    JOIN -->|"findings to act on (one fix round, one delta review)"| S6
    JOIN -->|nothing left to act on| S10["10 · Clean<br/>last verify on the final tree"]
    S10 --> S11["11 · Report<br/>commit, report"]
```

Every step runs on every task. A step that does not apply (design for an internal fix, QA for a docs change) is
passed with its reason in the run log. Verify and the report are always done by the chat itself: the checks and
the final word are never handed to anyone else.

A task with several issues becomes one delivery per issue, each with its own branch, worktree, commit and pull
request, run one after another and reported together. The role sessions carry over from one delivery to the
next, so the codebase is explored once per run. When you ask for parallel, each issue runs in a lane of its own
(In parallel). Issues ship together only when one cannot work without the other.

Parallel dispatch uses `skills/run/bin/lean.py batch <batch>` (read-only by default). Its optional `--seen`
receipt summarizes previously handled, unchanged questions without hiding new ones. `read` provides
content receipts for text slices. `meter <step>` and `meter <step> --since <mark>` report session counters
and deltas when available. These are advisory, not billing totals: cached reads are separate, specialist
sessions are not included, and missing counters do not block work. No model or profile settings change.

For run-wide usage, `cpipe.py cost` counts registered lane and role sessions once. Start the capture
before dispatch and finalize it once for the batch. Don’t add separate lane totals to it.
Within a turn, an identical long cpipe documentation read can return a short reminder. Read it again
to restore the full text. Changed content and new turns always receive the full result.

## Core concepts

### Graph engineering

A run is an explicit graph. Each **node** is a step with its own instructions file, loaded only when the run
reaches it. Each **edge** is a condition the chat checks on the current tree: a gate that passes, a check that
fails, findings that come back. The graph is written in the skill, and nothing outside the model picks the next
step.

- **Gates** guard the two expensive edges. The **plan gate** checks the plan before any code is written: every path
  and function exists, no step is vague or leaves a choice open, every acceptance, must-not-change and risk item is
  covered, no file is pushed past its size budget. A large or risky plan also gets one read by the review profile
  before the build. The **completion gate** searches the change before anyone reviews it: no skipped or focused
  tests, no placeholders, nothing outside the scope, no secrets, no silenced type or lint errors or empty catches,
  proof for every acceptance criterion, and every new test failing with the fix taken out. New typecheck and lint
  errors are compared with the base by id, so a base that is already red hides none of them. The builder runs the same searches before it hands back. A failed gate
  item is fixed on the spot, never a stop.
- **Fork and join.** The review only reads the code, so it starts once the narrow tests pass, beside the full
  suite and the build; QA joins when they finish. Their findings join into one fix round, followed by one delta
  review alongside a QA re-run of the items that failed; that is the last round.
- **Pass-through.** A node that does not apply is passed with a one-line reason, never silently.
- **Re-entry.** The run log is the graph's state. **continue**, a completion notification or a restart re-enters
  at the first unfinished step or unmet instruction. The report closes the run: a plain message after it is
  ordinary chat work, and only `/cpipe` re-enters, at the plan for the follow-up only.
- **One graph per delivery.** Several issues run as several graphs, one after another, sharing the role sessions,
  or one lane each when you ask for parallel.

### Loop engineering

A run is meant to be fast. Past 10 role launches or 90 minutes, `rounds` prints `OVER BUDGET`: the
coordinator stops handing rounds back and forth, finishes the smallest change the request needs itself, runs
the checks and sends one delta review. Plans name the runtime capabilities they rely on (a database feature,
a service) with where the project provides them, so a design is not built on something the setup lacks.

Loops start in planning, so the plan settles the design before any code. It lists every writer of the data
it guards, says how each guarantee holds when two requests race (preferring one record that owns it over
keeping two in step), and names the known gaps it leaves alone, which reviewers get as out of scope.
`cpipe.py plan-check` checks the structure before the build. For risky plans (permissions, tenancy, concurrent
writes, stored data), the reviewer reads the plan first and the planner revises it once.

The run loops until the goal is met: fix, verify, check the goal, and go round again. Only what the user alone
may do, or what the machine cannot run, ends it early. A bound limits one approach, not the run: reaching it
changes the approach, and an attempt that failed is never repeated. What the user alone may do is a closed list
(credentials, destructive actions, anything that leaves the machine, an approval Hermes asked for); a choice of
fix or scope never is. A checklist item is skipped only when it does not exist in the change or the machine cannot
run it, and never when it is one of your instructions. The run cannot end a turn on a question while its gate
still has work, nor on a wait while nothing it started is running: through Hermes' `pre_verify` hook, the gate's
verdict goes back to the chat, which keeps working. A continue carries the gate's verdict and the skill's version,
so the chat starts from the facts on the current rules, and every run message carries your standing answer on
scope: whatever the goal needs inside the worktree is authorized, and a limit you wrote yourself still holds.

| Loop | Bound |
|---|---|
| Build: change, narrow test, keep or undo | One change at a time; never two unverified changes stacked |
| A failing check, back to build | 3 attempts per approach, each a different idea; then a new approach |
| QA failures, back to build | Fix and re-run the failed items until they pass; a new idea after 3 rounds |
| Review, back to build | 2 full rounds; every later code change, after the report too, gets a delta review of exactly the diff since the last reviewed commit (plus a security delta when it touches security). `gate` and the plugin's ready/merge check refuse unreviewed code unless Christian orders otherwise. Review and security rounds count over the whole run, so a re-plan never starts them again |
| Fixes for checks, conflicts, the cleanup | Recheck only changed behavior and build inputs |
| No progress | 3 rounds in a row: change the approach and loop again |
| Build rounds | 3 since the last plan or review: re-plan before another, so a fix that keeps growing is cut back early. Each step prints the run's round counts, and a role at its cap gets no further round |
| Fixes that fight or chain | A fix that breaks working behavior, or two rounds whose fix raised new findings: back to the last green tree, narrower approach; the finding goes to the report |
| A role's profile | Its time budget, then the chat does the step; a card not picked up in 10 minutes counts as failed |

The ready/merge check discovers runs from the command's working directory, explicit
worktree paths (`cd`, `git -C`), and the session. Active, held and uncertain runs still
govern later chats. A verified final classic report (unchanged evidence and known
owners) or a supervised close with a recorded close time and no queued orders
releases unrelated chats only. The owning chat and its continuations still need a
delta review. Neither elapsed time nor `active --done` proves completion.

For an inactive legacy **classic** run, the user can run `python3 skills/run/bin/cpipe.py
retire <absolute-run-directory>` from this checkout in a separate interactive terminal.
Confirm by typing the full path. This explicitly releases the guard for that snapshot,
including the former owner. It refuses registered or held runs, moves no files and
keeps the receipt under the shared Hermes root in `cpipe/retired/`. Registration or
changed run evidence restores enforcement. Never confirm retirement for the user.

`--repo` alone does not locate a worktree: from another directory with
no matching session registration the hook can miss the PR. Use the PR worktree for
shipping. The hook is not a substitute for repository branch protection.

### Context engineering

The chat's context is the scarcest resource in a long run, so cpipe decides what enters it and when.

- **Load late.** Only the current step's instructions are loaded, when the run reaches the step, and only for a
  step the chat does itself: a profile loads its own. A file is loaded again only when its text has left the
  context (a follow-up or a compaction), so no step is worked from memory and nothing is loaded twice.
- **Read once.** One session explores and plans, so the code is read once per run: a plan profile on its own model,
  or the builder in the session it builds in. The flow map and the plan go to `plan.md` with paths and line numbers,
  and a builder working from a planner's plan reads only those. Each plan step is written for a builder on a
  weaker model: the exact change, its test, its check, and the new code itself where it is not obvious (at most 8
  lines), so the builder follows instead of designing. The chat never reads the project's code: it works
  from the replies, `git status`, the diff stats, the completion gate's searches, the result lines of the checks and
  the sections of the plan it needs, found by heading.
- **A short plan.** The plan is facts in a fixed format, at most 14,000 characters, with code cited by path and
  line rather than quoted, because the builder resends it with every reply.
- **Output to files.** Long command output goes to a file beside the run log; the chat reads the result lines
  or the tail.
- **Distilled skills.** Your skills are loaded once per run, only for work done in the chat and only when the
  step that uses them starts, and the rules that apply are written to `now.md` as one line each.
- **Compaction-proof.** A short state file, `now.md`, holds your instructions word for word, the current step, the
  running processes, the roles and the rules from your skills. Beside it, `track.json` holds the run's checklist,
  each item closed only with its evidence. The run's core rules, your instructions and the open items are pinned in
  the system prompt of every session of the run, so a compaction never drops them; after one, the chat reads
  `now.md` and reloads only the run skill and the current step, never every skill it loaded before.
- **One header.** The launcher puts the same header of working rules in front of every role brief (`header.md`),
  and only those rules in front of a follow-up, so no brief can drop or reword them.
- **Lean briefs.** The reviewer and security procedures live in `skills/run/briefs/` and reach a new session through the launcher, so the coordinator never loads them. A role's brief holds facts (goal, acceptance, diff, check states), not reasoning, and points
  to `plan.md` by its path instead of copying it or the run log. A fix round lists the findings themselves, not
  the reviewers' reports. A profile replies in at most 20 lines; findings, failures and corrections that do not
  fit go in a file, each in at most 5 lines, without what passed or what it did not do.
- **Lean reading.** Every reply resends all the context, so a profile reads the line ranges it needs, never a file
  twice, batches independent reads, edits and commands in one reply (a change's edits and the command that checks
  it go out together, without waiting for the edits' results), sends test output to a file with the same command
  printing only the summary and failures, and loads only the cpipe step files its brief names. Review, security
  and QA never run the suite or the build again: the brief gives their results. A diff is read by its stat, then
  each file once; the planner reads a commit's message, never its whole patch.

### Cost engineering

One builder is the default within a task; independent QA and review remain separate. Do not split a single build just because another role is available. To evaluate an opt-in read-only helper, replay the same task from the same commit in separate worktrees, with the same models, budgets, environment and acceptance checks. Let the helper trace callers while the builder reproduces the defect. Compare time to **verified** completion, uncached input, cache reads, output, rework and missed failures across all roles. Alternate trial order; report incomplete usage coverage instead of inferring savings. Do not promote a route from one fast run or a faster first patch.

Automated acceptance promises name their exact tests. A missing, skipped or failing promised test reopens verification without penalizing unrelated skips. Start a new check attempt before invoking the runner so interrupted checks cannot borrow last round’s green result. Two distinct misses on one example trigger a targeted diagnostic brief; they do not reset progress on unrelated work.

- **Fast checks.** While building, only the narrow tests run. Every verify runs the tests related to the changed
  files, never the full suite, which the pull request's CI runs; build initially and again only for changed build inputs, never
  beside another heavy job by default, with the runner's own parallel workers. Serial or single-worker flags are used
  only when the project's CI uses them. Long checks run in the background with a completion notification.
- **Same tree, same result.** Each check result carries a tree id built from the content of the files, so a
  commit does not change it; a check is not run again while the id is unchanged, and QA reuses verify's result.
- **New failures, once each.** A failure not in the baseline is rerun alone once; a pass alone triggers a rerun of the original group to catch order dependence. One with no baseline result is run once in the base worktree, and that decides it.
- **Baseline once, never in the way.** The light checks and the build run once on the base, in a worktree of the
  base commit with its own install, started in set up and running in the background while the code is explored
  and built. Only verify waits for them. Deliveries from the same base commit share one baseline, and a check that
  was already red is never chased.
- **Nothing hangs the run.** Every background job (installs, checks, profiles) runs under a time limit that also
  stops everything it started, so a hung test still ends and its notification still wakes the run.
- **The machine stays usable.** Background jobs run at low priority (on macOS also clamped to utility QoS).
  Installs, large test runs and builds run exclusively by default; independently measured checks can opt into
  the shared heavy queue described below.
- **Proven cause.** A bug is reproduced with a failing test during explore, so the plan is built on the cause,
  not a guess.
- **A thin chat.** The chat resends its whole history with every reply, so with a build profile it never reads
  the project's code; anything that needs the code is a follow-up for the builder.
- **Reproductions go to QA.** A request mid-run to reproduce or try a behavior (a browser, an emulator, a device)
  is a QA brief that runs alongside the build, never work in the chat.
- **Local test setup is done at once.** A request mid-run to set up your own testing (start the app, a test
  login, a temporary local-only edit such as skipping a password check) is done in the chat right away, exactly as
  asked and no bigger, never sent to a role. A temporary edit is named in each build brief, kept out of every
  commit and reverted when you and QA are done.
- **Few writes per round.** The builder writes a new file whole and sends one change's edits in one reply, since
  each reply resends its whole session.
- **Roles where they pay.** A profile starts cold and reads the code again, so one profile explores (a plan
  profile, else the builder, and an explore profile only without either), design gets a profile only for a new or
  changed screen, QA only where its profile can use the change, a second reviewer only for security-sensitive
  areas, and mechanical work (formatting, a commit, a pull request body, a rebase without conflicts) stays in the
  chat.
- **Code that builds.** The builder runs the build or typecheck, the narrow tests and its own cleanup before it
  hands a round back, so a compile error never costs a round.
- **Replies, not calls.** Every reply resends the whole chat, so independent tool calls go out together in one
  reply (calls run in order, so a brief and the command that starts its profile go out together), and long work
  runs in the background so its notification resumes a turn the cap ended. A profile's command prints the end of
  its log when it ends, so the notification carries the reply and no reply goes to reading it.
- **Waiting ends the turn.** While only a profile or a check is running, the chat ends its turn with one status
  line naming the latest time it ends, and the completion notification starts the next one; it never polls,
  sleeps or lists processes. Native job output or board phase changes show progress; no model wake is scheduled
  just to relay a timer update.
- **Deltas and resumed sessions.** The delta review and every follow-up see only the diff since the last one, and a
  QA re-run covers only the items that failed. Each role has one session per worktree: fix rounds, corrections,
  conflicts, the delta review, the next delivery and a later `/cpipe` in the same worktree resume it instead of
  starting cold, so most of what it resends
  is a prefix the provider has cached. Every follow-up repeats the header's working rules, so a session resumed
  after an update or a compaction works by the current ones. Profile briefs load only their step's file and skip
  the project's general guides.
- **The project's commands only.** Checks run with the project's own commands, with no wrapper scripts,
  harnesses or receipts around them. Fixes for checks or compile errors, conflicts, the cleanup and an update
  onto a moved base reuse proof only for unaffected work. A behavioral delta gets focused review and affected QA.

### Evidence over claims

Nothing counts until a command has run on the current tree and its result has been read.

- **Honest states.** Every check is **pass**, **fail**, **baseline** (already failing on the base) or **not run
  here** (with the reason and the other proof gathered).
- **Facts decided in code.** A small helper (`bin/cpipe.py`, standard library only) reads the runners' own
  machine-readable output and decides what the model must not guess: which failures are new, baseline or flaky
  and what to rerun, whether every checklist item is closed with evidence, and whether the run may report. The
  model runs what it asks for and never stops on "not sure". A port gets the list of source lines its diff
  does not contain, so a line lost inside a ported hunk shows.
- **Baseline by name.** The baseline saves the names of failing tests and lint errors, and verify compares names,
  not counts: one new failing name is a fail even when the total went down.
- **The standard way.** Every change follows how the codebase already does the same thing, else the documented way
  of the installed framework or library, else the language's standard, and the plan names that source. A change that
  plugs into another system uses that system's own extension point, never a way around it. Timers to order events,
  casts and ignore comments, disabled checks, edits to generated or vendored code, copied code, hard-coded values
  and "temporary" code are not shipped; review sends them back.
- **Root cause first.** Every failure, finding and QA item gets a Cause line (the mechanism, file and line) and
  the class of places it can happen, before its fix, and the fix goes where every caller passes through. A
  special-cased input, a weakened test, a retry, a sleep, a timeout bump or a silenced error is not a fix.
- **Claims are checked.** A profile's "done" is a claim until the chat has run and read the check
  itself. A QA failure is reproduced by a failing test before it is fixed.
- **Tests that catch something.** Each new test names the break it catches, the line or behavior that makes it
  fail. Tests that catch no realistic break (a constant, a getter, the framework, a mock returning what it was
  told) are not written.
- **Small files.** Every file the change adds or grows stays within 5,000 tokens (bytes / 4, about 500 lines), or
  the project's own size rule. New code for a file already over the limit goes in a new file beside it.
- **No shortcuts.** A test is never skipped, weakened or deleted to make a check pass, and a red lint or format
  baseline is never cleared by reformatting code the change does not touch.

### Proof by playbook

The kind of task decides what counts as proof. Explore picks the kind and loads its playbook; a task that mixes
kinds uses the stricter one. See [Playbooks](#playbooks).

### Blast-radius mapping

Before planning, explore traces every path through the code that will change:

- **Entrances:** routes, pages and UI actions, jobs, event and queue handlers, CLI commands, other modules.
- **Exits:** responses, data written, events emitted, UI rendered, and the code on the other side that consumes
  them.
- **Guards:** authentication, permissions, tenancy, feature flags, validation, rate limits, on both sides.
- **Behavior today:** a table of what each actor and case gets now (each role, the owner and a stranger, signed
  out, jobs, other clients, new and older stored data), read from the code on both sides of each boundary. A rule
  that lives on one side only, such as a permission the client enforces by hiding an action, is today's policy:
  a check added elsewhere copies its exact conditions.
- **Why it is there:** the history of each check or line the change removes or tightens, and the recent fixes
  and reverts in the files it touches.

A **premortem** then imagines the change shipped and broken, through contracts (anything a caller can observe,
old clients during a rollout, a rollback), data as stored, roles and environments, failure paths (a new error a
caller handles wrongly), concurrency (two writes at once, retries), resources (connections, handles and
listeners closed on every path, nothing unbounded), performance (queries in loops, missing indexes, unbounded
results, hot-path work) and user-facing states. Each risk gets a check or a reason it cannot happen.
The plan gives the table an After column: a row changes only where the request asks for it, and every other row
becomes a numbered **must-not-change** item, each with the test or QA step that proves it. A large table, such as
a permission matrix, becomes one table-driven test written first with today's results, so its diff is the
behavior change. The reviewer rebuilds
the before and after from the base on its own, and searches the whole repository again for any usage the map
missed.

### Decide, don't ask

A run never waits for you. Open questions (which base, which of two behaviors, a product detail) are settled from
the request, the code, the project's history and the conversation: the most likely answer, and of two equally
likely ones the more reversible. Each becomes an assumption in the report's Approach table.

Obstacles are worked around, never reasons to stop: a blocked command runs another way, a missing tool is
replaced by the project's own binary, a check that cannot run here is recorded as not run here with the other
proof gathered. Things only you may do (credentials, anything destructive or irreversible, anything leaving your
machine you did not ask for) are skipped and named in the report's status line.

A message mid-run is steering, not a stop: it gets a one-line answer, and new work either joins the plan as
numbered steps or waits for a follow-up after the report. The one exception ends the run: `/cpipe-stop`, or a
message that says to stop the run or not to use cpipe. The run is closed at once, its background steps are killed,
and the message is done as plain chat work.

### Independent review

The builder never approves its own work. The reviewer reads only a short brief and the diff, in a context that
did not write the code, and reviews for correctness, behavior before and after for each actor, proof,
regressions across the whole repository, risks the plan missed, security, concurrency and resources,
performance, and simplicity. Before a round leaves, the builder checks the same: resources closed, shared writes
safe, bounds in place, no queries in loops. Changes to
authentication, permissions, payments, data deletion or migrations also get a security reviewer in parallel,
on a brief of its own (access per actor, injection, secrets, concurrent writes) so the two never read the same
things twice. A run has one
full review, then delta-only review of changed behavior, including late fixes. The scope is
the goal, not the planned files: a finding that the change does not do what the goal says yet (a bypassable
guard, a race in the new check) is fixed wherever the fix lands, never left for you.

Every finding is given a disposition and checked against the code (by the builder, when there is one), so
nothing is filtered silently:

| Disposition | Means | What happens |
|---|---|---|
| **act** | Real, and the goal needs it fixed | Fixed in the fix round, then checked by the delta review |
| **consider** | Real, but a judgment call or a problem the goal does not cover | Listed in the report |
| **noted** | Minor or stylistic | Listed in the report |
| **dismissed** | Wrong: the code already handles it | The evidence is written in the run log |

A security finding is never dismissed without evidence, and an open one leads the report.

A finding is not a requirement: what the goal needs comes from your words and the spec. A reviewer's "should"
(bounded work everywhere, fairness under any load, volumes the project does not have) is fixed only for a concrete
case the project really has; otherwise it is **consider** and offered as follow-up work. The run sticks to the
task's scope: a problem the code already had, hardening beside the fix, and a fix that takes a large refactor (a
new transaction or lock layer, logic moved across modules) are follow-up deliveries in the report. A fix never
grows into a new subsystem you did not ask for, and a later `/cpipe` in the same worktree carries the earlier run's
instructions and spec, so a review before merge checks the change against them instead of growing it.

A port, backport or replay of named pull requests or commits measures against its source: a problem the source
has in the same form is **consider**, and only what the adaptation to the target caused is fixed. A range or list
that reads two ways (both ends, or every item between) is asked, never guessed. What a builder reports as
remaining is sorted like a finding before it becomes another round.

### Supervised runs

For an initial full route, the chat prepares the worktree and writes your task verbatim to the run's `task.md`,
then starts `bin/supervisor.py`, which a service manager keeps alive (launchd, systemd, or `setsid` where neither
exists). From there the supervisor runs the delivery on its own:

- **One builder, bounded sessions.** Rounds resume the same builder session, so it keeps what it learned. After three
  rounds a new session takes over with a handoff (your notes and answers, the plan, the latest round summaries and the
  commits), because a long session re-sends its whole history on every call.
- **Independent gates.** A quick check, the reviewer and, when the change warrants it, the security reviewer run
  against the same frozen head. After its first pass, the security reviewer reads a new head right away only when it
  had open findings or the fix touches a security-relevant path; otherwise it waits until the code reviewer approves.
  The final head always needs its approval.
- **The full suite once, compared with the base.** The base result is computed in its own tree (with its own
  install when the change edits a lockfile) and cached by base commit; only a complete result is cached. A
  failure the base already has is never the change's. A suite with no comparable result (cut off by its time
  limit, crashed, no report) is not a verdict on the code and never goes to the builder as failures.
- **Two stages.** All local work finishes on one head first; the PR's hosted CI is read only after that, as its
  own stage. A new CI failure sends the builder back and the local pipeline runs again.
- **Skipped hosted CI is non-blocking by design.** A skipped job or step does not hold up readiness or merge.
  cpipe reports it as skipped, not as a passing test or a failure. It neither adds nor waives local checks.
  Repository protections still apply.
- **Heavy work in turns.** Full suites take a machine-wide lock by default or a worktree lock on configured Linux hosts; a
  heavy check started inside another shares its turn instead of waiting on itself.
- **A coordinator when it is stuck.** When a fixed rule runs out, the supervisor starts a coordinator
  (`--coordinate <profile>`, the plan profile by default) with the whole run in front of it. It decides
  `rerun`, `builder`, `base_failure`, `replan` or `ask`; a base-failure claim is checked against the actual head
  failures. After three decisions in a row that move nothing forward, the run asks you.
- **Your word, executed.** Push, PR and merge happen only as you asked for this task (`--push each|end`,
  `--draft-pr`, `--ready-when-done`, `--merge-when-done`). Later orders go through `/cpipe <verb>` or
  `supervisor.py ctl <run dir> <verb>` and are carried out, never judged: `merge-now`, `push`, `ready`, `reopen`,
  `when-done reopen|ready|merge` (the latest replaces the earlier one), `skip <gate>`, `pause`, `resume`, `stop`, `note <text>`.

Check a run with `supervisor.py status <run dir>`; its events are in `<run dir>/logs/supervisor-events.jsonl`.

### Durable state and recovery

Each run keeps an append-only **run log** at `<git-dir>/cpipe/run.md` in its worktree: one row per round, every
workaround, every finding and what became of it. Beside it are the plan (`plan.md`) and a short state file
(`now.md`) that is rewritten at each step. None of them is committed, and they are how a run resumes.

- A chat turn has a cap on tool calls. Long work (installs, checks, profiles) runs in the background with a
  completion notification, and the notification starts the next turn at the first unfinished step.
- A turn the cap ends with nothing running posts a short pause message: where the run is, what it finished, the
  exact next action, the decision on anything open, and that your next message resumes it. Hermes sets the cap
  with `agent.max_turns`; `agent.budget_warning_ratio` (such as `0.8`) warns the run before it, so it saves its
  place and starts the next long work first.
- Recovery notices appear after the assistant's reply, including when the run pauses after repeated attempts
  without progress. The reply stays in chat history.
- A restart of the Hermes backend ends the turn; **continue** picks the run up again. Profiles and checks it
  started keep running, and continue uses their results instead of starting them again.
- A notification that arrives after the report gets one line and nothing more. A note about a kanban card the
  run did not create gets one `ignored:` line; it is never taken as the task.
- The log also marks the worktree as cpipe's: each new run removes cpipe worktrees whose pull request is merged
  and that hold no uncommitted work. Other worktrees are never touched.

### Your rules

Standing rules for cpipe runs, and only cpipe, kept apart from your Hermes memory and skills, at three levels like
`cpipe.yaml`, one `- ` line each:

| Applies to | File |
|---|---|
| every run | `~/.hermes/cpipe/rules.md` |
| one profile's sessions | `~/.hermes/profiles/<name>/cpipe/rules.md` |
| one repository's runs | `<repo>/.git/cpipe/rules.md`, shared by its worktrees, never committed |

They are pinned in every session of a run, a role's too, so a compaction never drops them, and the more specific
wins where two differ: the project's, then the profile's, then everywhere's. Each one counts as your
instruction for the run, so it can change how the run works and gives the permission a push asks for; the
task's own instructions win where they differ, and the report checks each rule like an instruction.
`/cpipe-rules` lists them; `/cpipe-rules <what to change>` changes them in words, and the chat picks the level
from what you say: `/cpipe-rules commit and push after each commit, only in this project`.

### Learning loop

cpipe is self-learning: each install gets better at its user's work.

- **Misses are recorded.** When review, QA or you catch something a run should have seen, the run logs a miss
  (the kind of change, the area, who found it, the step that should have caught it) in `history.jsonl`, and
  writes a one-line learning for that step: something to check, where to look, a state to cover. A problem you
  find after the report (`/cpipe-feedback <what you found>`, or just say it) is reproduced first; only a real
  one inside the task's scope counts, and it is fixed as a follow-up.
- **Learnings are per step, per user.** They live in `~/.hermes/cpipe/learnings/` (`plan`, `design`, `build`,
  `qa`, `review`, and `general` for how you work in any project), with optional per-profile files for what is
  specific to one profile. Facts about one repository stay in its own lessons file.
- **Every run uses them.** Explore reads them once and puts each one that fits into the plan as a check, a QA
  item or a question for review, so whoever does the step gets it. A step that let problems through in recent
  runs gets those areas checked by name.
- **Confidence is measured.** With at least five runs of the same kind, the report's Confidence line shows the
  record: `Past: QA missed 1 of 20 UI changes you checked`.
- **Core rules always win.** A learning only adds detail; it never skips a step, loosens a check, a gate or a
  limit, or contradicts cpipe's files, and the guard rails always hold. After you update cpipe, the first run
  checks each older learning against the new instructions: one the update now covers, or that conflicts with
  it, is retired to `retired.md` with the reason, so an update's fixes are never undone by a local learning.
- **Kept small.** Matching learnings are merged, a learning that failed to prevent a repeat is rewritten, each
  file holds at most 30, and one unused for 90 days is retired. Nothing is committed or shared.

A message after the report is a follow-up on the same worktree: it is reproduced, fixed, verified and reviewed,
then reported again.

## Steps

Only `cpipe:run` is registered; the steps are files inside it, so they never show up as separate commands.

| # | Step | Does | File |
|---|---|---|---|
| 1 | Set up | Finds the repository and base, moves a chat that is in no project into your project that holds the repository, creates the worktree, starts the run log, removes merged cpipe worktrees, finds the checks, and starts the installs and the baseline in a base worktree in the background | `steps/setup.md` |
| 2 | Explore | Reads the project's instructions, learnings and lessons, maps entrances, exits, guards and today's behavior, runs the premortem, reproduces a bug | `steps/plan.md` |
| 3 | Design | States, flow, copy, accessibility and edge cases of anything user-facing; for a look change, a visual direction and a mockup the build and QA are held to | `steps/design.md` |
| 4 | Decide | Settles open questions as assumptions with a one-line reason each | `steps/plan.md` |
| 5 | Plan | Goal, scope, behavior change, acceptance, must-not-change, risks, tests, checks, and numbered build steps that pass the plan gate | `steps/plan.md` |
| 6 | Build | Tests first, then the change, one verified step at a time; it builds and is cleaned before it is handed back | `steps/build.md` |
| 7 | Verify | The plan's checks with honest states, workarounds for checks that will not run, the completion gate | `steps/verify.md` |
| 8 | QA | Uses the change on the real surface, walks the acceptance criteria, tries to break it | `steps/qa.md` |
| 9 | Review | Independent review by a context that did not write the code, findings sorted into act, consider, noted and dismissed | `steps/review.md` |
| 10 | Clean | The cleanup is part of every build round; this is the last verify on the final tree | `steps/build.md` |
| 11 | Report | Commit, a draft pull request only when asked (then waits for CI), a merge only when asked and its conditions hold, the app left running, the report | `steps/publish.md`, `steps/report.md` |

Each plan step is written so a builder who has not read the code can follow it:

```
S1  src/invoices/update.ts  updateInvoice()
    Do: change the line-item rebuild to merge into the stored invoice, keeping discount
    Test first: update.test.ts "keeps the discount on edit", fails now because discount is dropped
    Verify: npx vitest run src/invoices -> 1 new test passes
    Covers: A1, M2
```

## Playbooks

| Kind | When | Proof |
|---|---|---|
| bug | Something that worked, or should work, is broken | A test that fails before the fix and passes after it; the cause found by tracing a working and a failing case to where they differ, or by bisecting to the commit that broke it |
| feature | New or changed behavior | New tests red then green, existing checks still green, behavior exercised on the real surface |
| refactor | Structure changes, behavior must not | The same checks green before and after |
| chore | Docs, config, dependency bumps, renames | Checks green, change read back |
| port | A change brought from another branch, commit or repository | Every hunk ported or marked not applicable with its reason, plus the proof of the change it carries |
| hotfix | The task says hotfix or urgent, or production is broken now | The failure reproduced and gone, narrow checks green, one review round; the root-cause work named as its own delivery |
| review | An existing change or pull request to check, no new work | Verified on its head commit, QA and an independent review, and a verdict: `✅ Approved` or `⚠️ Changes needed`; asked to fix it or make it right, the fixes are pushed to it |

## Configuration

cpipe works with no configuration. On the full route, Build, QA and Review use separate sessions on the chat's
own profile and model. A local styling fix that follows an existing pattern, leaves behavior unchanged, and has
no independent-review requirement uses one owner with focused checks and rendered QA. If later scope adds behavior
or data changes, cpipe runs the full flow for the new slice without redoing unaffected work on the same draft.

### Roles

To hand steps to your own Hermes profiles, create `~/.hermes/cpipe.yaml` (the Hermes root, or `$HERMES_HOME`
outside profile mode). Every profile's chat reads that one file, so a run started from any chat hands the same
steps to the same profiles; a profile with a `cpipe.yaml` of its own uses that one instead:

```yaml
roles:
  plan: <profile>       # explores, decides and plans, on its own model
  build: <profile>      # builds, makes every fix and cleans its own diff; plans too without a plan profile
  design: <profile>     # the designer: a new or changed screen's look and mockup
  qa: <profile>         # uses the change like a user would, where it can
  review: <profile>     # reviews the change
  security: <profile>   # second reviewer for security-sensitive changes
  explore: <profile>    # maps the code, only when no plan or build profile is set
```

Every role is optional. On the full route, Build, QA and Review run in sessions of their own: on the profile you name, else on
the chat's own profile and model, so a step never starts on a weaker model or inherits the chat's long history. The
chat stays in charge: it runs the flow and the checks, writes each brief to a file, and treats each answer as a
claim to verify. One builder session builds and makes every fix for the whole run, and the chat never reads the
project's code. Each step session has the run's rules pinned in its system prompt too, and one that reaches its turn
or time limit with work left hands off to a fresh session instead of growing further. The builder explores and plans
too, unless a plan profile does: then planning runs on the plan profile's model, in its own session, and the builder
works from its plan. Each role keeps one session per worktree.

| Role | Does | Without its profile |
|---|---|---|
| plan | Explores the code, settles open questions, writes the plan; turns a mockup's values into acceptance rules | The builder plans |
| design | The designer: for a new or changed screen, the states, copy and a visual direction, rendered as a mockup from the project's own fonts, tokens and components; after QA, checks QA's screenshots against it once | Whoever plans designs, with no mockup check after QA |
| build | Writes the tests and the code, porting the mockup instead of choosing a look; makes every fix and cleans its diff | The chat's own profile and model, in a session of its own |
| qa | Uses the change like a user; compares screenshots with the base and the mockup | The chat's own profile and model, in a session of its own |
| review | Reads the diff fresh for regressions and quality | The chat's own profile and model, in a session of its own |
| security | A second review for security-sensitive changes | Review covers it |
| explore | A read-only map of the code, only when no plan or build profile is set | Not needed |

The designer decides how a screen looks, and the builder follows it. With no design profile, whoever plans decides
the look before any code is written (the builder too, when it plans), never while building.

Whichever profile's chat runs `/cpipe`, the flow is cpipe's: that chat's persona and standing rules set its tone,
not the steps, the roles or the bar for done. A chat without a skill tool reads cpipe's files from the plugin's
folder. For each step it does, the chat looks for your skill across every profile's skills, not only its own, so a
skill kept in another profile (one for pull-request content, say) still shapes the run.

| Role | Time budget |
|---|---|
| plan | 30 minutes |
| design | 15 minutes, and 10 for its check of QA's shots |
| explore | 10 minutes |
| qa, review, security | 15 minutes |
| build | 60 minutes for a delivery's first brief, 25 for a follow-up |

The budgets are fixed. A profile that fails is retried once with a shorter brief, then the chat does the step
itself; a profile that
runs past its budget is stopped and the chat does the step at once. A failed plan profile's steps go to the build
profile instead, when one is set. Either way you are told in one line.

### Budget

The budget sets how hard your profiles reason, as the reasoning effort of every profile run cpipe starts:

| Budget | Reasoning effort |
|---|---|
| `unlimited` | max |
| `large` | xhigh |
| `medium` | high |
| `small` | medium |

Save a default with `/cpipe-budget <tier>` (it writes `budget: <tier>` in `cpipe.yaml`) and clear it with
`/cpipe-budget off`. Without a budget, each profile
reasons at its own setting. The budget only applies to the profile runs cpipe starts: your chat keeps its own
reasoning setting and no Hermes setting changes.

### Inherit the chat's model

`/cpipe-inherit <task>` (or `--inherit` at the start of a task), or asking for it in words, runs every
profile on the model and provider of the chat that started the run, for that run only. Each role keeps its own
profile, with its skills, rules and tools, and its own session; only the model changes, passed to each profile
run as `-m` and `--provider`, with the chat's speed (`/fast`) as `HERMES_SERVICE_TIER` (a Hermes that does not
read it runs the profile at its own speed). The roles file, the profiles and Hermes' settings stay as they are,
so the next run uses each profile's own model again. The launcher pins the originating orchestrator's model
and provider at registration, including for roles in parallel lanes. A resume must match both or it stops.

### On the kanban board

`/cpipe-kanban <task>` is the only Kanban command. Pass an existing card ID (and board if needed) to reuse it,
or cpipe creates one tracker. Tracking follows the same routing, including supervised full delivery. The configured specialists run in separate profile sessions under that card;
the coordinator posts phase changes and verified results there. Each role, review and retry shares the same
tracker. `/cpipe-kanban --parallel <issues>` also uses that one tracker across all lanes. The coordinator
resumes the exact card and closes it only when the requested delivery is verified. It does not take over a
live worker or replace an existing card it cannot adopt.

Every delivery uses the same `cpipe.py route` decision. Modes change coordination, not scope. For example,
a Kanban batch can contain a read-only inspection, a bounded fix and a full delivery on the same card.
Each issue keeps its own evidence, required checks and escalation on diff growth.

### In parallel

Without a flag, the issues of one task are delivered in the chat, one after another, so the role sessions carry
over and two issues that belong together can share a delivery. With `/cpipe-parallel <issues>`, or when you ask
for parallel in words, each issue gets a lane, one issue included: a Hermes sub-agent of the chat
(`delegate_task`) named `Lane <n> · <issue>`, which runs in the background, shows inside the chat, where you open
it to watch its activity, and stays out of the session list (role sessions stay hidden too). The chat is only a
status monitor and delivers nothing itself: a delivery it was already running becomes a lane that continues its
run. It starts lanes, posts each lane's report as it arrives, and writes a summary once every lane has reported.

- The chat finds each issue's repository once and hands it to the lane. When the chat is not in that repository,
  a candidate counts only when its own remote holds the branch the task branches from; the task's issues decide
  between candidates that do.
- Up to eight lanes run at once (name another number in the task, at most Hermes' `max_concurrent_children`); the
  rest start as lanes finish. Hermes' delegation config sets each lane's turns and time
  (`delegation.max_iterations`, `delegation.child_timeout_seconds`).
- A lane runs on the model Hermes gives sub-agents. When that is a pinned `delegation.model` rather than the
  chat's own, the chat posts a ⚠️ reminder at the start: with Advanced Delegation's profile routes and no default
  profile, lanes run on the chat's model. The reminder never stops the batch.
- A lane runs each role step in the background and waits on it with one foreground command of up to 390 seconds
  (`bin/wait.sh`), so a long step is never cut off by Hermes' limit on one tool call and a lane spends one short
  reply per wait, whatever terminal timeout the user's config sets.
- A lane that stops before its report (a turn or time limit, a crash, the chat stopped) is started again and
  continues its run from its files; one that stopped within five minutes waits ten before it is resumed.
- Steering for a lane goes to its `inbox.md`, which the lane reads at each step.
- A lane's run can be continued by hand in a chat of your own: that chat takes the lane over, the dispatcher no
  longer starts it, and posts the run's `report.md`. To take over a lane that still runs, tell the dispatcher: it
  stops the sub-agent and the role steps it started.
- Lanes and role steps run where Hermes asks no one for an approval and blocks the command at once. They edit
  with file tools and run scripts from files, so nothing needs one; a blocked command is done that way instead of
  retried. An action that needs you in itself is named in the lane's report, and you approve it by continuing the
  lane's run in a chat of your own, where Hermes can ask.
- `cpipe.py lanes <batch dir>` reads each lane's state from its files, so a lost notification loses nothing:
  `/cpipe-continue` picks every lane up again.
- Heavy jobs (installs, large test runs, builds) from all lanes take turns on the machine.

### Your own skills

cpipe sets the order of the steps; your skills say how a step is done. At each step it does itself, the chat looks
for one of your skills that covers that work (commit messages, pull-request content, code review, security review,
UI design, testing a web app, a project's conventions) and follows it over cpipe's defaults, including its scripts
and checks. cpipe's guard rails still apply: a skill never authorizes a push, merge or message the task did not ask
for.

### Project instructions

The project's agent and contributor instructions (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, the README's
development section) win over cpipe's steps where they conflict, apart from the guard rails. Branch names,
worktree locations, commit conventions and check commands follow the project.

## The report

The run reports once the required work is finished and verified. Hosted CI is informational unless explicitly
required; repository protections still govern merging. The report is written to the run folder's `report.md` and posted word for word once
`cpipe.py report <run dir> --check` passes: the status line and Proof facts kept, every section and cell written,
so it reads the same way every time. It is short, one line per row, and complete:

- **Status line:** `✅ Done`, `✅ Done, test by hand` or `⚠️ Done except …`; for a review, `✅ Approved` or
  `⚠️ Changes needed`.
- **Summary:** two to four lines. For a bug, what happened, the cause and the fix; for a feature, what was added
  and how; otherwise before, after and why.
- **Test it:** the app left running from the worktree when there is something to see or use, plus only what this
  machine could not verify, with steps and the expected result. Every QA gap is listed here.
- **Before and after:** QA's screenshots or output for each change you would see, shown in the chat.
- **Needs attention:** whatever is not simply done: a role that failed and who did its part instead, open or
  noted findings, baseline failures, limits, follow-ups, each with a recommendation.
- **Proof:** one line each for the tests (RED → GREEN), the checks, QA, the review (fixed findings named) and the
  rest of the eleven steps.
- **Where to look:** the two or three `file:line` spots a reviewer should read first, and why.
- **Risk:** what else reaches the changed code, how to roll it back, and what the confidence rests on.
- **Approach:** up to four choices a reviewer would question and each assumption, with why and what was avoided.
- **Run graph:** a flow chart of the whole run: each step and round with its role, minutes and result, fix
  rounds as arrows back, and retries, interruptions and stalls in red. The run folder also gets `run-graph.html`,
  which shows the flow and a timeline per role in any browser. A chat app that renders structured views (graphs,
  workflows) gets the run graph as one of those instead of a chart's source.
- **Cost:** minutes and measured usage since capture, by profile, model, provider and task: non-cached input,
  cache reads, cache writes, output and calls. Model-ledger rows separate main and auxiliary tasks without
  double counting. Setup captures private baselines; resumed roles keep their existing baselines. Missing
  attribution is marked partial, and older runs without capture are labeled lifetime selection, not exact run
  usage. Counters are not a provider bill or a claim of token savings.
- **Details:** one line: branch, commit, pull request, files, skills, learnings.

When Needs attention holds work for later, the report ends with a yes-or-no question for each separate piece of
it: each yes adds its own unassigned card to your kanban board, so nothing runs it until you assign it.
Only in your own chat, never in a lane or a scheduled run.

What went as planned is a count, not a row, so the report reads in about a minute. It never asks you to fix,
install, run, review or verify anything the run could have done itself.

<details>
<summary>Example report</summary>

```
✅ Done, test by hand: invoices keep their discount after an edit

What happened: editing an invoice dropped its discount. Cause: `updateInvoice()` rebuilt the line items
without the discount field. Fix: the update merges into the stored invoice instead of replacing it.

## Test it
App: http://localhost:3000 (worktree ../app-worktrees/fix-invoice-discount)
| # | What to check     | How                                      | Expected            |
| 1 | Discount survives | open an invoice with 10% off, edit, save | still shows 10% off |

## Needs attention
| What                              | Why it matters             | Recommended              |
| 2 date tests fail on the base too | same names before and after | a separate fix; not this change |

## Proof
✅ Tests: the bug reproduced; 2 new tests RED → GREEN
✅ Checks: lint pass · typecheck pass · 412 tests pass, 2 baseline
✅ QA: 4/4 on the running app; the invoice list unchanged
✅ Review: 1 fixed (bulk edit had the same overwrite), 1 noted
✅ Steps 1–11; — 3 Design: nothing user-facing changed

## Where to look
| Where                        | Why                                        |
| `src/invoices/update.ts:58`  | the merge that replaces the full overwrite |
| `src/invoices/bulk.ts:21`    | now goes through the same update           |

Risk: 2 routes, 1 import job · Rollback: revert the commit · Confidence: tests and QA; import job by tests only

## Approach
| Choice                   | Why                      | Instead of                               |
| Fix in `updateInvoice()` | every edit path calls it | a fix per caller: bulk edit stays broken |

## Cost
Time: 34 min
| Who               | Model  | Tokens | Cached |
| build builder     | sonnet | 0.7M   | 74%    |
| review reviewer   | opus   | 0.2M   | 65%    |
| plan, QA this chat | opus  | 0.2M   | 66%    |
| **Total**         |        | 1.1M   | 71%    |

Details: fix/invoice-discount · a1b2c3d fix(invoices): keep the discount on edit · 3 files +41 −9
```

</details>

## Files and state

| Path | Holds | Committed |
|---|---|---|
| `~/.hermes/cpipe.yaml` | The roles and the default budget, written by you or `/cpipe-budget` | — |
| `<repo>-worktrees/<branch>/` | The delivery worktree, beside the repository (or where the project's instructions say) | The delivery commit only |
| `$TMPDIR/…/base/` | A worktree of the base commit for the baseline, removed at the report | — |
| `<git-dir>/cpipe/run.md` | The run log: rounds, workarounds, findings | Never |
| `<git-dir>/cpipe/plan.md` | The plan, the builder's instructions | Never |
| `<git-dir>/cpipe/now.md` | Your instructions, the current step, running processes, roles and skill rules; read to resume | Never |
| `<git-dir>/cpipe/track.json` | The run's checklist (each step's Done when, your instructions, the merge conditions), each item closed with its evidence | Never |
| `<git-dir>/cpipe/results/` | Each check's failing names on the base and the change, as JSON, for the comparison | Never |
| `<git-common-dir>/worktrees/<name>/cpipe5/` | A supervised run: `task.md`, `run.json` (its state), `checks.json`, `results/`, `logs/` (with `supervisor-events.jsonl`) and `briefs/` | Never |
| `~/.hermes/cpipe/cache/` | Supervised runs' base trees and cached complete base results, by base commit | — |
| `<Hermes root>/cpipe/active/` | Which sessions are running a delivery, so their rules are pinned; removed at the report | — |
| `<git-dir>/cpipe/logs/` | Long command output | Never |
| `<git-dir>/cpipe/brief-<role>-<round>.md`, `<role>-reply.md` | Briefs to profiles and their long replies | Never |
| `<git-common-dir>/cpipe/lessons.md` | The project's lessons, shared by all its worktrees | Never |
| `~/.hermes/cpipe/learnings/<step>.md` | Your learnings per step, and `general.md` for how you work; `retired.md` holds retired ones | — |
| `~/.hermes/profiles/<name>/cpipe/learnings/<step>.md` | Optional learnings specific to one profile | — |
| `~/.hermes/cpipe/history.jsonl` | One line per run and per miss, for the measured confidence | — |

## Guard rails

Only when you ask for it, in the task or later:

- merging, pushing, opening a pull request, deploying or messaging anyone;
- reformatting files or the repository beyond the lines the change touches.

Never:

- editing your own checkout, other branches or other worktrees; scope that has to grow is named in one line;
- destructive commands outside the delivery worktree, apart from removing cpipe's own merged worktrees;
- skipping, weakening, deleting or marking as expected-failure a test to make a check pass;
- reporting a check as passed that was not run and read on the current tree;
- credentials, tokens or secrets in code, commits, logs, briefs or the report, or `.env` contents in the chat;
- AI attribution in commits or pull requests;
- changes to your Hermes profiles, config, skills or plugins.

## How it is built

The main skill keeps the flow, user contract and safety rules in context. Detailed waiting/recovery procedures
and helper syntax load from `lifecycle.md` and `facts.md` when needed. Role follow-ups reuse their session and
read the current acceptance contract and instructions rather than starting exploration again.

Checks can use `bin/check.sh` to save full logs and print a short tail while preserving the actual exit status.

**Linux worktree queues.** Put `worktree` in `~/.config/cpipe/queue-scope` to run independent trees concurrently
while serializing checks within each tree. All heavy flags then wait for memory, disk and pressure headroom.
Use separate leases for shared writable resources. Explicit `CPIPE_HEAVY_LOCK` selects the legacy queue instead.
See [admission](skills/run/admission.md) and [disposable scratch](skills/run/scratch.md) for limits and cleanup.

**Default heavy-work scheduling.** Use `check.sh -h <seconds> <log> <command> ...` for an exclusive turn. After profiling
the same check with its normal workers, operators can opt an independent, bounded check into two-job concurrency
with `check.sh --parallel-heavy <seconds> <log> <command> ...`. Supervised runs accept the JSON boolean
`"parallel_heavy": true` in the `full` check in `checks.json` for both base and head invocations. Leave it unset
for builds, installs, checks that share writable state, or commands that already saturate the machine. Re-evaluate
the opt-in when reusing a check manifest on another machine. Keep the same absolute `CPIPE_HEAVY_LOCK` across runs;
changing it creates a separate queue. Use a regular lock file on a local filesystem. The lock's owner uses a private
directory beside it for the two slots; if the directory or slots cannot be opened safely, the check runs exclusively.
New wrappers block admission to shared turns while an exclusive job waits on existing shared jobs. Older wrappers
still exclude shared jobs through the primary lock, but do not participate in admission ordering. Heavy checks must
not detach workers from their process group or start services that outlive the check. Shared checks cannot nest heavy
wrappers; in an exclusive check, a nested wrapper's timeout cancels the whole check. Do not mix old and new wrappers
within a check. Concurrent baselines share completed reports, not writable worktrees, and prepare dependencies in an
exclusive turn. The queue limits overlapping commands, not the number of lanes or CPU workers. Timing lines separate
queue wait from run time. Compare total batch time and peak memory pressure before enabling more overlap; remove the
opt-in to go back to exclusive runs.

The checklist distinguishes code that is `implemented` from an outcome verified as `done`. A `not-verified`
item requires a concrete machine limitation and stays visible in the final report as an exception; missing CI
records are not reported as green. These distinctions do not remove QA or independent review.

```mermaid
flowchart LR
    U["You"] -->|"/cpipe task"| P["__init__.py<br/>registers the skill and the command"]
    P -->|injects the task| C["Chat model<br/>runs the flow"]
    C -->|loads step by step| K["skills/run<br/>flow, steps, playbooks, roles"]
    C <-->|appends, resumes| L[("Run log")]
    C -->|commands| W["Delivery worktree<br/>the project's checks"]
    C -->|briefs| R["Your profiles<br/>direct or kanban cards"]
    C -->|diff only| V["Reviewer<br/>did not write the code"]
    C -->|report| U
```

The plugin's code only registers one skill and the `/cpipe` command, which injects the task into the chat with the
instruction to run the skill, plus a one-line reminder on any message you send while a run is going, so the model
treats it as steering and keeps the run moving, and a system prompt section that pins the run's rules, instructions
and open checklist items in every session of the run. It renders text and decides nothing. Everything else (the
flow, the decisions, the recovery) is skill text that the model follows with the tools it already has.

```
cpipe/
├── plugin.yaml           manifest
├── __init__.py           registers cpipe:run, /cpipe, the mid-run reminder and the pinned rules
├── AGENTS.md             rules for changing cpipe
└── skills/run/
    ├── SKILL.md          small entry point, authority, scope-based routing
    ├── supervised.md     full route: set up and start a supervised run, then relay its orders and reports
    ├── briefs5/          briefs for a supervised run's builder, reviewers, planner and coordinator
    ├── bin/supervisor.py the detached supervisor: rounds, gates, base comparison, CI stage, coordinator, orders
    ├── bin/notify.py     reaches the chat from the supervisor through Hermes' notification path
    ├── lightweight.md    read-only inspection and bounded edits
    ├── delivery.md       full flow, run log, limits and guard rails
    ├── lifecycle.md      detailed waits, steering, notifications and turn-limit recovery, loaded when needed
    ├── facts.md          helper syntax and evidence rules, loaded when needed
    ├── roles.md          handing steps to profiles
    ├── kanban.md         one tracking card, separate specialist sessions
    ├── spec.md           the spec: your words and plan, ❓ questions, --spec, proof per line
    ├── continue.md       continue and restart of a run
    ├── learning.md       where learnings live, how they are read, written and retired
    ├── contract.md       the rules pinned in the system prompt while a run is going
    ├── bin/cpipe.py      facts: check results, comparison, checklist, gate, report skeleton
    ├── parallel.md       --parallel: one sub-agent per issue, reporting to the chat
    ├── lane.md           lane ownership and handoff under the shared run contract
    ├── header.md         the working rules in front of every role brief; required criteria for each role, including configured profiles
    ├── bin/step.sh       runs one role session from its brief, under the time limit
    ├── bin/check.sh      captures a check's log and returns its real exit status
    ├── bin/limit.pl      the time limit and low priority of every background job
    ├── run-graph.html    page template that draws the run graph
    ├── guides/ui.md      how a screen looks, when you have no UI design skill
    ├── steps/            one file per step, loaded when the run reaches it
    │   ├── setup.md      worktree, installs, baseline in a base worktree, time limit, tidy-up
    │   ├── plan.md       explore, decide, plan
    │   ├── design.md     design
    │   ├── build.md      build and clean
    │   ├── verify.md     checks, workarounds, fast checks, completion gate
    │   ├── qa.md         QA on the real surface
    │   ├── review.md     independent review and dispositions
    │   ├── publish.md    commit, pull request, CI, merge
    │   └── report.md     finish and the report
    └── playbooks/        proof per task kind
        ├── bug.md        feature.md     refactor.md    chore.md
        └── port.md       hotfix.md      review.md
```

## FAQ

**Will it ask me anything?**
No. Open questions become assumptions with a reason each, listed in the report's Approach table. If one is wrong,
reply after the report; the follow-up reuses the same worktree.

**Will it push, open a pull request or merge?**
Only when you ask, in the task or later. Asking it to fix an existing pull request ("make sure there are no
regressions") pushes the fixes to that pull request. With a pull request it pushes the branch, opens a draft,
and waits up to 30 minutes for CI, fixing failures the change caused. Asked for a draft on the first commit, it
opens the draft right after the first verify and pushes each later round to it. With a merge ("merge it if there
are no regressions") it merges once the required local checks pass or match the baseline, no review finding or
QA item is open, and your conditions and repository protections are met. cpipe compares failing tests by name,
rechecks after a base update and fixes new CI failures first. A skipped hosted job or step needs no waiver or rerun.
A verified, out-of-scope failure on the base is also non-blocking for cpipe.

**Where does the work happen?**
In a new worktree and branch beside your repository, created from the base. Your checkout is never edited.
Merged cpipe worktrees are removed by later runs; the branches stay.

**The run went quiet. What now?**
Send `/cpipe-continue`. It reads `now.md` and the run log and picks up at the first unfinished step without redoing finished
ones, using the results of profiles and checks that kept running in the meantime.

**Can I steer it mid-run?**
Yes. A message mid-run is steering: its instructions join the run's contract, it gets a one-line answer, and
extra work joins the plan or waits for a follow-up after the report. A request such as "change the PR title" is
done inside the run, and the run continues in the same reply. Setting up your own testing ("start the app",
"bypass the password locally") is done right away in the chat, the way you said.

**Several issues in one task?**
Each issue is its own delivery with its own branch, worktree and commit, run one after another (or one lane each
when you ask for parallel) and reported together. The role sessions carry over
between deliveries, so the code is read once per run.

**Which languages and frameworks does it support?**
Any. It uses the project's own install, test, lint, typecheck and build commands, found in its scripts,
instructions and CI workflow.

**Do I need profiles?**
No. Without `cpipe.yaml`, the full route uses fresh sessions on the chat's model. Bounded edits, the default
for a single issue, always stay in the chat, with or without profiles. A profile lets a different model or setup take a full-route role. A review profile separates the reviewer from the builder. A
plan profile lets planning run on a different model from building.

**Can two runs share a machine?**
Yes, in different chats. Installs, test runs and builds from every run on the machine take turns, one at a
time, and every background job runs at low priority, so your own work stays responsive.

## Contributing

cpipe is skill text first; [AGENTS.md](AGENTS.md) holds the rules for changing it:

- **Skills drive the flow.** `__init__.py` only registers and adds context. No code decides the next step, calls
  a model or stops a run; change the skill text instead.
- **Keep going.** A change never adds a reason to stop or a message that asks the user to fix or run something.
- **No tool lock-in.** Describe a capability ("a code index, if you have one"), never a specific tool, server,
  skill or model.
- **Repository-agnostic.** No repository-, client- or person-specific names, paths or rules.
- **Skill format.** A description of at most 60 characters ending in a period; long material in a file beside
  the skill, loaded with `skill_view`.

Keep `version` in `plugin.yaml` and `skills/run/SKILL.md` in step, and run `hermes plugins validate .` before
opening a pull request.

## License

[MIT](LICENSE)
