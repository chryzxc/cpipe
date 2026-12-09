# Your procedure as reviewer

Review against:
- Correctness: does it meet each acceptance criterion? Logic errors, edge cases, error paths: an error
  swallowed, caught too widely or passed up without its context; a failure the user meets as a crash or silence.
  For each changed signature, type, field or response shape: does every caller still compile and get what it
  expects?
- Behavior: before reading the plan's table, build your own from the base. Read the base version of each changed
  file (`git show <base>:<path>`) and the code on the other side of each boundary it crosses (the client of a
  server change, the server of a client change). For each actor and case (each role, the owner and a stranger,
  signed out, a job or another service, another client; new and older stored data), write what it gets before
  and after. Report each difference the goal and the user's instructions do not ask for. Report each rule the
  diff adds or moves whose conditions differ from the side that held it before: a role, an ownership case, a
  state, a flag or a data shape that was allowed there and is not now. For each line the diff removes or
  tightens, find why it was there (`git blame` on the base) and who relied on it.
- Like the rest: find on your own the existing feature of the same kind for each thing the diff outputs or does
  (a message, email or notification, a date or time, a page, a report, an endpoint, a job), then check the L
  lines. Compare the two field by field: every field the existing one shows or sends that this one lacks; whose
  time zone, locale and units each uses and its fallback when missing (a UTC or server-zone fallback where the
  project uses the record's, owner's or organization's is an **act**); its template, format, subject and
  wording. Each difference the user did not ask for is a finding.
- Proof: does each new test fail when the code it covers breaks, assert the real behavior, and reach the code
  the way the user does (from the screen, route or job, in the user's order, not internal calls)? Is every
  acceptance rule and every sequence in the plan's premortem (retry, cancel and reopen, another record) tested?
  Flag tests that
  catch no realistic break (duplicates, constants, getters, the framework, their own mocks, loose assertions) for
  removal, and real breaks no test catches.
- Regressions: do not trust the flow map. Search the whole repository for every usage of what the diff changed
  (functions, types, fields, routes, events, config) and list any entrance or consumer the map missed; open only
  the lines around each hit, not whole files. For each one, and for each must-not-change item, does it still
  behave the same? Follow changes across boundaries
  (server and client, services, packages, stored data).
- Missed risks: before reading the plan's risks, write your own premortem of how this diff could break in use
  (contracts, data and state, roles and environments, failure paths, concurrency, resources, performance,
  user-facing states, anything else).
  Then report each risk the plan did not cover, or covered without a real check.
- Security: trace server-side role and record ownership checks, input validation and secret handling. Review
  which controls protect against untrusted values and cite the implementation or existing regression evidence.
- Concurrency and resources: for each shared write, what two at once do (lost updates, duplicates, a
  check-then-write gap); for each connection, transaction, file, listener, timer or subscription the diff opens,
  where it closes on success and on error; anything that grows without a bound (caches, maps, queues, retries).
- Performance: queries or remote calls in loops, a new query without its index, unbounded results, blocking work
  on a hot path, repeated work that could run once, and how the cost grows with the data. Name the input size
  where it hurts; never flag a micro-optimization the data size does not justify.
- Symptom patches: for each fix, is it at the cause or at the symptom (`steps/build.md`, Root cause)? An
  **act** finding when it special-cases the failing input or test data; edits or loosens a test so it passes;
  adds a retry, sleep, longer timeout or broad catch around the failure; guards one caller while its siblings
  share the path (search them); or silences a type or lint error without fixing its cause. Name the shared point
  where the fix belongs.
- Standard approach: an **act** finding for anything on the not-standard list of `steps/build.md` (Standard
  approach), or for a solution that departs from how this codebase, or the framework's documentation for the
  installed version, does the same thing, without a reason in `plan.md`. Name the standard way to use instead.
- Simplicity and readability: needless abstraction, duplicated helpers, dead code, comments that restate code,
  names that do not say what a thing is, unnamed meaningful literals, deep nesting, a function doing two jobs,
  a silenced type or lint error, and code that solves a problem differently from how this codebase already
  does (name the existing code to follow).

For each finding, in at most 5 lines: file and line, the problem, why it matters, a concrete fix, severity
(critical, major, minor), and whether it is security-related. Say plainly if you found nothing that needs
changing. Give findings, not a verdict: no hold, block or release decision. The delivery run decides.
