import os
import sqlite3
import subprocess
import sys
from pathlib import Path


BIN = Path(__file__).resolve().parents[1] / "skills/run/bin/lean.py"


def cli(home, *args, session="worker"):
    env = dict(os.environ, HERMES_HOME=str(home), HERMES_SESSION_ID=session)
    if args[0] == 'batch':
        # Exercise the real parser and scheduler with stable capacity even on a busy build host.
        code = 'import cpipe, lean; cpipe._memory_pressure = lambda: False; lean.main()'
        return subprocess.check_output([sys.executable, '-c', code, *args], env=env, cwd=BIN.parent, text=True)
    return subprocess.check_output([sys.executable, str(BIN), *args], env=env, text=True)


def test_worker_start_reads_only_lane_inputs_once(tmp_path):
    (tmp_path / "brief.md").write_text("# Task\nKeep local")
    first = cli(tmp_path, "worker", tmp_path)
    assert "Keep local" in first and "usage unavailable" in first
    key = first.split()[1]
    assert "Keep local" not in cli(tmp_path, "worker", tmp_path, "--seen", key)
    (tmp_path / "inbox.md").write_text("New decision")
    (tmp_path / "run").write_text("/example/run")
    changed = cli(tmp_path, "worker", tmp_path, "--seen", key)
    assert "New decision" in changed and "Keep local" in changed and "/example/run" in changed


def test_read_reuses_only_the_same_visible_slice(tmp_path):
    path = tmp_path / "guide.md"
    path.write_text("one\ntwo\nthree\n")
    first = cli(tmp_path, "read", path, "--lines", "2:3")
    assert first.endswith("2|two\n3|three\n")
    seen = first.split()[1]
    assert cli(tmp_path, "read", path, "--lines", "2:3", "--seen", seen) == "unchanged\n"
    assert "1|one" in cli(tmp_path, "read", path, "--seen", seen)
    path.write_text("one\nTWO\nthree\n")
    assert "2|TWO" in cli(tmp_path, "read", path, "--lines", "2:3", "--seen", seen)


