# cpipe: the plan step

Steps 2, 4 and 5 of `cpipe:run` (set up is `steps/setup.md`, design `steps/design.md`). Spend the reading here,
once, so the build does not repeat it. A plan profile does these steps in its brief and the builder builds from
its plan; with a build profile and no plan profile, the builder does them in its first brief and builds right
after (`roles.md` in `cpipe:run`). What they say to record in the run log, the profile writes in `plan.md`.

## 2. Explore

A plan profile does this step, or without one the builder. With an `explore` profile and neither, have it map
the code (`roles.md` in `cpipe:run`) and read the lines around each place it cites to confirm. Otherwise do it
yourself:

1. **Instructions.** Read the project's agent and contributor instructions (`AGENTS.md`, `CLAUDE.md`,
   `CONTRIBUTING.md`, the README's development section). They win over these skills where they conflict, except
   for the guard rails in `cpipe:run`. Read the learnings and the project's lessons too (`learning.md` beside
   `cpipe:run`: the version check, then Reading), once: each one is a check or a question this run must answer.
2. **Code.** If you have a code index or code-navigation tool, locate the code with it first. Read the code the
   task touches and the helpers you could reuse. Find the closest existing code that does the same kind of thing
   (a sibling route, component, job or test) and note how it handles errors, logging, data access, validation
   and naming: the build follows it. For a change people see, find where the same kind of thing is shown today
   (the list it joins, the form, the report, the related features) and its format: fields, labels, layout,
   components. Each image the user sent shows the place and the look. The change goes there, in that format
   (`spec.md`, Where it shows). For each thing the change outputs or does, read the existing feature of the same
   kind end to end: every field its message or page carries, its template, whose time zone and locale it uses and
   its fallback. Each is an L line (`spec.md`, Like). Skip code that is not on a path below.
