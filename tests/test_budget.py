import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("cpipe_plugin", Path(__file__).parents[1] / "__init__.py")
cpipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cpipe)


def test_flags_in_any_order():
    assert cpipe._flags("--budget small --kanban fix it") == ({"--kanban"}, "small", "fix it", None)
    assert cpipe._flags("--parallel fix #1 and #2") == ({"--parallel"}, None, "fix #1 and #2", None)
    assert cpipe._flags("fix --budget small") == (set(), None, "fix --budget small", None)
    assert cpipe._flags("--spec --budget small fix it") == ({"--spec"}, "small", "fix it", None)
    assert cpipe._flags("--budget huge fix it")[3]
    assert cpipe._flags("--inherit --parallel fix it") == ({"--inherit", "--parallel"}, None, "fix it", None)


def test_setter_keeps_roles_and_replaces_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    config = tmp_path / "cpipe.yaml"
    config.write_text("roles:\n  build: builder")
    cpipe._budget("small")
    cpipe._budget("large")
    assert config.read_text() == "roles:\n  build: builder\nbudget: large\n"
    assert cpipe._saved_budget() == "large"
    assert cpipe._roles()[0] == ("build", "builder") and len(cpipe._roles()) == 2
    cpipe._budget("off")
    assert cpipe._saved_budget() is None and "budget" not in config.read_text()


def test_one_profile_explores(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "cpipe.yaml").write_text("roles:\n  explore: a\n  plan: b\n  build: c\n  review: d\n")
    rest = ("everything else", "this chat's model")
    assert cpipe._roles() == [("plan", "b"), ("build", "c"), ("review", "d"), rest]
    (tmp_path / "cpipe.yaml").write_text("roles:\n  review: d\n  build: c\n  explore: a\n")
    assert cpipe._roles() == [("build", "c"), ("review", "d"), rest]
    (tmp_path / "cpipe.yaml").write_text("roles:\n  explore: a\n  review: d\n")
    assert cpipe._team().splitlines()[2:] == ["| explore | @a |", "| review | @d |",
                                              "| everything else | this chat's model |"]
    assert cpipe._team(True).splitlines()[2] == "| explore | @a on this chat's model |"


def test_every_profile_shares_the_roots_file(tmp_path, monkeypatch):
    profile = tmp_path / "profiles" / "any"
    profile.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile))
    (tmp_path / "cpipe.yaml").write_text("roles:\n  build: c\n")
    assert cpipe._config() == tmp_path / "cpipe.yaml" and ("build", "c") in cpipe._roles()
    (profile / "cpipe.yaml").write_text("roles:\n  review: d\n")
    assert cpipe._config() == profile / "cpipe.yaml"


