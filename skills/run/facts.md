# cpipe reference

## Facts

Questions with an exact answer are answered by `bin/cpipe.py` beside this file, never by judgment. Run it as
`python3 <skill dir>/bin/cpipe.py <command> …` from the worktree (`<skill dir>`: this file's folder, which the start
message names; `bin/` also holds the time limit and the role launcher); it reads files
and prints data and a verdict, and you act on what it prints:

- `context <run dir> <worktree> [--base <ref>] [<file or symbol>]...`: writes `<run dir>/context.md`, the run's
  shared code map from the index (each file's symbols and line numbers, callers of named symbols, the files the
  change touched with `--base`), about 1K characters a file. Every brief names it; a full route's first
  specialist needs it.
- `route <run dir> [--inspect] [--signal <name>=<evidence>]... [--diff <worktree> <base>]`: the run's route from
  the one routing policy (`route --help` lists tiers and signals). Judged signals carry what was observed;
  `--diff` measures `large-diff`, `contract` and `cross-layer` from the actual change. Writes the `Route:` line to
  `now.md`, logs it in `run.md`, prints it and the next read; `ESCALATE:` moves a run up, and a run whose
  specialists already ran never steps down. A rule (`rules.md`, a policy) is never a signal: rules are checks
  inside the route. `user-asked` quotes the user's words saved in `now.md`.
- `note <run dir> [--step <text>] [--next <text>] [--wake <ids>|""] [--log <line>]`: the checkpoint in one
  command: rewrites `now.md`'s `Step:`/`Next:`/`Wake:` lines and appends a `run.md` line. Chain it onto the
  command whose result it records (`<check> ; cpipe.py note …`) or send it in the same reply as the next action;
  a reply that only updates `now.md` or `run.md` resends the whole chat for nothing.
- `results <run dir>/results/<check>.<tree>.json <junit|jest|tsc|eslint|lines> <files> --log <check.sh log>`: a check's results from
  the runner's machine-readable output (`<tree>` is `base`, `head`, `base-alone`, `head-alone`, `head-group` or `base-group`), so a cut-off
  log never decides anything (`steps/verify.md`, Names from the runner).
- `results <check>.base.json --begin --baseline-key KEY [--reuse-from FILE]`: from the base checkout, the first lane records a key; peers may point to its completed same-name baseline. KEY must fingerprint the batch ID, exact command and selection, runtime, installed dependencies and environment (no secrets). Never share if uncertain. Git repository, working subdirectory and source must match. On `reused baseline` compare without running; on `awaiting this attempt` run and collect normally. Never reuse heads or isolated reruns.
- `results <out.json> --begin`: invalidate the previous result before starting a check (including isolated/group reruns), from the actual source worktree, chained in the same command as the check (`cpipe.py results <out.json> --begin && sh check.sh …`), never a call of its own. Write raw and normalized artifacts and the check log outside source inputs or to ignored paths. Finish using `--log` from the same invocation; no tests, missing status, abnormal exits and mismatched evidence are not passes. A rerun belongs only to the primary attempt and source state on its side. Normalize only this attempt's raw output. If it is missing, stale or unreadable, the item stays incomplete.
- `reparse-jest <result.json> <root> <raw.json> <check.log> ...`: after a Jest diagnostic parser change, reparse the
  original complete sharded attempt, supplying every original reporter/log pair in shard order. It verifies source,
  timestamps, runner exits, identities, outcomes and original diagnostic fingerprints before atomically replacing
  only diagnostics. It never reruns tests or changes recorded outcomes. Jest ObjectIds with embedded timestamps
  inside the suite window are canonicalized by first appearance; identity relationships remain, but independently
  meaningful IDs created in that same window can compare equal, so inspect sensitive failures before relying on a
  baseline classification. Older IDs and IDs without trustworthy suite timing remain literal.