3. **Flow map.** Trace every path through the code you will change, end to end, so nothing breaks out of sight:
   - **Entrances:** everything that reaches it: routes and endpoints, pages and UI actions, jobs, event and queue
     handlers, CLI commands, other modules and packages. Search for every usage across the whole repository, not
     only the direct callers.
   - **Exits:** everything it produces and who consumes it: responses and their shape, data written, events
     emitted, UI rendered, and the code on the other side that reads them (the client of a server change, the
     server of a client change, other services, shared types, generated clients).
   - **Guards on the way:** authentication, permissions and roles, tenancy, feature flags, validation, rate
     limits. Note which role or state may do what, on both sides (the server's check and what the client shows
     or hides).
   - **Work in flight:** open pull requests against the same base that change these files
     (`gh pr list --base <base> --json number,files`, filtered to the files on this map). Read what each one
     changes on these paths: the plan builds on behavior that may land first, and its tests do not assume a base
     that one of them is about to change. Name them in the run log; Merge (`steps/publish.md`) updates onto what
     lands first.
   - **Behavior today:** a table of what happens now, read from the code on both sides of each boundary, not
     from the request. One row per actor and case: each role, the owner and a stranger, signed out, a job or
     another service, another client or page; new data and the older shapes still stored. Each row has the path
     and today's result (allowed or rejected, shown or hidden, the response and what the caller does with it),
     with file and line. A rule that lives on one side only (a permission the client enforces by hiding an
     action, validation only in a form, a limit one job applies) is today's policy: record its exact
     conditions, special cases included, and make each caller that does not pass through that side a row too.
   - **Why it is there:** for each check, condition or odd-looking line the change removes, tightens or moves,
     the reason it exists (`git blame -L <lines> <file>`, then `git log -1 --format='%h %s%n%b' <sha>` for that
     commit's message and pull request, never its whole patch), and who relies on it. Recent fixes and reverts
     in these files (`git log --oneline -20 -- <files>`) are risks: regressions return where a bug was fixed
     before.
   Record the map with paths and line numbers. A path you cannot trace is a risk in the plan.
4. **Premortem.** Imagine the change shipped and something broke that the task never mentioned. List the most
   likely ways, looking through each lens that applies:
   - **Contracts:** API, schema, types, config, file formats, URLs, and anything a caller can observe: status
     codes, error text it matches, a field missing or null, order, defaults. Old clients, old data and old config
     still work; during a rollout the old client meets the new server and the reverse; after a rollback the old
     code still reads what the new code wrote. A contract changes by adding (the new beside the old, callers
     moved, the old removed later) unless the request asks to break it.
   - **Data and state:** existing records as stored, not as the types say (ids, dates and time zones, numbers,
     nulls, older values and shapes), migrations, caches and sessions holding old results, concurrent or
     repeated runs, partial writes.
   - **Who and where:** each role, tenant, locale, time zone, platform, device, feature-flag state, environment.
   - **Failure paths:** errors, timeouts, retries, empty and huge input, a dependency down, and a new error a
     caller handles wrongly (a denial that signs the user out, a retry that loops, a crash instead of a message).
     A success status whose body is empty, partial or for another record. A step after a write that throws, so
     the write is done but the caller is told it failed, and a retry writes again.
   - **User-facing:** loading, empty and error states, navigation, accessibility, wording.
   - **Sequences:** what the user does next, through the real screen or API: retry after a failure, submit twice,
     cancel then open again, open another record in the same screen or dialog, go back, refresh, a second tab.
     State kept from one attempt (ids, uploads, flags, drafts, a cached response) belongs to that attempt and
     that record: walk each sequence and say where it is kept, cleared or reused.
   - **Concurrency:** two requests, jobs, workers or tabs at once: check-then-write, read-modify-write, double
     submit, a retry that repeats a side effect, ordering between async steps, a missing lock, transaction,
     unique constraint or idempotency key, shared mutable state across requests.
   - **Resources:** each connection, pool client, transaction, file, stream, listener, timer, subscription or
     child process the change opens is closed on every path, errors included; pool size and timeouts under load;
     caches, maps, queues and retries have a bound; nothing grows per request or per render without a limit.
   - **Performance:** queries in loops (N+1), a new query without the index it needs, unbounded results without
     pagination or a limit, blocking or synchronous work on a hot path, work repeated on every request or render
     that could run once, payload size, the cost as the input or the data grows.
   - **The learnings and the project's lessons**, the areas of past misses, and anything its instructions warn
     about.
   Each risk gets a check (a test, a command or a QA step), or a one-line reason it cannot happen here, citing
   the code. These are prompts, not a form: find the risks this change has, including ones no lens names. Name
   each risk's class, not only the instance: where else the same mechanism lives (the other callers of a shared
   helper, the other routes past the same missing check), so the plan covers them together.
   **Why does the problem exist?** For a bug, a failing check or a request to change behavior, ask what lets it
   happen at all (a validation layer that is missing, a rule kept on one side only, a helper used wrongly, a
   contract nobody owns) and plan the change at that level, so every caller is covered by one fix
   (`steps/build.md`, Root cause).
5. **Checks.** From set up's commands, pick the narrowest one that covers the change (one file, a filter), plus
   the build or typecheck, plus the related-tests command for the changed files (record all coverage the task requires).
6. **Check dependency readiness** only before a command that needs the installed packages. Read code and
   trace callers while setup runs. Use the current install log and job from the brief: exit 0 means ready;
   a nonzero exit means recover that failure now (`steps/verify.md`), not wait for a success marker. If no
   install is needed, proceed immediately. If it is still running, continue independent work or wait on
   that job with its original deadline. A missing log or expired job is not success: inspect setup rather
   than starting a second install. Do not wait for unrelated baseline checks.
7. **Kind.** bug, feature, refactor, chore, port, hotfix or review (`cpipe:run`). Load the playbook. If the branch
   type from set up does not match the kind, rename the branch now.
