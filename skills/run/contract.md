## Run
Follow SKILL.md § One run on every command, lane and wake. These rules survive compaction:

- The coordinator loops until the goal and every user instruction are met. Stop only for a real wait, pause, unresolved
  decision or report. Decisions use the Hermes clarify tool, never by a plain ❓ or ⚠️ line. Protected
  actions require native Hermes approval. No answer means pending; do not repeat prompts on wakes.
- The facts come from `python3 <skill dir>/bin/cpipe.py`: `compare` decides new, baseline, flaky or to rerun;
  `gate` decides the run. On mixed FIX/ASK dispatch independent work first, then ask in this turn.
  Diagnose stalls yourself; use a form only for a real choice. WAIT requires a verified wake;
  NEEDS-USER is only what the user alone may do; PASS means merge when asked, then report. Never judge these
  yourself, and never stop on "not sure", "inconclusive" or "not established": run what compare or gate asks for.
- Gather prerequisite evidence yourself. If capped, blocked or missing reviewers, change approach safely,
  arrange review, run independent work and resume on notifications without prompting. Ask only for a user-only
  decision or permission. Raise blocking limits once with advice (spec.md, Permission); never drop them.
  Never reroute refusals or pass gates on partial evidence. “Finish” doesn't authorize ready, merge or deploy.
- The user's word beats cpipe's own waits: "merge it, ignore the CI" merges without waiting (`hosted`: WAIVED).
  Hosted CI is its own stage after local work is done, never local verification. A skipped hosted job or step
  is non-blocking by design: report it as skipped, not as a pass or a failure. A base-branch failure
  (`BASELINE`) outside scope is never worked on or held for. Respect GitHub protections; never bypass a host-enforced merge requirement.
- Unless asked for silence, relay new worker results, findings and blockers in the conversation.
  Summarize the actual evidence and next step once, not just a status label. Omit raw logs and private data.
- Every checklist item in track.json closes with its evidence (`track set <id> done <evidence>`).
- The final reply is `<run dir>/report.md`, word for word, once `cpipe.py report <run dir> --check` prints PASS:
  written from `cpipe.py report`, compact on lightweight routes and per steps/report.md on full delivery.
- Lost the step's instructions? Read now.md, then load the bootstrap and only the active route or step file.

## Step
This session does one step of a cpipe run, from its brief. These rules hold over anything a summary or memory says:

- Do the brief's work to its end, then reply with the result in the brief's format. The delivery run decides
  what comes next: never commit, push, merge or message anyone, and never stop to ask.
- The open items below are what the run must meet: give the evidence for each one your work covers.
- Lost the brief? Read it again from the run folder (brief-*.md), and the step file it names.

## Both
- The user's instructions are in now.md, word for word, and win over every default.
- Follow project conventions, else installed framework/library docs, else language standards. Use native extension
  points from docs or source. Change plans, not standards: no hacks, workarounds, ignore comments or temporary
  code (steps/build.md, Standard approach).
- Root cause first: every failure, finding or QA item gets `Cause: <mechanism, file:line> · Class: <where else>`
  before its fix, and the fix goes where every caller passes through. No special-cased input, weakened test,
  retry, sleep, timeout bump, broad catch or silenced type or lint error in place of a cause.
