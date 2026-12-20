import sqlite3, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/run/bin"))
import cpipe_events as events


def test_recovery_offers_unheld_alternative(tmp_path, monkeypatch):
    from test_facts import facts as cpipe
    monkeypatch.setitem(sys.modules, "cpipe", cpipe)
    for n in ('1', '2'):
        (tmp_path/n).mkdir()
    (tmp_path/'1/hold.json').touch()
    monkeypatch.setattr(cpipe, 'lanes', lambda *a, **k: 'ALTERNATIVES 2\nRESUME 1')
    signal = events.recovery_signal([tmp_path])
    assert ':2:' in signal and ':1:' not in signal
    (tmp_path/'2/hold.json').touch()
    assert not events.recovery_signal([tmp_path])


def test_failed_wake_is_not_acknowledged():
    assert not events.wake([sys.executable, '-c', 'raise SystemExit(1)'])
    assert events.wake([sys.executable, '-c', 'pass'])


def test_wake_on_problem_not_every_heartbeat():
    q = sqlite3.connect(":memory:")
    events.init(q)

    def add(mid, kind):
        q.execute("insert into events values(?,?,?)", ("owner", mid, kind))

    add(1, "assistant")
    assert not events.due(q, "owner", 100)
    add(2, "problem")
    assert events.due(q, "owner", 101)
    events.sent(q, "owner", 101, 2)
    assert not events.due(q, "owner", 102)
    add(3, "problem")
    assert not events.due(q, "owner", 103)
    assert events.due(q, "owner", 117)
    events.sent(q, "owner", 117, 3)
    assert events.due(q, "owner", 301)
    events.ack(q, "owner", 3)
    assert not events.due(q, "owner", 302)


def test_scope_and_classify_long_events():
    db = sqlite3.connect(":memory:")
    q = sqlite3.connect(":memory:")
    events.init(q)
    db.executescript(
        'create table sessions(id,parent_session_id,ended_at);create table messages(id integer primary key,session_id,role,content);insert into sessions values("root",null,null),("child","root",null)'
    )
    db.executemany(
        "insert into messages values(?,?,?,?)",
        [
            (1, "other", "tool", "failed"),
            (2, "child", "tool", "x" * 70000 + "unwritten cell <a@example.org>"),
            (3, "root", "assistant", "No lane worker is currently active"),
            (4, "child", "tool", "blocked by lifecycle guard"),
        ],
    )
    events.scan(db, q, "root", 0)
    assert events.pending(q, "root") == "pending=2,3,4"
    assert events.triage(db, q, "root") == {2: "report-template", 3: "idle", 4: "hold"}
    assert "example.org" not in str(list(q.iterdump()))
    events.ack(q, "root", 3)
    assert events.triage(db, q, "root") == {4: "hold"}


def test_controller_recovers_without_chat_and_requires_evidence(tmp_path):
    db = sqlite3.connect(":memory:")
    q = sqlite3.connect(tmp_path / "receipts")
    events.init(q)
    db.executescript(
        "create table sessions(id,parent_session_id,ended_at);create table messages(id integer primary key,session_id,role,content);insert into sessions values('root',null,null);insert into messages values(1,'root','assistant','No lane worker is currently active')"
    )
    calls = []

    def dispatch(owner, plan):
        calls.append(plan)
        return True

    def step(now, held=False):
        return events.cycle(db, q, "root", 0, now, held, dispatch)

    assert step(1, True) == "held" and not calls
    assert step(2) == "requested" and calls == [{1: "idle"}]
    assert step(3) == "waiting" and events.pending(q, "root")
    q.close()
    q = sqlite3.connect(tmp_path / "receipts")
    assert step(4) == "waiting"
    assert step(183) == "requested"
    events.ack(q, "root", 1)
    assert step(184) == "quiet"
    db.execute("insert into messages values(2,'root','tool','failure')")
    db.execute("update sessions set ended_at=200")
    assert step(201) == "held" and len(calls) == 2


def test_verify_reports_preserves_holds_and_never_closes(tmp_path):
    (tmp_path / "report.md").write_text("draft")

    def check(run, *, close):
        assert not close
        return "PASS: report only"

    assert events.verify_reports([tmp_path], check) == {tmp_path: "verified"}
    (tmp_path / "hold.json").touch()
    assert events.verify_reports([tmp_path], check) == {}


def test_cap_is_not_a_provider_refusal():
    assert (
        events.classify("step.sh: CAP: coverage already attempted here")
        == "reconcile-coverage"
    )
    assert events.classify("CAP: review has run 5 times") == "focused-checks"
    assert events.classify("provider refused. CAP: review has run") == "hold"


def test_quiet_orphan_recovers_eligible_work_once_not_holds(tmp_path):
    db, q = sqlite3.connect(':memory:'), sqlite3.connect(tmp_path/'events')
    events.init(q)
    db.executescript("create table sessions(id,parent_session_id,ended_at,end_reason);"
                     "create table messages(id integer primary key,session_id,role,content);"
                     "insert into sessions values('root',null,1,'ws_orphan_reap')")
    calls = []
    def check(now, signal, held=False):
        return events.cycle(db, q, 'root', 0, now, held, lambda _, p: not calls.append(p), signal)
    assert check(10, 'RESUME 1', True) == 'held'
    assert check(11, '') == 'quiet'
    assert check(12, 'RESUME 1') == 'requested'
    assert check(14, 'RESUME 1') == 'waiting'
    assert check(200, 'RESUME 1') == 'waiting'
    assert calls == [{0: 'orphan-reconcile'}]
    db.execute("insert into messages values(1,'root','tool','approval required')")
    assert check(300, 'START 2') == 'held'
    assert len(calls) == 1


def test_orphan_keeps_incident_recovery_but_not_explicit_stop():
    db = sqlite3.connect(":memory:")
    q = sqlite3.connect(":memory:")
    events.init(q)
    db.executescript(
        "create table sessions(id,parent_session_id,ended_at,end_reason);create table messages(id integer primary key,session_id,role,content);insert into sessions values('root',null,1,'ws_orphan_reap');insert into messages values(1,'root','assistant','No lane worker is currently active')"
    )
    assert events.cycle(db, q, "root", 0, 10, False, lambda *a: True) == "requested"
    db.execute("update sessions set end_reason='stop'")
    assert events.cycle(db, q, "root", 0, 250, False, lambda *a: True) == "held"