8. **Reproduce** (bug and hotfix). Before planning, prove the cause: write the failing test in the worktree (the
   playbook's steps 1 to 3), run it, and record the RED output and the cause it proves. The plan
   is built on that cause, not a guess; a cause you cannot prove yet is a risk in the plan with the check that
   will prove it. When the user asked for a draft pull request first or for incremental pushes, this
   test is the draft's first commit: commit and push it, and open the draft now (`steps/publish.md`, Early draft).

## 4. Decide the open questions

Write `spec.md` from the request and any planning the user did in the chat before the run, add each R, C, D and L
line to the checklist, and reconcile it with what explore found
(`skill_view(name='cpipe:run', file_path='spec.md')`). A plan the user made first is the spec, not this plan:
step 5 still runs on the plan profile. With `--spec`, use the spec already agreed in the owning chat
(`spec.md`, --spec). Keep independent work moving (`lifecycle.md`, Unattended).
List what the request leaves open: a product decision, which of
two behaviors is wanted, which base or tenant, an external system you have no access to. A question one of the
user's instructions answers is not open: apply the instruction. Settle each of the others from the
request, the code, the project's history and the conversation: pick the most likely answer, and of two equally
likely ones the more reversible. Each becomes an assumption in the plan with a one-line reason. One whose answers
change what the user would see, with nothing to settle it, is also asked as a spec question without building
anything that depends on the answer (`spec.md`, Asking mid-run). Something only
the user may do (credentials, destructive actions, an unasked push) is left out of the scope and goes in the
report.

A fix keeps every feature working. When a risky path has to change, guard it (a safe client, limits, validation,
an allow list) and keep what the user sees; turning a feature off or hiding it is a step only when the user asked
for it. Of two ways to fix, never pick the smaller one because it drops a feature.

## 5. Plan

A plan profile writes the plan, and the builder (or you, without a build profile) builds from it, correcting what
the code contradicts. With a build profile and no plan profile, the builder writes the plan and builds from it in
the same brief. Write the plan to `plan.md` beside the run log (the run log names it). It is the builder's
instructions and is resent with every build reply, so it holds facts in this format and nothing else: at most
14,000 characters (`wc -c`), existing code cited by path and line and never quoted, no sections the format does
not list.

- **Goal:** one sentence, in the user's words.
- **Kind** and playbook.
- **Base** (branch and commit) and **worktree**.
- **Scope:** the exact files to change, new ones marked `(new)`. **Non-goals:** what you will not touch.
- **Flow map:** the entrances, exits and guards from explore, with paths and line numbers.
- **Behavior change:** the behavior-today table with an After column. A row changes only when the goal or one of
  the user's instructions asks for it; name which. Every other row keeps today's result. A rule the change puts
  where it did not live before (a server check for what only the client enforced) copies today's conditions from
  the side that held it, so only the rows the request names change. Where the request's picture of today
  differs from the code, the code wins and the difference is an assumption. A change to how existing data is
  read, written or returned that the goal does not need (a different query style, a projection, dropped
  schema defaults, a new reread) is a row too, or it is not made.
- **Approach:** the standard way to do this, from the first source that has one: how this codebase already does
  it (path), else the documented way of the framework or library at the installed version (its docs, types or
  source in the dependency folder: cite which), else the language's or platform's standard. A change that plugs
  into another system (an agent runtime, a host app, a server, a plugin host, an API) uses that system's own
  extension point for it (its hooks, context or prompt providers, events, settings, public API): find it in the
  system's docs or source, wherever that lives on this machine, and cite it, before planning. Then each idea the
  change rests on, with its source, why, the alternative avoided and the problem it would have caused, and the
  trade-off. A step away from the standard way names the reason it cannot apply here; a workaround is never the
  plan (`steps/build.md`, Standard approach). The report's Approach table is built from this
  and the assumptions.
- **Runtime needs:** each capability the design relies on beyond plain code (a database feature such as
  transactions or a specific index, a queue, a service, a version, an environment variable), with the source
  that confirms the project's local and deployed setups provide it (a path in its config, docs or compose
  file). A need that is unconfirmed is replaced now by a design that does without it; never build on one and
  discover it at release. `none` when the change is plain code.