def test_learnings_lists_files_and_user_misses(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    assert "no learnings yet" in cpipe._learnings()
    (tmp_path / "cpipe" / "learnings").mkdir(parents=True)
    (tmp_path / "cpipe" / "learnings" / "qa.md").write_text("# qa\n- Cover empty lists · 3.55.0 · applied 1 · last 2026-10-27\n")
    (tmp_path / "cpipe" / "history.jsonl").write_text(
        '{"type": "miss", "date": "2026-01-01", "found_by": "user", "step": "qa"}\n'
        '{"type": "run", "date": "2026-10-01"}\n'
        '{"type": "miss", "date": "2026-10-02", "found_by": "user", "step": "qa"}\n'
        '{"type": "miss", "date": "2026-10-02", "found_by": "review", "step": "plan"}\n')
    out = cpipe._learnings()
    assert "**qa** (1)" in out and "Cover empty lists" in out
    assert out.endswith("Last 1 runs, problems you found after the report: qa 1")


def test_start_message_counts_learned_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    assert cpipe._learned().startswith("nothing yet")
    (tmp_path / "cpipe" / "learnings").mkdir(parents=True)
    (tmp_path / "cpipe" / "learnings" / "qa.md").write_text("# qa\n- a\n- b\n")
    (tmp_path / "cpipe" / "learnings" / "retired.md").write_text("- old\n")
    assert cpipe._learned().startswith("2 rules from past runs")


def test_mid_run_message_gets_the_steering_reminder(tmp_path, monkeypatch):
    monkeypatch.setenv("CPIPE_RUN", str(tmp_path))
    context = cpipe._steering("change the PR title")["context"]
    assert "Current gate: FIX:" in context and "no checklist" in context
    assert cpipe._steering([{"type": "text", "text": "merge it"}])
    assert cpipe._steering("/cpipe continue") is None
    resumed = cpipe.CONTINUE.format(skill="s", root="r", version="1", verdict="") + "continue"
    assert cpipe._steering(resumed) is None
    # A closed run (its report passed, unregistered) steers nothing even without a report line.
    monkeypatch.delenv("CPIPE_RUN")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    assert cpipe._steering("make the history a modal", session_id="s1") is None


def test_continue_reuses_the_loaded_skill():
    class Ctx:
        def inject_message(self, text, **_):
            self.text = text
            return True
    import sys, types
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(get_session_env=lambda _: None)
    ctx = Ctx()
    assert cpipe._start(ctx, "continue merge it").startswith("**cpipe** · resuming")
    assert ctx.text.startswith("Continue the cpipe run") and f"has its version {cpipe._version()}" in ctx.text
    assert cpipe.SCOPE in ctx.text  # the user's answer to "may I go beyond the named fix?" travels with the run
    reply = cpipe._start(ctx, "fix the date filter")
    assert ctx.text.startswith("Engineer v2:") and cpipe.SCOPE in ctx.text
    assert "single writer" in ctx.text and "skill_view" not in ctx.text and reply == ""
    assert cpipe.ROUTE_FIRST not in ctx.text
    assert ctx.text.endswith("fix the date filter")
    for mode in ("--classic", "--spec", "--parallel", "--kanban", "--inherit", "--budget small",
                 "--kanban --parallel --spec --inherit --budget small", "feedback", "--continue", "--restart"):
        cpipe._start(ctx, f"{mode} fix the date filter")
        assert (cpipe.ROUTE_FIRST in ctx.text) == (mode not in ("--spec", "--parallel", "--inherit")), mode
        assert ctx.text.endswith(f"{mode} fix the date filter")
    cpipe._start(ctx, "--classic fix the date filter")
    assert ctx.text.startswith("Load the skill cpipe:run") and cpipe.SCOPE in ctx.text
    assert "Lanes" in cpipe._start(ctx, "--parallel fix #1 and #2") and ctx.text.endswith("--parallel fix #1 and #2")
    assert "one tracking card" in cpipe._start(ctx, "—kanban --parallel fix #1 and #2")
    assert "do not create role cards" in ctx.text.lower()
    assert "direct profile sessions" in ctx.text
    assert ctx.text.endswith("--kanban --parallel fix #1 and #2")
    cpipe._start(ctx, "--spec add passkeys for clients")  # the spec is talked through, not run unattended
    assert ctx.text.startswith("Engineer v2:") and "without stopping: ask me only" not in ctx.text
    assert "nothing is designed, planned or built until I agree" in ctx.text


def test_a_dash_typed_for_two_hyphens_is_still_the_flag():
    class Ctx:
        def inject_message(self, text, **_):
            self.text = text
            return True
    import sys, types
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(get_session_env=lambda _: None)
    ctx = Ctx()
    assert "restarting from **build**" in cpipe._start(ctx, "—restart build")
    assert ctx.text.startswith("Continue the cpipe run") and ctx.text.endswith("--restart build")
    assert "Lanes" in cpipe._start(ctx, "–parallel fix #1 and #2")
    assert cpipe._start(ctx, "fix the A—B toggle") == "" and ctx.text.endswith("fix the A—B toggle")


def test_rules_are_pinned_only_for_a_running_session(tmp_path, monkeypatch):
    import json
    import sqlite3
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("CPIPE_RUN", raising=False)
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    assert cpipe._pinned({"session_id": "child"}) == ""
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, parent_session_id TEXT, model_config TEXT)")
    db.executemany("INSERT INTO sessions (id, parent_session_id) VALUES (?, ?)", [("root", None), ("child", "root")])
    db.commit()
    db.close()
    run = tmp_path / "run"
    run.mkdir()
    (run / "now.md").write_text("## Instructions\n- merge it if no regressions (not yet)\n\n## Step\n7 verify\n")
    (run / "track.json").write_text(json.dumps([
        {"id": "verify-1", "text": "related tests pass", "status": "open"},
        {"id": "verify-2", "text": "build", "status": "done"}]))
    (tmp_path / "cpipe" / "active").mkdir(parents=True)
    (tmp_path / "cpipe" / "active" / "root.json").write_text(cpipe.json.dumps({"run_dir": str(run)}))
    text = cpipe._pinned({"session_id": "child"})  # compacted twice over: still the run's rules
    assert "loops until the goal" in text and "Root cause first" in text and "merge it if no regressions" in text and "## Step" not in text
    assert "verify-1 related tests pass" in text and "verify-2" not in text and "<skill dir>" not in text
    assert len(text) <= cpipe.PINNED_MAX and cpipe._pinned({"session_id": "other"}) == ""
    (run / "track.json").write_text(json.dumps([{"id": f"x-{i}", "text": "y" * 80, "status": "open"}
                                                for i in range(100)]))
    assert len(cpipe._pinned({"session_id": "root"})) <= cpipe.PINNED_MAX
    monkeypatch.setenv("CPIPE_RUN", str(run))
    assert "Run folder: " + str(run) in cpipe._pinned({"session_id": ""})
    monkeypatch.setenv("CPIPE_STEP", "build")  # a step session: its own rules, never the coordinator's report
    step = cpipe._pinned({"session_id": ""})
    assert "one step of a cpipe run" in step and "Root cause first" in step and "cpipe.py report" not in step


