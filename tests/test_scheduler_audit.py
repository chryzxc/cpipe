"""Batch scheduler regressions, using only a temporary session store."""
import importlib.util
import os
import sqlite3
import time
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("scheduler", Path(__file__).parents[1] / "skills/run/bin/cpipe.py")
assert spec and spec.loader
scheduler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scheduler)


@pytest.fixture
def batch(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    root = tmp_path / "batch"
    for name in ("1", "2"):
        lane = root / name
        lane.mkdir(parents=True)
        (lane / "brief.md").write_text(f"# Issue #{name}")
    return root


def test_scope_is_not_a_slot_limit(batch, monkeypatch):
    (batch / 'selected-lanes.json').write_text('["2"]')
    assert scheduler.gate(batch).startswith('FIX: START 2 (')
    with pytest.raises(ValueError, match='not eligible'):
        scheduler.lanes(batch, dispatch=['1'])
    assert not list(batch.glob('*/started'))
    monkeypatch.setattr(scheduler, '_lane_report', lambda lane, sid: 'done' if lane.name == '2' else '')
    assert scheduler.gate(batch) == 'PASS'
    assert scheduler.lanes(batch, compact=True).endswith('DONE')
    assert not (batch / '1/started').exists()


@pytest.mark.parametrize('raw', ['[]', '["1","1"]', '["3"]', '[1]', '{', 'null'])
def test_invalid_scope_fails_closed(batch, raw):
    (batch / 'selected-lanes.json').write_text(raw)
    assert scheduler.gate(batch).startswith('ASK:')
    with pytest.raises(ValueError):
        scheduler.lanes(batch)
    assert not list(batch.glob('*/started'))


def test_scoped_dependency_does_not_refill(batch):
    (batch / 'selected-lanes.json').write_text('["2"]')
    (batch / '2/waits-on').write_text('1')
    assert scheduler.gate(batch).startswith('ASK:')
    assert 'START' not in scheduler.lanes(batch, compact=True, record=False)


def test_selection_preserves_hold_and_parked_capacity(batch):
    (batch / 'selected-lanes.json').write_text('["2"]')
    (batch / '1/started').write_text(str(time.time()))
    assert 'START' not in scheduler.lanes(batch, at_once=1, record=False)
    (batch / '2/run').write_text(str(batch / 'target'))
    (batch / 'target').mkdir()
    (batch / 'target/hold.json').write_text('{}')
    assert scheduler.gate(batch).startswith('ASK:')
    with pytest.raises(ValueError, match='not eligible'):
        scheduler.lanes(batch, dispatch=['2'])


def test_dependency_cycle_is_not_completion(batch):
    (batch / "1/waits-on").write_text("2")
    (batch / "2/waits-on").write_text("1")
    assert scheduler.lanes(batch, record=False).endswith("WAIT")
    assert scheduler.gate(batch).startswith("WAIT:")


def test_url_first_issue_blocks_dependent(batch):
    (batch / "2/brief.md").write_text("# https://github.com/example/repo/issues/74 Fix this")
    (batch / "1/waits-on").write_text("74")
    out = scheduler.lanes(batch, at_once=1, record=False)
    assert "waiting on #74 (lane 2)" in out
    assert out.endswith("START 2")


def worker(batch, started, ended=None, goal=False):
    with sqlite3.connect(batch.parent / "state.db") as db:
        db.execute("CREATE TABLE sessions(id, started_at, ended_at, end_reason, last_activity_at, model_config)")
        db.execute("INSERT INTO sessions VALUES ('worker', ?, ?, NULL, ?, ?)",
                   (started, ended, ended or time.time(), '{"_delegate_from":"parent"}'))
        db.execute("CREATE TABLE messages(session_id, role, content)")
        if goal:
            db.execute("INSERT INTO messages VALUES ('worker', 'user', 'read batch/1/brief.md')")
    db.close()


def test_unmarked_live_goal_prevents_duplicate_dispatch(batch):
    worker(batch, (batch / "1/brief.md").stat().st_mtime, goal=True)
    assert scheduler.lanes(batch, 1, record=False).endswith("WAIT")
    assert not (batch / "1/session").exists()
    with pytest.raises(ValueError, match="not eligible"):
        scheduler.lanes(batch, dispatch=["1"])
    assert scheduler.lanes(batch, 1).endswith("WAIT")
    assert (batch / "1/session").read_text().strip() == "worker"


@pytest.mark.parametrize("seconds_before", [1, 300])
def test_reused_unmarked_lane_ignores_live_worker_from_previous_brief(batch, seconds_before):
    worker(batch, (batch / "1/brief.md").stat().st_mtime - seconds_before, goal=True)
    assert scheduler.lanes(batch, 1).endswith("START 1")
    assert not (batch / "1/session").exists()


def test_marked_lane_recovers_live_worker_started_before_marker(batch):
    started = time.time()
    (batch / "1/started").write_text(str(started))
    worker(batch, started - 1, goal=True)
    assert scheduler.lanes(batch, 1).endswith("WAIT")
    assert (batch / "1/session").read_text().strip() == "worker"


def test_unmarked_old_brief_recovers_long_running_live_worker(batch):
    started = time.time() - 2 * scheduler.STALE
    os.utime(batch / "1/brief.md", (started - 120, started - 120))
    worker(batch, started, goal=True)
    assert scheduler.lanes(batch, 1).endswith("WAIT")
    assert (batch / "1/session").read_text().strip() == "worker"


def test_new_lane_does_not_consult_ancient_owner(batch, monkeypatch):
    worker(batch, time.time() - 86400, ended=time.time() - 80000, goal=True)
    monkeypatch.setattr(scheduler, "_session", lambda sid: pytest.fail(f"historical lookup: {sid}"))
    assert scheduler.lanes(batch, 1, record=False).endswith("START 1")


def test_continued_worker_after_starting_grace_without_goal_or_run(batch):
    now = time.time()
    started = now - scheduler.STARTING - 10
    worker(batch, started - 3600)
    (batch / "1/started").write_text(str(started))
    (batch / "1/last-session").write_text("worker")
    (batch / "1/resume-from").write_text(f"worker {started - 1} {started}")
    assert scheduler.lanes(batch, 1, record=False).endswith("WAIT")
    assert scheduler.lanes(batch, 1).endswith("WAIT")
    assert (batch / "1/session").read_text().strip() == "worker"


def test_reported_live_delegate_still_occupies_slot(batch, monkeypatch):
    worker(batch, time.time() - 30)
    (batch / "1/session").write_text("worker")
    monkeypatch.setattr(scheduler, "_lane_report", lambda lane, sid: "Done" if sid == "worker" else "")
    out = scheduler.lanes(batch, 1, record=False)
    assert "reported · Done" in out
    assert out.endswith("WAIT")
    with pytest.raises(ValueError, match="only 0 dispatch slots"):
        scheduler.lanes(batch, 1, dispatch=["2"])
    with sqlite3.connect(batch.parent / "state.db") as db:
        db.execute("UPDATE sessions SET ended_at = ?", (time.time(),))
    db.close()
    assert scheduler.lanes(batch, 1, record=False).endswith("START 2")

def test_pressure_limits_new_dispatch_without_changing_capacity(batch, monkeypatch):
    monkeypatch.setattr(scheduler, '_memory_pressure', lambda: True)
    assert scheduler.lanes(batch, at_once=4).count('START ') == 1
    assert (batch / 'at-once').read_text().strip() == '4'
    assert 'START ' not in scheduler.lanes(batch, record=False)
    monkeypatch.setattr(scheduler, '_memory_pressure', lambda: False)
    assert 'START ' in scheduler.lanes(batch, record=False)


def test_hold_and_open_decision_are_local_to_one_lane(batch, monkeypatch):
    lane = batch / '1'
    target = batch / 'target'
    target.mkdir()
    (lane / 'run').write_text(str(target))
    (target / 'hold.json').write_text('{}')
    assert 'START 1' not in scheduler.lanes(batch, record=False)
    (target / 'hold.json').unlink()
    (lane / 'started').write_text(str(time.time() - 4000))
    (target / 'now.md').write_text('# Current checkpoint\nStep: blocked on export format decision\n')
    state = scheduler.gate(batch)
    assert 'START 2' in state and 'RESUME 1' not in state and 'export format' in state
    (lane / 'inbox.md').touch()
    assert 'RESUME 1' not in scheduler.gate(batch)
    (lane / 'inbox.md').write_text('Answer: CSV')
    assert 'RESUME 1' in scheduler.gate(batch)


def test_memory_signals_are_sampled_per_admission(monkeypatch):
    monkeypatch.setattr(scheduler.sys, 'platform', 'linux')
    monkeypatch.delenv('CPIPE_HEAVY_MIN_AVAILABLE_MB', raising=False)
    data = {'meminfo': 'MemAvailable: 8000000 kB', 'memory': 'some avg10=0.00 avg60=0.00'}
    monkeypatch.setattr(scheduler, '_read', lambda path: data[path.name])
    assert not scheduler._memory_pressure()
    data['memory'] = 'some avg10=5.00 avg60=0.00'
    assert scheduler._memory_pressure()
    data.update(meminfo='MemAvailable: 80000 kB', memory='')
    assert scheduler._memory_pressure()
    monkeypatch.setattr(scheduler.sys, 'platform', 'darwin')
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: '2')
    assert scheduler._memory_pressure()


