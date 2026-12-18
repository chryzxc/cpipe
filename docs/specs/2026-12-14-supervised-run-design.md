# cpipe 5: a supervised run

Status: design for review. Replaces the chat-driven run of cpipe 4.x.

## Why

Report #27 (Weight Tracking company scope) ran over 90 minutes for an 11-file fix. Its targeted tests took 1–52
seconds each; the time went to overhead:

| Cause | Cost in #27 |
|---|---|
| The run lives inside a chat turn. A gateway freeze killed Forge and the base install (both were gateway children) and nothing woke the chat until Christian typed "continue". | 25 min dead |
| Five cold sessions (setup, plan, build, verify, review) each re-read the repo and re-ran the same tests. | ~15 min |
| The coordinating chat drove every step from ~3,800 lines of prompt rules: 32 `skill_view` calls, 660 KB, 40% of everything it read. It still got the order wrong (draft PR late) because order was advice, not code. | ~10 min + a wrong order |
| Local verify ran the full suite twice (head and a fresh base copy) behind a machine-wide heavy lock, queued behind other runs. | ~20 min |

The fix removes waits and handoffs. Making the agents faster would not help.

## Goals

1. A change the size of #27 reaches a reviewed draft PR in **≤ 30 minutes**. The full-suite comparison finishes a few minutes later.
2. A gateway restart or crash costs **≤ 2 minutes**. A reboot costs ≤ 5 minutes.
3. Order is enforced in code: failing test → commit → review → full check. Pushes and a PR happen only as the task's instruction asks.
4. **Christian's word overrides cpipe.** A direct order (merge now, push, skip a check, stop) is executed by the supervisor at once.
5. Independence is preserved. Sentry reviews and Cypher judges security in their own sessions, never the builder's.
6. `/cpipe <task>` stays the entry point, on Mac and Linux.

## Non-goals

- No change to Hermes core and no use of the Kanban dispatcher to run workers.
- CI is not replaced. It still runs on the PR as an extra signal.
- 4.x runs already in flight are not migrated (see Migration).

## Architecture

```
chat (/cpipe)            supervisor (detached, one per run)            workers (hermes -p <bot> chat -Q)
───────────────          ─────────────────────────────────            ─────────────────────────────────
understand task  ──start──▶ run.json state machine ──launch/resume──▶ Forge: one warm build session
answer questions           watches git HEAD, pushes, opens PR          Sentry: review per pushed commit
relay results    ◀─wake──  run card (notify+wake)                      Cypher: when diff touches authz/data
ctl verbs        ──ctl───▶ executes orders at once                     Archon: only on risk or plan_wrong
```

### 1. Supervisor (`bin/supervisor.py`)

- A stdlib Python process, one per run, that owns `run.json` in the run dir. Every transition is written before it takes effect, so a restarted supervisor resumes from disk.
- **Launched outside the gateway.** macOS: a per-run LaunchAgent (`launchctl bootstrap gui/<uid>`, `KeepAlive` on failure). Linux: `systemd-run --user --unit cpipe-<run> -p Restart=on-failure`. Fallback when neither works: `setsid nohup`. Workers are the supervisor's children, so a gateway restart touches none of them.
- **No judgment.** It holds mechanics only: launch, resume, push, open or update the PR, run checks, compare results, start reviews, report. Every judgment is a worker's.
- States: `setup → build ⇄ review → full_check → ready → [merge] → report → closed`, plus `paused` and `needs_input` from any state.

### 2. Workers and the result protocol

- Each worker gets a **one-page brief**: task, acceptance, repo facts, its rules, and where to write its result. A worker never reads cpipe's rulebook.
- Each worker ends by writing `out/<role>-<n>.json`: `{status: green|red|blocked|needs_input|plan_wrong|approve|changes, head, summary, findings[]}`. The supervisor validates it against git (the commit exists, quick checks pass on it). A worker that exits without a valid result is resumed in the same session once with "write your result"; a second failure is retried by a fresh session, then blocks.
- **Forge (one warm session)** understands the task, writes the failing test, fixes, and commits after each green round. It does not push; the supervisor pushes, so pushes and draft order cannot drift. Findings and Christian's notes reach Forge by resuming the same session (`--resume <id>`), so context is never re-read.
- **Archon** is used only when setup marks the task risky or cross-cutting, or Forge returns `plan_wrong`. Its plan goes into Forge's next resume.
- **Sentinel** checks acceptance only for user-visible behaviour (UI, API contract). Otherwise the full check is code.

### 3. Pushes, PR and reviews