- `track <run dir> bind <id> <check> "<exact normalized test ID>"`: declare a test promised by a checklist item. Bind each promised test before marking it done. All bound tests must pass in `<check>.head.json`; an isolated rerun cannot replace a missing primary result. Unrelated skips are not acceptance failures. For manual proof, use the normal evidence field.
- `track <run dir> miss <id> <attempt-id> "<observed result>"`: reopen the example and count each failed implementation attempt once. Use one attempt ID for all notifications of the same failure.
- `compare <run dir> <check>`: every failing name on the delivery as **new**, **baseline**, **flaky** or a rerun
  to do (`rerun-head`: run it alone on the delivery; `rerun-base`: run it on the base; `rerun-group` / `rerun-base-group`: repeat the original group on that side). Never undecided: do the
  reruns and compare again.
- `track <run dir> add <step> <text>`, `set <id> implemented|done|not-verified|skip|user <evidence>`,
  `open [<step>]`: the checklist in
  `track.json`. When a step starts, add its Done when items, one per condition; each instruction in `now.md`
  the moment it arrives (step `instruction`, its words; `gate` holds until each is on); at the report each merge
  condition. An item closes only with its evidence (a result, a file, a count):
  `implemented` when code exists but outcome evidence is still owed (it stays open), `done` when the outcome is
  verified, `not-verified` only as `machine: <what this machine cannot run>` (reported as an exception, not a pass),
  `skip` only as `n/a: <why it does not exist in this change>` or legacy `machine: <what this machine
  cannot run>` and never for a user's instruction, `user` for what only the user may do, its evidence starting
  with its kind: `credentials:`, `destructive:`, `external:` (push, pull
  request, merge, deploy, messages) or `approval:` (one Hermes asked the user, refused or timed out), or a
  spec question `answer: <R or C id of spec.md>: <question>` (`spec.md`), or `permission: <what the goal needs
  and the limit that stops it> · recommended: <your advice>` (`spec.md`, Permission; `gate` asks it like a spec
  question). `track` and
  `gate` refuse any other: which fix, the scope or how the code behaves is the run's to decide. Unclear, "not established" or "inconclusive" stays open and is work for the loop.
- `gate <run dir> --before-ready` / `--before-merge`: prerequisites for the named authorized PR action. `READY` is not delivery: read back the result, record it, then use the normal gate. Record standalone transition receipts separately from conditions such as QA and approvals; these conditions must already have evidence. A standalone readiness instruction can say why the user wants the PR ready (for example, to review and merge it) without making that purpose a prerequisite. Nothing that follows the action is its prerequisite: an instruction whose only part left is the action ("…do incremental commits and merge it once done"; you read the words, the gate reads only the field) is set `implemented` with evidence for every other part and `--after merge|ready` (`track set <id> implemented <evidence> --after merge`), and `done` after the action, and an open report item is covered by a checked draft report (`report <run dir> --draft --check`); the final report follows the action and carries its outcome.
- `report <run dir> --draft [--check]`: prepare/check `report-draft.md` without publishing it or closing the run; it cannot substitute for the final report.
- `gate <run dir>`: the run's verdict. `FIX: …` is the loop's next work; `WAIT: …` ends the turn on a wait line;
  `SPEC: …` the spec is still drafted with the user (`spec.md`, --spec);
  `ASK: …` means only decisions remain: use the clarify tool once (`spec.md`, Nothing left but answers);
  `NEEDS-USER: …` is what only the user may do; `PASS` means the checklist is settled, with any machine-only
  verification exceptions kept explicit in the report. It never proves absent CI green. Merge only when asked
  and its conditions hold, then report.
- `ci <run dir> <pull request>`: records one `results/ci.json` snapshot without polling. It is never local
  proof; the CI stage itself, after local work, uses `hosted`. `--wait` is available only for a specifically requested hosted check.
