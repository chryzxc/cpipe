"""skills/run/bin/cpipe.py over recorded runner output: every failing name ends up new, baseline, flaky or to rerun."""
import importlib.util
import json
import re
import os
import sqlite3
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("facts", Path(__file__).parents[1] / "skills/run/bin/cpipe.py")
facts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(facts)


@pytest.fixture(autouse=True)
def stable_capacity(monkeypatch):
    # These tests assert exact dispatch sets. Pressure transitions are covered in test_scheduler_audit.
    monkeypatch.setattr(facts, '_memory_pressure', lambda: False)


PYTEST_JUNIT = """<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" errors="0" failures="2"
 skipped="1" tests="5"><testcase classname="tests.test_orders" name="test_total" time="0.01"/>
<testcase classname="tests.test_orders" name="test_filter" time="0.02"><failure message="assert 2 == 3">E   assert 2 == 3
</failure></testcase><testcase classname="tests.test_orders" name="test_slow" time="0"><skipped message="slow"/></testcase>
<testcase classname="tests.test_users" name="test_login" time="0.1"><error message="fixture db">db down</error></testcase>
<testcase classname="tests.test_users" name="test_logout" time="0.1"/></testsuite></testsuites>"""

JEST = {"numFailedTests": 1, "success": False, "testResults": [
    {"name": "/work/base/src/orders.test.ts", "status": "failed", "assertionResults": [
        {"ancestorTitles": ["orders", "filter"], "title": "by date", "status": "failed"},
        {"ancestorTitles": ["orders"], "title": "totals", "status": "passed"},
        {"ancestorTitles": ["orders"], "title": "later", "status": "pending"}]},
    {"name": "/work/base/src/broken.test.ts", "status": "failed", "assertionResults": [],
     "message": "Cannot find module"}]}

TSC = """src/a.ts(10,5): error TS2322: Type 'string' is not assignable to type 'number'.
src/b.ts:3:1 - error TS2304: Cannot find name 'foo'.
Found 2 errors."""

ESLINT = [{"filePath": "/work/head/src/a.ts", "messages": [
    {"ruleId": "no-unused-vars", "severity": 2, "message": "'x' is defined but never used.", "line": 4},
    {"ruleId": "semi", "severity": 1, "message": "Missing semicolon.", "line": 9}]}]


def write(path, text):
    path.write_text(text if isinstance(text, str) else json.dumps(text))
    return str(path)


def test_parsers_name_each_result_without_tree_paths(tmp_path):
    r = facts.results(tmp_path / "o.json", "junit", [write(tmp_path / "j.xml", PYTEST_JUNIT)], "/x")
    assert r["failed"] == ["tests.test_orders::test_filter", "tests.test_users::test_login"]
    assert r["skipped"] == ["tests.test_orders::test_slow"] and len(r["passed"]) == 2
    r = facts.results(tmp_path / "o.json", "jest", [write(tmp_path / "j.json", JEST)], "/work/base")
    assert r["failed"] == ["src/orders.test.ts::orders filter by date"]
    assert r["errors"] == ["src/broken.test.ts::<suite failed to run>"] and r["skipped"] == ["src/orders.test.ts::orders later"]
    r = facts.results(tmp_path / "o.json", "tsc", [write(tmp_path / "t.txt", TSC)], "/x")
    assert r["kind"] == "static" and r["errors"] == [
        "src/a.ts:TS2322:Type 'string' is not assignable to type 'number'.", "src/b.ts:TS2304:Cannot find name 'foo'."]
    r = facts.results(tmp_path / "o.json", "eslint", [write(tmp_path / "e.json", ESLINT)], "/work/head")
    assert r["errors"] == ["src/a.ts:no-unused-vars:'x' is defined but never used."]
    r = facts.results(tmp_path / "o.json", "lines", [write(tmp_path / "l.txt", "/r/a.py:12:4: E501 line too long\n")], "/r")
    assert r["errors"] == ["a.py: E501 line too long"]


def test_cut_off_or_missing_results_ask_for_a_rerun(tmp_path):
    with pytest.raises(SystemExit, match="cut off"):
        facts.results(tmp_path / "o.json", "junit", [write(tmp_path / "j.xml", PYTEST_JUNIT[:300])], "/x")
    with pytest.raises(SystemExit, match="no results file"):
        facts.results(tmp_path / "o.json", "jest", [str(tmp_path / "missing.json")], "/x")


@pytest.mark.parametrize("tree,raw", [("head", JEST), ("base", JEST), ("head", "{"),
                                      ("head", {"kind": "tests", "passed": "not a list"})])
def test_invalid_comparison_record_names_evidence_to_regenerate(tmp_path, capsys, tree, raw):
    d = tmp_path / "results"
    d.mkdir()
    for side in ("base", "head"):
        write(d / f"focused.{side}.json", {"kind": "tests", "attempt": 1, "exit_code": 0, "passed": ["a"], "failed": [],
                                           "skipped": [], "errors": []})
    write(d / f"focused.{tree}.json", raw)
    with pytest.raises(SystemExit, match=rf"focused\.{tree}\.json.*regenerate"):
        facts.main(["cpipe.py", "compare", str(tmp_path), "focused"])
    assert not capsys.readouterr().out
    verdict = facts.gate(tmp_path)
    assert verdict.startswith("FIX:") and f"focused.{tree}.json" in verdict and "regenerate" in verdict


def put(run, name, **kw):
    (run / "results").mkdir(parents=True, exist_ok=True)
    rec = {"kind": "tests", "passed": [], "failed": [], "skipped": [], "errors": [], **kw}
    primary = re.fullmatch(r'(.+\.(?:base|head))-(?:alone.*|group)\.json', name)
    target = run / 'results' / (primary[1] + '.json') if primary else None
    rec.update(attempt=time.time_ns(), source='fixture', parent=json.loads(target.read_text())['attempt'] if target and target.exists() else None,
               exit_code=int(bool(rec['failed'] or rec['errors'])), diagnostics={n: ['fixture failure'] for n in rec['failed']})
    (run / "results" / name).write_text(json.dumps(rec))


def closed(run):
    Path(run, "spec.md").write_text("# Spec\n")
    facts.track(run, "set", [facts.track(run, "add", ["verify", "related", "tests", "pass"]), "done", "41 pass"])


def lane_report(run):
    closed(run)
    put(run, "unit.base.json", passed=["a"])
    put(run, "unit.head.json", passed=["a"])
    report = run / "report.md"
    report.write_text(re.sub(r"<[^<>\n]+>", "x", facts.report(run)))
    return report


def test_missing_state_never_passes(tmp_path):
    """A run from before the checklist, or one that lost it, has proven nothing."""
    assert "no checklist" in facts.gate(tmp_path) and "no check results" in facts.gate(tmp_path)
    assert facts.report(tmp_path).startswith("not ready to report")
    closed(tmp_path)
    put(tmp_path, "unit.base.json", passed=["a"])  # saved on the base, never run on the delivery
    assert facts.gate(tmp_path).startswith("FIX: unit: run * alone")


def test_seven_failures_on_both_trees_are_baseline_and_pass_the_gate(tmp_path):
    failing = [f"t{i}" for i in range(7)]
    put(tmp_path, "unit.base.json", failed=failing, passed=["a"])
    put(tmp_path, "unit.head.json", failed=failing, passed=["a", "b"])
    closed(tmp_path)
    c = facts.compare(tmp_path, "unit")
    assert c["baseline"] == failing and not (c["new"] or c["flaky"] or c["rerun-head"] or c["rerun-base"])
    assert facts.gate(tmp_path).startswith("PASS")


def test_a_new_name_is_rerun_alone_then_decided(tmp_path):
    put(tmp_path, "unit.base.json", passed=["a", "b"])
    put(tmp_path, "unit.head.json", failed=["a", "b", "c"])
    c = facts.compare(tmp_path, "unit")
    assert c["rerun-head"] == ["a", "b", "c"] and facts.gate(tmp_path).startswith("FIX")
    put(tmp_path, "unit.head-alone.json", passed=["a"], failed=["b", "c"])
    (tmp_path / "results" / "unit.head-alone.raw.json").write_text('{"numFailedTests": 2}')  # the reporter's own
    c = facts.compare(tmp_path, "unit")
    assert c["rerun-group"] == ["a"] and c["new"] == ["b"] and c["rerun-base"] == ["c"]
    put(tmp_path, "unit.base-alone.json", failed=["c"])
    c = facts.compare(tmp_path, "unit")
    assert c["baseline"] == ["c"] and c["new"] == ["b"] and "new failure b" in facts.gate(tmp_path)
    put(tmp_path, "unit.head.json", failed=["c", "d"])  # d: a test the delivery added, absent on the base
    put(tmp_path, "unit.head-alone.json", failed=["c", "d"])
    assert facts.compare(tmp_path, "unit")["new"] == ["d"]


def test_static_errors_compare_by_id_without_reruns(tmp_path):
    put(tmp_path, "types.base.json", kind="static", errors=["a.ts:TS1:x"])
    put(tmp_path, "types.head.json", kind="static", errors=["a.ts:TS1:x", "b.ts:TS2:y"])
    c = facts.compare(tmp_path, "types")
    assert c["baseline"] == ["a.ts:TS1:x"] and c["new"] == ["b.ts:TS2:y"]


def test_a_new_file_cannot_inherit_another_files_static_errors(tmp_path):
    put(tmp_path, "types.base.json", kind="static", errors=[
        "old.test.js:TS2304:Cannot find name 'expect'.",
        "views/__tests__/old.spec.js:TS2307:Cannot find module '../Old.vue' or its corresponding type declarations."])
    put(tmp_path, "types.head.json", kind="static", errors=[
        "new.test.js:TS2304:Cannot find name 'expect'.",
        "views/__tests__/new.spec.js:TS2307:Cannot find module '../a/New.vue' or its corresponding type declarations.",
        "new.test.js:TS2339:Property 'typo' does not exist on type 'User'."])
    c = facts.compare(tmp_path, "types")
    assert len(c["new"]) == 3 and not c["baseline"]


def test_track_needs_evidence_and_the_gate_orders_its_verdicts(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    a = facts.track(tmp_path, "add", ["verify", "related", "tests", "pass"])
    b = facts.track(tmp_path, "add", ["report", "merge", "approved"])
    assert facts.track(tmp_path, "add", ["verify", "related", "tests", "pass"]) == a
    with pytest.raises(SystemExit, match="evidence"):
        facts.track(tmp_path, "set", [a, "done"])
    assert facts.gate(tmp_path).startswith("FIX") and a in facts.track(tmp_path, "open", [])
    facts.track(tmp_path, "set", [a, "done", "41", "pass"])
    put(tmp_path, "unit.base.json", passed=["a"])
    put(tmp_path, "unit.head.json", passed=["a"])
    with pytest.raises(SystemExit, match="loop's work.*spec question"):  # fix or scope is never the user's
        facts.track(tmp_path, "set", [b, "user", "the smallest-fix scope rules out the transaction fix"])
    assert "no spec.md" in facts.gate(tmp_path)  # without one, a clash of the user's lines cannot be asked
    (tmp_path / "spec.md").write_text("# Spec\n")
    facts.track(tmp_path, "set", [b, "user", "external: a required approving review"])
    c = facts.track(tmp_path, "add", ["design", "screens", "match"])
    with pytest.raises(SystemExit, match="cannot be skipped"):  # "too big" or "out of scope" is the loop's work
        facts.track(tmp_path, "set", [c, "skip", "out of scope for the smallest fix"])
    facts.track(tmp_path, "set", [c, "skip", "n/a: no screen changes"])
    (tmp_path / "now.md").write_text("## Instructions\n- [ ] merge it if there are no regressions\n")
    d = facts.track(tmp_path, "add", ["report", "merge", "it", "if", "there", "are", "no", "regressions"])
    with pytest.raises(SystemExit, match="only the user drops it"):
        facts.track(tmp_path, "set", [d, "skip", "machine: no merge rights here"])
    facts.track(tmp_path, "set", [d, "done", "merged"])
    (tmp_path / "results" / "ci.json").write_text(json.dumps([{"name": "test", "bucket": "pending"}]))
    assert facts.gate(tmp_path) == f"NEEDS-USER: {b} external: a required approving review"
    ci = [{"name": "test", "bucket": "pass"}, {"name": "quality", "bucket": "skipping"}, {"name": "lint", "bucket": "fail"}]
    (tmp_path / "results" / "ci.json").write_text(json.dumps(ci))
    assert facts.gate(tmp_path) == f"NEEDS-USER: {b} external: a required approving review"
    ci[-1]["bucket"] = "pass"
    (tmp_path / "results" / "ci.json").write_text(json.dumps(ci))
    assert facts.gate(tmp_path) == f"NEEDS-USER: {b} external: a required approving review"
    assert facts.report(tmp_path).startswith("⚠️ Done except")


@pytest.fixture
def published(tmp_path, monkeypatch):
    live = dict(body='Published', headRefOid='1'*40, baseRefOid='2'*40, statusCheckRollup=[dict(name='unit', conclusion='SUCCESS')])
    monkeypatch.setattr(facts, '_published', lambda *a: live)
    monkeypatch.setattr(facts, '_head', lambda tree: live['headRefOid'])
    def capture():
        d = tmp_path / 'results'
        write(d/'pr-1.json', dict(url='url', head=live['headRefOid'], base=live['baseRefOid'], body=facts._body_hash('Published'), tree='.', qa=facts._pr_qa(tmp_path)))
        write(d/'ci.json', dict(url='url', head=live['headRefOid'], base=live['baseRefOid'], checks=facts._checks(live)))
    return capture


def test_checked_report_and_undraft_are_not_their_own_prerequisites(tmp_path, published):
    run = tmp_path
    closed(run)
    for tree in ('base', 'head'):
        put(run, f'unit.{tree}.json', passed=['checks'])
    report_id = facts.track(run, 'add', ['report', 'Publish incremental verified commits and provide the checked report.'])
    ready_id = facts.track(run, 'add', ['instruction', 'Undraft it once done'])
    assert facts.gate(run).startswith('FIX:')
    draft = facts.report(run, draft=True)
    assert draft.startswith('Draft:')
    (run / 'report-draft.md').write_text(re.sub(r'<[^<>\n]+>', 'written', draft))
    assert facts.check_report(run, draft=True).startswith('DRAFT CHECKED:')
    assert facts.check_report(run, close=False).startswith('FIX:')
    assert not facts.gate(run, before_ready=True).startswith('READY:')  # mixed publish/report still needs proof
    facts.track(run, 'set', [report_id, 'done', 'incremental pushes verified independently; draft report checked'])
    qa = facts.track(run, 'add', ['qa', 'Exercise changed flow'])
    assert qa in facts.gate(run, before_ready=True)
    facts.track(run, 'set', [qa, 'done', 'observed expected result'])
    published()
    assert ready_id in facts.gate(run, before_ready=True)  # the model has not said what is left of it
    facts.track(run, 'set', [ready_id, 'implemented', 'work done and checked', '--after', 'ready'])
    assert facts.gate(run, before_ready=True).startswith('READY:')
    assert ready_id in facts.gate(run)
    merge = facts.track(run, 'add', ['instruction', 'Merge it once done'])
    facts.track(run, 'set', [merge, 'implemented', 'work done and checked', '--after', 'merge'])
    assert facts.gate(run, before_ready=True).startswith('READY:')
    assert ready_id in facts.gate(run, before_merge=True)
    facts.track(run, 'set', [ready_id, 'done', 'remote isDraft=false'])
    assert facts.gate(run, before_merge=True).startswith('READY:')
    assert merge in facts.gate(run)
    facts.track(run, 'set', [merge, 'done', 'remote merged'])
    assert facts.gate(run).startswith('PASS:')
    assert facts.check_report(run, close=False).startswith('FIX:')  # draft never becomes the delivered report
    (run / 'report.md').write_text(re.sub(r'<[^<>\n]+>', 'written', facts.report(run)))
    assert facts.check_report(run, close=False).startswith('PASS:')


@pytest.mark.parametrize("instruction", ["Undraft it once done", "Undraft the PR only if CI passes",
                                         "get it out of draft when you're happy with it"])
def test_readiness_waits_on_what_the_model_says_is_left_not_on_the_words(tmp_path, instruction, published):
    """No wording decides: the instruction holds the ready gate until the model records that only the ready
    action is left (`--after ready`, with evidence for the rest). A requirement it reads in the words (CI, QA)
    keeps it open, as it would any other unfinished part."""
    closed(tmp_path)
    for tree in ("base", "head"):
        put(tmp_path, f"unit.{tree}.json", passed=["checks"])
    item = facts.track(tmp_path, "add", ["instruction", instruction])
    published()
    gate = facts.gate(tmp_path, before_ready=True)
    assert gate.startswith("FIX:") and item in gate and "--after ready" in gate
    with pytest.raises(SystemExit):
        facts.track(tmp_path, "set", [item, "done", "x", "--after", "ready"])  # --after goes with implemented
    facts.track(tmp_path, "set", [item, "implemented", "fix pushed; CI green", "--after", "ready"])
    assert facts.gate(tmp_path, before_ready=True).startswith("READY:")
    assert item in facts.gate(tmp_path, before_merge=True)  # undrafting comes before a merge
    assert item in facts.gate(tmp_path)

def test_the_report_waits_for_the_loop(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    closed(tmp_path)
    put(tmp_path, "unit.base.json", passed=["a"])
    put(tmp_path, "unit.head.json", failed=["a"])
    put(tmp_path, "unit.head-alone.json", failed=["a"])
    assert facts.report(tmp_path).startswith("not ready to report")
    put(tmp_path, "unit.head.json", passed=["a"])
    out = facts.report(tmp_path)
    assert out.startswith("✅ Done") and "✅ unit: 1 pass, 0 baseline, 0 new" in out
    assert "## Decided on my own" not in out
    (tmp_path / "run.md").write_text("09:10 Decided: skipped the security job · because the workflow disables it\n")
    assert "- skipped the security job: the workflow disables it" in facts.report(tmp_path)
    assert facts.check_report(tmp_path).startswith("FIX: write the report")
    (tmp_path / "report.md").write_text("Merged PR #5.\n\nProof\n- 95 passed\n")
    bad = facts.check_report(tmp_path)
    assert "status line" in bad and "missing `## Test it`" in bad and "Proof line changed" in bad
    (tmp_path / "report.md").write_text(out)
    assert "unwritten cell <goal>" in facts.check_report(tmp_path)
    filled = re.sub(r"<[^<>\n]+>", "x", out)
    (tmp_path / "report.md").write_text(filled)
    assert facts.check_report(tmp_path).startswith("PASS")
    (tmp_path / "report.md").write_text(filled.replace("✅ Done: x", "✅ Approved: x"))
    assert facts.check_report(tmp_path).startswith("PASS")
    # A passing report closes the chat's run, so later messages are ordinary work, not the run's.
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    (tmp_path / "now.md").touch()
    facts.active(tmp_path)
    assert facts.check_report(tmp_path).endswith("the run is closed for this chat")
    assert not (tmp_path / "home/cpipe/active/s1.json").exists()


def test_active_registers_this_chat(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "profiles" / "p"))
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    with pytest.raises(SystemExit, match="no now.md"):  # a flag or a wrong path registers nothing
        facts.active(tmp_path / "--help")
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "now.md").touch()
    facts.active(tmp_path / "run")
    assert json.loads((tmp_path / "cpipe/active/s1.json").read_text())["run_dir"] == str((tmp_path / "run").resolve())
    facts.active(tmp_path / "run", done=True)
    assert not (tmp_path / "cpipe/active/s1.json").exists()
    # A compaction continued the chat as s2: closing it also drops s1's record, which the plugin still follows.
    home = tmp_path / "profiles" / "p"
    home.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home / "state.db")
    db.executescript("CREATE TABLE sessions (id TEXT, parent_session_id TEXT, model_config TEXT);"
                     "INSERT INTO sessions (id, parent_session_id) VALUES ('s2', 's1'), ('s1', NULL);")
    db.commit()
    db.close()
    facts.active(tmp_path / "run")
    monkeypatch.setenv("HERMES_SESSION_ID", "s2")
    facts.active(tmp_path / "run", done=True)
    assert not (tmp_path / "cpipe/active/s1.json").exists()
    db = sqlite3.connect(home / "state.db")  # a --parallel lane: a sub-agent of chat s2
    db.execute("""INSERT INTO sessions VALUES ('lane', 's2', '{"_delegate_from": "s2"}')""")
    db.commit()
    db.close()
    facts.active(tmp_path / "run")
    monkeypatch.setenv("HERMES_SESSION_ID", "lane")
    facts.active(tmp_path / "run")
    facts.active(tmp_path / "run", done=True)
    assert (tmp_path / "cpipe/active/s2.json").exists() and not (tmp_path / "cpipe/active/lane.json").exists()


