# cpipe: supervised run (initial full route)

The chat sets the run up and hands it to a supervisor that runs outside the gateway. The supervisor pushes and
opens a PR only as Christian's instruction for this run says, resumes one warm builder session for up to three rounds before a handoff to a new one, starts the
independent reviewers, runs the full test suite once against a cached base result, and writes to this chat (a
notification and a wake) when it needs Christian or when it is done. A gateway restart does not stop it.

Apply SKILL.md § One run. The supervisor executes the full route, not a new delivery.
Use the setup below for this handoff; do not also start chat workers.

## 1. Set up

Before launch, reconcile the request with the code and prior decisions. Batch unresolved material choices in one form.

1. Repository, base and branch: follow `steps/setup.md` items 1–3 only (repository and base, branch name,
   worktree). Fetch the base first. A task on an existing PR or branch continues that branch (pass `--pr <n>`).
2. Write the task to `<run dir>/task.md` before starting: Christian's words verbatim first (his task, not the
   cpipe command prompt that came before it), then (under
   "## Notes") the settled decisions, acceptance checks, and verified trace with its revision. Clearly label
   observations separately from user instructions. The run dir is
   `$(git -C <worktree> rev-parse --path-format=absolute --git-common-dir)/worktrees/<worktree name>/cpipe5`
   (create it).
3. Ready the worktree's dependencies when the lockfile's install is missing (`worktree-gateway` covers env files
   and installs). Do not run any test suite here: the supervisor computes the base result itself.
   Concurrent runs share one base check when the repository, base commit, platform, suite, dependency
   setup, lockfile paths and runtime settings match. Each head still needs its own checks. If versions
   vary, set `runtime` in the checks file to a command that prints non-sensitive version information.
   A failed or empty probe disables sharing. Interrupted or incomplete results are not reused.

## 2. Start it

```sh
python3 <skill dir>/bin/supervisor.py start <run dir> --worktree <worktree> --base <remote>/<base> \
  --branch <branch> --repo <owner/name> --task <run dir>/task.md [--title "<short title>"] \
  [--tracker <board> <card> [--claim <run-id> <unix-expiry-seconds>]] \
  [--build <profile>] [--review <profile>] [--security <profile>] [--plan <profile>] \
  [--push each|end|none] [--draft-pr] [--ready-when-done] [--merge-when-done] [--merge-method squash|merge|rebase] [--pr <n>]
```

- In Kanban mode, bind the single tracker per `kanban.md` before starting. Always pass `--tracker`;
  for an adopted card also pass `--claim` with the saved active run ID and lease deadline. Do not
  put tracking metadata in task.md or public text. Verify the binding in run.json on startup and resume.
  On normal wakes reconcile phase events once on that same card; only the owning chat updates it.
  Keep it open until the final report, gates and requested publication (including merge) are verified.
- Profiles come from `~/.hermes/cpipe.yaml` `roles:` (build, review, security, plan); the defaults are forge,
  sentry, cypher, archon. A role the file removes still needs a profile here: use the chat's own profile.
- Publishing comes only from what Christian said for this task (or his standing instruction in memory), never
  from cpipe: `--push each` when he asked for incremental pushes, `--push end` when he asked for the branch pushed
  once done, `--draft-pr` when he asked for a draft PR (with `--push each` it opens at the first push). Nothing
  said about pushing or a PR: leave both out, and nothing is pushed.
- `--ready-when-done` when Christian asked for the PR to be ready for review at the end; `--merge-when-done`
  when he asked for it to be merged once done (`--merge-method` if he named one).
- Run it from this chat's terminal so the run is bound to this chat (it reads the chat's session from the
  environment). It prints the supervisor's mode (launchd, systemd or setsid). Check it with
  `supervisor.py status <run dir>` a few seconds later: the supervisor is `alive` and the builder is running.

End the turn silently after verifying startup. The supervisor owns the final notification. Do not wait, poll or sleep.

## 3. Later turns