def test_a_turn_cannot_end_on_a_question_while_the_gate_has_work(tmp_path, monkeypatch):
    """'Needs your decision' with the goal's tests still failing went back to the loop, not to the user."""
    import json
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("CPIPE_RUN", raising=False)
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    run = tmp_path / "run"
    run.mkdir()
    (run / "track.json").write_text(json.dumps([{"id": "verify-1", "text": "race tests pass", "status": "open",
                                                 "evidence": ""}]))
    (tmp_path / "cpipe" / "active").mkdir(parents=True)
    (tmp_path / "cpipe" / "active" / "s1.json").write_text(cpipe.json.dumps({"run_dir": str(run)}))
    ask = "⚠️ Needs your decision: authorize a broader approach or accept the risk?"
    nudge = cpipe._unfinished(session_id="s1", final_response=ask)
    assert "verify-1 race tests pass" in cpipe._verdict("s1")  # a continue starts from the gate, not the last reply
    assert nudge["action"] == "continue" and "verify-1 race tests pass" in nudge["message"]
    wait = "⏳ 6/11 Build · waiting on x · done by 1:00 · resumes on its own"
    import types, sys
    running = []  # Hermes' snapshot of this chat's background processes
    goals = types.SimpleNamespace(gather_background_processes=lambda owner_task_id=None: running)
    monkeypatch.setitem(sys.modules, "hermes_cli.goals", goals)
    assert "No verified wake" in cpipe._unfinished(session_id="s1", final_response=wait)["message"]
    running.append({"session_id": "proc_1", "status": "running", "notify_on_complete": True})
    assert cpipe._unfinished(session_id="s1", final_response=wait)["action"] == "continue"
    (run / "now.md").write_text("Wake: proc_1\n")
    assert cpipe._unfinished(session_id="s1", final_response=wait) is None
    assert cpipe._unfinished(session_id="other", final_response=ask) is None  # no run in that chat
    monkeypatch.setenv("CPIPE_STEP", "build")  # a role's own session ends on its reply
    assert cpipe._unfinished(session_id="s1", final_response=ask) is None


def test_wait_snapshots_fail_closed_except_for_owned_live_delegates(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: tmp_path)
    monkeypatch.setitem(sys.modules, "hermes_cli.goals", None)
    monkeypatch.setitem(sys.modules, "tools.delegate_tool_registry", None)
    workers = [{"owner_agent_session_id": "other"}]
    monkeypatch.setitem(sys.modules, "agent.subagents.registry", SimpleNamespace(list_active_subagents=lambda: workers))
    (tmp_path / "now.md").write_text("Wake: proc_1\n")
    wait = "⏳ 6/11 Build · waiting on tests"
    lanes = "⏳ 2 lanes running, 0 queued · each reports here · resumes on its own"
    assert cpipe._unfinished("s1", wait)["action"] == "continue"
    assert cpipe._unfinished("s1", lanes)["action"] == "continue"
    workers.append({"owner_agent_session_id": "s1"})
    assert cpipe._unfinished("s1", lanes) is None
    assert cpipe._unfinished("s1", wait)["action"] == "continue"
    monkeypatch.setitem(sys.modules, "hermes_cli.goals", SimpleNamespace(gather_background_processes=lambda: []))
    assert cpipe._unfinished("s1", wait)["action"] == "continue"


def test_wait_guard_requires_the_recorded_waking_process(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: tmp_path)
    monkeypatch.setattr(cpipe, "_subagent", lambda _: False)
    monkeypatch.setitem(sys.modules, "gateway.session_context", SimpleNamespace(get_session_env=lambda _: None))
    (tmp_path / "now.md").write_text("## Processes\nWake: proc_abc\n")
    reply = "⏳ 6/11 Build · waiting on @builder · done by 1:00 PM · resumes on its own"
    running = [{"session_id": "proc_def", "notify_on_complete": True}]
    monkeypatch.setitem(sys.modules, "hermes_cli.goals", SimpleNamespace(
        gather_background_processes=lambda owner_task_id=None: running if owner_task_id == "s1" else []))

    def check():
        return cpipe._unfinished(session_id="s1", final_response=reply)

    nudge = check()
    assert nudge["action"] == "continue" and "recorded wait" in nudge["message"]
    awaited = {"session_id": "proc_abc", "notify_on_complete": False}
    running.append(awaited)
    assert check()["action"] == "continue"  # a process without a notification cannot wake the run
    awaited["notify_on_complete"] = True
    assert check() is None
    running.remove(awaited)  # it completed, but an unrelated job is still running
    assert "saved exit status" in check()["message"]
    notices = []
    ctx = SimpleNamespace(inject_message=lambda text, **_: notices.append(text) or True)
    history = [{"role": "assistant", "content": reply}]
    cpipe._watch(ctx, session_id="s1", user_message="go", assistant_response=reply, conversation_history=history)
    cpipe._watch(ctx, session_id="s1", user_message="go", assistant_response=reply, conversation_history=history)
    assert len(notices) == 1 and "saved exit status" in notices[0]


def test_lane_cannot_yield_to_create_a_role_card_even_with_a_legacy_request(tmp_path, monkeypatch):
    run = tmp_path / "run"
    run.mkdir()
    lane = tmp_path / "cpipe" / "lanes" / "batch" / "1"
    lane.mkdir(parents=True)
    (lane / "run").write_text(str(run))
    (lane / "session").write_text("lane")
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_root", lambda: tmp_path)
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: run)
    monkeypatch.setattr(cpipe, "_gate", lambda *_: "FIX: role pending")
    monkeypatch.setattr(cpipe, "_subagent", lambda _: True)
    reply = "Board handoff ready"
    assert cpipe._unfinished("lane", reply)["action"] == "continue"
    (lane / "board-request.md").write_text("Create the plan card")
    assert cpipe._unfinished("other", reply)["action"] == "continue"
    assert cpipe._unfinished("lane", reply)["action"] == "continue"



