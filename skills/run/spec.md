# cpipe: the spec

What the user asked for, line by line, checked against the code, and the questions where the two disagree. Every
run writes it in plan step 4 (`steps/plan.md`), from the request and any planning the user did before the run
(Planned before the run), or with the user first in chat with `--spec`. It lives in
`<run dir>/spec.md`; the plan is built from it and the delivery proves it line by line.

## Format

```
# Spec
Goal: <one sentence, in the user's words>

- R1: <a requirement: what must happen> · from: "<the user's exact words>"
- C1: <a constraint: a limit the change keeps> · from: "<the user's exact words>"
- D1: <a design decision the user agreed to> · from: <the plan file, section, or "<their words agreeing>">
- N1: <a non-goal: what the change leaves alone> · from: "<the user's exact words>"
- I1: <an inference: the run's own reading> · why: <one line: the code, history or request that settles it>
- L1: <what this change outputs or does> · like: <the existing feature of its kind, file:line> · matches: <what>

## Trace
<owner file:line, its callers, the change it needs, the size signal: plain lines, no ids>

## Reconcile
| Spec | Finding | Kind | Settled by |

## Questions
- Q1 (R2): <the question> · recommended: <answer> · until answered: <what the run builds on> · open
```

An R or C line quotes what the user wrote, copied word for word from the chat; `gate` checks the quote and
turns a line without one into work. A limit or a guarantee the user did not write is the run's reading: an I
line, which gives way when it stands in the goal's way (`recovery.md`, Limits). The plan's acceptance rules
(`A1`… in `plan.md`) each name the R they prove, and every R has one (Proven line by line).

**Where it shows.** A change people see (a screen, a list, a report, a document, a message) has a line that names
where it appears and in what existing form: one more of an existing thing (a row in the existing list, a field in
the existing form, an entry like its siblings), in that thing's format. An image the user sent shows the place:
the line quotes the words that point to it (`· from: "<their words>" and their image`) and names what the image
shows. With no image and no words about it, it is an I line: the closest existing feature of the same kind, by
file and line. A new section, panel, page, component or layout beside the existing one breaks that line: it needs
words of the user's or a D line, and otherwise it is a Two readings row.

## Like

What the user asks for is rarely all they expect: a new reminder is expected to read like the project's other
reminders, a new date to be in the zone its other dates are in, a new endpoint to fail like its siblings. Explore
finds the existing feature of the same kind for each thing the change outputs or does (a message, email or
notification, a date or time shown or sent, a page, a report, an export, an endpoint, a job) and reads how it
does it. Each becomes an L line that names it by file and line and what the change matches, read from its code:

- **Content:** every field it shows or sends (names, titles, people, places, amounts, links), its template,
  layout or component, its subject or heading, its wording.
- **Whose context:** whose time zone, locale, currency and units it uses and where it reads them (the record,
  its owner, the organization, the recipient), its fallback when that is missing, and its date and time format.
- **Behavior:** its errors and empty states, who receives or sees it, when and how often.

`gate` stays at `FIX` while a spec with an R line has no L line. Where nothing of the kind exists, the line is
`- L1: none · why: <what was searched>`. An L line is proven like an R: a test or a QA step shows the change's
output beside the existing one's, field by field, with data in a time zone and locale other than UTC and the
machine's own. A difference the user did not ask for is a defect, not a style choice.

## Reconcile

Read each R, C and N against what explore found and record every mismatch as a row, its finding cited by file
and line:

- **Today:** the request describes the code differently from what it does.
- **Conflict:** two of the user's lines ask for results that cannot both hold.
- **Two readings:** one line can mean two things that behave differently.
- **Infeasible as written:** a line cannot be met under another as the user wrote it.
- **Goal vs. non-goal:** the goal needs a change an N rules out.

Most rows are settled without the user: by the code (the code wins over the request's picture of today), by
another of the user's lines, by the project's history, or by the most likely and reversible reading. Each of
those becomes an I line and its row names it. A row becomes a question only when its answers lead to behavior the
user would notice and nothing they wrote or the code says which. Never a question about the scope, which fix,
how big the change may be or how hard to try: those are the run's (the user's standing answer in the run
message). Which things the user named is not scope but their words: a range or list that reads two ways
("#12 -> #15" as the two ends or every item between, "these PRs" after several were mentioned) is a Two
readings row, asked as a question when the readings change what is built, never settled by an I line. What
only the user may do (credentials, destructive actions, what leaves this machine) is a `user` item of its kind,
not a question.

## Asking mid-run

A question never stops the work:

1. Add it under Questions with its recommended answer, and to the checklist:
   `track <run dir> add <step> "<the question>"`, then
   `track <run dir> set <id> user "answer: R2: <the question> · recommended: <answer>"`. `track` refuses an
   `answer:` item that names no R or C line in `spec.md`.