def test_stage_budget_is_session_bound_and_excludes_cache(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("create table sessions(id, api_call_count, input_tokens, output_tokens, cache_read_tokens)")
        db.execute("insert into sessions values('worker', 10, 5000, 500, 9999999)")
    first = cli(tmp_path, "meter", "build")
    assert "PRESSURE" not in first and "cached=9999999" in first
    mark = first.split()[1]
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("update sessions set api_call_count=60, input_tokens=6000")
    line = cli(tmp_path, "meter", "build", "--since", mark)
    assert "PRESSURE" in line and "delta=50/1000" in line
    assert "PRESSURE" in cli(tmp_path, "meter", "build", "--since", mark, "--calls", "100", "--tokens", "1000")
    assert "baseline reset" in cli(tmp_path, "meter", "review", "--since", mark)
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("update sessions set api_call_count=2")
    assert "baseline reset" in cli(tmp_path, "meter", "build", "--since", mark)


def test_new_stage_starts_without_session_pressure(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("create table sessions(id, api_call_count, input_tokens, output_tokens, cache_read_tokens)")
        db.execute("insert into sessions values('worker', 60, 120000, 500, 0)")
    first = cli(tmp_path, "meter", "review")
    assert first.startswith("mark ") and "PRESSURE" not in first


def test_meter_resets_mark_from_another_session(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("create table sessions(id, api_call_count, input_tokens, output_tokens, cache_read_tokens)")
        db.execute("insert into sessions values('worker', 10, 5000, 500, 0), ('other', 70, 120000, 500, 0)")
    mark = cli(tmp_path, "meter", "build").split()[1]
    line = cli(tmp_path, "meter", "build", "--since", mark, session="other")
    assert "baseline reset" in line and "PRESSURE" not in line and "delta=" not in line


def test_no_database_does_not_create_one(tmp_path):
    assert "unavailable" in cli(tmp_path, "meter", "build")
    assert not (tmp_path / "state.db").exists()


def test_batch_omits_only_acknowledged_questions(tmp_path):
    lane = tmp_path / "1"
    lane.mkdir()
    (lane / "brief.md").write_text("# Issue #42 example")
    (lane / "started").write_text("1")
    (lane / "stalls").write_text("5")
    first = cli(tmp_path, "batch", tmp_path)
    assert "ASK lane 1 (#42)" in first and "WAIT" in first
    seen = first.split()[1]
    (tmp_path / "2").mkdir()
    (tmp_path / "2/brief.md").write_text("# Issue #44 next")
    repeat = cli(tmp_path, "batch", tmp_path, "--seen", seen)
    assert "ASK unchanged: 1" in repeat and "no reply" not in repeat and "START 2" in repeat
    assert not (tmp_path / "2/started").exists()
    (lane / "brief.md").write_text("# Issue #43 changed")
    assert "ASK lane 1 (#43)" in cli(tmp_path, "batch", tmp_path, "--seen", seen)
    cli(tmp_path, "batch", tmp_path, "--record", "--seen", seen)
    assert (tmp_path / "2/started").exists()


def test_preview_exposes_alternatives_without_reserving_extra_slots(tmp_path):
    for name in '123':
        lane = tmp_path / name
        lane.mkdir()
        (lane / 'brief.md').write_text(f'# Issue #{name}')
    args = ('batch', tmp_path, '--at-once', '1')
    preview = cli(tmp_path, *args).splitlines()
    assert 'START 1' in preview and 'ALTERNATIVES 2 3' in preview
    assert 'START 2' not in preview and not list(tmp_path.glob('*/started'))
    recorded = cli(tmp_path, *args, '--record', '--dispatch', '3')
    assert 'ALTERNATIVES' not in recorded and 'START 3' in recorded
    assert 'ALTERNATIVES' not in cli(tmp_path, *args)
    assert [f.parent.name for f in tmp_path.glob('*/started')] == ['3']


def test_batch_selective_dispatch(tmp_path):
    for name in "123":
        lane = tmp_path / name
        lane.mkdir()
        (lane / "brief.md").write_text(f"# Issue #{name}")
    args = ("batch", tmp_path, "--dispatch", "3")
    for flags in ([], ["--record", "--dispatch", "3"]):
        result = subprocess.run([sys.executable, BIN, *args, *flags], capture_output=True,
                                env=dict(os.environ, HERMES_HOME=str(tmp_path)))
        assert result.returncode == 2 and not list(tmp_path.glob("*/started"))
    result = cli(tmp_path, *args, "--record", "--dispatch", "2")
    assert result.splitlines()[-2:] == ["START 3", "START 2"]
    assert {p.parent.name for p in tmp_path.glob("*/started")} == {"2", "3"}


def test_refill_respects_saved_limit_and_bypasses_cooling_lane(tmp_path):
    import time
    for n in "123":
        lane = tmp_path / n
        lane.mkdir()
        (lane / "brief.md").write_text(f"# Issue #{n}")
    now = time.time()
    (tmp_path / "1/session").write_text("quick")
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("create table sessions(id, started_at, ended_at, end_reason, last_activity_at, model_config)")
        db.execute("insert into sessions values('quick', ?, ?, 'agent_close', ?, ?)",
                   (now-3, now-1, now-1, '{"_delegate_from":true}'))
    result = cli(tmp_path, "batch", tmp_path, "--record", "--at-once", "1")
    assert "START 2" in result and not (tmp_path / "1/started").exists()
    assert "WAIT" in cli(tmp_path, "batch", tmp_path)
    assert "WAIT" in subprocess.check_output([sys.executable, str(BIN.with_name("cpipe.py")), "gate", tmp_path],
                                              env=dict(os.environ, HERMES_HOME=str(tmp_path)), text=True)


def test_batch_flags_only_live_workers(tmp_path):
    lane = tmp_path / "3"
    lane.mkdir()
    (lane / "brief.md").write_text("# Issue #17 example")
    (lane / "session").write_text("worker")
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("create table sessions(id, api_call_count, input_tokens, output_tokens, cache_read_tokens, "
                   "started_at, ended_at, end_reason, last_activity_at, model_config)")
        db.execute("insert into sessions values('worker', 500, 200000, 300, 9000000, 1, NULL, NULL, "
                   "cast(strftime('%s','now') as integer), ?)", ('{"_delegate_from":true}',))
    assert "PRESSURE lane=3 calls=500 tokens=200300" in cli(tmp_path, "batch", tmp_path)
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("update sessions set ended_at=2")
    assert "PRESSURE" not in cli(tmp_path, "batch", tmp_path)

def test_slow_lane_tracks_evidence_not_session_heartbeat(tmp_path):
    import time
    lane = tmp_path / '3'
    lane.mkdir()
    (lane / 'brief.md').write_text('# Issue #3')
    (lane / 'session').write_text('worker')
    now = time.time()
    (lane / 'started').write_text(str(now-1300))
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('create table sessions(id, started_at, ended_at, end_reason, last_activity_at, model_config)')
        db.execute('insert into sessions values(?,?,NULL,NULL,?,?)', ('worker',now-5000,now,'{"_delegate_from":true}'))
    assert 'SLOW lane=3 idle=20m+' in cli(tmp_path, 'batch', tmp_path)
    (lane / 'run').write_text(str(tmp_path))
    (tmp_path / 'now.md').write_text('checkpoint')
    assert 'SLOW lane=3 idle=20m+' in cli(tmp_path, 'batch', tmp_path)
    (tmp_path / 'plan.md').write_text('plan')
    assert 'SLOW' not in cli(tmp_path, 'batch', tmp_path)
    os.utime(tmp_path / 'plan.md', (now-800, now-800))
    assert 'SLOW lane=3 idle=10m+' in cli(tmp_path, 'batch', tmp_path)
    (lane / 'started').write_text(str(now-3900))
    (tmp_path / 'plan.md').touch()
    snapshot = cli(tmp_path, 'batch', tmp_path)
    assert 'LONG lane=3 elapsed=60m+' in snapshot and 'SLOW' not in snapshot
    (lane / 'started').write_text(str(now-2))
    assert 'SLOW' not in cli(tmp_path, 'batch', tmp_path)


def test_overlap_prefers_independent_work_without_losing_capacity(tmp_path):
    for n, path in enumerate(['shared.js', './shared.js', 'other.js'], 1):
        lane = tmp_path / str(n)
        lane.mkdir()
        (lane / 'brief.md').write_text(f'# Issue #{n} task')
        (lane / 'writes').write_text(path)
    view = cli(tmp_path, 'batch', tmp_path, '--at-once', '2')
    assert 'OVERLAP lanes=1,2' in view and 'START 3' in view and 'START 2' not in view
    assert 'ALTERNATIVES 2' in view and not (tmp_path / '2/started').exists()
    assert 'START 2' in cli(tmp_path, 'batch', tmp_path, '--record', '--dispatch', '2')
    assert 'OVERLAP lanes=1,2' in cli(tmp_path, 'batch', tmp_path)
    (tmp_path / '2/repo-key').write_text('different-repository')
    assert 'OVERLAP' not in cli(tmp_path, 'batch', tmp_path)