- **Writers:** for each record or collection the change guards or validates, every path in the repository
  that creates, updates or deletes it (search the whole repository for its model, table and route, not only
  the feature's files), each with path and line and marked `in scope` or `known gap`. A guard that one writer
  skips is not a guard: a writer the goal needs guarded is in Scope now, never found by review later. `none`
  when the change guards no stored data.
- **Enforcement:** for each guarantee the change adds (a check, a relationship, a uniqueness, a limit), where it
  holds when two requests race: the predicate inside the write's own filter (a conditional update), a unique
  index, or a single record that owns the relationship so one atomic write keeps it. Prefer a design where a
  single record owns the guarantee over one that keeps two records in step; coordination across records (a
  transaction, a lock, a queue) only when no single-record design meets the user's words and Runtime needs
  confirms it. A check read before a separate write is named as such, with the actor who could win the race.
  `none` when the change adds no guarantee.
- **Known gaps:** problems found while exploring that this change leaves as they are, each with path and line
  and why it is out of scope (it is older than this change, or the goal does not name it). The reviewers get
  this list; a finding that matches one goes to the report, not into another round. `none` when there are none.
- **Acceptance:** numbered `A1`, `A2`…, each one rule in the form `When <trigger, state or input>, <who or
  what> <observable result>`, including the design note's states and, for a mockup, its listed values at each
  width as rules QA can measure. Each edge the premortem keeps (an empty or
  wrong response, a failure after the write, a retry, a cancel and reopen) is a rule of its own, never a clause
  of another, so each gets its own test.
- **Must not change:** numbered `M1`…; for each row of the behavior table that keeps today's result, each
  entrance, consumer and guard in the map, and each behavior the user's instructions say to keep, the behavior
  that has to stay, with the check, test or QA step that proves it. An
  existing test or check that already covers it is named, not duplicated. A change that adds a check or guard
  lists the states real data can be in, not only a clean fixture: a reference to a record that was deleted (look
  for deletes that leave references behind), legacy shapes, empty or missing fields, and for a tenant or owner
  check, a record stamped with a group its subject has since left and a subject or actor in no group. For each,
  every actor who can do the action today and still must, each with its test.
- **Risks:** numbered `R1`…; the premortem, each with its check or the reason it cannot happen. A new test only
  where nothing existing would catch the break.
- **Tests:** the new tests, each with the break it catches: the line or behavior that, when broken, makes it
  fail. Before adding one, look for an existing test that already fails on that break; then it covers the item
  and nothing is added. Extend an existing test before writing a new file. A test that fails on no realistic
  break of this change is not planned (rendering a constant, a getter, the framework, a mock returning what it
  was told). Fewer, sharper tests over many. Cases come from the behavior table: one per class of input or actor
  that gets a different result, plus the values at each boundary. A table with many rows (a permission matrix)
  becomes one table-driven test written first with today's results, passing on the base; the build then edits
  only the changed rows to their After results, so the test's diff is the behavior change. A test of code that
  crosses a boundary (a database query, an HTTP call, auth middleware) goes through the real layer or the
  project's in-memory version of it; a mock of the code under change proves nothing. A test reaches the change
  from an entrance in the flow map, the way the user or caller does (the UI action, the route, the job), in the
  order the user's sequence takes: never internal calls in an order no user can produce. A parser, validator,
  serializer, converter or other code with a wide input space also gets one property test (a round trip, an
  invariant, the same result as today on inputs the change must not touch) when the project already has a
  property-based testing library; never install one.
- **Checks:** the exact commands, with the baseline result of each (or `running` while it is not back).
- **Steps:** the build, in the playbook's order, one behavior per step, written so a builder who has not read
  the code, on a model weaker than yours, can follow it without guessing. Where the step's code is not obvious
  from its Do line (a signature, a condition, a query, a state change), write that new code as a `Code:` block of
  at most 8 lines in the codebase's own style, so the builder types it in rather than designing it:
  ```
  S1  <path>  <function, class or line it changes>
      Do: <add | change | remove | move | extract> <exactly what: names, values, conditions>
      Code: <optional: at most 8 lines of the new code>
      Test first: <test file> <test name>, fails now because <reason>; or covered by <existing test>
      Verify: <narrow command from Checks> -> <expected result>
      Covers: A1, M2
  ```
- **Assumptions:** each with its one-line reason from step 4.
- **Deliverable:** a local commit on the delivery branch (default), or a draft pull request if asked.

### Plan gate

Before building, run `cpipe.py plan-check <run dir> <worktree>` and fix every FIX it prints (missing sections,
coordination with no confirmed runtime need, steps without Verify, acceptance rules no step covers, Scope paths
that do not exist, size). Then check the plan item by item and fix every no. It is your own check, never a stop:

- Every step's path exists (`git ls-files <path>`) or is marked `(new)`, and every function or class it names is
  found in that file (`grep -n`).
- Every Do line says exactly what changes. None says "as needed", "if needed", "make sure", "improve", "clean
  up", "etc.", "appropriately", "TBD", or leaves a choice open: decisions belong in step 4.
- Every step has a Verify command from Checks with its expected result.
- Every step whose code is not obvious from its Do line has its `Code:` block, at most 8 lines.
- Every `A`, `M` and `R` is in some step's Covers, or names the existing test or check that covers it (a risk
  may instead give the reason it cannot happen).