1. The supervisor polls the worktree's HEAD every 5 s. A new Forge commit runs `check quick` on that commit.
2. Pushing and the PR are not cpipe policy. They follow only Christian's instruction for the task, given to the supervisor at start (`--push each|end|none`, `--draft-pr`, `--ready-when-done`, `--merge-when-done`) or later as a ctl order. With no such instruction nothing is pushed and no PR opens. When a PR is requested, its body is Forge's `out/pr.md`, refreshed when it changes.
3. Each green, quick-checked commit (pushed first under `--push each`) starts a **Sentry** review of `last_reviewed..head` in parallel with Forge's next round. Blocking findings go to Forge's next resume; after 3 review cycles on one task the supervisor blocks for Christian instead of looping.
4. **Cypher** runs once on the final diff when changed paths match the repo's authz/data rules (routes, middleware, models, queries) or Forge flags it.
5. `ready` = Forge green + Sentry approve (+ Cypher approve when triggered) + full check shows no new failures vs base. Only then is the PR marked ready, if the task asked for it.

### 4. Tests

- **`check quick`** (seconds, every round): the new failing test, tests related to changed files (`jest --findRelatedTests`, `vitest related`, `node --test` on mapped files, `pytest` by path), plus lint and tsc on changed files. No heavy lock.
- **Full check** (once, background, on the final head): the full suite, compared with the **cached base result** keyed by `(repo, base sha, lockfile hash, runtime version)` under `~/.hermes/cpipe/cache/baselines/`. A missing baseline is computed at setup, in parallel with the build, never at verify. The heavy lock covers only full-suite runs; `limit.pl`'s idle watchdog stays as the backstop against a hung suite.
- **Install cache:** `node_modules` per lockfile hash is copy-on-write cloned (`cp -c` on APFS, `cp --reflink=auto` on Linux) into each worktree instead of a fresh install.

### 5. Chat interaction

- `/cpipe <task>`: the chat clarifies the task with Christian (the only time questions are asked up front), writes `task.md`, then runs `cpipe start <run>`. That creates the run dir and a **run card**: an unassigned Kanban card (never dispatched) with a `notify+wake` subscription on this chat. Its DB cursor survives gateway restarts, so no wake is lost.
- The supervisor **blocks** the card when it needs Christian (a decision, approval, 3-cycle review loop) and **completes** it with the report. Progress is not pushed; `cpipe status <run>` answers on demand.
- **Christian's word overrides cpipe in code.** The chat translates what he says into `cpipe ctl <run> <verb>`: `merge-now`, `push`, `ready`, `skip <gate>`, `pause`, `resume`, `stop`, `note "<text>"`. The supervisor executes direct orders immediately, without its gates: `merge-now` merges the pushed head (`--admin` when GitHub refuses only on a rule his account can bypass), reads back the merge, and reports in one line what is not in it. `note` is delivered to Forge's next resume.
- The in-chat skill shrinks to about 100 lines: start, relay, ctl verbs.

### 6. Crash recovery

| Failure | Recovery |
|---|---|
| Gateway restart | Workers and supervisor unaffected; pending wakes delivered from the card cursor when it returns. |
| Worker crash or timeout | Resume the same session (`--resume`), then a fresh session with the last result; then block. |
| Supervisor crash | launchd/systemd restarts it; it reconciles `run.json` with live worker pids (pid + start time) and resumes. |
| Reboot | LaunchAgent / user unit restarts the supervisor; workers resumed by session id. |
| Hung test | `limit.pl` idle watchdog and Node test timeout end it; the file is reported as failed. |

## Migration

- cpipe 5.0 keeps the run dir location (`.git/worktrees/<wt>/cpipe/`). `run.json` with `"engine": 5` marks a supervised run; a 4.x run without it continues on the 4.x skill path until it closes.
- `cpipe.py`'s `compare`, `gate`, `pr_proof`, `ci`, `cost` and result parsers become the supervisor's library. `step.sh` stays as the worker launcher. `wait.sh`, the chat watcher hook and most of `steps/*.md` are retired; their rules that still matter move into the worker briefs or into supervisor code.
- `/cpipe-parallel` becomes N supervisors, one per task, sharing the baseline and install caches.

## Verification

1. Unit tests for the state machine with fake workers: order (review only on a green head; push and PR only when the run's instruction asks), override verbs, review loop cap, resume after a supervisor kill.
2. Crash tests: kill the gateway mid-build, kill the supervisor mid-build, kill a worker; each run must finish without a chat message.
3. End-to-end: re-run report #27's task on a scratch branch from its base and measure time to a reviewed draft and to a full-check result. Success means ≤ 30 min to a reviewed draft. The result is reported with its real timings.
4. The same e2e on Linux before release there.

## Decisions taken in this design

- Plan and build are one Forge session by default; Archon is used only on risk or `plan_wrong`.
- Local gate = `check quick` per round + one full-suite comparison against a cached base; CI is extra, not the gate.
- Notifications use a never-dispatched Kanban run card because it is the only Hermes delivery path that survives a gateway restart.