def test_chat_flags_follow_this_chats_profile_model_and_switched_provider(tmp_path, monkeypatch):
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("CREATE TABLE sessions (id TEXT, profile_name TEXT, model TEXT, billing_provider TEXT, "
               "model_config TEXT)")
    db.execute("INSERT INTO sessions VALUES ('s1', 'builder', 'model-a', 'prov-a', NULL)")
    db.execute("INSERT INTO sessions VALUES ('s2', 'builder', 'model-b', 'prov-a', '{\"provider\": \"prov-b\"}')")
    db.commit()
    db.close()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    assert facts.chat() == "hermes -p builder chat -m model-a --provider prov-a"
    monkeypatch.setenv("HERMES_SESSION_ID", "s2")
    assert facts.chat() == "hermes -p builder chat -m model-b --provider prov-b"
    assert facts.chat("forge") == "hermes -p forge chat -m model-b --provider prov-b"
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("INSERT INTO sessions VALUES ('s3', 'builder', 'model-c', 'prov-c', '{\"service_tier\": \"priority\"}')")
    db.commit(); db.close()
    monkeypatch.setenv("HERMES_SESSION_ID", "s3")
    assert facts.chat() == "hermes -p builder chat -m model-c --provider prov-c"  # its own speed already
    assert facts.chat("forge") == "hermes -p forge chat -m model-c --provider prov-c --service-tier priority"


def test_an_instruction_the_user_never_wrote_holds_the_gate_and_every_brief(tmp_path, monkeypatch):
    """A reading of an answer ("disclose the gap") written as the user's words would let a role stop short."""
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("CREATE TABLE sessions (id TEXT, parent_session_id TEXT, model_config TEXT)")
    db.execute("CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT)")
    db.executemany("INSERT INTO sessions (id, parent_session_id) VALUES (?, ?)", [("s1", None), ("s2", "s1")])
    db.executemany("INSERT INTO messages VALUES (?, ?, ?)", [
        ("s1", "user", "Fix it and do an incremental\ncommit"), ("s2", "user", "Just use what is current now"),
        ("s2", "assistant", "Disclose the gap")])
    db.commit()
    db.close()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_ID", "s2")
    run = tmp_path / "run"
    run.mkdir()
    (run / "brief-plan-1.md").write_text("plan it")
    now = run / "now.md"
    now.write_text("## Instructions\n- [x] do an incremental commit\n- [ ] Just use what is current now\n## Current\n")
    assert facts.unsaid(run) == [] and "plan it" in facts.brief(str(run), "/w", "plan", 1)
    now.write_text("## Instructions\n- [ ] Just use what is current now. Disclose the gap\n## Current\n")
    assert facts.unsaid(run) == ["Just use what is current now. Disclose the gap"]
    assert "not in the user's words" in facts.gate(run)
    with pytest.raises(SystemExit, match="not in the user's words"):
        facts.brief(str(run), "/w", "plan", 1)


def test_a_run_continued_in_a_new_chat_keeps_the_users_words_of_the_first(tmp_path, monkeypatch):
    """The second chat's gate rejected every instruction and spec quote the user wrote in the first one."""
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("CREATE TABLE sessions (id TEXT, parent_session_id TEXT, model_config TEXT)")
    db.execute("CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT)")
    db.executemany("INSERT INTO sessions (id, parent_session_id) VALUES (?, ?)", [("a1", None), ("b1", None)])
    db.executemany("INSERT INTO messages VALUES (?, ?, ?)", [
        ("a1", "user", 'Port only #1. Remove item I2 ("no new risks").'), ("b1", "user", "continue")])
    db.commit()
    db.close()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    run = tmp_path / "run"
    run.mkdir()
    (run / "now.md").write_text(
        '## Instructions\n- not yet: "Port only #1."\n- met: "Remove item I2 (\\"no new risks\\")."\n'
        '- not yet: "Run it to the report without stopping: ask me only spec questions (cpipe:run, spec.md), keep '
        'working while they are open, and wait on them only when nothing else is left."\n## Current\n')
    (run / "spec.md").write_text('# Spec\n- C1: keep auth · from: "Remove item I2 (\\"no new risks\\")."\n')
    assert facts._told(run) == ["Port only #1.", 'Remove item I2 ("no new risks").']  # not cpipe's run text
    monkeypatch.setenv("HERMES_SESSION_ID", "a1")
    facts.active(run)
    monkeypatch.setenv("HERMES_SESSION_ID", "b1")
    assert facts.unsaid(run) == [] and facts.unsourced(run) == []
    (run / "chats").unlink()  # a run registered before the chats record: its chats' records still count
    assert facts.unsaid(run) == []
    (tmp_path / "cpipe" / "active" / "a1.json").unlink()
    assert facts.unsaid(run) == ["Port only #1.", 'Remove item I2 ("no new risks").']


def test_gate_reads_history_once_and_keeps_messages_separate(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("create table sessions (id, parent_session_id, model_config)")
        db.execute("create table messages (session_id, role, content)")
        for message in ("Keep the draft", "open today", "[cpipe watcher] The gate: publish the draft"):
            db.execute("insert into messages values ('s', 'user', ?)", (message,))
    (tmp_path / "now.md").write_text("## Instructions\n- [ ] Keep the draft open today\n")
    (tmp_path / "spec.md").write_text('- C1: publish · from: "publish the draft"\n')
    reads = []
    original = facts._said
    def counted(*args):
        reads.append(1)
        return original(*args)
    monkeypatch.setattr(facts, "_said", counted)
    verdict = facts.gate(tmp_path, "s")
    assert len(reads) == 1
    assert facts.UNSAID.format("Keep the draft open today") in verdict
    assert facts.UNSOURCED.format("C1") in verdict


def test_a_whole_loop_through_the_command_line(tmp_path):
    """'Merge it if there are no regressions': failures on both trees are baseline, a new one loops, then PASS."""
    import subprocess
    import sys

    def cli(*args):
        if args[0] == 'results':
            # Model the production runner contract: begin, produce raw report and runner log, collect.
            dest, raw = args[1], Path(args[3])
            subprocess.run([sys.executable, str(facts.__file__), 'results', str(dest), '--begin'], check=True, capture_output=True)
            raw.touch()
            log = raw.with_suffix('.log')
            log.write_text('exit 1\n' if '<failure' in raw.read_text() else 'exit 0\n')
            args = (*args, '--log', log)
        out = subprocess.run([sys.executable, spec.origin, *map(str, args)], capture_output=True, text=True)
        return (out.stdout + out.stderr).strip()

    def junit(name, failing):
        cases = "".join(f'<testcase classname="t" name="{n}">' + ('<failure message="x"/>' if n in failing else "")
                        + "</testcase>" for n in ["old", "new", "ok"])
        return write(tmp_path / name, f"<testsuites><testsuite>{cases}</testsuite></testsuites>")

    run, res = tmp_path / "run", tmp_path / "run" / "results"
    res.mkdir(parents=True)
    (run / "spec.md").write_text("# Spec\n")
    item = cli("track", run, "add", "report", "merge it if there are no regressions").split()[-1]
    cli("results", res / "unit.base.json", "junit", junit("base.xml", {"old"}))
    cli("results", res / "unit.head.json", "junit", junit("head.xml", {"old", "new"}))
    assert "rerun-head: t::new" in cli("compare", run, "unit") and cli("gate", run).startswith("FIX")
    cli("results", res / "unit.head-alone.json", "junit", junit("alone.xml", {"new"}))
    assert "new: t::new" in cli("compare", run, "unit") and "new failure t::new" in cli("gate", run)
    cli("results", res / "unit.head.json", "junit", junit("fixed.xml", {"old"}))  # fixed at its cause
    for stale in res.glob("unit.head-alone*.json"):
        stale.unlink()
    assert "baseline: t::old" in cli("compare", run, "unit") and cli("gate", run) == f"FIX: {item} merge it if there are no regressions"
    cli("track", run, "set", item, "done", "no new failures; merged")
    assert cli("gate", run).startswith("PASS") and cli("report", run).startswith("✅ Done")


def sessions(home, *rows):
    """A state.db of (id, parent, started, ended, end_reason, last activity, sub-agent?) rows."""
    db = sqlite3.connect(home / "state.db")
    db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT, parent_session_id TEXT, started_at REAL, ended_at REAL,"
               " end_reason TEXT, last_activity_at REAL, model_config TEXT, cwd TEXT, git_repo_root TEXT)")
    db.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,'',NULL)",
                   [(*r[:6], json.dumps({"_delegate_from": "chat"} if r[6] else {})) for r in rows])
    db.commit(); db.close()


@pytest.mark.parametrize("invalid", [0, -1])
def test_lane_capacity_rejects_invalid_override(tmp_path, invalid):
    saved = tmp_path / "at-once"
    saved.write_text("3\n")
    args = ["cpipe.py", "lanes", str(tmp_path), "--at-once", str(invalid)]
    assert facts.main(args) == 2
    assert facts.main(args[:3] + ["--at-once", "2"] + args[3:]) == 2
    assert saved.read_text() == "3\n"
    with pytest.raises(ValueError, match="positive concurrency"):
        facts.lanes(tmp_path, invalid)
    assert saved.read_text() == "3\n"


@pytest.mark.parametrize("invalid", [b"0", b"-1", b"bad", b"\xff"])
def test_lane_capacity_ignores_invalid_saved_limit(tmp_path, invalid, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "at-once").write_bytes(invalid)
    (tmp_path / "1").mkdir()
    (tmp_path / "1/brief.md").write_text("# issue 1\n")
    assert "START 1" in facts.lanes(tmp_path, record=False).splitlines()


def test_lane_capacity_replaces_saved_limit_atomically(tmp_path):
    saved = tmp_path / "at-once"
    saved.write_text("3\n")
    with saved.open() as reader:
        facts.lanes(tmp_path, 2)
        assert reader.read() == "3\n"
    assert saved.read_text() == "2\n"


@pytest.mark.parametrize("first", [None, ["1"]])
def test_lane_recorders_share_batch_lock(tmp_path, monkeypatch, first):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in "12":
        (tmp_path / name).mkdir()
        (tmp_path / name / "brief.md").write_text(f"# issue {name}")
    writing, competing, release = Event(), Event(), Event()
    write = facts._write_atomic

    def pause(path, text):
        if path == tmp_path / "1/started":
            writing.set()
            assert release.wait(5)
        return write(path, text)

    def compete():
        competing.set()
        return facts.lanes(tmp_path, dispatch=["2"])

    monkeypatch.setattr(facts, "_write_atomic", pause)
    with ThreadPoolExecutor(2) as pool:
        owner = pool.submit(facts.lanes, tmp_path, 1, dispatch=first)
        try:
            assert writing.wait(5)
            other = pool.submit(compete)
            assert competing.wait(5)
            with pytest.raises(TimeoutError):
                other.result(timeout=0.2)
        finally:
            release.set()
        assert "START 1" in owner.result()
        with pytest.raises(ValueError, match="only 0 dispatch slots"):
            other.result()
    assert not (tmp_path / "2/started").exists()


@pytest.mark.parametrize("rollback_error", [False, True])
def test_selective_dispatch_second_lane_io_failure(tmp_path, monkeypatch, rollback_error):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in "123":
        (tmp_path / name).mkdir()
        (tmp_path / name / "brief.md").write_text(f"# issue {name}")
    for name, value in {"at-once": "7", "1/session": "old", "1/started": "1", "1/stalls": "1",
                        "1/inbox.md": "retry", "1/last-session": "older", "3/session": "untouched"}.items():
        path = tmp_path / name
        path.write_text(value)
        os.utime(path, ns=(12345678901, 12345678901))

    def snapshot():
        return {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in tmp_path.rglob("*") if f.is_file()}

    before = snapshot()
    write, unlink = facts._write_atomic, Path.unlink

    def fail_second(path, text):
        result = write(path, text)
        if path == tmp_path / "2/started":
            assert not (tmp_path / "1/session").exists()
            assert not (tmp_path / "1/stalls").exists()
            raise OSError("second write failed")
        return result

    def fail_cleanup(path, **kwargs):
        if rollback_error and path == tmp_path / "2/started":
            raise OSError("cleanup denied")
        return unlink(path, **kwargs)

    monkeypatch.setattr(facts, "_write_atomic", fail_second)
    monkeypatch.setattr(Path, "unlink", fail_cleanup)
    with pytest.raises(OSError, match="second write failed") as error:
        facts.lanes(tmp_path, 2, dispatch=["1", "2"])
    after = snapshot()
    if rollback_error:
        assert "rollback" in str(error.value) and "cleanup denied" in str(error.value)
        after.pop(tmp_path / "2/started")
    assert after == before


@pytest.mark.parametrize("marker", ["last-session", "session"])
@pytest.mark.parametrize("link", ["symlink_to", "hardlink_to"])
def test_legacy_marker_alias_cannot_corrupt_target(tmp_path, monkeypatch, marker, link):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    lane = tmp_path / "cpipe/lanes/b/1"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# issue 1")
    (lane / "started").write_text("1")
    target = tmp_path / "target"
    target.write_text("untouched")
    getattr(lane / marker, link)(target)
    if marker == "session":
        (lane / "run").write_text(str(tmp_path))
        (tmp_path / "now.md").touch()
        facts.active(tmp_path, session_id="worker")
    else:
        (lane / "session").write_text("worker")
        assert "RESUME 1" in facts.lanes(lane.parent)
    assert target.read_text() == "untouched"
    assert (lane / marker).read_text().strip() == "worker"
    assert not (lane / marker).samefile(target)