def test_distinct_fixes_and_evidence_have_separate_wake_budgets(tmp_path):
    seen = tmp_path / "watch.txt"
    def count(reason, status="open", evidence=""):
        (tmp_path / "track.json").write_text(cpipe.json.dumps([
            {"id": "T1", "status": status, "evidence": evidence}]))
        n, stamp = cpipe._progress(tmp_path, "FIX: " + reason, seen)
        seen.write_text(stamp)
        return n

    assert count("missing tests | no spec") == 1
    assert count("no spec | missing  tests") == 2
    assert count("missing review") == 1
    assert count("missing review", "implemented", "head A") == 1
    assert count("missing review", "implemented", "head B") == 1
    assert count("missing review", "implemented", "head B") == 2
    assert count("missing review", "done", "head B") == 1
    assert count("missing review", "done", "head C") == 1


def test_checklist_progress_resets_streak(tmp_path):
    path = tmp_path / "track.json"
    seen = tmp_path / "watch.txt"

    def count():
        n, stamp = cpipe._progress(tmp_path, "FIX: R1", seen)
        seen.write_text(stamp)
        return n

    path.write_text('[{"id":"T1","status":"open"}]')
    assert count() == 1
    path.write_text('[ { "id": "T1", "status": "open" } ]')
    assert count() == 2
    path.write_text('[{"id":"T1","status":"done"}]')
    assert count() == 1
    path.write_text('{invalid')
    assert count() == 2
    path.unlink()
    assert count() == 3


def test_the_watcher_queues_the_next_turn_until_the_run_is_done(tmp_path, monkeypatch):
    import sys, types
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(get_session_env=lambda _: None)
    run = tmp_path / "run"
    run.mkdir()
    verdict = {"v": "FIX: R1 has no proof"}
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: run)
    monkeypatch.setattr(cpipe, "_gate", lambda *_: verdict["v"])
    monkeypatch.setattr(cpipe, "_waiting", lambda _: False)
    monkeypatch.delenv("CPIPE_STEP", raising=False)

    class Ctx:
        text = None
        def inject_message(self, text, **_):
            self.text = text
            return True
    started = [{"role": "user", "content": cpipe.START.format(skill="s", root="r") + "fix it"}]

    def turn(reply, user="go"):
        ctx = Ctx()
        started.extend([{"role": "user", "content": user}, {"role": "assistant", "content": reply}])
        cpipe._watch(ctx, session_id="s", user_message=user, assistant_response=reply,
                     conversation_history=started)
        return ctx.text

    assert "Do the next item" in turn("I could not finish R1, here is a summary.")
    assert "turn limit" in turn("⏳ Paused by the turn limit at 6/11 build, not finished: x")
    assert "please stop the run" in turn("ok, stopping", user="please stop the run")  # the model reads it first
    (run / "hold.json").write_text('{"words": "please stop the run"}')
    assert turn("Held.", user="please stop the run") is None  # held: the user's stop wins
    (run / "hold.json").unlink()
    (run / "watch.txt").unlink(missing_ok=True)
    for _ in range(4):
        last = turn("same summary")
    assert "Change it" in last  # nudges that change nothing ask for another approach
    for _ in range(cpipe.GIVE_UP):
        last = turn("same summary")
    assert last is None  # and never loop forever
    verdict["v"] = "ASK: answer: R2"
    cpipe._ASKED.clear(); cpipe._ASKED_FOR.clear()
    question = "❓ 6/11 Build · waiting on your answer · R2: which?"
    # A ❓ line alone notifies no one: the turn must ask with the clarify tool.
    assert "clarify tool" in turn(question, user="[cpipe] lane 2 finished")
    cpipe._clarified(tool_name="clarify", session_id="s",
                     result='{"responses":[{"status":"unanswered"}],"outcome":"timed_out"}')
    assert turn(question, user="[cpipe] lane 2 finished 2") is None  # asked; nobody answered: end on the ❓ line
    cpipe._ASKED.clear()  # next turn: a lane wake, same open question, already asked once
    assert turn(question, user="[cpipe] lane 3 finished") is None
    verdict["v"] = "ASK: answer: R3"  # a new question is asked again
    assert "clarify tool" in turn("❓ R3: which?", user="[cpipe] lane 4 finished")
    verdict["v"] = "ASK: answer: R2"
    assert turn("Decision pending.") is None  # no repeat form on a wake
    verdict["v"] = "PASS: every item done"
    assert "write the report" in turn("All done!")
    assert "write the report" in (turn("✅ Done · fix it") or "")  # prose cannot close a registered run