- **Christian's word is executed, never judged.** Merge, push, mark ready, skip a gate, pause, resume, stop or a
  note for the builder go through `supervisor.py ctl <run dir> <verb> [arg] --wait 60` (verbs: merge-now
  [squash|merge|rebase], push, ready, reopen, when-done reopen|ready|merge [method], skip
  quick|review|security|full, pause, resume, stop, note <text>), or he types `/cpipe merge` (etc.) and the plugin
  sends it without a model. Relay its one-line result exactly; the supervisor itself reports what a merge does not
  contain. Do not refuse, re-ask or add a gate.
- **Map what he means to the verb that does it.** The builder only edits code: anything about the PR or the branch
  (reopen, ready, merge, push, now or once the work is done) is a verb, never a note, or nobody carries it out.
  Something he wants at the end is `when-done …`, listing everything he now wants: it replaces the earlier
  when-done, so "just make it ready" after "merge it" is `when-done ready`. A note is only for the code. One
  message can need both.
- **Two stages.** The supervisor finishes local work first (build, quick, review, security, full suite on one
  head) and only then reads the PR's hosted CI, as its own stage; `ready`/`merge` when-done orders run after both.
  A new CI failure sends the builder back and the local pipeline runs again; `skip ci` ends the CI stage. Report CI
  on its own line, never as a local gate.
- **A stuck run is diagnosed before you hear about it.** When the fixed rules run out (a check that keeps
  vanishing, head and base that cannot be compared, the review cap, repeated CI
  failures, a builder or planner requesting input), the supervisor starts a coordinator (`--coordinate <profile>`, default
  the plan profile). It reads the whole run, reproduces what it needs and decides: rerun a check (after fixing the
  check setup), give the builder the real cause, show failures are the base's, re-plan, or ask Christian one
  question. A question that reaches the chat already carries its diagnosis; after three coordinator decisions in a
  row that move nothing forward, the run asks Christian.
- Report a gate as the status prints it: `skipped` is not `ok`, and a full suite with no base comparison is not a
  pass of the comparison.
- **Decision wake:** call `cpipe_decision` with the exact decision ID. It opens the owning chat’s
  Hermes clarify form and returns the submitted answer to the same supervisor. Never send a second note.
  A timeout, dismissal or skipped question holds dependent work only. A confirmed delivery failure gets
  one fresh notification. Never repeat a delivered question. If both attempts fail, use `clarify` in the owning chat and
  relay only an answered submission via `ctl ... note`. Protected operations use their own native approval,
  never a clarification. Preserve refusals.
- **A "cpipe done" notification** is the final report: relay it as is (PR, head, gates, full-suite comparison,
  timeline). Do not re-run checks.
- **Status:** `supervisor.py status <run dir>`; logs are in `<run dir>/logs/`.
- A supervisor that is not alive is restarted by any `ctl` call, or `supervisor.py detach <run dir>`.

A red round that added commits and reports something new goes straight back to the builder, at most twice in a row.
On any other red, missing or inconsistent build result, the coordinator compares saved tool outcomes,
worker observations, run state and previous corrections before another attempt. It must cite evidence
and provide a new permitted correction to resume the builder automatically. It cannot waive checks or
rerun the project during diagnosis. Real user choices and approvals go to their respective channels.
Hold only when no permitted path remains, evidence is insufficient or a correction repeats without progress.

A worker block goes to the coordinator for a dependency decision, not a run-wide stop. Disjoint
static reviews may proceed during diagnosis; they cannot clear gates. Preserve provider refusals. For a current refusal, the builder supplies `independent_nodes` with
source-only reasons for each disjoint review. A fresh coordinator selects a subset without receiving
the incident or worker history. Only pending graph nodes on the same clean revision can run. Unknown
scope stays held. Static evidence never authorizes a retry, publication or a gate pass.
For a paused legacy worker hold only, verify ownership, revision and the source of the restriction.
If it is not a provider refusal, `ctl <run> reassess '<evidence>'` requests read-only diagnosis on
the same run. Never use this to bypass a restriction or repeat an adjudicated decision.