- `hosted <run dir> <pull request>`: compare finished checks to the latest completed push on the exact
  base SHA. `PASS`, `BASELINE` (same workflow/job/step and out-of-scope failing test or Prettier path;
  report once and continue), `NEW` (added or in scope), `RERUN` (one rerun of a cancelled job) or
  `WAIT`, or `WAIVED` when one of the user's instructions says not to wait for or be held by CI ("ignore the
  CI", "even though the checks are not done"): CI then never holds the merge, and `ci` stops waiting.
  Saves `results/hosted.json`.
- `report <run dir>`: the report's skeleton with its facts filled in; `report <run dir> --check`: `PASS` when
  `<run dir>/report.md` keeps those facts and has every section and cell written, else `FIX` with what is wrong
  (`steps/report.md`, Report).
- `cost <run dir> <worktree> --start`: capture private usage baselines before work; repeated calls preserve
  existing baselines. `cost <run dir> <worktree>` previews live deltas until `--final` freezes the receipt;
  then both commands read the same totals. `--start --reopen` opens a new follow-up window without overwriting
  the previous receipt. Missing capture or uncertain attribution stays partial (`steps/report.md`, Cost).
- `active <run dir>` once the run log exists (`report <run dir> --check` closes it when it passes, and
  `active <run dir> --done` when the user ends the run, with the chats it was compacted from): registers this chat's
  run, so the run's rules, the user's instructions and the open items stay pinned in this chat's system
  prompt whatever a compaction drops, and `gate` and the watcher check the run. `/cpipe` marks the chat's run as
  started; until `active` registers its folder, every turn is told to set it up and register it, and nothing else
  counts. A `project:` line it prints names the user's project that holds the repository while this chat is in
  none: move this chat into it before anything else (`steps/setup.md`, This chat's project), on a continue too.
- `port <source> <base> [--repo <source repository>]`: each line the source change (a commit, or `<from>..<to>`)
  adds that this tree's diff from the base does not contain, by file, the code's before the tests'
  (`playbooks/port.md`).
- `lanes <batch dir> [--at-once <n>] [--report <lane>]`: each lane of a `--parallel` batch as queued, running,
  reported or stopped, then what to do: `START`, `RESUME`, `WAIT` or `DONE` (`parallel.md`).

Long command output goes to a file beside the run log (`logs/<step>-<check>.txt`), not into the chat:
`sh <skill dir>/bin/check.sh [-h|--parallel-heavy|--auto-heavy] <seconds> <run dir>/logs/<step>-<check>.txt <command> [<arguments>]`.
It invokes the existing time limit, saves all output and the exit status, prints the tail and returns that status.
Never append a display pipeline that replaces it. Machine-readable runner results still decide by-name comparisons.

On Linux hosts configured for [worktree admission](admission.md), all heavy flags serialize within the tree,
not across trees. Keep shared resources separately leased. Use [private scratch](scratch.md) for disposable
fixtures and keep proof outside it. The following slot limits apply to the default or explicitly named queue.

Use `-h` for builds, suites, installs, shared resources and unknown costs. Only explicitly approved,
measured, independent cheap checks may use `--parallel-heavy` (two slots) or `--auto-heavy` (same
slots, with a resource check at admission). Set `CPIPE_HEAVY_MIN_AVAILABLE_MB` for auto to a positive
whole MiB floor covering both workloads plus reserve. Auto runs exclusively if available memory is
below that floor, Linux PSI `some avg10` reaches 20% CPU or 1% memory or I/O, or configuration or
readings are missing. Host readings are snapshots, not reservations or container limits. All modes
honor the same `CPIPE_HEAVY_LOCK`; never use another lock to get around contention.

Read the check log while queued: `state=waiting` names the blocked stage (`slot`, `admission`, or
`primary`) immediately and every 30 seconds. `CPIPE_HEAVY_WAIT_SECONDS` (default 3600, positive
integer) bounds all stages together. `state=queue_timeout` means no command ran (exit 124, zero
runtime); do not count this as a test result. `state=running` starts the separate command budget.
The final heavy line reports `wait_s` and `run_s`; the last `exit` line gives the status.