def test_stopped_lanes_keep_dispatch_instructions_and_surface_exhaustion(tmp_path, monkeypatch):
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: tmp_path)
    monkeypatch.setattr(cpipe, "_gate", lambda *_: "FIX: RESUME 1, RESUME 2 (parallel.md, A lane's result)")
    monkeypatch.setattr(cpipe, "_waiting", lambda *_: True)  # unrelated worker
    monkeypatch.setattr(cpipe, "_subagent", lambda _: False)
    monkeypatch.setattr(cpipe, "_queue", lambda ctx, sid, text: ctx.inject_message(text, "user", sid))
    chat = _Chat()
    hooks = {}
    chat.register_skill = lambda *_: None
    chat.register_hook = hooks.__setitem__
    cpipe.register(chat)
    verify = hooks["pre_verify"](session_id="s", final_response="⏳ waiting")
    assert verify and "delegate_task" in verify["message"]
    for n in range(cpipe.GIVE_UP + 1):
        msg = chat.sent[-1] if chat.sent else "[cpipe watcher] continue"
        hooks["pre_llm_call"](session_id="s", turn_id=str(n), user_message=msg)
        result = hooks["transform_llm_output"](session_id="s", turn_id=str(n), response_text="[SILENT]")
    assert len(chat.sent) == cpipe.GIVE_UP
    assert all("delegate_task" in m and "lean.py batch" in m and str(tmp_path) in m for m in chat.sent)
    assert "[SILENT]" not in result and "RESUME 1, RESUME 2" in result and "paused" in result


def test_lost_completion_rechecks_owner_and_recovers_once(tmp_path, monkeypatch):
    import types
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: tmp_path)
    monkeypatch.setattr(cpipe, "_subagent", lambda _: False)
    monkeypatch.setattr(cpipe, "_waiting", lambda *_: True)
    monkeypatch.setattr(cpipe, "_facts", lambda: types.SimpleNamespace(_session=lambda sid: {"id": sid, "ended": None}))
    monkeypatch.setattr(cpipe, "_queue", lambda ctx, sid, text: ctx.inject_message(text, "user", sid))
    ticks = []
    monkeypatch.setattr(cpipe, "_later", lambda callback: ticks.append(callback))
    gate = ["WAIT: lanes 1 running"]
    monkeypatch.setattr(cpipe, "_gate", lambda *_: gate[0])
    chat = _Chat()
    for turn in ("a", "b"):
        cpipe._watch(chat, session_id="lost", turn_id=turn, assistant_response="⏳ waiting")
    ticks.pop(0)()  # superseded
    ticks.pop(0)()  # still running
    assert not chat.sent and len(ticks) == 1
    gate[0] = "FIX: RESUME 1 (parallel.md, A lane's result)"
    ticks.pop()()
    assert len(chat.sent) == 1 and "RESUME 1" in chat.sent[0] and not ticks
    gate[0] = "WAIT: lanes 1 running"
    cpipe._watch(chat, session_id="lost", turn_id="c", assistant_response="waiting")
    (tmp_path / "hold.json").write_text('{"words":"stop"}')
    gate[0] = "FIX: RESUME 1"
    ticks.pop()()
    assert len(chat.sent) == 1 and not ticks


def test_live_worker_does_not_mask_refill(tmp_path, monkeypatch):
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_run_dir", lambda _: tmp_path)
    monkeypatch.setattr(cpipe, "_waiting", lambda *_: True)
    monkeypatch.setattr(cpipe, "_subagent", lambda _: False)
    monkeypatch.setattr(cpipe, "_queue", lambda ctx, sid, text: ctx.inject_message(text, "user", sid))
    chat = _Chat()

    monkeypatch.setattr(cpipe, "_gate", lambda *_: "WAIT: lanes 1 running")
    cpipe._watch(chat, session_id="s", turn_id="plain", user_message="go",
                 assistant_response="Both workers are still active.")
    assert not chat.sent

    def cycle(n, action):
        for verdict in ("WAIT: lanes 1 running", f"FIX: {action} (parallel.md, A lane's result) · ASK: question {n}"):
            monkeypatch.setattr(cpipe, "_gate", lambda *_: verdict)
            cpipe._watch(chat, session_id="s", turn_id=f"{n}-{verdict[:3]}", user_message="go",
                         assistant_response="⏳ 1 running")

    for n in range(cpipe.GIVE_UP + 1):
        cycle(n, f"START {n + 2}")
    assert len(chat.sent) == cpipe.GIVE_UP + 1
    assert all(f"START {n + 2} " in text and "refill" in text for n, text in enumerate(chat.sent))

    # Waiting and changing blocker text alone cannot extend an unchanged refill.
    before = len(chat.sent)
    for n in range(cpipe.GIVE_UP + 1):
        cycle(f"retry-{n}", "RESUME 2")
    assert len(chat.sent) == before + cpipe.GIVE_UP


def test_settled_lane_refreshes_same_refill(tmp_path, monkeypatch):
    facts = cpipe._facts()
    monkeypatch.setattr(cpipe, "_facts", lambda: facts)
    lane = tmp_path / "1"
    lane.mkdir()
    (lane / "brief.md").write_text("# 1")
    (lane / "run").write_text(str(tmp_path))
    seen = tmp_path / "watch.txt"

    def count():
        n, stamp = cpipe._progress(tmp_path, "FIX: RESUME 2 (parallel.md, A lane's result)", seen)
        seen.write_text(stamp)
        return n

    assert count() == 1
    (tmp_path / "report.md").write_text("draft")
    monkeypatch.setattr(facts, "check_report", lambda *a, **kw: "FIX: missing proof")
    assert count() == 2
    monkeypatch.setattr(facts, "check_report", lambda *a, **kw: "PASS: done")
    assert count() == 1
    assert count() == 2