- Every Scope file is in a step, and every step's file is in Scope.
- Every row of the behavior table either changes with the request's words that ask for it, or is held by an
  `M`. Every actor and caller that reaches a changed path has a row, not only the one the task named.
- No step leaves a file over 4,500 tokens (its size now, `wc -c` / 4, plus what the step adds) except by the
  import and call into a new file: the new code goes in a new file the step names (`steps/verify.md`, File size).
- Each step depends only on steps before it.
- Every idea in Approach names its source (a path in this codebase, or the installed version's docs or types),
  and no step is on the not-standard list of `steps/build.md`, Standard approach.
- For each automated acceptance example, bind the checklist item to the normalized test name as soon as it exists (`track <run dir> bind <id> <check> "<exact test ID>"`). Keep manual QA as an observation, not a pretend automated test.
- Runtime needs is `none` or every need cites where the project's setups provide it.
- Every writer in Writers marked `in scope` is in a step; every guarantee in Enforcement names its mechanism;
  every Known gap names why it is out of scope.
- Every acceptance rule has the `When … <result>` form and is covered by a test that starts at an entrance.
- Every L line has an acceptance rule per field and context it matches (each field in the output, the time in
  the zone the existing feature uses), and its test runs with data in a zone other than UTC and the machine's.
- The plan is at most 14,000 characters and has only the sections above. Over it, cut prose, quoted code and
  repeats, and merge steps that change one function, until it fits.

**Second opinion.** With a review profile, a plan of 6 steps or more, or one that touches authentication,
permissions, tenancy, payments, deletion, migrations, concurrent writes or the shape of stored data, gets one
read by the review profile before the first build (`roles.md`, plan review). A design flaw found
here costs one plan edit; found in code review it costs build and review rounds. Sort its findings as
`steps/review.md` does (a finding is not a requirement; an older problem is a known gap). Whoever wrote the plan
revises `plan.md` once for every **act** finding, adds the rest to Known gaps, and reruns `plan-check`. It is one
pass, never a stop and never a second plan review.

When a profile wrote the plan, run `plan-check` yourself before the first build brief; a FIX resumes the plan
session with only the FIX lines, never starts the build. Post the plan's goal and step count in one line
together with your next tool call and start building; do not wait for approval.
If the user steers mid-run, revise `plan.md`, note why in the run log and continue. If the user cancels, remove the
worktree and branch you created (nothing is committed on them) and the base worktree.

## Rules

- Nothing outside the worktree changes in these steps; exploring is read-only.
- The plan is the builder's instructions: exact enough to follow step by step without re-reading the code.
- Every acceptance criterion must be checkable by a test, a command or a QA step.
- Every constraint and acceptance criterion names the instruction it serves, in the user's words. The plan
  adds no guarantee they did not ask for: a test proves what the instruction says, never a stronger property,
  and the design is the simplest one that meets them. A limit no instruction carries is an assumption, never
  a constraint.
- Every new test must name the break it catches (Tests above); no test is added for coverage alone.
- Never stop to ask: every open question ends as a recorded assumption, and only a spec question is put to the
  user, without waiting (`spec.md`).

## Done when

The flow map and the premortem are recorded, `spec.md` is reconciled, and the plan with its must-not-change
list, risks, assumptions and
steps passes the plan gate and is in `plan.md`.