2. Resolve known decisions before execution with one Hermes clarify form. For late questions, dispatch independent work and ask in that turn.
3. Continue only independent work until the decision is settled. Never assume the recommendation is consent.

**The answer** comes from a submitted form or explicit user steering (`lifecycle.md`, Unattended). Rewrite the line
it settles with their words as its `from:`, mark the question `answered: <their words>`, close the item
(`track set <id> done "answered: <their words>"`), and when it differs from the recommended answer, revise
`plan.md` and redo what it changes. A reply that does not answer leaves the question open.

**Nothing left but answers.** When `gate` says `ASK`, every other item is done and the run waits on the user.
Ask with the clarify tool, never as plain text: a clarify call is what notifies the user (Herm shows it as a
question to answer), a `❓` line in the chat does not. Preserve the detailed result, evidence and decision context in chat; watcher notices may only append, never replace it. Do not duplicate the form. Use one form, up to five questions per call
(batch any remaining questions separately): the question in plain words with its R or C id, its recommended answer as the first choice, at
most four choices, none for an open question. A submitted answer is the user's answer (The answer, above):
close it, finish what it changes, run `gate` again and go on in the same turn. A skipped question stays open.
A confirmed delivery failure allows one retry. Cancellation, skips and timeouts are not permission;
never repeat it in prose or re-open it on a watcher wake. Without interactive tools route to the owning
chat immediately. A Kanban tracker records the open decision; never block independent work on the card.

## Permission

A limit is never a reason to drop the goal. When the goal (or a user's instruction) needs what a rule or a limit
stops (a large refactor, a module or service past the scope, another non-review round past a cap, a limit the user wrote
themselves), the run asks once, with what it recommends:

`track <run dir> set <id> user "permission: <what the goal needs and the limit that stops it> · recommended:
<your advice and why, with its size and risk, and the smaller alternative and what it gives up>"`

`gate` treats it like a spec question (`ASK`): keep it private, continue independent work and put
the exact action and target in the clarify tool once. Never substitute it for native command approval.
Never report the goal as blocked, unresolved or "a follow-up" instead of asking. A yes is built in this run: append
their words to now.md's Instructions, then for a cap record them with `grant <run dir> <role> <rounds> "<their
words>"` so `cap` lets the granted rounds launch (and `grant <run dir> ci "<their words>"` when they said not to
wait for hosted CI). You decide what their words mean; the command checks only that they are theirs, and never ask again for what they already gave; a no
closes the item with their words and the report names what the goal is missing. cpipe's own scope paragraph in
the run's message is cpipe's, not the user's: it is never an R, C or N line.

## Planned before the run

The user may plan in the chat before starting cpipe: talking it through, or the host's plan mode writing a plan
file (Hermes: under the workspace's `.hermes/plans/`). Read that first. It is the spec's source, not the
builder's plan:

- **The user's answers and decisions** in that conversation become R, C and N lines, quoted word for word.
- **A plan file or design the user agreed to** becomes D lines, one per decision it makes about how the change
  works (where it lives, the data it keeps, the flow, what each role sees), each
  `· from: <the plan file, section>` or `· from: "<the user's words agreeing>"`. A D line binds like the user's
  words: the planner builds on it, and where the code contradicts it, that is a Reconcile row and a question.
- **A question that conversation already answered** is never asked again.

For full delivery the planner still runs (`steps/plan.md`, step 5, on the plan profile): a spec says what to build and how it
works, often not completely, and the plan fills in what the builder needs, from the code, the standard approach
and the steps. Where the plan adds a decision of its own it is an I line; where it would change an R, C or D line
it is a question.

## Proven line by line

Every R, C, D and L line is a checklist item whose text starts with its id: `track <run dir> add plan "R1: <the
line>"`. `gate` stays at `FIX` while a line has no item. The plan's acceptance rules and tests name the lines
they prove (`Covers: R1, A2`, `A2` an acceptance rule of the plan), QA checks each one the way the user would,
and the item closes with that proof (`track set <id> done "<the test or QA step and its result>"`). `report`
lists each line with its proof under Proof. An answer that changes a line reopens its item: the proof is redone
for the new line. The Where it shows line is proven on the screen, against the user's image when they sent one.

## --spec

The owning chat works out the spec before dispatch, design, planning or implementation. Use the scope trace,
not full setup. Save `Status: drafting` under the `spec.md` title so `gate` says `SPEC` until agreement.
Show the relevant existing behavior, where the change fits and the proposed requirements in Hermes clarify.
Ask up to five independent questions at once, recommendations first. Request agreement or corrections there.
Keep submitted answers verbatim; silence, cancellation and skipped answers are not agreement. Repeat only for
new decisions or revisions. If a specialist is explicitly required, honor that requirement through the shared route.

On explicit agreement write `Status: agreed` and the agreed choices in this file's format. Preserve the trace
and pass the applicable requirements to each delivery. Use `SKILL.md` Route on the agreed scope, then prove
each requirement under the selected route. Never infer publication authority from spec agreement.