def test_live_lane_surfaces_new_decision_without_surrendering_its_slot(batch, monkeypatch):
    monkeypatch.setattr(scheduler, '_memory_pressure', lambda: False)
    lane = batch / '1'
    target = batch / 'target'
    target.mkdir()
    (lane / 'run').write_text(str(target))
    (lane / 'session').write_text('worker')
    worker(batch, time.time() - 30)
    checkpoint = target / 'now.md'
    checkpoint.write_text('Step: blocked on export format decision\n')
    assert scheduler.lanes(batch, 1).endswith('WAIT')
    gate = scheduler.gate(batch)
    assert gate.startswith('WAIT: lanes active;') and 'export format' in gate
    assert 'RESUME' not in gate
    assert scheduler.lanes(batch, 2, record=False).endswith('START 2')
    (target / 'hold.json').write_text('{}')
    assert not scheduler.gate(batch).startswith('WAIT: lanes active;')
    (target / 'hold.json').unlink()
    inbox = lane / 'inbox.md'
    inbox.write_text('Answer: CSV')
    os.utime(inbox, (time.time() + 1,) * 2)
    assert not scheduler.gate(batch).startswith('WAIT: lanes active;')
    checkpoint.write_text('Step: blocked on delimiter decision\n')
    os.utime(checkpoint, (time.time() + 2,) * 2)
    assert 'delimiter' in scheduler.gate(batch)