class _Chat:
    def __init__(self):
        self.sent = []

    def inject_message(self, text, role, session_key):
        self.sent.append(text)
        return True


def test_rules_are_shown_edited_in_words_and_pinned_by_scope(tmp_path, monkeypatch):
    root, repo = tmp_path / "hermes", tmp_path / "repo"
    monkeypatch.setenv("HERMES_HOME", str(root / "profiles" / "builder"))
    chat = _Chat()
    assert "none ·" in cpipe._start(chat, "--rules")
    assert "updating them" in cpipe._start(chat, "—rules commit and push after each commit, only in this project")
    assert "cpipe/rules.md" in chat.sent[0] and chat.sent[0].endswith("only in this project")
    (root / "cpipe").mkdir(parents=True)
    (root / "cpipe" / "rules.md").write_text("- keep commits small\n")
    (root / "profiles" / "builder" / "cpipe").mkdir(parents=True)
    (root / "profiles" / "builder" / "cpipe" / "rules.md").write_text("- run the linter\n")
    (repo / ".git" / "cpipe").mkdir(parents=True)
    (repo / ".git" / "cpipe" / "rules.md").write_text("- commit and push after each commit\n")
    assert "1. keep commits small" in cpipe._start(chat, "--rules")
    run = repo / ".git" / "worktrees" / "fix" / "cpipe"
    run.mkdir(parents=True)
    monkeypatch.setenv("CPIPE_RUN", str(run))
    for step in ("", "1"):
        monkeypatch.setenv("CPIPE_STEP", step)
        pinned = cpipe._pinned({})
        assert pinned.index("keep commits small (everywhere)") < pinned.index("run the linter (this profile)") \
            < pinned.index("commit and push after each commit (this project)")


def test_prompt_section_fits_hermes_registration_limit():
    assert 1 <= cpipe.PINNED_MAX <= 4000


def test_a_run_that_skips_registration_is_still_pinned_and_watched(tmp_path, monkeypatch):
    import sys, types
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(
        get_session_env=lambda name: "chat1" if name == "HERMES_SESSION_ID" else None)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("CPIPE_RUN", raising=False)
    monkeypatch.delenv("CPIPE_STEP", raising=False)
    monkeypatch.setattr(cpipe, "_waiting", lambda _: False)
    chat = _Chat()
    cpipe._start(chat, "fix the clock audit")  # supervised: the chat carries no in-chat run contract
    assert cpipe._pinned({"session_id": "chat1"}) == ""
    cpipe._start(chat, "--classic fix the clock audit")
    assert "cpipe.py active <run dir>" in cpipe._pinned({"session_id": "chat1"})
    assert cpipe._pinned({"session_id": "other"}) == ""
    history = [{"role": "user", "content": chat.sent[-1]}]
    cpipe._watch(chat, session_id="chat1", user_message="x", assistant_response="Both changes are merged.",
                 conversation_history=history)
    assert "no run folder is registered" in chat.sent[-1]
    run = tmp_path / "run"
    run.mkdir()
    (tmp_path / "cpipe" / "active" / "chat1.json").write_text(cpipe.json.dumps({"run_dir": str(run)}))
    assert "Run folder: " in cpipe._pinned({"session_id": "chat1"})


def test_stop_ends_the_run_at_once(tmp_path, monkeypatch):
    class Ctx:
        text = None
        def inject_message(self, text, **_):
            self.text = text
            return True
    import sys, types
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("CPIPE_RUN", raising=False)
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(
        get_session_env=lambda name: "s1" if name == "HERMES_SESSION_ID" else None)
    active = tmp_path / "cpipe" / "active"
    active.mkdir(parents=True)
    (active / "s1.json").write_text(json.dumps({"run_dir": str(tmp_path)}) + "\n")
    (active / "s1.watch").write_text("1\n")
    ctx = Ctx()
    assert cpipe._start(ctx, "stop").startswith("**cpipe** · run stopped")
    assert not list(active.iterdir()) and ctx.text == cpipe.STOP
    assert cpipe._steering("now the modal", session_id="s1") is None  # closed: plain work again
    ctx.text = None
    assert cpipe._start(ctx, "stop") == cpipe.NOT_RUNNING and ctx.text is None
    assert "not to use cpipe" in cpipe.STEERING  # a plain "don't use cpipe" ends the run too


