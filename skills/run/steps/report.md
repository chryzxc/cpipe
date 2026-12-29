# cpipe: the report step

A requirement recorded `not-verified` (or legacy `skip` with `machine:` evidence) is not verified here: `report` opens
with `⚠️ Done except not verified here (<ids>)`, never `✅ Done`, and the Needs attention table names each one.

Step 11 of `cpipe:run`. The commit, the pull request and the merge come first, from `steps/publish.md`;
this file finishes the run and writes the report.

## Finish before reporting

The report comes after the work is finished, not when the steps have run once. Before writing it, add every
instruction in `now.md`, each of the user's rules (`SKILL.md`, Contract) and each merge condition that
applies to `track.json` and run `gate`: only `PASS` or `NEEDS-USER` lets the report be written; `ASK` waits
for the user's answers first (`spec.md`). Check that every step in the report's Proof below would be ✅ or — and
the goal is met. For any other step, go back and loop until it is (`recovery.md`, Limits): fix every **act**
finding and
QA failure, retry a required check another way, merge when asked. A step stays open only when the run truly
cannot close it: something only the user may do, a permission asked with your advice (`spec.md`, Permission),
or a check that needs what this machine does not have. A question
about how the code should behave, a needed policy, a role's hold or blocked verdict, a builder saying a fix is out
of scope (`steps/review.md`, Fix and the delta review), or a flaky result whose cause is unknown (`steps/verify.md`,
New failures) never keeps a step open. Decide it from the user's instructions (`SKILL.md`, Contract), fix and verify. Test it is the last thing left for the user, and only when needed.

## Running app

When the change has a page or an endpoint a person can use, leave it running for them: start the app from the
worktree the way the project does (its dev script, the same setup QA used) in the background without a
completion notification, wait until it answers, and put the URL in Test it. For a command, give it ready to run.
A mobile app is left running on the device `herm_simulator` launched or attached, in the chat's simulator tab
(`steps/qa.md`, Devices and pages). When the user asks to open or show a page, open it in their default browser
(`open <url>`).
One app per delivery: stop the one this run started before (an earlier report, a follow-up) first, and use
another port if the default is taken. If it will not start, say so in Test it with the error; never ask the user
to start it. A follow-up restarts it with the new code.

## Base worktree

Once no later delivery of this run uses it, remove the base worktree set up added (`now.md`): stop what still
runs inside it (`lsof -d cwd -Fn`), then `git worktree remove --force <path>` and `git worktree prune`. A failed
removal is noted in the run log and never holds the report.

## Report

Write the report to `<run dir>/report.md`, in this order, starting from what `report <run dir>` prints
(`facts.md`): its status line and Proof lines are facts, kept as they are; you write the `<…>` cells.
If an open item requires a checked report, generate `report <run dir> --draft`, fill `<run dir>/report-draft.md`, and run `report <run dir> --draft --check`. `DRAFT CHECKED` validates current facts and formatting only: do not send it, close the run, or claim outstanding actions happened. If the item also requires commits or pushes, independently verify those before recording the combined evidence. After authorized publication actions, regenerate `report.md` from current facts and use the normal final check.

When it prints "not ready to report", that is the loop's work: do it first. Then `report <run dir> --check`:
each `FIX` is a fix to the file, and the check runs again until it prints `PASS`. Your final reply is that file,
word for word: never a summary of it, a merge note or a reply in your own shape, which the user cannot read the
same way every time. With several deliveries, one status line per delivery first, then each delivery's file under
a heading naming its issue. Its `PASS` closes the run for this chat (`delivery.md`, After the report and Continue).
When Needs attention has work for later, the report goes out with the board offer (Board offer below) instead,
except in single-card mode: leave follow-ups in the report without offering or creating another card for this run.

For a standalone board-mode run, reconcile its tracking card (`kanban.md`, Tracking card) against the verified
delivery before replying. Report a failed board write separately; don't say the card closed when it did not.
Parallel lanes leave the batch tracking card to the parent chat.

Short, and still complete: the user reads it in a minute and knows what changed, what was proven and what is
left for them. What needs the user comes first; what went as planned is a count, not a row. Plain words,
technical terms where they are precise; file and function names where they help. One line per row, cells of a
few words; no paragraph longer than three lines; no line that repeats another section; omit a section with
nothing in it. Facts only, from the run log. Name the step or role (Review, QA), never a profile; profiles,
skills and tools are named only in Needs attention, Cost and Details. Any other internal name gets a plain
description.