def test_selective_dispatch_does_not_write_through_marker_alias(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in "12":
        (tmp_path / name).mkdir()
        (tmp_path / name / "brief.md").write_text(f"# issue {name}")
    (tmp_path / "1/started").symlink_to(tmp_path / "2/started")
    with pytest.raises(OSError):
        facts.lanes(tmp_path, 1, dispatch=["1"])
    assert not (tmp_path / "2/started").exists()
    assert not (tmp_path / "at-once").exists()


def test_selective_dispatch_checks_all_lanes_before_writing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now, batch = time.time(), tmp_path / "batch"
    sessions(tmp_path, ("live", "chat", now - 600, None, None, now, True),
             ("quick", "chat", now - 5, now - 1, None, now - 1, True))
    for name in "123456":
        lane = batch / name
        lane.mkdir(parents=True)
        (lane / "brief.md").write_text(f"# issue {name}")
    (batch / "1/session").write_text("old")
    (batch / "1/started").write_text("1")
    (batch / "1/stalls").write_text("0")
    (batch / "2/session").write_text("quick")
    (batch / "3/run").write_text(str(tmp_path))
    (tmp_path / "chats").write_text("live")
    (batch / "4/waits-on").write_text("1")
    args = ["cpipe.py", "lanes", str(batch), "--at-once", "3", "--dispatch", "6"]
    for invalid in ("", "../1", "99", "6", "2", "3", "4"):
        assert facts.main(args + ["--dispatch", invalid]) == 2
    assert facts.main(args + ["--read-only"]) == 2
    assert facts.main(args + ["--dispatch", "5", "--dispatch", "1"]) == 2
    assert not (batch / "at-once").exists()
    assert not (batch / "6/started").exists()
    assert "START 6" not in facts.lanes(batch, 3, record=False)
    assert not facts.main(args)
    assert capsys.readouterr().out.splitlines()[-1] == "START 6"
    assert (batch / "6/started").exists() and not (batch / "5/started").exists()
    assert (batch / "1/session").read_text() == "old"
    assert (batch / "1/started").read_text() == "1"
    assert (batch / "1/stalls").read_text() == "0"
    assert not (batch / "3/session").exists()


def test_lanes_start_resume_and_report(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now, batch = time.time(), tmp_path / "b"
    def lane(name, session=None, run=None, started=now - 4000):
        d = batch / name
        d.mkdir(parents=True)
        (d / "brief.md").write_text(f"# issue {name}\nLoad the skill…\n")
        if session:
            (d / "session").write_text(session)
        if started:
            (d / "started").write_text(str(started))
        if run:
            run.mkdir()
            (d / "run").write_text(str(run))
        return run
    sessions(tmp_path, ("s1", "chat", now - 600, None, None, now - 10, True),
             ("s2", "chat", now - 4000, now - 100, None, now - 100, True),
             ("s3", "chat", now - 3000, now - 100, None, now - 100, True),
             ("s4", "chat", now - 200, now - 40, None, now - 40, True),
             ("s7", "chat", now - 4000, now - 3000, "compression", now - 3000, True),
             ("s7b", "s7", now - 3000, None, None, now - 5, True))
    (lane("1", "s1", tmp_path / "r1") / "now.md").write_text("## Step\n6/11 Build · round 2\n")
    report = lane_report(lane("2", "s2", tmp_path / "r2")).read_text()
    lane("3", "s3")
    lane("4", "s4")
    lane("5", started=None)
    lane("6", started=None)
    lane("7", "s7")  # compacted: its continuation still runs
    lane("8", started=now - 30)  # just started: no session yet
    out = facts.lanes(batch, at_once=5, report_of="2").splitlines()
    assert "1 issue 1 · running · 6/11 Build · round 2 · 10 min · plans 0, builds 0" in out
    assert "2 issue 2 · reported · ✅ Done: x" in out
    assert "3 issue 3 · stopped · ended after 48 min" in out and "RESUME 3" in out
    assert not any(v.startswith("RESUME 4") for v in out)  # cooling down, not a live slot
    assert "7 issue 7 · running · setting up · 50 min" in out and "8 issue 8 · starting" in out
    assert "START 5" in out and "START 6" not in out  # three running, one resume, one start
    assert any(v.startswith("RESUME 4 after ") for v in facts.lanes(batch, 8, record=False).splitlines())
    assert "\n".join(out).endswith("Report of 2:\n" + report)
    assert not (batch / "3" / "session").exists() and (batch / "4" / "session").exists()
    for name in "1345678":
        (batch / name / "brief.md").unlink()
    assert facts.lanes(batch).splitlines()[-1] == "DONE"


def test_dispatch_keeps_last_session_only_for_stall_display(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    lane = tmp_path / "batch/1"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# issue 1")
    (lane / "session").write_text("previous")
    (lane / "started").write_text("1")
    monkeypatch.setattr(facts, "_last_reply", lambda sid: "Approve build?" if sid == "previous" else "")
    assert "RESUME 1" in facts.lanes(lane.parent, dispatch=["1"])
    assert not (lane / "session").exists()
    assert (lane / "stalls").read_text().strip() == "1"
    assert (lane / "last-session").read_text().strip() == "previous"
    (lane / "started").write_text("2")  # no replacement ever registered
    monkeypatch.setattr(facts, "_lane_report", lambda lane, sid: "old report" if sid else "")
    assert "ASK lane 1 (#1): Approve build?" in facts.lanes(lane.parent, record=False)
    (lane / "session").write_text("current")
    assert "Approve build?" not in facts.lanes(lane.parent, record=False)


def test_a_lane_that_stops_twice_without_evidence_goes_to_the_user(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now, batch = time.time(), tmp_path / "batch"
    sessions(tmp_path, ("s1", "chat", now - 4000, now - 3000, None, now - 3000, True),
             ("s2", "chat", now - 4000, now - 3000, None, now - 3000, True))
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, timestamp REAL)")
    db.execute("INSERT INTO messages (session_id, role, content, timestamp) VALUES "
               "('s1', 'assistant', 'Lane 1 status\n- Still blocked: the focused tests need a test-target build.', 1)")
    db.commit(); db.close()
    for name in "12":
        lane = batch / name
        lane.mkdir(parents=True)
        (lane / "brief.md").write_text(f"# 10{name} Issue {name}\n")
        (lane / "session").write_text(f"s{name}")
        (lane / "started").write_text(str(now - 4000))
        os.utime(lane / "brief.md", (now - 5000, now - 5000))
    (batch / "2" / "report.md").write_text("draft")  # lane 2 left evidence in its last run
    os.utime(batch / "2" / "report.md", (now - 3500, now - 3500))

    first = facts.lanes(batch).splitlines()
    assert "RESUME 1" in first and "RESUME 2" in first  # one more try each
    # Both stop again; only lane 2 left anything new
    for name in "12":
        (batch / name / "started").write_text(str(now - 3900))
        (batch / name / "session").write_text(f"s{name}")
    os.utime(batch / "2" / "report.md", (now - 3200, now - 3200))
    out = facts.lanes(batch, record=False).splitlines()
    assert "RESUME 1" not in out and "RESUME 2" in out
    assert any(r.startswith("1 101 Issue 1 · ⛔ stalled · 2 runs") and "test-target build" in r for r in out)
    assert "ASK lane 1 (#101): Still blocked: the focused tests need a test-target build." in out
    mixed = facts.gate(batch)
    assert mixed.startswith("FIX: RESUME 2") and "ASK: lane 1 (#101)" in mixed
    # The user's answer is new input: the lane runs again
    (batch / "1" / "inbox.md").write_text("Answer: yes, build the test target once\n")
    assert "RESUME 1" in facts.lanes(batch, record=False).splitlines()


def test_legacy_board_handoff_resumes_without_requesting_a_role_card(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now = time.time()
    sessions(tmp_path, ("s1", "chat", now - 40, now - 5, None, now - 5, True))
    batch = tmp_path / "batch"
    lane = batch / "1"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# issue 1\n")
    (lane / "started").write_text(str(now - 40))
    (lane / "session").write_text("s1")
    (lane / "board-request.md").write_text("Create the plan card")

    assert facts.lanes(batch, record=False).splitlines()[-1] == "RESUME 1"
    assert (lane / "session").read_text() == "s1"
    assert facts.gate(batch).startswith("FIX: RESUME 1")

    (lane / "board-receipt.md").write_text("plan card recorded")
    assert facts.lanes(batch).splitlines()[-1] == "RESUME 1"
    assert not (lane / "session").exists()
    assert facts.lanes(batch).splitlines()[-1] == "WAIT"


def test_delegation_note_only_for_a_pinned_sub_agent_model(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    config = tmp_path / "config.yaml"
    config.write_text("model:\n  default: big\ndelegation:\n  model: small  # pinned\n  max_iterations: 400\n")
    assert "sub-agent model small" in facts.delegation_note()
    batch = tmp_path / "b" / "1"
    batch.mkdir(parents=True)
    (batch / "brief.md").write_text("# issue 1\n")
    assert facts.lanes(batch.parent).splitlines()[0].startswith("⚠️ Lanes run on the sub-agent model small")
    config.write_text("delegation:\n  model: small\n  backend: profile_routes\n")
    assert facts.delegation_note() == ""
    config.write_text("delegation:\n  model: ''\n")
    assert facts.delegation_note() == ""


def test_active_locks_batch_and_respects_live_owner(tmp_path, monkeypatch):
    import fcntl

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    lane = tmp_path / "cpipe/lanes/b/1"
    lane.mkdir(parents=True)
    (lane / "run").write_text(str(tmp_path))
    (tmp_path / "now.md").touch()
    now = time.time()
    sessions(tmp_path, *((sid, "parent", now, None, None, now, True) for sid in ("one", "two")))
    locked = []
    flock = fcntl.flock

    def observe(fd, op):
        flock(fd, op)
        if op == fcntl.LOCK_EX and os.path.samestat(os.fstat(fd), lane.parent.stat()):
            locked.append(True)

    monkeypatch.setattr(fcntl, "flock", observe)
    facts.active(tmp_path, session_id="one")
    facts.active(tmp_path, session_id="two")
    assert (lane / "session").read_text().strip() == "one"
    assert len(locked) == 2


def test_dispatch_rechecks_registration_after_scan(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    lane = tmp_path / "1"
    lane.mkdir()
    (lane / "brief.md").write_text("# issue 1")

    def register(path, sid):
        (path / "session").write_text("worker")
        return ""

    monkeypatch.setattr(facts, "_lane_report", register)
    with pytest.raises(ValueError, match="registration changed"):
        facts.lanes(tmp_path, dispatch=["1"])
    assert (lane / "session").read_text() == "worker"
    assert not (lane / "started").exists()


def test_dispatch_preserves_registration_during_marker_writes(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    lane = tmp_path / "1"
    lane.mkdir()
    (lane / "brief.md").write_text("# issue 1")
    write = facts._write_atomic

    def register(path, data):
        write(path, data)
        if path == lane / "started":
            (lane / "session").write_text("worker")

    monkeypatch.setattr(facts, "_write_atomic", register)
    with pytest.raises(OSError, match="registration changed"):
        facts.lanes(tmp_path, dispatch=["1"])
    assert (lane / "session").read_text() == "worker"
    assert not (lane / "started").exists()


def test_a_chat_that_continues_a_stopped_lane_takes_it_over(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now = time.time()
    sessions(tmp_path, ("chat", None, now, None, None, now, False),
             ("lane", "dispatcher", now - 900, None, None, now - 5, True))
    batch, run = tmp_path / "cpipe" / "lanes" / "b", tmp_path / "run"
    lane = batch / "1"
    lane.mkdir(parents=True)
    run.mkdir()
    (run / "now.md").write_text("## Step\n2/11 Explore\n")
    (lane / "brief.md").write_text("# issue 1\n")
    (lane / "started").write_text(str(now - 900))
    (lane / "run").write_text(str(run))
    monkeypatch.setenv("HERMES_SESSION_ID", "lane")
    assert "taken over" not in facts.active(run)  # the lane registers its own run
    assert (lane / "session").read_text().strip() == "lane"
    monkeypatch.setenv("HERMES_SESSION_ID", "chat")
    assert "taken over" not in facts.active(run)  # its sub-agent still runs it
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("UPDATE sessions SET ended_at = ? WHERE id = 'lane'", (now - 1,))
    db.commit(); db.close()
    assert "taken over by this chat" in facts.active(run)
    assert facts.lanes(batch).splitlines() == ["1 issue 1 · taken over in its chat · 2/11 Explore", "WAIT"]
    lane_report(run)
    assert facts.lanes(batch, report_of="1").splitlines()[:2] == ["1 issue 1 · reported · ✅ Done: x", "DONE"]


def test_brief_puts_the_header_in_front(tmp_path):
    (tmp_path / "now.md").write_text("## Instructions\n- merge it if no regressions\n\n## Step\n9 review\n")
    (tmp_path / "brief-review-1.md").write_text("Review this change.\n")
    first = facts.brief(str(tmp_path), "/wt", "review", 1)
    assert first.startswith("Direct request") and "Work only in /wt." in first and "<" + "instructions>" not in first
    assert "- merge it if no regressions" in first and "## Step" not in first
    assert f"{tmp_path}/review-reply.md" in first and first.endswith("\n\nReview this change.\n")
    again = facts.brief(str(tmp_path), "/wt", "review", 1, resume=True)
    assert again.startswith("The goal and what must hold are in") and "Work only in" not in again

    assert "You review code" in first  # every profile receives its role criteria
    bare = facts.brief(str(tmp_path), "/wt", "review", 1, bare=True)
    assert bare.index("required outcomes") < bare.index("You review code") < bare.index("Work only in")
    assert "You review code" not in facts.brief(str(tmp_path), "/wt", "review", 1, resume=True, bare=True)
    (tmp_path / "brief-other-1.md").write_text("x")
    assert "You review code" not in facts.brief(str(tmp_path), "/wt", "other", 1, bare=True)  # no stance for it


@pytest.mark.parametrize('resume,role,round_', [(False,'build',1), (False,'review',1), (True,'build',2)])
def test_specialist_brief_is_linked_to_the_tracker_without_board_authority(tmp_path, resume, role, round_):
    (tmp_path / 'now.md').write_text('## Execution mode\nBoard: test-board\nTracking card: t-abcd1234\n')
    (tmp_path / f'brief-{role}-{round_}.md').write_text('Do the requested step.')
    query = facts.brief(tmp_path, '/work', role, round_, resume=resume)
    assert 'Tracking card: test-board/t-abcd1234' in query
    assert 'Only the coordinator updates it' in query
    assert 'Do not create or mutate any board card' in query


def test_a_spec_question_waits_only_when_nothing_else_is_left(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))  # no state.db: only the quote's presence is checked
    run = tmp_path / "run"
    run.mkdir()
    (run / "spec.md").write_text("# Spec\nStatus: drafting\n")
    assert facts.gate(run).startswith("SPEC")  # --spec: the turn may end on the planner's message
    closed(run)
    put(run, "unit.base.json", passed=["a"])
    put(run, "unit.head.json", passed=["a"])
    (run / "spec.md").write_text('# Spec\n- R1: deny strangers · from: "only owners may edit"\n- C1: no migrations\n')
    assert "FIX: spec C1 has no source in the user's words" in facts.gate(run)
    (run / "spec.md").write_text('# Spec\n- R1: deny strangers · from: "only owners may edit"\n- I1: no migrations\n')
    assert facts.gate(run).startswith("FIX: spec R1 has no checklist item")  # every spec line is proven
    r1 = facts.track(run, "add", ["plan", "R1: deny strangers"])
    facts.track(run, "set", [r1, "done", "test_stranger_cannot_edit passes"])
    assert facts.gate(run).startswith("FIX: spec has no L line")  # a requirement names what it is like
    (run / "spec.md").write_text('# Spec\n- R1: deny strangers · from: "only owners may edit"\n'
                                 '- L1: the edit guard · like: api/notes.py:40 · matches: 403 and its message\n')
    assert facts.gate(run).startswith("FIX: spec L1 has no checklist item")  # and proves it
    l1 = facts.track(run, "add", ["plan", "L1: the edit guard"])
    facts.track(run, "set", [l1, "done", "test_stranger_gets_notes_403 passes"])
    assert "✅ R1: deny strangers · test_stranger_cannot_edit passes" in facts.report(run)
    q = facts.track(run, "add", ["build", "may", "admins", "edit?"])
    with pytest.raises(SystemExit, match="not a spec question"):  # a scope question names no spec line
        facts.track(run, "set", [q, "user", "answer: may I widen the scope?"])
    facts.track(run, "set", [q, "user", "answer: R1: may admins edit too? · recommended: yes"])
    assert facts.gate(run) == "ASK: R1: may admins edit too? · recommended: yes"
    assert "waits on your answer" in facts.report(run)
    open_ = facts.track(run, "add", ["qa", "screens", "checked"])
    assert facts.gate(run).startswith("FIX") and " · ASK: R1:" in facts.gate(run)
    facts.track(run, "set", [open_, "done", "1", "pass"])
    lane = tmp_path / "lanes" / "1"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# issue 1\n")
    (lane / "run").write_text(str(run))
    (lane / "inbox.md").touch()
    os.utime(lane / "inbox.md", (time.time() - 2000,) * 2)
    (lane / "started").write_text(str(time.time() - 1000))  # started after its inbox was written, now gone
    assert facts.lanes(lane.parent).splitlines() == [
        "1 issue 1 · ❓ waiting on your answer, here · R1: may admins edit too? · recommended: yes",
        "ASK lane 1 (#1): R1: may admins edit too? · recommended: yes", "WAIT"]
    (lane / "inbox.md").write_text("admins too\n")  # answered: started again
    os.utime(lane / "inbox.md", (time.time() + 5,) * 2)
    assert facts.lanes(lane.parent).splitlines()[-1] == "RESUME 1"
    facts.track(run, "set", [q, "done", "answered: admins too"])
    assert facts.gate(run).startswith("PASS")
    # A goal that needs a large refactor is asked with advice, never dropped as "a follow-up" (PR #6081).
    big = facts.track(run, "add", ["review", "atomic", "upload", "on", "standalone", "MongoDB"])
    with pytest.raises(SystemExit, match="spec.md, Permission"):  # no advice: not a permission question
        facts.track(run, "set", [big, "user", "permission: needs a transaction redesign"])
    ask = ("permission: atomic uploads on standalone MongoDB need the upload flow redesigned, past the "
           "no-large-refactor limit · recommended: yes, a compensating delete after a failed save (3 files)")
    facts.track(run, "set", [big, "user", ask])
    assert facts.gate(run) == "ASK: " + ask  # the run waits on the user, it never reports around it
    assert "waits on your answer" in facts.report(run)
    facts.track(run, "set", [big, "done", "answered: yes; compensating delete built, test_failed_save passes"])
    assert facts.gate(run).startswith("PASS")


def test_cpipes_own_scope_paragraph_is_never_the_users_limit(tmp_path, monkeypatch):
    """ClimateRX #6081: spec R2 "large refactors outside this delivery" quoted cpipe's launch text as the user."""
    plugin = importlib.util.spec_from_file_location("cpipe_plugin", Path(__file__).parents[1] / "__init__.py")
    mod = importlib.util.module_from_spec(plugin)
    plugin.loader.exec_module(mod)
    db = sqlite3.connect(tmp_path / "state.db")
    db.execute("CREATE TABLE sessions (id TEXT, parent_session_id TEXT, model_config TEXT)")
    db.execute("CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT)")
    db.execute("INSERT INTO sessions (id, parent_session_id) VALUES ('s1', NULL)")
    for scope in (mod.SCOPE, *mod.OLD_SCOPES):
        db.execute("INSERT INTO messages VALUES ('s1', 'user', ?)", ("Fix the upload. " + scope,))
    db.commit()
    db.close()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    said = facts._said("s1")
    assert "fix the upload" in said.lower() and "large refactor" not in said.lower()
    assert "permission" in mod.SCOPE.lower() and "never drop it" in mod.SCOPE


def test_cost_capture_subtracts_earlier_usage(tmp_path, monkeypatch):
    root, tree, run = tmp_path / "h", tmp_path / "wt", tmp_path / "run"
    root.mkdir(); tree.mkdir(); run.mkdir()
    db = sqlite3.connect(root / "state.db")
    db.execute("CREATE TABLE sessions (id, profile_name, model, input_tokens, "
               "output_tokens, cache_read_tokens, cwd, started_at)")
    db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",
               ("chat", "", "test-model", 100, 10, 900, str(tree), 0))
    db.commit()
    monkeypatch.setenv("HERMES_HOME", str(root))
    monkeypatch.setenv("HERMES_SESSION_ID", "chat")
    (run / "chats").write_text("chat\n")
    facts.cost(run, tree, start=True)
    before = (run / "usage-start.json").read_bytes()
    facts.cost(run, tree, start=True)
    assert (run / "usage-start.json").read_bytes() == before
    db.execute("UPDATE sessions SET input_tokens=120, output_tokens=15, "
               "cache_read_tokens=1080 WHERE id='chat'")
    db.commit(); db.close()
    text = facts.cost(run, tree)
    assert "since capture" in text.lower()
    cells = [cell.strip() for line in text.splitlines() if "this chat" in line
             for cell in line.split("|")]
    assert all(str(n) in cells for n in (20, 180, 5))


def test_cost_counts_tokens_per_profile_and_model(tmp_path, monkeypatch):
    import sqlite3
    root, tree, run = tmp_path / "h", tmp_path / "wt", tmp_path / "run"
    (root / "profiles" / "builder").mkdir(parents=True)
    tree.mkdir()
    run.mkdir()
    for store, rows in ((root / "state.db", [("chat", "", "sol", 100, 10, 900, "/elsewhere", 0)]),
                        (root / "profiles" / "builder" / "state.db",
                         [("b1", "builder", "terra", 1000, 100, 9000, str(tree), 9e9),
                          ("b2", "builder", "terra", 0, 0, 0, str(tree / "sub"), 9e9),
                          ("old", "builder", "terra", 5, 5, 5, str(tree), 0)])):
        db = sqlite3.connect(store)
        db.execute("CREATE TABLE sessions (id, profile_name, model, input_tokens, output_tokens, "
                   "cache_read_tokens, cwd, started_at)")
        db.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)", rows)
        db.commit()
        db.close()
    monkeypatch.setenv("HERMES_HOME", str(root))
    monkeypatch.setenv("HERMES_SESSION_ID", "chat")
    out = facts.cost(run, tree).splitlines()
    assert out[:2] == ["| Who | Model | Tokens | Cached |", "|---|---|---|---|"]
    assert out[2:-1] == ["| @builder | terra | 10k | 90% |", "| this chat | sol | 1k | 90% |",
                        "| **Total** |  | 11k | 90% |"]
    assert 'legacy/lifetime selection, not exact run usage' in out[-1]


def test_ci_reads_through_passing_errors(tmp_path):
    import types
    def response(checks):
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(dict(url='url', headRefOid='1'*40,
            baseRefOid='2'*40, statusCheckRollup=checks)), stderr='')
    down = types.SimpleNamespace(returncode=1, stdout='', stderr='network unavailable')
    replies = iter([down, response([{'name':'unit','status':'IN_PROGRESS'}]), down,
                    response([{'name':'unit','conclusion':'SUCCESS'}])])
    code, line = facts.ci(tmp_path, 5690, run=lambda *a, **k: next(replies), sleep=lambda s: None)
    assert code == 0 and line == 'CI done: unit success'
    assert json.loads((tmp_path/'results/ci.json').read_text())['head'] == '1'*40
    assert facts.ci(tmp_path, 1, tries=2, run=lambda *a, **k: down, sleep=lambda s: None)[0] == 1
    assert not (tmp_path/'results/ci.json').exists()
    assert facts.ci(tmp_path, 1, tries=2, run=lambda *a, **k: response([]), sleep=lambda s: None) == (0, 'CI done: no checks')


def test_port_lists_source_lines_the_port_lost(tmp_path):
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, text=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t"), git("config", "user.name", "t")
    page = tmp_path / "page.vue"
    page.write_text("<form>\n</form>\n")
    git("add", "."), git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD").stdout.strip()
    page.write_text('<form>\n  <check label="Email" />\n  <tip text="Sent to your email." />\n  }\n</form>\n')
    (tmp_path / "page.test.js").write_text("expect(tip).toBeVisible()\n")
    git("add", "."), git("commit", "-qm", "source")
    source = git("rev-parse", "HEAD").stdout.strip()
    git("checkout", "-q", "-b", "port", base)
    page.write_text('<form>\n    <check label="Email" />\n</form>\n')
    out = facts.port(source, base, root=str(tmp_path)).splitlines()
    assert out[:2] == ["page.vue: 1 source lines not in this change", '  + <tip text="Sent to your email." />']
    assert out[2].startswith("page.test.js:") and out[-1].startswith("FIX: 2 source lines")
    page.write_text('<form>\n<check label="Email" /><tip text="Sent to your email." />\n</form>\n')
    (tmp_path / "page.test.js").write_text("expect(tip).toBeVisible()\n")
    assert facts.port(source, base, root=str(tmp_path)) == "PASS"


def test_skill_version_matches_plugin():
    root = Path(__file__).parents[1]
    v = lambda p: re.search(r"^version: (\S+)$", (root / p).read_text(), re.M).group(1)
    assert v("skills/run/SKILL.md") == v("plugin.yaml")


def test_an_instruction_off_the_checklist_holds_the_gate(tmp_path, monkeypatch):
    """'I will sign in, then QA adds screenshots' was never tracked, so the gate said PASS and the report began."""
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    closed(tmp_path)
    put(tmp_path, "unit.base.json", passed=["a"])
    put(tmp_path, "unit.head.json", passed=["a"])
    (tmp_path / "now.md").write_text("## Instructions\n- [ ] I will login and QA adds\n  screenshots\n## Current\n")
    assert "not on the checklist: I will login and QA adds" in facts.gate(tmp_path)
    i = facts.track(tmp_path, "add", ["instruction", "I", "will", "login", "and", "QA", "adds", "screenshots"])
    facts.track(tmp_path, "set", [i, "done", "qa/client-account.png"])
    assert facts.gate(tmp_path).startswith("PASS")


def test_rounds_count_since_the_latest_plan(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    order = ["plan-1", "build-1", "review-1", "security-1", "build-2", "review-2", "plan-2", "build-3",
             "review-3", "build-4", "build-5", "build-6", "security-2"]
    for t, name in enumerate(order):
        q = logs / f"query-{name}.md"
        q.write_text("x")
        os.utime(q, (1000 + t, 1000 + t))
    line = facts.rounds(tmp_path)
    assert line.startswith("Rounds since plan 2: build 4 (3 since the last plan or review). "
                           "In the whole run: review 3, security 2, qa 0.")
    assert "build at its cap of 3" in line and "review at its cap of 2" in line and "security at" not in line
    assert "Plans 2, builds 6 in all." in line and "LOOPING" not in line
    for t, name in enumerate(["plan-3", "plan-4"]):
        (logs / f"query-{name}.md").write_text("x")
        os.utime(logs / f"query-{name}.md", (2000 + t, 2000 + t))
    assert "LOOPING: 3 re-plans and 6 builds" in facts.rounds(tmp_path)
    (tmp_path / "new" / "logs").mkdir(parents=True)
    assert facts.rounds(tmp_path / "new").startswith("Rounds since the start: build 0")


def test_rounds_flag_a_run_that_spent_its_speed_budget(tmp_path):
    """A run that spent 34 launches over four hours should have been told to stop briefing much earlier."""
    logs = tmp_path / "logs"
    logs.mkdir()

    def launch(name, at):
        q = logs / f"query-{name}.md"
        q.write_text("x")
        os.utime(q, (at, at))

    for n in range(1, 6):
        launch(f"build-{n}", 1000 + n)
    assert "OVER BUDGET" not in facts.rounds(tmp_path)
    for n in range(1, 4):
        launch(f"review-{n}", 1100 + n)
    for n in range(1, 4):
        launch(f"qa-{n}", 1200 + n)
    line = facts.rounds(tmp_path)
    assert "Launches 11 over 3 min." in line and "OVER BUDGET" in line
    assert "in this chat" in line and "one delta review" in line
    for name in ("build-1", "build-2", "build-3", "build-4", "build-5", "review-1", "review-2", "review-3",
                 "qa-1", "qa-2"):
        (logs / f"query-{name}.md").unlink()
    launch("plan-1", 1000)
    launch("build-1", 1000 + facts.SPEED_MINUTES * 60 + 1)
    assert "OVER BUDGET" in facts.rounds(tmp_path)


PLAN_SECTIONS = ["Goal", "Kind", "Base", "Scope", "Non-goals", "Flow map", "Behavior change", "Approach",
                 "Runtime needs", "Writers", "Enforcement", "Known gaps", "Acceptance", "Must not change", "Risks",
                 "Tests", "Checks", "Steps", "Assumptions", "Deliverable"]


def _plan(**over):
    body = {s: "none" for s in PLAN_SECTIONS}
    body.update({"Scope": "src/app.py; src/new_guard.py (new)",
                 "Acceptance": "A1 When a stranger reads, the route returns 404.\nA2 When the owner reads, 200.",
                 "Steps": "S1  src/app.py  read\n    Do: change x\n    Verify: pytest -k read -> pass\n"
                          "    Covers: A1, A2"})
    body.update(over)
    return "\n".join(f"## {name}\n{text}\n" for name, text in body.items() if text is not None)


def test_plan_check_passes_a_complete_plan_and_names_each_gap(tmp_path):
    """A plan that skipped who else writes the data, or how a guarantee holds, looped for hours in review."""
    work = tmp_path / "work"
    (work / "src").mkdir(parents=True)
    (work / "src/app.py").write_text("x")
    run = tmp_path / "run"
    run.mkdir()
    assert facts.plan_check(run, work).startswith("FIX: no plan.md")
    (run / "plan.md").write_text(_plan())
    assert facts.plan_check(run, work) == "PASS: plan structure"
    (run / "plan.md").write_text(_plan(Writers=None, **{"Known gaps": None}))
    line = facts.plan_check(run, work)
    assert line.startswith("FIX:") and "Writers" in line and "Known gaps" in line and "Enforcement" not in line
    (run / "plan.md").write_text(_plan(Enforcement="Wrap both writes in a MongoDB transaction."))
    assert "transaction" in facts.plan_check(run, work) and "Runtime needs" in facts.plan_check(run, work)
    (run / "plan.md").write_text(_plan(Enforcement="Wrap both writes in a transaction.",
                                       **{"Runtime needs": "transactions: replica set in docker-compose.yml:4"}))
    assert facts.plan_check(run, work) == "PASS: plan structure"
    (run / "plan.md").write_text(_plan(Steps="S1  src/app.py  read\n    Do: change x\n    Covers: A1"))
    line = facts.plan_check(run, work)
    assert "S1 has no Verify" in line and "A2 is in no step's Covers" in line
    (run / "plan.md").write_text(_plan(Scope="src/app.py; src/missing.py"))
    assert "src/missing.py" in facts.plan_check(run, work)
    (run / "plan.md").write_text(_plan(Assumptions="x" * 14_001))
    assert "14,000" in facts.plan_check(run, work)


def test_planning_rules_settle_design_before_the_build():
    ROOT = Path(__file__).parents[1]
    plan = (ROOT / "skills/run/steps/plan.md").read_text()
    for section in ("**Writers:**", "**Enforcement:**", "**Known gaps:**", "plan-check"):
        assert section in plan
    assert "single record" in plan and "before the first build" in plan
    roles = (ROOT / "skills/run/roles.md").read_text()
    assert "Writers" in roles and "Enforcement" in roles
    review = (ROOT / "skills/run/steps/review.md").read_text()
    assert "Known gaps" in review


def test_plan_and_failure_rules_keep_runs_fast():
    ROOT = Path(__file__).parents[1]
    plan = (ROOT / "skills/run/steps/plan.md").read_text()
    assert "Runtime needs" in plan and "unconfirmed" in plan
    roles = (ROOT / "skills/run/roles.md").read_text()
    assert "approval prompt" in roles and "not a provider refusal" in roles
    recovery = (ROOT / "skills/run/recovery.md").read_text()
    assert "OVER BUDGET" in recovery and "Speed budget" in recovery


def test_review_cap_ends_the_review_loop_instead_of_reopening_coverage(tmp_path):
    """A Herm lane ran 28 delta reviews for 4 builds: each in-chat fix went back to the reviewer, who found more on
    the fix's own lines. At the cap, the reviews that ran meet the gate and later edits are proven in this chat."""
    logs = tmp_path / 'logs'
    logs.mkdir()
    assert facts.cap(tmp_path, 'review') == ''  # a review that never ran is never skipped
    for n in range(1, 3):
        (logs / f'query-review-{n}.md').write_text('Prior slice')
    line = facts.rounds(tmp_path)
    assert 'review 2' in line and 'step.sh refuses another' in line and 'Every change is reviewed' in line
    assert 'remains open' not in line
    refusal = facts.cap(tmp_path, 'review')
    assert refusal.startswith('CAP: review has run 2 times') and 'in this chat' in refusal
    assert 'delta review of exactly its diff' in refusal
    assert 'another round number or profile' in refusal
    assert facts.cap(tmp_path, 'security') == '' and facts.cap(tmp_path, 'qa') == ''


def test_a_granted_permission_lifts_the_cap_it_names(tmp_path):
    """A Linux lane asked to go past its review cap, the user said "Ok go", and the lane hit the same cap and asked
    again: nothing recorded the yes, so `cap` kept refusing. `grant` records it from the user's own words only."""
    logs = tmp_path / 'logs'
    logs.mkdir()
    for n in range(1, 3):
        (logs / f'query-review-{n}.md').write_text('x')
    assert 'grant' not in facts.cap(tmp_path, 'review')
    assert 'CPIPE_REVIEW_GAP' in facts.cap(tmp_path, 'review')
    with pytest.raises(SystemExit, match="not in now.md's Instructions"):
        facts.grant(tmp_path, 'review', '2', 'Ok go')  # the run never grants itself rounds
    (tmp_path / 'now.md').write_text('# Now\n\n## Instructions\n\n- [ ] "Ok go"\n')
    assert facts.grant(tmp_path, 'review', '2', '"Ok go"').startswith('granted 2 more review launches')
    assert facts.cap(tmp_path, 'review') == ''
    assert 'Granted by the user past the caps: 2 review' in facts.rounds(tmp_path)
    for n in range(3, 5):
        (logs / f'query-review-{n}.md').write_text('x')
    assert 'plus 2 the user granted' in facts.cap(tmp_path, 'review')  # the grant is a number, not a blank cheque
    with pytest.raises(SystemExit, match='role is one of'):
        facts.grant(tmp_path, 'merge', '1', 'Ok go')


def _git(tree, *args):
    return subprocess.run(['git', '-C', str(tree), *args], check=True, capture_output=True, text=True).stdout.strip()


def _reviewed_run(tmp_path, reviews):
    """A worktree with one commit, and a run dir whose <reviews> review rounds each looked at that commit."""
    tree, run = tmp_path / 'wt', tmp_path / 'run'
    tree.mkdir()
    (run / 'logs').mkdir(parents=True)
    _git(tree, 'init', '-q')
    _git(tree, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'base')
    (tree / 'app.js').write_text('one\n')
    _git(tree, 'add', '.')
    _git(tree, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'fix: reviewed')
    head = _git(tree, 'rev-parse', 'HEAD')
    for n in range(1, reviews + 1):
        (run / 'logs' / f'query-review-{n}.md').write_text('x')
        (run / 'logs' / f'review-{n}.txt').write_text(f'session_id: s{n}\ncpipe_head: {head}\nexit 0\n')
    return tree, run


def _commit(tree, name, text):
    (tree / name).parent.mkdir(parents=True, exist_ok=True)
    (tree / name).write_text(text)
    _git(tree, 'add', '.')
    _git(tree, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', f'fix: {name}')


def test_code_committed_after_the_last_review_is_reviewed_past_the_cap(tmp_path):
    """A Linux run's last commit landed after its second, capped review and went into the PR unreviewed; a review
    asked for later found the regression it brought. Unreviewed code reopens a delta review and blocks the gate."""
    tree, run = _reviewed_run(tmp_path, 2)
    assert facts.unreviewed(run, tree) is None
    assert facts.cap(run, 'review', tree).startswith('CAP: review has run 2 times')  # nothing new: no round
    _commit(tree, 'docs/notes.md', 'docs only\n')
    assert facts.unreviewed(run, tree) is None  # docs are exempt
    _commit(tree, 'server/config.js', 'optional in production\n')
    reviewed, files = facts.unreviewed(run, tree)
    assert files == ['server/config.js'] and len(reviewed) == 40
    assert facts.cap(run, 'review', tree) == ''  # past the cap, the delta review is allowed
    (tree / 'app.js').write_text('uncommitted edit\n')
    assert facts.unreviewed(run, tree)[1] == ['app.js', 'server/config.js']


def test_gate_blocks_on_code_changed_after_the_last_review(tmp_path, monkeypatch):
    tree, run = _reviewed_run(tmp_path, 2)
    monkeypatch.setattr(facts, '_run_worktree', lambda run_dir: tree)
    _commit(tree, 'server/config.js', 'x\n')
    assert 'UNREVIEWED: code changed after the last review' in facts.gate(run)
    head = _git(tree, 'rev-parse', 'HEAD')
    (run / 'logs' / 'query-review-3.md').write_text('x')
    (run / 'logs' / 'review-3.txt').write_text(f'session_id: s3\ncpipe_head: {head}\nexit 0\n')
    assert 'UNREVIEWED' not in facts.gate(run)


@pytest.mark.parametrize('role', ['review', 'security'])
def test_automatic_followup_is_scoped_to_role_revision_and_gap(tmp_path, role):
    tree, run = _reviewed_run(tmp_path, 3)
    logs = run / 'logs'
    head = _git(tree, 'rev-parse', 'HEAD')
    for n in range(1, 4):
        (logs / f'query-security-{n}.md').write_text('security')
        (logs / f'security-{n}.txt').write_text(f'session_id: s{n}\ncpipe_head: {head}\nexit 0\n')
    assert facts.cap(run, role, tree).startswith('CAP:')
    gap = 'verify uncovered persistence on final revision'
    assert facts.cap(run, role, tree, gap) == ''
    (logs / f'query-{role}-4.md').write_text('followup')
    (logs / f'{role}-4.txt').write_text(f'session_id: s4\ncpipe_gap: {gap}\ncpipe_head: {head}\nexit 0\n')
    assert facts.cap(run, role, tree, gap).startswith('CAP:')
    _commit(tree, 'server/new.js', 'new code\n')
    assert facts.cap(run, role, tree) == ''
    assert not (run / 'grants.json').exists()


def test_required_delta_review_never_needs_a_round_grant(tmp_path, monkeypatch):
    tree, run = _reviewed_run(tmp_path, 6)
    monkeypatch.setattr(facts, '_run_worktree', lambda run_dir: tree)
    assert facts.cap(run, 'review', tree).startswith('CAP:')
    for n in (7, 8):
        _commit(tree, 'server/a.js', f'change {n}\n')
        assert facts.cap(run, 'review', tree) == ''
        assert 'UNREVIEWED' in facts.gate(run)
        head = _git(tree, 'rev-parse', 'HEAD')
        (run / 'logs' / f'query-review-{n}.md').write_text('delta')
        (run / 'logs' / f'review-{n}.txt').write_text(f'session_id: s{n}\ncpipe_head: {head}\nexit 0\n')
        assert 'UNREVIEWED' not in facts.gate(run)
        assert facts.cap(run, 'review', tree).startswith('CAP:')


def test_a_run_from_before_the_head_footer_uses_the_review_launch_time(tmp_path, monkeypatch):
    tree, run = _reviewed_run(tmp_path, 2)
    for n in (1, 2):
        (run / 'logs' / f'review-{n}.txt').write_text(f'session_id: s{n}\nexit 0\n')
        os.utime(run / 'logs' / f'query-review-{n}.md', (time.time() + 30, time.time() + 30))  # after the commit
    assert facts.unreviewed(run, tree) is None
    later = f'@{int(time.time()) + 120} +0000'  # committed after the last review launched
    monkeypatch.setenv('GIT_COMMITTER_DATE', later)
    _commit(tree, 'server/late.js', 'x\n')
    assert facts.unreviewed(run, tree)[1] == ['server/late.js']


def test_cap_refuses_a_fourth_plan_and_rounds_past_twice_the_speed_budget(tmp_path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    for n in range(1, 4):
        (logs / f'query-plan-{n}.md').write_text('x')
    assert facts.cap(tmp_path, 'plan').startswith('CAP: 3 plans')
    assert facts.cap(tmp_path, 'build') == ''
    for n in range(1, 18):
        (logs / f'query-build-{n}.md').write_text('x')
    assert facts.cap(tmp_path, 'build').startswith('CAP: 20 role launches')
    assert facts.cap(tmp_path, 'qa') == ''  # the first QA round is a required gate
    (logs / 'query-qa-1.md').write_text('x')
    assert facts.cap(tmp_path, 'qa').startswith('CAP: 21 role launches')
    assert facts.cap(tmp_path, 'security') == ''


def test_active_names_the_project_that_holds_the_repository(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    os.system(f"git -C {repo} init -q")
    (repo / ".git" / "cpipe").mkdir()
    run = repo / ".git" / "cpipe"
    (run / "now.md").touch()
    db = sqlite3.connect(home / "projects.db")
    db.executescript("CREATE TABLE projects (id TEXT, name TEXT, primary_path TEXT, archived INTEGER);"
                     "CREATE TABLE project_folders (project_id TEXT, path TEXT);"
                     f"INSERT INTO projects VALUES ('p1', 'Repo', '{repo.resolve()}', 0), ('p2', 'Other', '/elsewhere', 0);")
    db.commit()
    db = sqlite3.connect(home / "state.db")
    db.executescript("CREATE TABLE sessions (id TEXT, parent_session_id TEXT, cwd TEXT, git_repo_root TEXT);"
                     "INSERT INTO sessions VALUES ('s1', NULL, '', NULL), ('s2', NULL, '/elsewhere/x', NULL);")
    db.commit()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    assert "project 'Repo' holds" in facts.active(run)
    monkeypatch.setenv("HERMES_SESSION_ID", "s2")  # already in a project: it stays there
    assert "project:" not in facts.active(run)
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    db = sqlite3.connect(home / "state.db")
    db.executescript("ALTER TABLE sessions ADD COLUMN started_at REAL; ALTER TABLE sessions ADD COLUMN ended_at REAL;"
                     "ALTER TABLE sessions ADD COLUMN end_reason TEXT; ALTER TABLE sessions ADD COLUMN last_activity_at REAL;"
                     "ALTER TABLE sessions ADD COLUMN model_config TEXT;"
                     """UPDATE sessions SET model_config = '{"_delegate_from": "chat"}' WHERE id = 's1';""")
    db.commit(); db.close()
    assert "project:" not in facts.active(run)  # a lane is a sub-agent of its dispatcher's chat


def test_a_batch_gate_reads_its_lanes_without_starting_them(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now, batch = time.time(), tmp_path / "b"
    sessions(tmp_path, ("s1", "chat", now - 600, None, None, now - 10, True))
    for name in ("1", "2"):
        (batch / name).mkdir(parents=True)
        (batch / name / "brief.md").write_text(f"# issue {name}\n")
    (batch / "1" / "session").write_text("s1")
    (batch / "1" / "started").write_text(str(now - 600))
    assert facts.gate(batch) == "FIX: START 2 (parallel.md, A lane's result)"
    assert not (batch / "2" / "started").exists()  # only the dispatcher's own `lanes` records a start
    (batch / "2" / "run").write_text(str(tmp_path / "r2"))
    (tmp_path / "r2").mkdir()
    lane_report(tmp_path / "r2")
    assert facts.gate(batch) == "WAIT: lanes 1 issue 1 · running · setting up · 10 min"
    (tmp_path / "r1").mkdir()
    lane_report(tmp_path / "r1")
    (batch / "1" / "run").write_text(str(tmp_path / "r1"))
    assert facts.gate(batch) == "PASS"


@pytest.mark.parametrize("change", ["open merge", "new instruction", "unchecked report"])
def test_a_batch_resumes_a_lane_with_a_stale_report(tmp_path, monkeypatch, change):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_ID", "dispatcher")
    batch, run = tmp_path / "batch", tmp_path / "run"
    lane = batch / "1"
    lane.mkdir(parents=True)
    run.mkdir()
    (lane / "brief.md").write_text("# issue 1\n")
    (lane / "run").write_text(str(run))
    (lane / "started").write_text("1\n")
    (batch / "now.md").touch()
    facts.active(batch)
    report = lane_report(run)
    assert facts.gate(batch) == "PASS"
    active = tmp_path / "cpipe/active/dispatcher.json"
    assert active.exists()  # checking a lane's report must not close the batch
    (batch / "report.md").write_text(re.sub(r"<[^<>\n]+>", "x", facts.report(batch)))

    item = None
    if change == "open merge":
        item = facts.track(run, "add", ["publish", "verify requested merge"])
    elif change == "new instruction":
        os.utime(report, (1, 1))
        (lane / "inbox.md").write_text("Merge into the corrected target branch.\n")
    else:
        report.write_text("✅ Done: issue 1\n")

    assert facts.gate(batch).startswith("FIX: RESUME 1")
    assert facts.check_report(batch).startswith("FIX: not ready to report")
    assert active.exists()
    out = facts.lanes(batch, report_of="1", record=False).splitlines()
    assert out[-1] == "RESUME 1" and "Report of 1:" not in out

    if item:
        facts.track(run, "set", [item, "done", "merge confirmed on target"])
    lane_report(run)
    assert facts.lanes(batch, record=False).splitlines()[-1] == "DONE"
    assert facts.check_report(batch).startswith("PASS:")
    assert not active.exists()

def test_generic_task_is_not_specialist_request(tmp_path):
    (tmp_path / 'now.md').write_text('## Instructions\n--parallel I want you to work on this task\n')
    with pytest.raises(SystemExit, match="specialist"):
        facts.route(tmp_path, given=['user-asked="I want you to work on this task"'])


def test_shared_baseline_preserves_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(facts, '_source', lambda root: 'same')
    a, b = (tmp_path / lane / 'unit.base.json' for lane in ('one', 'two'))
    key = 'batch42 node22 jest test.js test-env'
    def begin(out, identity=key):
        return facts.begin_results(out, before_run=True, baseline_key=identity, reuse_from=a)
    assert not begin(a)
    raw, log = tmp_path / 'report', tmp_path / 'runner'
    raw.write_text(json.dumps({'testResults': [{'name': 'test.js', 'assertionResults': [
        {'title': 'slow', 'status': 'failed', 'failureMessages': ['Exceeded timeout of 600000 ms']}]}]}))
    log.write_text('exit 1\n')
    facts.results(a, 'jest', [raw], '.', log)
    assert begin(b)
    assert facts._result_record(b) == facts._result_record(a)
    assert facts._result_record(b)['failed'] == ['test.js::slow']
    assert facts._result_record(b)['timeouts'] == ['test.js::slow']
    assert not begin(b, key + ' changed')
    monkeypatch.setattr(facts, '_source', lambda root: 'different')
    assert not begin(b)
    with pytest.raises(SystemExit):
        begin(tmp_path / 'unit.head.json')


def test_failed_empty_jest_report_is_inconclusive(tmp_path):
    with pytest.raises(SystemExit, match="inconclusive"):
        facts.results(tmp_path / 'out', 'jest', [write(tmp_path / 'raw', {'success': False, 'testResults': []})], '.')


def test_duplicate_static_error_counts_as_new(tmp_path):
    for side, lines in [('base', 1), ('head', 2)]:
        dest = tmp_path / 'results' / f'types.{side}.json'
        facts.begin_results(dest, before_run=True)
        log = write(tmp_path / 'check.log', 'exit 2\n')
        facts.results(dest, 'tsc',
                      [write(tmp_path / side, 'src/a.ts(1,1): error TS1234: mistake\n' * lines)], '.', log)
    assert facts.compare(tmp_path, 'types')['new'] == ['src/a.ts:TS1234:mistake']


def test_unverified_behavior_is_reportable_not_merge_ready(tmp_path):
    closed(tmp_path)
    put(tmp_path, 'unit.head.json', passed=['a'])
    q = facts.track(tmp_path, 'add', ['qa', 'primary journey'])
    facts.track(tmp_path, 'set', [q, 'not-verified', 'machine: unavailable device'])
    assert facts.gate(tmp_path).startswith('PASS:')
    assert q in facts.gate(tmp_path, before_merge=True)


def test_group_failure_after_isolated_pass_is_a_regression(tmp_path):
    put(tmp_path, 'unit.base.json', passed=['a'])
    put(tmp_path, 'unit.head.json', failed=['a'])
    put(tmp_path, 'unit.head-alone.json', passed=['a'])
    put(tmp_path, 'unit.head-group.json', failed=['a'])
    put(tmp_path, 'unit.base-group.json', passed=['a'])
    assert facts.compare(tmp_path, 'unit')['new'] == ['a']


@pytest.mark.parametrize('snapshot, note', [
    (None, 'CI not recorded'),
    ({}, 'CI not recorded'),
    ([], 'no checks reported'),
    ([{'name': 'unit', 'bucket': 'pending'}], 'unit pending'),
    ([{'name': 'unit', 'bucket': 'failure'}], 'unit failure'),
    ([{'name': 'quality', 'bucket': 'skipping'}], 'quality skipping'),
])
def test_hosted_ci_does_not_block_delivery_or_readiness(tmp_path, published, snapshot, note):
    closed(tmp_path)
    put(tmp_path, 'unit.head.json', passed=['ok'])
    published()
    cached = tmp_path/'results'/'ci.json'
    if snapshot is None:
        cached.unlink()
    else:
        write(cached, snapshot)
    facts.track(tmp_path, 'add', ['ci', 'Wait for hosted CI'])  # old implicit step
    for flags, prefix in (({}, 'PASS:'), ({'before_ready': True}, 'READY:'), ({'before_merge': True}, 'READY:')):
        verdict = facts.gate(tmp_path, **flags)
        assert verdict.startswith(prefix) and note in verdict
    required = facts.track(tmp_path, 'add', ['instruction', 'Merge only after hosted integration passes'])
    assert required in facts.gate(tmp_path, before_merge=True)


def test_advisory_snapshot_returns_on_first_pending_read(tmp_path):
    live = dict(url='url', headRefOid='1'*40, baseRefOid='2'*40,
                statusCheckRollup=[dict(name='unit', status='IN_PROGRESS')])
    def no_wait(_):
        pytest.fail('An advisory snapshot must not wait for hosted checks')
    code, line = facts.ci(tmp_path, '1', once=True, run=lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps(live)), sleep=no_wait)
    assert code == 0 and 'unit in_progress' in line
    assert not (tmp_path/'results'/'pr-1.json').exists()

def test_merge_gate_does_not_wait_on_what_follows_the_merge(tmp_path, published):
    """An instruction ending in 'merge it once done' and the final report both follow the merge."""
    run = tmp_path
    closed(run)
    for tree in ('base', 'head'):
        put(run, f'unit.{tree}.json', passed=['checks'])
    report_id = facts.track(run, 'add', ['report', 'Provide the checked report.'])
    combined = facts.track(run, 'add', ['instruction', 'Branch from IC-develop, do incremental commits and merge it once done'])
    published()
    gate = facts.gate(run, before_merge=True)
    assert gate.startswith('FIX:') and '--after merge' in gate and 'merge it once done' in gate
    facts.track(run, 'set', [combined, 'implemented', 'branched from IC-develop; 4 incremental commits pushed',
                             '--after', 'merge'])
    gate = facts.gate(run, before_merge=True)
    assert combined not in gate and f'{report_id}:' in gate
    draft = facts.report(run, draft=True)
    (run / 'report-draft.md').write_text(re.sub(r'<[^<>\n]+>', 'written', draft))
    assert facts.check_report(run, draft=True).startswith('DRAFT CHECKED:')
    assert facts.gate(run, before_merge=True).startswith('READY:')
    assert combined in facts.gate(run)  # still not done: the merge itself closes it
    facts.track(run, 'set', [combined, 'done', 'remote merged'])
    facts.track(run, 'set', [report_id, 'done', 'final report written with merge outcome'])
    assert facts.gate(run).startswith('PASS:')


@pytest.mark.parametrize('instruction', [
    'Do incremental commits and merge it once done',
    'Fix the bug, then merge the PR when done.',
    'Do incremental commits and undraft it once done',
])
def test_action_clause_needs_evidence_for_the_rest(tmp_path, instruction, published):
    closed(tmp_path)
    for tree in ('base', 'head'):
        put(tmp_path, f'unit.{tree}.json', passed=['checks'])
    item = facts.track(tmp_path, 'add', ['instruction', instruction])
    published()
    flag = dict(before_ready=True) if 'undraft' in instruction else dict(before_merge=True)
    assert item in facts.gate(tmp_path, **flag)  # open: the rest is unproven
    facts.track(tmp_path, 'set', [item, 'implemented', 'incremental commits pushed'])
    assert item in facts.gate(tmp_path, **flag)  # implemented, but nothing says the action is all that is left
    after = 'ready' if 'undraft' in instruction else 'merge'
    facts.track(tmp_path, 'set', [item, 'implemented', 'incremental commits pushed', '--after', after])
    assert facts.gate(tmp_path, **flag).startswith('READY:')


@pytest.mark.parametrize('instruction', [
    'Merge it once done only after CI passes',
    'Merge it once done and deploy it',
    'Do not merge it once done',
])
def test_conditions_after_the_merge_clause_stay_prerequisites(tmp_path, instruction, published):
    closed(tmp_path)
    for tree in ('base', 'head'):
        put(tmp_path, f'unit.{tree}.json', passed=['checks'])
    item = facts.track(tmp_path, 'add', ['instruction', instruction])
    published()
    facts.track(tmp_path, 'set', [item, 'implemented', 'partial'])
    assert item in facts.gate(tmp_path, before_merge=True)


def _fake_gh(head_names, base_names, *, cancelled=(), files=('Sources/Feature.swift',), checks=None):
    """gh for `hosted`: PR run 1 fails `test` with head_names; main's runs 2 and 3 fail with base_names."""
    def log(names):
        return "".join(f"test\tUNKNOWN STEP\t2026-12-11T03:31:58.31Z \u2718 Test {n}() recorded an issue at X.swift:1\n"
                       for n in names) + "test\tUNKNOWN STEP\t2026-12-11T03:33Z \u2718 Test run with 1400 tests failed\n"
    def jobs(names, cancel=()):
        rows = [dict(name='test', conclusion='failure' if names else 'success',
                     steps=[dict(name='Run tests', conclusion='failure' if names else 'success')]),
                dict(name='verify', conclusion='failure', steps=[dict(name='Require every job to pass', conclusion='failure')])]
        return rows + [dict(name=j, conclusion='cancelled', steps=[]) for j in cancel]
    pr = dict(url='https://github.com/o/r/pull/7', headRefOid='a' * 40, baseRefName='main', mergeable='MERGEABLE',
              mergeStateStatus='BLOCKED', files=[dict(path=f) for f in files],
              statusCheckRollup=checks or [dict(name='verify', conclusion='FAILURE', workflowName='CI',
                                                detailsUrl='https://github.com/o/r/actions/runs/1/job/9')])
    def run(cmd, **kw):
        a = cmd[1:]
        out = {('pr', 'view'): lambda: json.dumps(pr),
               ('run', 'list'): lambda: json.dumps([dict(databaseId=2, headSha='b'*40, conclusion='failure', event='push')]),
               ('api', 'repos/o/r/pulls/7'): lambda: json.dumps(dict(base=dict(sha='b'*40),head=dict(sha='a'*40),changed_files=len(files)))}.get(tuple(a[:2]))
        if out:
            text = out()
        elif a[:2] == ['run', 'view']:
            rid, want = a[2], a[3]
            names = head_names if rid == '1' else (base_names if rid == '2' else [])
            text = log(names) if want == '--log-failed' else json.dumps(dict(headSha=('a' if rid == '1' else 'b')*40, workflowName='CI', event='pull_request' if rid == '1' else 'push', jobs=jobs(names, cancelled if rid == '1' else ())))
        return subprocess.CompletedProcess(cmd, 0, text, '')
    return run


def test_hosted_failure_the_base_branch_already_has_never_blocks(tmp_path):
    """Herm's required `verify` was red on main (flaky MarkdownResize/Streaming tests): five lanes held their
    PRs for it for hours. The same failing names on the base are baseline, and the merge goes ahead."""
    code, line = facts.hosted(tmp_path, 7, run=_fake_gh(['streamingStaysOrdered'], ['streamingStaysOrdered', 'other']))
    assert code == 0 and line.startswith('BASELINE') and 'streamingStaysOrdered' in line and '--admin' not in line


def test_diagnostics_ignore_tolerated_earlier_step(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path))
    step = 'Run npm run format:check'
    job = {'databaseId': 123, 'name': 'verify', 'steps': [dict(name=step, number=3, conclusion='failure')]}
    meta = dict(id=123, head_sha='sha', steps=[dict(name=step, number=3, conclusion='failure',
                started_at='2026-12-01T00:00:10Z', completed_at='2026-12-01T00:00:15Z')])
    def group(command, start, end, message):
        return (f'2026-12-01T00:00:{start}.1Z ##[group]{command}\n{message}\n'
                f'2026-12-01T00:00:{end}.2Z ##[error]Process completed with exit code 1.\n')
    old = '[warn] x.ts\n[warn] Code style issues found in 1 file.'
    def parse(log):
        def gh(args):
            return log if args[-1].endswith('/logs') else json.dumps(meta)
        return facts._job_diagnostics(gh, 'o/r', 'sha', 'CI', job, step)
    assert not parse(group(step, '01', '09', old) + group('Run other', '10', '15', 'command not found'))
    assert not parse(group(step, '09', '10', old))
    assert not parse(group(step, '10', '15', 'command not found'))
    assert parse(group(step, '10', '15', old)) == [('format', 'x.ts')]



def test_format_scope_and_colored_job_log(tmp_path):
    log = '[\x1b[33mwarn\x1b[39m] x.ts\n[warn] Code style issues found in 1 file.'
    assert facts._hosted_diagnostics(log, 'format:check') == [('format', 'x.ts')]
    def changed(line):
        return facts._format_config({'package.json'}, lambda _: json.dumps([
            dict(filename='package.json', changes=1, patch='@@ -1 +1 @@\n+' + line)]), 'pull')
    assert not changed('"csv-parse": "1"')
    assert changed('"prettier": "2"')
    assert changed('"format:check": "new"')
    assert changed('')


def test_hosted_format_paths_are_scoped_to_current_base(tmp_path):
    def compare(head, files=('feature.ts',), stale=False, partial=False):
        fake = _fake_gh(['a'], ['a'], files=files)
        def run(cmd, **kw):
            p = fake(cmd, **kw)
            if cmd[1:3] == ['run', 'view']:
                if '--log-failed' in cmd:
                    paths = head if cmd[3]=='1' else ['old.ts']
                    p.stdout = ''.join('test\tRun npm run format:check\t2026-12-11T01:01:01Z [warn] '+x+'\n' for x in paths)
                    if not partial:
                        p.stdout += f'test\tRun npm run format:check\t2026-12-11T01:01:02Z [warn] Code style issues found in {len(paths)} files.\n'
                else:
                    data = json.loads(p.stdout)
                    data['jobs'][0]['steps'][0]['name']='Run npm run format:check'
                    data['jobs']=data['jobs'][:1]
                    p.stdout=json.dumps(data)
            if stale and cmd[1:3]==['run','list']:
                p.stdout=p.stdout.replace('b'*40,'c'*40)
            return p
        return facts.hosted(tmp_path, 7, run=run)
    assert compare(['old.ts'])[1].startswith('BASELINE')
    code, msg = compare(['old.ts','new.ts'])
    assert code == 1 and 'new.ts' in msg and 'old.ts' not in msg
    assert compare(['old.ts'], ('old.ts',))[0] != 0
    assert compare(['old.ts'], ('.prettierrc',))[0] != 0
    assert compare(['old.ts'], stale=True)[0] != 0
    assert compare(['old.ts'], partial=True)[0] != 0


def test_hosted_names_only_the_failures_the_change_added(tmp_path):
    code, line = facts.hosted(tmp_path, 7, run=_fake_gh(['streamingStaysOrdered', 'newBreak'], ['streamingStaysOrdered']))
    assert code == 1 and line.startswith('NEW') and 'newBreak' in line and 'streamingStaysOrdered' not in line


def test_hosted_baseline_name_in_a_test_file_the_change_edits_is_its_own(tmp_path):
    run = _fake_gh(['StreamingTests'], ['StreamingTests'], files=('Tests/StreamingTests.swift',))
    assert facts.hosted(tmp_path, 7, run=run)[1].startswith('NEW')


def test_hosted_reruns_a_cancelled_job_once_then_never_blames_the_change(tmp_path):
    run = _fake_gh([], [], cancelled=('guard',))
    code, line = facts.hosted(tmp_path, 7, run=run)
    assert code == 3 and line.startswith('RERUN') and 'gh run rerun 1 --failed' in line
    code, line = facts.hosted(tmp_path, 7, run=run)
    assert code == 3 and line.startswith('WAIT') and 'never as a failure of this change' in line


def test_hosted_passes_green_and_skipped_checks(tmp_path):
    ok = [dict(name='verify', conclusion='SUCCESS', workflowName='CI'), dict(name='release', conclusion='SKIPPED')]
    assert facts.hosted(tmp_path, 7, run=_fake_gh([], [], checks=ok)) == (0, 'PASS: every hosted check passed on aaaaaaaa')


def _gh_runs(pr_checks, runs):
    """gh for `hosted` on a green rollup: `runs` maps a run id to its jobs on the head."""
    pr = dict(url='https://github.com/o/r/pull/7', headRefOid='a' * 40, baseRefName='main', mergeable='MERGEABLE',
              mergeStateStatus='CLEAN', files=[], statusCheckRollup=pr_checks)
    def run(cmd, **kw):
        a = cmd[1:]
        if a[:2] == ['pr', 'view']:
            return subprocess.CompletedProcess(cmd, 0, json.dumps(pr), '')
        if a[:2] == ['run', 'view'] and a[2] in runs:
            return subprocess.CompletedProcess(cmd, 0, json.dumps(dict(headSha='a' * 40, jobs=runs[a[2]])), '')
        return subprocess.CompletedProcess(cmd, 1, '', 'not found')
    return run


def _check(name, conclusion, rid):
    return dict(name=name, conclusion=conclusion, workflowName='Develop Checks',
                detailsUrl=f'https://github.com/o/r/actions/runs/{rid}/job/1')


def test_hosted_pass_names_test_steps_the_workflow_skipped(tmp_path):
    # A workflow whose test steps say `if: false` reports success without running a test.
    jobs = [dict(name='Security and Quality', conclusion='success', steps=[
        dict(name='Install', conclusion='success'), dict(name='Run Server Tests', conclusion='skipped'),
        dict(name='Run Client Tests', conclusion='skipped'), dict(name='Deploy preview', conclusion='skipped')])]
    code, line = facts.hosted(tmp_path, 7, run=_gh_runs([_check('Security and Quality', 'SUCCESS', 5)], {'5': jobs}))
    assert code == 0 and line.startswith('PASS: every hosted check passed on aaaaaaaa, but CI skipped these tests')
    assert 'Security and Quality/Run Server Tests' in line and 'Run Client Tests' in line and 'Deploy' not in line
    # A skipped job named for tests counts too; an unreadable run leaves the plain PASS.
    code, line = facts.hosted(tmp_path, 7, run=_gh_runs([_check('verify', 'SUCCESS', 6),
                                                          dict(name='e2e', conclusion='SKIPPED')], {}))
    assert (code, line.endswith('these tests: e2e. Green CI is no evidence for them; name them in the report '
                                'and rely on the local results.')) == (0, True)
    ran = [dict(name='test', conclusion='success', steps=[dict(name='Run tests', conclusion='success')])]
    assert facts.hosted(tmp_path, 7, run=_gh_runs([_check('test', 'SUCCESS', 8)], {'8': ran})) == (
        0, 'PASS: every hosted check passed on aaaaaaaa')


def test_hosted_ignores_a_cancelled_run_a_newer_run_of_the_same_check_replaced(tmp_path):
    # Marking a draft ready re-triggers the workflow; the first run is cancelled and stays in the rollup.
    checks = [_check('Security and Quality', 'CANCELLED', 50967544530), _check('label', 'SUCCESS', 50967544502),
              _check('Security and Quality', 'SUCCESS', 50967663011)]
    assert facts.hosted(tmp_path, 7, run=_gh_runs(checks, {})) == (0, 'PASS: every hosted check passed on aaaaaaaa')
    # The newest run decides: a later cancellation is still open.
    checks[0], checks[2] = checks[2], dict(checks[0], detailsUrl='https://github.com/o/r/actions/runs/50967700000/job/1')
    assert facts._latest_checks(checks) == [checks[1], checks[2]]


def test_publish_continues_without_overriding_required_checks():
    skill = Path(__file__).resolve().parents[1] / 'skills/run'
    text = (skill / 'steps/publish.md').read_text()
    assert 'Baseline-only required checks' in text and '--admin' not in text
    assert 'never bypass a host-enforced merge requirement' in (skill / 'contract.md').read_text()


def test_ci_and_the_merge_gate_carry_the_hosted_verdict_to_running_sessions(tmp_path, monkeypatch, capsys):
    """Running coordinators froze their rules at session start; the commands they already call print the verdict."""
    (tmp_path / 'results').mkdir()
    (tmp_path / 'results' / 'ci.json').write_text(json.dumps(dict(url='https://github.com/o/r/pull/7', checks=[
        dict(name='verify', conclusion='FAILURE')])))
    monkeypatch.setattr(facts, 'hosted', lambda run_dir, pr: (0, f'BASELINE: verify for {pr}'))
    monkeypatch.setattr(facts, 'gate', lambda *a, **k: 'READY: x')
    facts.main(['cpipe.py', 'gate', str(tmp_path), '--before-merge'])
    assert 'BASELINE: verify for https://github.com/o/r/pull/7' in capsys.readouterr().out
    monkeypatch.setattr(facts, 'gate', lambda *a, **k: 'NOT READY: y')
    facts.main(['cpipe.py', 'gate', str(tmp_path), '--before-merge'])
    assert 'BASELINE' not in capsys.readouterr().out
    monkeypatch.setattr(facts, 'ci', lambda *a, **k: (0, 'CI: verify fail'))
    with pytest.raises(SystemExit):
        facts.main(['cpipe.py', 'ci', str(tmp_path), '7'])
    assert 'BASELINE: verify for 7' in capsys.readouterr().out


def _instruction_run(tmp_path, said):
    (tmp_path / 'now.md').write_text('## Instructions\n- [ ] ' + said + '\n')
    (tmp_path / 'track.json').write_text(json.dumps([dict(id='instruction-1', step='instruction', text=said,
                                                          status='open', evidence='')]))
    return tmp_path


def test_users_ci_waiver_means_hosted_never_holds_the_merge(tmp_path):
    """Christian: "Merge the PRs that are already done. Ignore the CI": the coordinator still waited on CI."""
    run_dir = _instruction_run(tmp_path, 'Merge the PRs that are already done. Ignore the CI as long as the PR is okay')
    running = [dict(name='verify', status='IN_PROGRESS', workflowName='CI',
                    detailsUrl='https://github.com/o/r/actions/runs/1/job/9')]
    code, line = facts.hosted(run_dir, 7, run=_fake_gh([], [], checks=running))
    assert code != 0  # nothing recorded: CI holds until the model records what he said
    assert 'waived' in facts.grant(run_dir, 'ci', None, 'Ignore the CI as long as the PR is okay')
    code, line = facts.hosted(run_dir, 7, run=_fake_gh([], [], checks=running))
    assert code == 0 and line.startswith('WAIVED') and 'Ignore the CI' in line and '--admin' not in line


def test_without_a_waiver_running_checks_still_wait(tmp_path):
    run_dir = _instruction_run(tmp_path, 'Make sure CI passes before merge')
    running = [dict(name='verify', status='IN_PROGRESS', workflowName='CI')]
    assert facts.hosted(run_dir, 7, run=_fake_gh([], [], checks=running))[1].startswith('WAIT')


def test_only_the_users_own_words_grant_anything(tmp_path):
    """grant and --resume take the user's words, checked against now.md's Instructions: a whole line or 3+ words
    of one. A fragment like "ok" inside another instruction, or words nobody said, grant nothing."""
    run_dir = _instruction_run(tmp_path, 'Ok go')
    with open(run_dir / 'now.md', 'a') as f:
        f.write('- [ ] "Fix the export, ok to skip the flaky e2e"\n')
    for words in ('ok', 'go', 'skip CI', 'the flaky'):
        with pytest.raises(SystemExit):
            facts.grant(run_dir, 'ci', None, words)
    assert 'waived' in facts.grant(run_dir, 'ci', None, 'ok to skip the flaky e2e')
    assert 'granted' in facts.grant(run_dir, 'review', 2, 'ok go')
    with pytest.raises(SystemExit):
        facts.grant(run_dir, 'review', 2, 'Ok')

def test_lane_waiting_on_another_lane_starts_that_lane_first(tmp_path, monkeypatch):
    """Linux report #4: lanes for #86/#88/#99 depend on #74; resuming them all at once only repeated the blocker."""
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    batch = tmp_path / "b"
    for name, issue in (("1", 74), ("2", 88), ("3", 99)):
        (batch / name).mkdir(parents=True)
        (batch / name / "brief.md").write_text(f"# {issue} Feat: x\n")
    (batch / "2" / "waits-on").write_text("#74\n")
    out = facts.lanes(batch, at_once=1, record=False).splitlines()
    assert any("waiting on #74 (lane 1)" in v for v in out), out
    assert "START 1" in out and "START 2" not in out


def test_hand_started_lane_is_not_queued(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    lane = tmp_path / "b" / "6"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# 6 x\n")
    (lane / "session").write_text("nope")
    out = facts.lanes(lane.parent, record=False)
    assert "queued" not in out and "START 6" not in out


def test_over_budget_never_forbids_the_first_review(tmp_path):
    d = tmp_path / "logs"; d.mkdir()
    for n in range(1, 12):
        (d / f"query-build-{n}.md").write_text("x")
    line = facts.rounds(tmp_path)
    assert "OVER BUDGET" in line and "Not yet run: review and qa" in line
    assert facts.cap(tmp_path, "review") == "" and facts.cap(tmp_path, "qa") == ""


def test_a_full_route_needs_a_big_signal_before_any_specialist_starts(tmp_path):
    """ClimateRX #6086: a 3-file log fix was routed full for "security-sensitive logging" and ran five roles."""
    run = tmp_path
    (run / "now.md").write_text("## Execution mode\nRoute: full · security-sensitive logging across two backend routes\n")
    assert facts.cap(run, "plan").startswith("ROUTE:")
    assert "bounded" in facts.cap(run, "build")
    (run / "now.md").write_text("## Execution mode\nRoute: full · cross-layer: new endpoint, schema and screen\n")
    assert facts.cap(run, "plan").startswith("CONTEXT:")  # a signal, then the shared code map
    (run / "context.md").write_text("# Code map · abc · x\n")
    assert facts.cap(run, "plan") == ""
    (run / "now.md").write_text("## Execution mode\nRoute: bounded · two log lines, 3 files\n")
    assert facts.cap(run, "build") == ""


def _repo(tmp_path, files):
    repo = tmp_path / "repo"
    repo.mkdir()
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    git("init", "-q", "-b", "main"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
    (repo / "README.md").write_text("x\n"); git("add", "."); git("commit", "-qm", "base")
    for name, n in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("line\n" * n)
    git("add", "."); git("commit", "-qm", "change")
    return repo


def test_route_decides_from_one_policy_and_logs_the_decision(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "now.md").write_text("## Execution mode\nBoard: main\nRoute: full · security-sensitive logging\n")
    out = facts.route(run)  # no big signal: the cheapest tier, replacing the hand-typed line
    assert out.startswith("Route: bounded · no big signal") and "Bounded edit" in out
    now = (run / "now.md").read_text()
    assert now.count("Route: ") == 1 and "Board: main" in now and "security" not in now
    assert "(was full)" in (run / "run.md").read_text()
    assert facts.route(run, inspect=True).startswith("Route: inspect")
    with pytest.raises(SystemExit, match="never a big signal"):
        facts.route(run, given=["security=logs leak payloads"])
    with pytest.raises(SystemExit, match="needs what you observed"):
        facts.route(run, given=["issues=two"])
    with pytest.raises(SystemExit, match="measured from the diff"):
        facts.route(run, given=["large-diff=a big one surely"])
    out = facts.route(run, given=["issues=three separate bugs in sync, export and login"])
    assert out.startswith("ESCALATE: Route: full · issues: three separate") and "next: SKILL.md → Full delivery" in out
    assert facts.cap(run, "plan").startswith("CONTEXT:")


def test_source_edit_needs_the_configured_review_even_without_a_risk_signal(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "cpipe.yaml").write_text("roles:\n  review: sentry\n")
    repo = _repo(tmp_path, {"server/filter.js": 1})
    (tmp_path / "gitdir").write_text(str(repo / ".git"))
    run = tmp_path / "run"
    logs = run / "logs"
    logs.mkdir(parents=True)
    facts.route(run)
    assert "route --diff" in facts.gate(run)
    assert "impact" in facts.route(run, diff=(repo, "HEAD~1"))
    head = facts._git_out(repo, "rev-parse", "HEAD")
    for item in facts._items(run):
        facts.track(run, "set", [item["id"], "done", "proof " + head])
    (run / "brief-review-1.md").write_text("Review filter")
    query = facts.brief(run, repo, "review", 1)
    assert "cpipe_regression: clear" in query
    for n, (profile, result) in enumerate([("builder", "cpipe_regression: clear"),
                                           ("sentry", "REQUEST_CHANGES"), ("sentry", "cpipe_regression: clear"),
                                           ("sentry", "cpipe_regression: findings")], 1):
        (logs / f"query-review-{n}.md").write_text(query)
        (logs / f"review-{n}.txt").write_text(
            f"{result}\nsession_id: independent\ncpipe_profile: {profile}\ncpipe_resume: none\ncpipe_head: {head}\nexit 0")
        assert ("independent review receipt" in facts.gate(run)) == (n != 3)


def test_write_impact_survives_reroute_and_requires_independent_proof(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    repo = _repo(tmp_path, {"server/routes/save.js": 1})
    run = tmp_path / "run"
    run.mkdir()
    (tmp_path / "gitdir").write_text(str(repo / ".git"))
    path = repo / "server/routes/save.js"
    path.write_text("return Summary.findOneAndUpdate(id, changes)\n")
    out = facts.route(run, diff=(repo, "HEAD"))
    assert out.startswith("Route: bounded") and "impact" in out
    assert "impact" in facts.route(run)
    head = facts._git_out(repo, "rev-parse", "HEAD")
    for item in facts._items(run):
        facts.track(run, "set", [item["id"], "done", "proof " + head])
    assert facts.cap(run, "review", repo) == ""
    assert "independent review receipt" in facts.gate(run)
    (run / "logs").mkdir()
    (run / "logs/query-review-1.md").write_text("review the write")
    (run / "logs/review-1.txt").write_text(f"APPROVE\ncpipe_head: {head}")
    assert "independent review receipt" in facts.gate(run)  # legacy text is not a session
    (run / "logs/review-1.txt").write_text(
        f"cpipe_regression: clear\nsession_id: review-session\ncpipe_profile: reviewer\ncpipe_resume: none\ncpipe_head: {head}\nexit 0")
    assert "independent review receipt" not in facts.gate(run)
    assert "UNREVIEWED" in facts.gate(run)  # local edits still need coverage
    assert len(facts._items(run)) == 2
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", "change update"], check=True)
    assert "full final HEAD" in facts.gate(run)
    assert "impact" in facts.route(run, given=["impact=partial update clears stored fields"])
    assert len(facts._items(run)) == 2
    assert facts.route(run, given=["contract=changed the shared schema"]).startswith("ESCALATE: Route: full")


def test_diff_warns_before_verifying_a_stale_branch_not_test_fixtures(tmp_path):
    repo = _repo(tmp_path, {"tests/save.js": 1})
    run = tmp_path / "run"
    run.mkdir()
    (repo / "tests/save.js").write_text("db.updateOne({})")
    assert "impact" not in facts.route(run, diff=(repo, "HEAD"))
    subprocess.run(["git", "-C", str(repo), "checkout", "--", "tests/save.js"], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "--detach", "HEAD~1"], check=True)
    out = facts.route(run, diff=(repo, "main"))
    assert "REFRESH:" in out and "impact" not in out


def test_route_escalates_before_the_first_commit(tmp_path):
    repo = _repo(tmp_path, {"server/a.js": 1})
    run = tmp_path / "run"
    run.mkdir()
    assert facts.route(run).startswith("Route: bounded")
    (repo / "server/a.js").write_text("line\n" * 310)
    assert facts.route(run, diff=(repo, "HEAD")).startswith("ESCALATE: Route: full · large-diff")
    subprocess.run(["git", "-C", str(repo), "add", "server/a.js"], check=True)
    assert facts.route(run, diff=(repo, "HEAD")).startswith("Route: full · large-diff")


def test_route_measures_the_diff_and_never_steps_down_after_specialists(tmp_path):
    small = _repo(tmp_path, {"server/routes/a.js": 20, "server/tests/a.test.js": 200})
    run = tmp_path / "run"
    run.mkdir()
    assert facts.route(run, diff=(small, "HEAD~1")).startswith("Route: bounded · no big signal: measured")
    (tmp_path / "repo").rename(tmp_path / "small")
    big = _repo(tmp_path, {"client/src/A.jsx": 40, "server/routes/b.js": 40, "server/migrations/001.js": 10})
    out = facts.route(run, diff=(big, "HEAD~1"))
    assert out.startswith("ESCALATE: Route: full · cross-layer: measured: touches client, data, server")
    (run / "logs").mkdir()
    (run / "logs" / "query-plan-1.md").write_text("brief")
    assert "Route: full · kept" in facts.route(run)  # specialists ran: the route holds
    assert facts.cap(run, "build") == ""
    (tmp_path / "repo").rename(tmp_path / "big")
    schema = _repo(tmp_path, {"server/migrations/002.js": 10})
    assert "contract: measured: changes server/migrations/002.js" in facts.route(run, diff=(schema, "HEAD~1"))


def test_engineer_matching_hold_still_blocks_classic_gate(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.setenv('HERMES_SESSION_ID', 'chat')
    hold = 'Do not publish or claim completion.'
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('CREATE TABLE messages(session_id,role,content)')
        db.execute("INSERT INTO messages VALUES ('chat','user',?)", (hold,))
    db.close()
    (tmp_path / 'now.md').write_text(f'## Instructions\n- [ ] {hold}\n')
    item = facts.track(tmp_path, 'add', ['instruction', hold])
    assert item in facts.gate(tmp_path, before_ready=True)
    assert hold in facts._told(tmp_path)


def test_engineer_preamble_is_not_user_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.setenv('HERMES_SESSION_ID', 'chat')
    module = importlib.util.spec_from_file_location('engineer', Path(__file__).parents[1] / '__init__.py')
    assert module and module.loader
    plugin = importlib.util.module_from_spec(module)
    module.loader.exec_module(plugin)
    quote = 'Use a fresh generic reviewer'
    request = 'Fix the date filter.\n\nhave @sentry review it'
    launch = plugin._engineer_prompt({'--parallel', '--spec'})
    assert quote in launch
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('CREATE TABLE messages(session_id,role,content)')
        db.execute("INSERT INTO messages VALUES ('chat','user',?)", (launch + request,))
    db.close()
    (tmp_path / 'now.md').write_text(f'## Instructions\n{quote}\n{request}\n')
    assert facts._said('chat') == facts._fold(request)
    with monkeypatch.context() as offline:
        offline.delenv('HERMES_SESSION_ID')
        assert not facts._quoted_instruction(tmp_path, f'"{quote}"', scope=True)
    with pytest.raises(SystemExit, match="user's own words"):
        facts.route(tmp_path, given=[f'user-asked="{quote}"'])
    assert facts.route(tmp_path, given=['user-asked="have @sentry review it"']).startswith('Route: full')


def test_route_refuses_rules_as_signals_and_user_asked_needs_the_users_words(tmp_path):
    """ClimateRX #6089 (5 files, +274): routed full on 'global cpipe rule requires it for security'."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "now.md").write_text("# Current checkpoint\n\n## Instructions (verbatim)\n"
                                "Fix it, and have @sentry review it independently please\n")
    with pytest.raises(SystemExit, match="cites a rule"):
        facts.route(run, given=["user-asked=global cpipe rule requires it for security and persistence"])
    with pytest.raises(SystemExit, match="user's own words"):
        facts.route(run, given=["user-asked=the user surely wants an independent review"])
    with pytest.raises(SystemExit, match="user's own words"):  # quoted, but not what they said
        facts.route(run, given=['user-asked=they said "run every specialist on it"'])
    out = facts.route(run, given=["user-asked=asked \u201chave @sentry review it\u201d in the request"])
    assert out.startswith("Route: full · user-asked")


@pytest.mark.parametrize("mode", ["--parallel", "--kanban --parallel", "--inherit", "--spec",
                                  "--classic", "--budget small", "/cpipe-kanban", "run --parallel"])
def test_modes_do_not_supply_scope_evidence(tmp_path, mode):
    request = f"{mode} fix the date filter and push it"
    (tmp_path / "now.md").write_text(f"## Instructions\n{request}\nhave @sentry review it\n")
    with pytest.raises(SystemExit, match="mode"):
        facts.route(tmp_path, given=[f'user-asked="{request}"'])
    assert facts.route(tmp_path, inspect=True).startswith("Route: inspect")
    assert facts.route(tmp_path).startswith("Route: bounded")
    assert facts.route(tmp_path, given=['user-asked="have @sentry review it"']).startswith("ESCALATE: Route: full")


def test_note_writes_the_checkpoint_in_one_command(tmp_path):
    """ClimateRX #6089: 37 separate now.md patches, each resending the whole chat."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "now.md").write_text("# Current checkpoint\nStep: setup\n\n## Instructions (verbatim)\nDo it\n")
    assert facts.note(run, step="2/11 Build · @forge", nxt="verify", wake="proc_a proc_b",
                      log="build started") == "note: Step, Next, Wake, run.md"
    text = (run / "now.md").read_text()
    assert text.startswith("# Current checkpoint\nStep: 2/11 Build · @forge\nNext: verify\nWake: proc_a proc_b\n")
    assert "## Instructions (verbatim)\nDo it" in text and text.count("Step:") == 1
    facts.note(run, wake="")
    assert "Wake:" not in (run / "now.md").read_text()
    assert "build started" in (run / "run.md").read_text()


def test_context_builds_one_shared_code_map_that_every_brief_names(tmp_path, monkeypatch):
    """ClimateRX #6086: six sessions each ran codegraph explore on the same two route files."""
    repo = _repo(tmp_path, {"server/routes/a.js": 20, "server/routes/b.js": 5, "README2.md": 3})
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "codegraph").write_text("#!/bin/sh\n[ \"$1\" = node ] && printf '**%s** - 2 symbols\\n- `POST /a` (route) - :3\\n> Drop symbolsOnly\\n' \"$3\"\n"
                                    "[ \"$1\" = callers ] && echo \"router.post calls $2\"\nexit 0\n")
    (bin_ / "codegraph").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    run = tmp_path / "run"
    run.mkdir()
    (run / "now.md").write_text("## Execution mode\nRoute: full · cross-layer: endpoint, schema and screen\n")
    assert facts.cap(run, "plan").startswith("CONTEXT:")
    out = facts.context(run, repo, "HEAD~1", ["saveBilling"])
    assert "2 files, 1 symbols" in out
    text = (run / "context.md").read_text()
    assert "**server/routes/a.js**" in text and "**server/routes/b.js**" in text and "README2" not in text
    assert "router.post calls saveBilling" in text and "> Drop" not in text
    assert facts.cap(run, "plan") == ""
    assert "Code map: " in facts._context_line(run, repo) and "moved" not in facts._context_line(run, repo)
    (repo / "server/routes/a.js").write_text("x\n")
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", "edit"], check=True)
    assert "the tree moved since" in facts._context_line(run, repo)
    with pytest.raises(SystemExit, match="name the trace"):
        facts.context(run, repo)


def test_a_launch_hermes_refused_is_no_round_and_no_earlier_attempt(tmp_path):
    mod = facts
    logs = tmp_path / 'logs'; logs.mkdir()
    (logs / 'query-build-1.md').write_text('q'); (logs / 'build-1.txt').write_text('reply\nsession_id: a\nexit 0\n')
    (logs / 'query-build-2.md').write_text('q')
    (logs / 'build-2.txt').write_text('Session not found: local-typo\nUse a session ID from a previous CLI run.\nexit 1\n')
    assert [r[1:] for r in mod._launches(tmp_path)] == [(1, 'build')]
    assert mod._no_session(logs / 'build-2.txt') and not mod._no_session(logs / 'build-1.txt')


def test_the_same_failure_matches_across_trees_despite_clock_values_and_file_named_tests(tmp_path):
    def report(root, when):
        xml = tmp_path / f'{root.name}.xml'
        xml.write_text(f'''<testsuites><testsuite name="s">
<testcase classname="test" name="{root}/server/a.test.js"><failure message="boom">at {root}/server/a.test.js:1</failure></testcase>
<testcase classname="test" name="date"><failure message="x">expected 200, got 503 {{"date":"{when}"}} at 2026-12-12T17:11:08.123Z</failure></testcase>
</testsuite></testsuites>''')
        return facts._junit([xml], root)
    base, head = tmp_path / 'base', tmp_path / 'head'
    old, new = report(base, 'Sat, 12 Dec 2026 17:11:08 GMT'), report(head, 'Sat, 12 Dec 2026 17:10:57 GMT')
    assert old['failed'] == new['failed'] == {'test::server/a.test.js', 'test::date'}
    assert old['diagnostics'] == new['diagnostics']


def test_a_yes_a_coordinator_relayed_under_a_verbatim_heading_is_theirs(tmp_path):
    """Linux #6127: the lane's now.md said `## Instructions (verbatim)` and the coordinator relayed
    `User answer to permission question, verbatim: "Ok go". Approved …`. The reader matched only a bare
    `## Instructions`, so the yes was invisible: grant refused it, every brief said the instructions were "none",
    and the lane stopped at the review cap that the user had already lifted."""
    run = tmp_path
    (run / "now.md").write_text('## Instructions (verbatim)\n- [ ] Lane 2 · Enforce offboarding\n'
                                '- [ ] User answer to permission question, verbatim: "Ok go". Approved exceeding cpipe '
                                'round caps, and proceed with merge when all gates pass.\n## Execution mode\nx\n')
    assert any('Ok go' in line for line in facts._told(run))
    assert 'granted' in facts.grant(run, 'review', 1, 'Ok go')
    assert facts._granted(run)['review'] == 1
    with pytest.raises(SystemExit):
        facts.grant(run, 'review', 1, 'Ok')  # a piece of their quote is not their answer
    assert facts._quoted_instruction(run, 'they said "proceed with merge when all gates pass"')


def test_throughput_rejoins_continued_owner(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now = time.time()
    sessions(tmp_path, ("owner", "chat", now - 7200, None, None, now, True))
    lane = tmp_path / "batch" / "1"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# Issue #23 example")
    (lane / "started").write_text(str(now - 2000))
    (lane / "run").write_text(str(tmp_path))
    (tmp_path / "chats").write_text("owner\n")
    assert facts.lanes(lane.parent, record=False).endswith("WAIT")
    assert not (lane / "session").exists()
    assert facts.lanes(lane.parent).endswith("WAIT")
    assert (lane / "session").read_text().strip() == "owner"


@pytest.mark.parametrize("indent, comment", [("    ", ""), ("  ", " # workers"), (" ", " # workers")])
def test_delegation_reads_only_direct_children(tmp_path, monkeypatch, indent, comment):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text(
        f"delegation:{comment}\n# limits\n{indent}nested:\n{indent} model: ignored\n"
        f"{indent} max_concurrent_children: 9\n{indent}max_concurrent_children: 2\n")
    assert facts._delegation_key("max_concurrent_children") == "2"
    assert not facts._delegation_key("model")


@pytest.mark.parametrize("registered", ["old", "missing", None])
def test_lane_finds_live_goal_before_registration(tmp_path, monkeypatch, registered):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now = time.time()
    sessions(tmp_path, ("old", "chat", now - 900, now - 300, None, now - 300, True),
             ("new", "chat", now - 200, None, None, now, True),
             ("history", "chat", now - 100, now - 90, None, now - 90, True),
             ("dispatcher", None, now - 50, None, None, now, False))
    lane = tmp_path / "batch" / "1"
    lane.mkdir(parents=True)
    (lane / "brief.md").write_text("# Issue #23 example")
    (lane / "started").write_text(str(now - 900))
    if registered is not None:
        (lane / "session").write_text(registered)
    (lane / "run").write_text(str(tmp_path))
    (tmp_path / "chats").write_text("old\n")
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT)")
        goal = "INSERT INTO messages VALUES (?, 'user', 'read batch/1/brief.md')"
        db.executemany(goal, [("dispatcher",), ("history",)])
    if registered == "old":
        assert "stopped · ended after 10 min" in facts.lanes(lane.parent, record=False)
    with db:
        db.execute(goal, ("new",))
    db.close()
    assert "· running" in facts.lanes(lane.parent, record=False)
    if registered is None:
        assert not (lane / "session").exists()
    else:
        assert (lane / "session").read_text() == registered
    assert facts.lanes(lane.parent).endswith("WAIT")
    assert (lane / "session").read_text().strip() == "new"


@pytest.mark.parametrize('suffix,found', [('.', True), ('/brief.md', True), ('0.', False), ('-other', False)])
def test_directory_goal_owner(tmp_path, monkeypatch, suffix, found):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    now = time.time()
    sessions(tmp_path, ('new', 'parent', now-50, None, None, now, True))
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('CREATE TABLE messages(session_id,role,content)')
        db.execute("INSERT INTO messages VALUES ('new','user',?)", ('Continue lane /tmp/batch/1'+suffix+' Read brief',))
    assert bool(facts._lane_session('batch/1', now-60, live_only=True)) is found


def test_late_ended_owner_without_session_keeps_reservation(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now, batch = time.time(), tmp_path / "batch"
    for name in "12":
        (batch / name).mkdir(parents=True)
        (batch / name / "brief.md").write_text(f"# issue {name}")
    lane = batch / "1"
    (lane / "started").write_text("1")

    (lane / "run").write_text(str(tmp_path))
    (tmp_path / "chats").write_text("old")
    (lane / "board-request.md").write_text("handoff")  # immediately resumable despite a short run
    sessions(tmp_path, ("old", "chat", now - 30, now - 5, None, now - 5, True),
             ("older", "chat", now - 45, now - 35, None, now - 35, True))
    goal = "INSERT INTO messages VALUES (?, 'user', 'read batch/1/brief.md')"
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT)")

    assert "RESUME 1" in facts.lanes(batch, 1, dispatch=["1"])
    assert not (lane / "session").exists()
    assert not (lane / "last-session").exists()
    with db:
        db.execute(goal, ("old",))
    with pytest.raises(ValueError, match="only 0 dispatch slots"):
        facts.lanes(batch, dispatch=["2"])
    assert not (batch / "2/started").exists()
    assert "· starting" in facts.lanes(batch)
    assert not (lane / "session").exists()


@pytest.mark.parametrize("replacement", ["live goal", "continued owner", "new ended goal", "ended continuation"])
def test_recorded_resume_holds_slot_before_registration(tmp_path, monkeypatch, replacement):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    now, batch = time.time(), tmp_path / "batch"
    for name in "12":
        (batch / name).mkdir(parents=True)
        (batch / name / "brief.md").write_text(f"# issue {name}")
    lane = batch / "1"
    (lane / "started").write_text(str(now - 50))
    (lane / "session").write_text("old")
    (lane / "run").write_text(str(tmp_path))
    (tmp_path / "chats").write_text("old")
    (lane / "board-request.md").write_text("handoff")  # immediately resumable despite a short run
    sessions(tmp_path, ("old", "chat", now - 30, now - 5, None, now - 5, True),
             ("older", "chat", now - 45, now - 35, None, now - 35, True))
    goal = "INSERT INTO messages VALUES (?, 'user', 'read batch/1/brief.md')"
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT)")
        db.executemany(goal, [("older",), ("old",)])
    assert "RESUME 1" in facts.lanes(batch, 1, dispatch=["1"])
    assert not (lane / "session").exists()
    with pytest.raises(ValueError, match="only 0 dispatch slots"):
        facts.lanes(batch, dispatch=["2"])
    assert not (batch / "2/started").exists()
    assert "· starting" in facts.lanes(batch)
    assert not (lane / "session").exists()

    monkeypatch.setattr(facts.time, "time", lambda: now + 3)
    if replacement == "ended continuation":
        with db:
            db.execute("UPDATE sessions SET ended_at = ? WHERE id='older'", (now + 1,))
        assert "· starting" in facts.lanes(batch, record=False)
        with db:
            db.execute("UPDATE sessions SET ended_at = ? WHERE id='old'", (now + 2,))
        db.close()
        assert "RESUME 1" in facts.lanes(batch, record=False)
        return
    ended = replacement == "new ended goal"
    with db:
        db.execute("INSERT INTO sessions SELECT 'new', parent_session_id, ?, ?, NULL, ?, model_config, cwd, "
                   "git_repo_root FROM sessions WHERE id='old'",
                   (now + 1 if ended else now - 40, now + 2 if ended else None, now + 2))
        if replacement == "continued owner":
            (tmp_path / "chats").write_text("old\nnew")
        else:
            db.execute(goal, ("new",))
    db.close()
    assert ("RESUME 1" if ended else "· running") in facts.lanes(batch, record=False)


def test_throughput_compact_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    batch = tmp_path / "batch"
    for n in range(1, 36):
        lane = batch / str(n)
        lane.mkdir(parents=True)
        (lane / "brief.md").write_text(f"# Issue #{n} example")
    out = facts.lanes(batch, record=False)
    assert out.count("START ") == 8
    (tmp_path / "config.yaml").write_text("delegation:\n  max_concurrent_children: 2\n")
    for n in "123":
        (batch / n / "started").write_text("1")
    (batch / "4" / "waits-on").write_text("#6")
    out = facts.lanes(batch, compact=True)
    assert "START 6" in out and "RESUME 1" in out and "RESUME 2" not in out
    assert "queued=31" in out and "example" not in out
    assert not (batch / "2" / "stalls").exists()
    assert (batch / "2" / "started").read_text() == "1"
    assert facts.lanes(batch, compact=True).endswith("WAIT")


def _js_repo(tmp_path, source_before, source_after):
    repo = _repo(tmp_path, {"pad.txt": 1})
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    (repo / "server/routes").mkdir(parents=True)
    (repo / "server/routes/__tests__").mkdir()
    (repo / "server/routes/save.js").write_text(source_before)
    (repo / "server/routes/__tests__/save.test.js").write_text("const save = require('../save');\n")
    (repo / "server/routes/__tests__/other.test.js").write_text("const x = require('../other');\n")
    git("add", "."); git("commit", "-qm", "existing")
    git("branch", "target")
    (repo / "server/routes/save.js").write_text(source_after)
    git("commit", "-qam", "change")
    return repo


def test_related_tests_are_found_by_what_they_import_not_by_name(tmp_path):
    repo = _js_repo(tmp_path, "a\n", "b\n")
    assert facts.related_tests(repo, "target") == {"server/routes/__tests__/save.test.js": "server/routes/save.js"}




def test_orchestrator_honors_closed_report_not_stale_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    tree = _repo(tmp_path, {'a': 1})
    lane = tmp_path / '1'
    run = lane / 'run-data'
    run.mkdir(parents=True)
    (lane / 'run').write_text(str(run))
    (lane / 'gitdir').write_text(str(tree / '.git'))
    (run / 'chats').write_text('worker')
    report = lane_report(run)
    report.write_text(report.read_text() + facts._head(tree))
    monkeypatch.setattr(facts, 'gate', lambda *a: 'FIX: parity: new rule')
    assert not facts._lane_report(lane, '')
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('create table messages(session_id,role,tool_name,timestamp,content)')
        receipt = f'PASS: post {report} word for word as the final reply; the run is closed for this chat'
        db.execute("insert into messages values('worker','tool','terminal',?,?)",
                   (time.time(), json.dumps({'output': receipt, 'exit_code': 0})))
    assert facts._lane_report(lane, '') == report.read_text().strip()
    assert facts.check_report(run, close=False).startswith('FIX:')
    (run / 'track.json').write_text('[]')
    assert not facts._lane_report(lane, '')


def test_orchestrator_freezes_completed_evidence_not_future_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    tree = _repo(tmp_path, {'a': 1})
    lane = tmp_path / '1'
    run = lane / 'run-data'
    run.mkdir(parents=True)
    (lane / 'run').write_text(str(run))
    (lane / 'gitdir').write_text(str(tree / '.git'))
    report = lane_report(run)
    assert facts.check_report(run, sid='worker').startswith('PASS:')
    monkeypatch.setattr(facts, 'gate', lambda *a: 'FIX: new verification requirement')
    assert not facts._lane_report(lane, '')  # same policy: live blocker wins
    monkeypatch.setattr(facts, '_policy_id', lambda: 'later')
    assert facts._lane_report(lane, '') == report.read_text().strip()
    assert facts.check_report(run, close=False).startswith('FIX:')
    report.write_text(report.read_text() + 'changed')
    assert not facts._lane_report(lane, '')


def test_orchestrator_ignores_rewritten_logs_until_input_changes(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    lane = tmp_path / 'batch/1'
    run = lane / 'data'
    (run / 'logs').mkdir(parents=True)
    (lane / 'brief.md').write_text('# task')
    (lane / 'run').write_text(str(run))
    (lane / 'started').write_text('1')
    (run / 'logs/retry.txt').write_text('retry')
    assert 'RESUME 1' in facts.lanes(lane.parent)
    (lane / 'started').write_text('1')
    (run / 'logs/retry.txt').write_text('retry again')
    assert 'RESUME 1' not in facts.lanes(lane.parent, record=False)
    with monkeypatch.context() as changed:
        changed.setattr(facts, 'gate', lambda *a: 'FIX: dependency now available')
        assert 'RESUME 1' in facts.lanes(lane.parent, record=False)
    (lane / 'inbox.md').write_text('changed scope')
    assert 'RESUME 1' in facts.lanes(lane.parent, record=False)


def test_orchestrator_isolates_only_confirmed_unrelated_files(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    tree = _repo(tmp_path, {'feature': 1})
    run = tmp_path / 'run'
    run.mkdir()
    (tmp_path / 'gitdir').write_text(str(tree / '.git'))
    (run / 'route-base').write_text('HEAD~1')
    (tree / 'README.md').write_text('private')
    isolated = Path(facts.verify_tree(run, 'README.md'))
    assert facts._head(isolated) == facts._head(tree)
    assert (isolated / 'README.md').read_text() == 'x\n'
    assert (tree / 'README.md').read_text() == 'private'
    assert facts.verify_tree(run, 'README.md') == str(isolated)
    (tree / 'feature').write_text('unfinished')
    with pytest.raises(SystemExit):
        facts.verify_tree(run, 'README.md', 'feature')


def test_targeted_parity_ignores_unrelated_filters():
    assert not facts._parity_cases({'select.js': ['microscope.filter(x => x === 1)']})


def test_targeted_parity_blocks_silent_loss_and_expires_on_change(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    repo = _js_repo(tmp_path, 'const key = ObjectId(input)\n',
                    'const hits = scopedIds.filter(id => String(id) === String(input))\n')
    (tmp_path / 'gitdir').write_text(str(repo / '.git'))
    run = tmp_path / 'run'
    (run / 'logs').mkdir(parents=True)
    facts.route(run, diff=(repo, 'target'))
    for item in facts._items(run):
        facts.track(run, 'set', [item['id'], 'done', 'proof ' + facts._head(repo)])
    for flags in ({}, {'before_ready': True}, {'before_merge': True}):
        assert 'parity:' in facts.gate(run, **flags)
    base = tmp_path / 'base'
    subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '-q', str(base), 'target'], check=True)
    probe = tmp_path / 'probe'
    probe.write_text("""#!/usr/bin/env python3
import json, pathlib
path = 'server/routes/save.js'
rows = ['synthetic-result']
lost = 'String(id)' in pathlib.Path(path).read_text()
print(json.dumps({path: dict(allowed=rows, upper=[] if lost else rows, mixed=rows, denied=[])}))
""")
    probe.chmod(0o700)
    with pytest.raises(SystemExit, match='upper'):
        facts.parity(run, base, probe)
    assert 'parity:' in facts.gate(run)
    source = repo / 'server/routes/save.js'
    source.write_text('const hits = scopedIds.filter(id => id.equals(ObjectId(input)))\n')
    subprocess.run(['git', '-C', str(repo), 'commit', '-qam', 'normalize'], check=True)
    facts.parity(run, base, probe)
    assert 'synthetic-result' not in (run / 'parity.json').read_text()
    assert 'parity:' not in facts.gate(run)
    original = probe.read_text()
    for bad, reason in [(original.replace('denied=[]', 'denied=rows'), 'denied'),
                        (original.replace("['synthetic-result']", '[]'), 'allowed'),
                        ('#!/bin/sh\necho synthetic-result >&2\nexit 1\n', 'probe failed')]:
        probe.write_text(bad)
        with pytest.raises(SystemExit, match=reason) as error:
            facts.parity(run, base, probe)
        assert 'synthetic-result' not in str(error.value)
        assert not (run / 'parity.json').exists()
    probe.write_text(original)
    facts.parity(run, base, probe)
    source.write_text(source.read_text() + '// changed\n')
    assert 'parity:' in facts.gate(run)
    with pytest.raises(SystemExit):
        facts.parity(run, base, probe)
    assert not (run / 'parity.json').exists()


def test_null_drift_flags_loose_checks_replaced_by_strict_ones(tmp_path):
    repo = _js_repo(tmp_path, "if (body.A != undefined) go();\n", "if (body.A !== undefined) go();\n")
    assert facts.null_drift(repo, "target") == {"server/routes/save.js": (1, 1)}
    (tmp_path / "b").mkdir()
    clean = _js_repo(tmp_path / "b", "if (x) go();\n", "if (y) go();\n")
    assert facts.null_drift(clean, "target") == {}


def test_gate_names_existing_tests_never_run_and_a_loosened_null_check(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    repo = _js_repo(tmp_path, "if (body.A != undefined) go();\n", "if (body.A !== undefined) go();\n")
    (tmp_path / "gitdir").write_text(str(repo / ".git"))
    run = tmp_path / "run"
    (run / "logs").mkdir(parents=True)
    facts.route(run, diff=(repo, "target"))
    for item in facts._items(run):
        facts.track(run, "set", [item["id"], "done", "proof " + facts._git_out(repo, "rev-parse", "HEAD")])
    out = facts.gate(run)
    assert "related test not run: server/routes/__tests__/save.test.js imports server/routes/save.js" in out
    assert "other.test.js" not in out
    assert "null check: server/routes/save.js" in out
    facts.track(run, "add", ["verify", "Null input keeps its old behavior: server/routes/save.js"])
    item = facts._items(run)[-1]
    facts.track(run, "set", [item["id"], "done", "proof null body"])
    assert "null check" not in facts.gate(run)


@pytest.mark.parametrize('count', [13, 33])
def test_batch_checks_each_profile_store_once(tmp_path, monkeypatch, count):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    batch = tmp_path / 'batch'
    batch.mkdir()
    for n in range(1, count + 1):
        lane = batch / str(n)
        lane.mkdir()
        (lane / 'brief.md').write_text(f'# Issue #{n}')
    for directory in [tmp_path, *(tmp_path / 'profiles' / str(i) for i in range(5))]:
        directory.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(directory / 'state.db')
        db.executescript('CREATE TABLE sessions(id,started_at,ended_at,end_reason,last_activity_at,model_config);'
                         'CREATE TABLE messages(session_id,role,content);')
        db.close()
    (batch / 'selected-lanes.json').write_text('["4","5"]')
    opens, connect = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, 'connect', lambda path, **kw: opens.append(path) or connect(path, **kw))
    assert 'START 4' in facts.gate(batch)
    assert len(opens) == len(set(opens)) == 6
    assert 'START 4' in facts.gate(batch)
    assert len(opens) == 12
    with connect(tmp_path / 'state.db') as db:
        db.execute("INSERT INTO sessions VALUES ('owner', 1, NULL, NULL, 1, '{}')")
    assert facts._session('owner')['id'] == 'owner'
    assert len(opens) == 13