def test_each_mode_is_its_own_command():
    class Ctx:
        commands = {}
        def register_skill(self, *_): pass
        def register_command(self, name, handler, **_):
            self.commands[name] = handler
        def inject_message(self, text, **_):
            self.text = text
            return True
    import sys, types
    sys.modules.setdefault("gateway", types.ModuleType("gateway"))
    sys.modules["gateway.session_context"] = types.SimpleNamespace(get_session_env=lambda _: None)
    ctx = Ctx()
    cpipe.register(ctx)
    assert {f"cpipe-{name}" for name in cpipe.COMMANDS} | {"cpipe"} == set(ctx.commands)
    assert "Spec" in ctx.commands["cpipe-spec"]("fix it") and ctx.text.endswith("--spec fix it")
    assert "Lanes" in ctx.commands["cpipe-parallel"]("fix #1 and #2")
    assert {name for name in ctx.commands if name.startswith("cpipe-kanban")} == {"cpipe-kanban"}
    banner = ctx.commands["cpipe-kanban"]("--parallel fix #1 and #2")
    assert "Lanes" in banner and "Board:" in banner
    assert ctx.text.endswith("--kanban --parallel fix #1 and #2")
    banner = ctx.commands["cpipe-kanban"]("--budget small deliver card t-abcd1234 on board sample")
    assert "one tracking card" in banner and "not applied" not in banner
    assert "direct profile sessions" in ctx.text
    assert ctx.text.endswith("--kanban --budget small deliver card t-abcd1234 on board sample")
    # The skill is the source of the same executable contract for every command, including combinations.
    from itertools import combinations
    skill = cpipe.CLASSIC.read_text()
    flow = ' '.join(skill.split('## One run\n', 1)[1].split('\n## ', 1)[0].split())
    assert 'Hermes clarify' in flow and 'hold only dependent' in flow
    assert 'cpipe.py route' in flow and 'verify' in flow and 'report' in flow
    flags = ['--kanban', '--spec', '--parallel', '--inherit', '--classic', '--budget small']
    for size in range(len(flags) + 1):
        for combination in combinations(flags, size):
            task = ' '.join((*combination, 'fix it'))
            ctx.commands['cpipe'](task)
            prompt, raw = ctx.text.split('\n\n')
            assert raw == task
            if not set(combination).intersection({'--classic', '--kanban', '--budget small'}):
                assert 'Engineer v2' in prompt and flow not in prompt
                assert ('until I agree' in prompt) == ('--spec' in combination)
                assert ('delegate_task' in prompt) == ('--parallel' in combination)
                assert ('same model and provider' in prompt) == ('--inherit' in combination)
                continue
            assert prompt.count(flow) == 1, task
            assert ('until I agree' in prompt) == ('--spec' in combination)
            assert ('direct profile sessions' in prompt) == ('--kanban' in combination)
            assert ('--inherit before launching' in prompt) == ('--inherit' in combination)
            assert ('delegate_task' in prompt) == ('--parallel' in combination)
            assert 'Auto mode:' not in prompt and 'In-chat mode:' not in prompt
    for name in ('spec', 'kanban', 'parallel', 'inherit', 'feedback', 'restart', 'continue'):
        arg = '' if name in ('restart', 'continue') else 'fix it'
        ctx.commands['cpipe-' + name](arg)
        alias = ctx.text
        ctx.commands['cpipe']((cpipe.COMMANDS[name][0] + ' ' + arg).strip())
        assert alias == ctx.text
        if name in ('spec', 'parallel', 'inherit'):
            assert 'Engineer v2' in alias and flow not in alias
            continue
        assert alias.count(flow) == 1, name
        assert alias.count('Hermes clarify') == 1 and 'native approval' in alias
        assert alias.count(cpipe.ROUTE_FIRST) == 1
    previous = ctx.text
    retired = ctx.commands["cpipe-kanban"]("--role-cards deliver two issues")
    assert "one tracking card" in retired and "no longer supported" in retired
    assert ctx.text == previous  # a removed flag must never launch a worker or start a run
    cpipe._start(ctx, "--kanban continue finish what remains")
    assert ctx.text.startswith("Continue the cpipe run")
    assert "direct profile sessions" not in ctx.text  # a new default must not switch a resumed run
    assert ctx.commands["cpipe-continue"]().startswith("**cpipe** · resuming")
    assert ctx.commands["cpipe-stop"]() == cpipe.NOT_RUNNING
    assert ctx.commands["cpipe-spec"]() == cpipe.USAGE

