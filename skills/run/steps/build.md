# cpipe: the build step

Steps 6 and 10 of `cpipe:run`. The builder (the build profile, else this chat's own profile and model in a session
of its own) does step 6 in its first brief, from its own plan or a plan profile's `plan.md`, and every fix after it
as a follow-up of the same session (`roles.md` in `cpipe:run`); you verify what it reports with `steps/verify.md`.
You do them yourself on contained styling without a configured builder, or when every builder session failed
(`roles.md`, When a role fails).

## 6. Build

Follow the plan's steps in order (`steps/plan.md`, Steps); the playbook says what proof the kind needs. A step
that turns out wrong (the code is not where it says, its test cannot fail as written, a helper to reuse turns up)
is never improvised silently: record the correction (what was wrong, what instead), then follow it. A step's
`Code:` block goes in as written, adapted only to the names the code really has. In every playbook:

1. **Tests first.** Write only the tests the plan lists, and see each fail for the right reason (an assertion,
   not an import error) before writing the change. The playbook says what proof the kind needs. A test written
   in explore (`steps/plan.md`, Reproduce) is already one of them: run it once to see it is still RED.
   A test of behavior that already exists (pinning a must-not-change item) passes from the start, so prove it
   instead: break the line it guards for a moment, see the test fail, and restore it. A test that still passes
   with its code broken catches nothing: fix it or delete it. A table-driven test of the behavior table takes two
   moves: today's results first (it passes; prove it as above), then only the changed rows set to their After
   results, which fail until the change is made. Once a test fails for the right reason it is the contract:
   the build changes the code, not the test. A test that is itself wrong is changed only with the reason in the
   round (what was wrong, the assertion now); verify proves the tests still catch the change (Proof by undo).
2. **Climb the ladder** before writing code: does it need to exist, does the codebase already have it, does the
   standard library or an installed dependency do it. Then write the minimum that works. Keep every file you
   add or grow within the file size budget (`steps/verify.md`, File size): new logic for a large file goes in a
   new file beside it.
3. **One change at a time.** Make a change and test it in one reply: all its edits (in one file or several), then
   the narrow test command, which runs after them and sees them. Never wait for an edit's result before sending
   its test: a failed edit shows in the same reply's results. Keep the change if it moves toward the acceptance
   criteria, otherwise undo it and try a different idea. Never stack two unverified changes.
4. **Narrow tests only.** The related tests and a slow production bundle run in `steps/verify.md` (Fast checks),
   and only those results count; do not run them here as well.
5. **It builds before it leaves.** Before the round ends, run the fastest command that compiles the change: the
   project's typecheck, or for a compiled language its compiler's build (such as `swift build`, `cargo check`,
   `go build ./...` or `tsc --noEmit`); a project with neither (plain JavaScript) has the lint of the changed files,
   which parses them, never its production bundle (item 4). Then the plan's narrow tests, and the three searches and
   the size check of the completion gate (`steps/verify.md`), and fix what they report. Compare the typecheck's
   errors with the baseline by id (`steps/verify.md`, Run the checks): a red baseline never excuses a new error. The
   reply gives each command with its exit code and summary line, not "it passes". Code that does not build or fails
   the gate never leaves a round: found in verify, it costs a whole extra round.
6. **Clean before it leaves.** Read your own diff (`git diff` plus new files) once as a stranger would and
   remove:
   - dead code, debug output, commented-out code;
   - duplicates of helpers the codebase already has (reuse them);
   - abstractions with one caller, configuration for a value that never changes;
   - comments that restate the code; keep the ones that explain why;
   - unclear code: names that do not say what a thing holds or does in the project's words (`data`, `tmp`,
     `handle2`, a private abbreviation), a meaningful literal (a limit, a timeout, a status) without a named
     constant, nesting an early return removes, a function that does two jobs;
   - tests that catch no break: duplicates of an existing test, tests of constants, getters, the framework or their
     own mocks, assertions so loose any output passes. Merge near-duplicates into one table-driven test.
   Then check it is sound, and fix what is not: every error is handled where something can be done about it, or
   passed up with its context, never swallowed (an empty catch, a catch that logs and carries on as if it worked) or
   caught wider than what can be thrown; a failure the user can hit reaches them as a message, not a crash or
   silence; input from outside (a request, a file, the environment, another service) is validated where it enters,
   and the code inside trusts its types; every signature, type, field or response shape the change alters has each
   caller the flow map found updated in this diff, or stays compatible; every resource it opens is closed on every
   path, errors included; every shared write is safe with two at once (a transaction, a lock, an atomic update or a
   constraint); every cache, queue or retry has a bound; no query or remote call runs in a loop that one batched
   call could replace; no blocking work sits on a hot path. Prefer the project's own pattern for each. Then the
   build and the narrow tests once more if anything changed.
7. **A round** ends with a row in the run log: what changed, why, the check results (a build profile puts it in
   its reply instead).
8. **Read little.** The plan names the files and lines: read those ranges, search before opening a whole file, and
   never read again a file whose text you already have or that you just patched. Independent reads and searches go
   together in one reply. Test output goes to a file beside the run log (`logs/build-<test>.txt`, never in the
   worktree), and the same command prints only what you need from it, so no reply goes to reading the file:
   `sh <skill dir>/bin/check.sh <seconds> <run dir>/logs/build-<test>.txt <test command>`.
   It prints the tail and returns the test's own exit status; never pipe a test into a display filter.