```
<status line>

<Summary>

## Test it
App: <URL or command, worktree>
| # | What to check | How | Expected |

## Before and after
| # | What | Before | After | QA |

## Needs attention
| What | Why it matters | Recommended |

## Decided on my own
- <what was done or skipped>: <the fact behind it>

## Proof
<one line per kind of proof>

## Where to look
| Where | Why |

Risk: <blast radius> · Rollback: <how> · Confidence: <what it rests on; the weak spot>

## Approach
| Choice | Why | Instead of |

## Run graph
<the flow chart>

## Cost
Time: <minutes> min
<the frozen usage receipt>

Details: <one line>
```

**Status line**, one of:
- `✅ Done: <goal>`: every step is ✅ or —, and no manual testing is needed.
- `✅ Done, test by hand: <goal>`: the same, plus the Test it items.
- `⚠️ Done except <what>: <goal>`: steps that stay open (something only the user may do, an open security
  finding in code this change does not touch, a check this machine cannot run). Name each, and each unmet
  instruction with its reason.
- For a review: `✅ Approved: <change>` or `⚠️ Changes needed: <what>`.

**Summary**, by kind, two to four lines with no heading:
- **bug:** **What happened**: the symptom and where the user saw it. **Cause**: the root cause, with the file and
  the mechanism (a stale closure, a race between two writes, a missing permission check), and the commit and
  pull request that introduced it, with how sure that is (`playbooks/bug.md`). **Fix**: what changed
  and why it removes the cause, not only the symptom.
- **feature:** **Added**: what the user or system can do now. **How**: the main pieces and where they live.
- **refactor, chore, port or improvement:** **Before**, then **After**, then **Why**.
- **review:** what the change does, then the **Verdict** with its reason.

**Test it**: the running app (Running app above) and only what this machine could not verify (a signed-in
session, a device, a live service, visual judgment), each with exact steps and the expected result, so the user
can run it in a few minutes. Every QA gap is in it, so nothing untested passes silently: each QA item that is
**not run here** or still fails after the last round, each screenshot pair QA could not judge, and QA that was
skipped or cut short (no QA profile answered, the app would not start, a limit reached), each with what was not
checked and why. Never a code review, a re-review, reading a diff, running a check or command, or confirming a
result: the run does those. When nothing is left, the section is one line: `None needed: <why>`, with the app
line when one is running.

**Before and after**: what the user would see change, so they can compare it in the chat without opening the
app. One row per QA pair (`steps/qa.md`): the page, state or command; before and after; QA's pass, fail or not
run here. For a UI, the before and after screenshots, attached the way this chat's instructions say a local file
or image is shown, so they render inline; where the chat has no way to show files, their paths. For an endpoint,
CLI or output change, the before and after text in short code blocks (the response, output or message), trimmed
to the lines that changed. Pairs QA could not judge come first. Omit for a change nobody sees.

**Needs attention**: everything that is not simply done, one row each, most serious first:
- a role whose profile failed, or a tool or service that blocked a step (each `Problem:` line in the run log,
  `roles.md`, When a role fails), so the user knows
  who did not do their part: **What** names the role, its profile and the exact error in a few words
  (`Review: @reviewer, provider startup failed twice`); **Why it matters** what it cost (`review done in this chat,
  not independent`); **Recommended** what clears it next time (the provider, the profile's config);
- every step that ran without a sign-in or credential it needed (QA behind a login, screenshots for the pull
  request, a live service), every run it happens: **What** names the service and what was missing
  (`QA: no signed-in GitHub session`); **Why it matters** what was skipped; **Recommended** the exact command
  or setting that provides it;
- a gap in the user's setup this run worked around, once per run it applied, each its own row: a step that ran on
  cpipe's defaults because no skill of theirs covers it (a look change on cpipe's UI guide, a pull request on
  cpipe's fallback sections); a role with no profile of its own (review on the builder's model, a look change with
  no design profile); a capability a step lacked (QA with no browser tool, on a headless script or not run).
  **What** names it (`Setup: no UI design skill`); **Why it matters** what a better setup would add here;
  **Recommended** the profile line for `cpipe.yaml`, the kind of skill or the toolset that would close it;
- an open finding, a baseline failure that stays, an unmet instruction, a step left ⚠️, ⏳ or ❌;
- **Changed after review**: only docs edited after the last review round (files, why); code is never here,
  because every code edit gets a delta review before the report (steps/review.md, Every change is reviewed);