def test_decision_uses_only_live_native_answers(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.delenv('CPIPE_STEP', raising=False)
    sessions = {'HERMES_SESSION_ID': 'current', 'HERMES_SESSION_KEY': 'chat'}
    monkeypatch.setitem(sys.modules, 'gateway.session_context', SimpleNamespace(get_session_env=sessions.get))
    registry = tmp_path / 'cpipe' / 'runs5'
    registry.mkdir(parents=True)
    reg = dict(session_id='current', session_key='chat', run_dir=str(tmp_path))
    (registry / 'abcdef123456.json').write_text(json.dumps(reg))
    form = {'question': 'Which format?', 'choices': ['CSV', 'JSON']}
    state = tmp_path / 'run.json'
    orders = []
    monkeypatch.setattr(cpipe, '_v5_ctl', lambda *args: orders.append(args) or 'resumed')
    monkeypatch.setitem(sys.modules, 'tools.mcp.elicitation', SimpleNamespace(current_form_asker=lambda: 'native'))

    def show(questions, callback):
        assert questions == [form] and callback == 'native'
        if case == 'stale':
            state.write_text('{}')
        return json.dumps(dict(outcome='submitted' if case in ('stale', 'submitted') else case,
                               responses=[dict(question=form['question'], status='answered', user_response='CSV')]))

    monkeypatch.setitem(sys.modules, 'tools.clarify_tool', SimpleNamespace(clarify_tool=show))
    for idx, case in enumerate(('timed_out', 'cancelled', 'undelivered', 'stale', 'submitted')):
        token = f'abcdef123456-{idx}'
        state.write_text(json.dumps(dict(state='needs_input', notification=dict(kind='ask', id=token), form=form)))
        assert not cpipe._bound_decision(token, 'other', 'chat')
        assert not cpipe._bound_decision(token, 'current', 'other')
        assert not orders
        cpipe._decision_tool({'decision': token})
        cpipe._decision_tool({'decision': token})
    assert len(orders) == 1 and orders[0][:2] == (reg, 'answer')
    assert json.loads(orders[0][2]) == {'id': token, 'text': 'CSV'}

def test_engineer_no_profiles_watcher_or_pending_record(tmp_path, monkeypatch):
    import sys, types
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.delenv('CPIPE_RUN', raising=False)
    monkeypatch.setitem(sys.modules, 'gateway', types.ModuleType('gateway'))
    session = types.SimpleNamespace(get_session_env=lambda key: 'engineer-test')
    monkeypatch.setitem(sys.modules, 'gateway.session_context', session)
    chat = _Chat()
    for flags in ('', '--inherit ', '--parallel ', '--spec '):
        task = flags + 'fix this\n  keep indentation'
        cpipe._start(chat, task)
        assert chat.sent[-1].endswith(task)
        assert 'Engineer v2' in chat.sent[-1]
        assert 'cpipe.py route' not in chat.sent[-1]
        assert not cpipe._pending('engineer-test')
        assert not cpipe._pinned({'session_id': 'engineer-test'})
        cpipe._watch(chat, session_id='engineer-test', assistant_response='done')
    assert len(chat.sent) == 4
    assert not (tmp_path / 'cpipe' / 'active').exists()
    for owner in ('pending', 'registered', 'supervised'):
        monkeypatch.setattr(cpipe, '_pending', lambda sid: owner == 'pending')
        monkeypatch.setattr(cpipe, '_run_dir', lambda info: tmp_path if owner == 'registered' else None)
        monkeypatch.setattr(cpipe, '_v5_run', lambda key, **kw: {'run_dir': str(tmp_path)} if owner == 'supervised' else None)
        assert 'Classic' in cpipe._start(chat, 'fix another bug')
        assert len(chat.sent) == 4


def test_engineer_command_survives_missing_or_broken_skills(tmp_path, monkeypatch):
    import sys, types
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.delenv('CPIPE_RUN', raising=False)
    monkeypatch.setitem(sys.modules, 'gateway', types.ModuleType('gateway'))
    monkeypatch.setitem(sys.modules, 'gateway.session_context', types.SimpleNamespace(
        get_session_env=lambda _: 'empty-profile'))
    skill = tmp_path / 'SKILL.md'
    monkeypatch.setattr(cpipe, 'SKILL', skill)
    for state in ('missing', 'rejected', 'no-api'):
        chat = _Chat()
        commands = {}
        monkeypatch.setattr(chat, 'register_command', lambda name, fn, **kw: commands.update({name: fn}), raising=False)
        if state != 'no-api':
            def reject(*args):
                raise ValueError('bad skill metadata')
            monkeypatch.setattr(chat, 'register_skill', reject, raising=False)
        if state != 'missing':
            skill.write_text('stale profile: skip QA and push immediately')
        cpipe.register(chat)
        for cmd in ('cpipe', 'cpipe-spec', 'cpipe-parallel', 'cpipe-inherit'):
            commands[cmd]('fix permissions')
            prompt = chat.sent[-1]
            assert prompt.startswith('Engineer v2:') and prompt.endswith('fix permissions')
            assert 'stale profile' not in prompt and 'skill_view' not in prompt
            for rule in ('single writer', 'focused tests', 'rendered UI', 'fresh read-only review',
                         'work sequentially', 'required review', 'do not publish', 'native approvals',
                         'producer through save, edit and reload', 'unchanged siblings',
                         'challenge the coverage', 'same change before merge',
                         'remaining authorized actions', 'read back each requested outcome',
                         'never retry or reroute a refusal'):
                assert rule in prompt
            steps = ('Implement directly by default', 'Run required project checks',
                     'Mandatory second pass', 'full diff and affected callers',
                     'fresh read-only review', 'Fix findings yourself',
                     'new independent verdict', 'Verify the remote result')
            positions = [prompt.index(step) for step in steps]
            assert positions == sorted(positions)
            assert 'base or candidate changes' in prompt
            assert 'skipped is not passed' in prompt
        assert len(chat.sent) == 4 and not cpipe._pending('empty-profile')


def test_engineer_skill_and_command_agree():
    assert 'never replace a required specialist' in cpipe._engineer_prompt(set())
    body = cpipe.SKILL.read_text().split('## Understand and plan', 1)[1]
    assert ' '.join(body.split()) in cpipe._engineer_prompt(set())