9. **Write in few calls.** Every reply resends the whole session, so a round of one small edit per reply costs
   many times the same edits sent together. A new file, test file included, is written whole in one call; several
   tests or hunks for one file go in one edit (a multi-hunk patch when the file tool takes one); the edits of
   one change go in one reply with their test command (One change at a time).

**A fix round** (a failing check, a review finding, a QA failure, a conflict) gets the same rules. Check each item
against the code first. A real one is fixed at its root cause (below), with a failing test first when it is about
behavior: a QA failure is reproduced by that test before the fix. One the code shows is not real is left alone and
answered with the evidence (file and line, a test or a command's output). Reply per item: fixed (how, and the test)
or not real (the evidence). A conflict from an update onto a moved base is resolved keeping what both sides meant.

### Standard approach

Every change, not only a fix, is built the way a senior engineer on this project would build it for good: the
standard way, never a workaround that only makes the symptom or the check go away.

1. **Follow the source the plan names.** How this codebase already does the same thing; else the documented way
   of the framework or library at the installed version (read its docs, types or source in the dependency folder
   rather than guessing an API); else the language's or platform's standard. Use the existing helper, type,
   component or pattern instead of writing a second one. Talking to another system goes through the extension
   point that system provides for it, never around it from the outside.
2. **Not standard, never shipped:** a timer or sleep to order events; a type cast, `any`, non-null assertion or
   ignore comment to quiet the compiler; a lint, test or check disabled; `!important`, inline styles or DOM reaching
   around the framework; editing generated, vendored or installed code; patching a library at runtime; a global or
   module-level flag for state the framework already manages; copied code instead of the shared helper; a hard-coded
   id, URL, path, secret or environment value; an error caught and ignored; a feature turned off or hidden; the same
   context or instructions added to every message, request or render where the system has a place to give them once
   (a prompt section, a session or context hook, a setting); a new dependency for what the codebase or standard
   library already does; code marked temporary, quick fix, hack or "TODO later". 3. **When the standard way does not
   fit,** the plan was wrong, not the standard: rewrite that step's Approach in `plan.md` with what the code showed
   and the next standard option, and note it in the run log. Never fall back to an item of the list above to get
   past it.

### Root cause

Every failure, finding and QA item is fixed where it comes from, not where it shows. A symptom fixed in one place
comes back through the next caller, so the loop finds it again and again.

1. **Cause before fix.** Before any edit, write the item's row in the run log (or the reply) as
   `Cause: <the mechanism, file:line> · Class: <every other place the same cause can act>`. The mechanism says why
   it happens (a check that lives only in the client, a shared helper called with the wrong unit, state kept
   across records), not what was seen. Find it the way `playbooks/bug.md` step 2 does. No Cause line, no fix.
2. **Fix at the shared point.** Search every caller and sibling of the code the cause lives in, and fix where
   they all pass through: one guard in the shared function, not one in each caller the item names. Each place
   on the Class list is fixed in this change or shown not to be affected (file:line, the reason).
3. **The test fails for the cause.** The regression test fails on the base for the stated cause (its failure
   message shows the mechanism, not only the symptom) and passes with the fix; Proof by undo
   (`steps/verify.md`) checks it.
4. **Not a fix:** special-casing the failing input or test data; editing or loosening a test so it passes;
   a retry, sleep, longer timeout or broad catch around the failure; a guard on one caller while its siblings
   share the path; silencing a type or lint error. Each one hides the cause, and review sends it back
   (`briefs/review.md`, Symptom patches).
5. **Twice in one area means a wrong cause.** An item in an area a fix round already touched, or a fix that did
   not hold, gets its Cause line written again from scratch with a new hypothesis, never a second patch on the
   first (`recovery.md`, Limits).

Side discoveries that block the acceptance (a broken helper, a wrong fixture): fix them inside the scope and note
them. Anything outside the scope goes in the report.

Commands you cannot run as written (an approval policy blocks `execute_code`, inline `-c`/`-e` code, `sh -c` or
heredocs): edit files with your file tools (patch, write), write a script to a file and run the file, or call the
program directly with its arguments. Never run the blocked command again as it was. This never ends a step.

## 10. Clean

The cleanup is part of every round (step 6, Clean before it leaves), done while the code is still in context,
so it costs no extra round. Step 10 is the last verify (`steps/verify.md`) on the final tree: the related tests and
the light checks (When); when the tree id is the one the first verify passed on, its results stand and nothing
runs again.
If it turns red, the builder fixes or undoes the cause (a follow-up), and the last verify runs again. That verify
covers mechanical fixes; behavioral edits also need affected QA, and the delta review while review is under its
cap (`steps/review.md`, Fix and the delta review).

## Rules

- Only the plan's scope. Never reformat, rename or "improve" code the task does not need.
- Follow the project's style, patterns and instructions over your own preferences: new code looks like the
  existing code the plan says to follow (its error handling, logging, data access, validation, naming, tests).
- Never silence the type checker or the linter (an ignore comment, `any`, a cast to make it compile): fix the
  type. The completion gate's escape-hatch search lists each one.
- Never skip, weaken or delete a test, and never add `.only`, `skip` or expected-failure markers.
- Never hard-code secrets, test credentials or environment-specific paths.
- No new dependency unless the plan names it.
- The builder does not commit; the report step commits. When the user asked for a draft or for incremental
  commits and pushes, the run commits and pushes each round itself as soon as its narrow tests pass, without
  waiting for verify (`steps/publish.md`, Early draft), and a brief never tells the builder that nothing is pushed.

## Done when

Every acceptance criterion has a test or a recorded check, the build or typecheck and the narrow tests pass,
the diff is clean, and the round is in the run log. For step 10: the last verify passed on the final tree.