- **consider** and **noted** findings, out-of-scope problems and known limits, and a follow-up delivery (a
  hotfix's root cause), with what you recommend and why; never only "unresolved".

Findings that were fixed are not rows here: Proof counts them. Omit the section when nothing is left.

**Proof**: what the run proved, one line per kind, numbers over words, `✅` or `⚠️` first:
- **Tests**: the bug reproduced; new tests RED → GREEN, how many.
- **Checks**: each check and its state (lint, types, the related tests with pass and baseline counts, the
  build, and any required broader coverage). Hosted CI is not one of them.
- **CI** (its own stage, after local work): the `hosted` verdict on the head, naming failed, pending, skipped or
  unavailable checks, test steps a green workflow skipped, and any base-branch failures; never counted as test
  evidence. Label skipped jobs and steps `skipped (non-blocking)` on the CI line, even when `hosted` returns
  `PASS`. Do not list the skip itself as a regression, blocker or follow-up. Report any host-enforced merge
  requirement as a remote condition, not a failure of local verification.
- **QA**: scenarios run on the real surface and how many passed; must-not-change items held.
- **Review**: findings by outcome (fixed, noted, dismissed), with the fixed ones named in a few words each, and
  the rounds run; when review and security ran on the builder's model, `same model as the build` ends the line,
  so the user sees the second opinion was a fresh context, not another model.
- **Steps**: one line for the rest of the eleven steps: `✅ 1–11` with each — or non-✅ step and its reason
  (`— 3 Design: no UI change`).

**Where to look**: the two or three places in the diff a human reviewer should read first, as `file:line` (a
link when the chat renders one) and why each matters: the core of the fix, a changed contract or shared function,
the line the review argued about, the code QA could not reach. Taken from the plan's flow map and the review.
Omit for a change of a few lines.

**Risk**, one line under it: **blast radius**, what else reaches the changed code (callers, routes, jobs,
consumers, from the flow map: `3 routes, 1 nightly job`); **Rollback**, how to undo it (`revert the commit`, or
`⚠️ the migration cannot be undone: <why>`); **Confidence**, what the result rests on (`6 tests and QA on the
running app`) and its weakest spot (`the export path is covered by tests only`), and the past record
(`learning.md`, Confidence).

**Decided on my own**: every `Decided:` line of the run log (`lifecycle.md`, Turn limits; `recovery.md`, Looping), one plain
sentence each, in the user's terms: what you did, chose or skipped, and the fact that made it the call (`Skipped
the security job: the workflow disables it for every pull request.`, `Opened the trigger to signed-in super
administrators only: no client calls it.`, `Tested on synthetic data: the real service needs credentials.`).
Never capped and never merged into Approach. Omit when there are none.

**Approach**: the choices a reviewer would question and every assumption made for an open question, at most
four rows: **Choice** the approach or assumption; **Why** the deciding fact (from the code, the request or a
lesson); **Instead of** the alternative not taken and the problem it would have caused. Omit when the change had
only one sensible way.

**Run graph**: what happened in the whole run, drawn (Run graph below): a structured view when the chat offers
one, else the flow chart.

**Cost**: `Time:` the minutes from the run log's first to last row, then the entire output of
`cost <run dir> <worktree> --final` (`facts.md`), including its interval and coverage notes. Freeze only after
work and required verification are complete, not when writing a draft or progress report. Keep the receipt
verbatim. Later `cost` reads that same receipt; a follow-up opens a new window. Keep the exact non-cached input,
cache-read, cache-write, output and call columns. Main and auxiliary task rows are separate; the total includes
both, without adding session counters on top of the model ledger.

Capture happens in setup, before role work. Older runs without capture have no exact run totals: a plain
preview may show legacy/lifetime selection, but the final receipt labels the gap and omits those totals.
Missing baselines, uncertain inherited counters, unavailable stores and counter resets
stay **partial**; never replace a gap with zero or remove its warning. Session-counter fallback cannot separate
model history or auxiliary tasks and says so. A later baseline excludes earlier work in that session. These
are recorded usage counters, not a provider bill, quota debit or proof of savings. Leave unavailable usage
out, never guess it. None of these telemetry gaps holds the delivery.

**Details**: one line: the branch, the commit SHA and subject, the pull request link, `git diff --stat` in a few
words, the user skills used, the learnings written, and `run-graph.html`.

The report never asks the user to fix, install, run, review or verify anything you could have done yourself, and
has no "next steps" or "remaining" list for the user beyond Test it and Needs attention. If you could do it, do it
before reporting.

## Run graph

Draw the run from the run log's times and the times of the files in `logs/`; a time in neither is left out,
never guessed. Two Mermaid diagrams:

- **Flow** (`flowchart LR`): one node per step and per round (`Build 2`, `Delta review`), labelled with the step,
  the role and its @profile, the minutes and the result in a few words. Arrows in the order things happened; work
  that ran in parallel branches from the same node, and a fix round is an arrow back. Retries, interruptions, a
  wait for the user and any gap over 10 minutes are dashed arrows labelled with the cause, into a node of class
  `bad`; verified results are class `ok`. At most 25 nodes: fold repeated rounds into one. Colors that read in
  light and dark: `classDef bad fill:#e5484d33,stroke:#e5484d` and `classDef ok fill:#30a46c33,stroke:#30a46c`.
- **Timeline** (`gantt`, `dateFormat HH:mm`): one section per role and this chat, a bar per piece of work, and
  each gap or stall as a `crit` bar named by its cause.

Write them to `<run dir>/graph.part` as two blocks, `<script type="text/x-mermaid" data-title="Flow">` and
`data-title="Timeline"`, after a `<p>` line with the goal, branch and date. Then
`cat <this skill's folder>/run-graph.html <run dir>/graph.part > <run dir>/run-graph.html`: the template (beside
`SKILL.md`) renders them in a browser. Details names `run-graph.html`.

In the report, show the same flow as `graph.part`, never a shorter one:

- **A structured view, when the chat offers one.** Instructions anywhere in this chat (the system prompt, or a
  note attached to the user's messages) that describe a fenced format for interactive or structured views with a
  graph, workflow or timeline block: the run graph always uses it, never a code block, whatever they say about
  when to prefer plain text. The flow becomes the graph block (each node titled with the step, the role and its
  profile; its detail the minutes and the result; each edge labelled, retries and interruptions included), the
  steps a workflow block with their states and evidence from the run log, and the run graph's text the
  fallback. Where the graph block takes a node status or an edge style, the nodes the flow marks `ok` are
  passed and those it marks `bad` failed or blocked, and the dashed arrows are dashed edges. Follow the format
  exactly as that chat describes it. Never paste `run-graph.html` into a view that
  runs offline: its diagrams load a remote script.
- **Otherwise** the flow in a ` ```mermaid ` block.

## Board offer

Needs attention rows that are work for a later delivery (an out-of-scope problem, a **consider** or **noted**
finding worth doing, an open finding in code this change does not touch, a baseline failure, a follow-up
delivery) are offered as cards on the user's task board, so they are not lost in the chat. Not offered: what only
the user can do (a sign-in, a setting, a profile's provider) and limits with nothing to change.

Only when this chat has a clarify tool and the user's board (`hermes kanban`), and is the user's own chat: never
in single-card mode, in a lane (the dispatcher posts its report), or in a one-shot or scheduled session (no one
answers). Otherwise the report is the final reply, as above.

1. **Split.** One card per piece of work that can be done and shipped alone: different files, a different cause
   or a different owner are separate cards, never one card holding two. Several rows about one fix are one card.
2. **Ask.** The report, word for word, is the text of the message that makes the clarify call, so the user reads
   it above the questions. One question per card, at most five per call (a second call for the rest), each
   standing alone: `Add to the board: <what, a few words> (<why it matters>)?` with the choices `Yes` and `No`.
   The run is over, so waiting on the user here holds nothing up (`lifecycle.md`, Unattended).
3. **Add.** For each `Yes`, write the card's body to `<run dir>/todo-<n>.md`: what is wrong or missing, why it
   matters, the recommendation, the `file:line` places, the repository and base, and where it came from (the
   branch and pull request). Then
   `hermes kanban create "<what>" --body-file <run dir>/todo-<n>.md --created-by cpipe --idempotency-key <branch>-todo-<n> --json`,
   with no assignee: nothing picks the card up until the user assigns it or starts a delivery from it. Write
   each card id in the run log. A `No`, a timeout or no answer adds nothing.
4. **Reply.** The final reply is one line: `On the board: <id> <what>, …`, or `Nothing added to the board.`

## Rules

- Never claim a state the run log does not show.

## Done when

The work is committed on the delivery branch, the run log has the final row, `run-graph.html` is written, every
`Problem:` line in the run log has its Needs attention row, and the report is posted in this file's sections and
order, never as free text.
