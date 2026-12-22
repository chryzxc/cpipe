import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/run/bin'))
import cpipe_watchdog as w

def test_single_run_ignores_checkpoint_heartbeat_and_respects_holds(tmp_path):
    import os
    db = sqlite3.connect(':memory:')
    db.executescript("""
        create table sessions(id,parent_session_id,started_at,ended_at,last_activity_at);
        create table messages(session_id,role,timestamp,tool_name);
        insert into sessions values ('parent',null,1,null,9999);
    """)
    (tmp_path/'now.md').write_text('Wake: proc_123')
    (tmp_path/'watch.txt').write_text('FIX 8 hash')
    os.utime(tmp_path/'watch.txt', (60,60))
    snap = w.single(db, 'parent', tmp_path, 1300, 'FIX: missing check')
    assert snap['idle'] == 20 and snap['wake'] == ['proc_123'] and snap['nudges'] == 8
    assert snap['alert'] == 'inspect'
    assert w.single(db, 'parent', tmp_path, 90, 'FIX: missing check')['alert'] == 'inspect'
    assert not w.single(db,'parent',tmp_path,1300,'ASK: hold')['alert']
    db.execute("insert into sessions values ('worker','parent',100,null,9999)")
    assert not w.single(db,'parent',tmp_path,1300,'FIX: check')['alert']
    db.execute('delete from sessions where id="worker"')
    (tmp_path/'hold.json').write_text('{}')
    assert not w.single(db,'parent',tmp_path,1300,'FIX: check')['alert']
    (tmp_path/'hold.json').unlink()
    (tmp_path/'plan.md').write_text('work')
    os.utime(tmp_path/'plan.md', (1250,1250))
    assert not w.single(db,'parent',tmp_path,1300,'FIX: check')['alert']


def test_registered_reports_idle_metadata_without_evaluating_gate(tmp_path, monkeypatch):
    import json
    import os
    from types import SimpleNamespace

    def forbidden(*args, **kwargs):
        raise AssertionError('gate may read transcript bodies')

    monkeypatch.setitem(sys.modules, 'cpipe', SimpleNamespace(gate=forbidden))
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.executescript("""
            create table sessions(id,parent_session_id,started_at,ended_at);
            insert into sessions values ('parent',null,1,null);
        """)
    active = tmp_path / 'cpipe/active'
    active.mkdir(parents=True)
    run = tmp_path / 'run'
    run.mkdir()
    (active / 'parent.json').write_text(json.dumps({'run_dir': str(run)}))
    (run / 'track.json').write_text('private evidence')
    os.utime(run / 'track.json', (1, 1))
    (run / 'now.md').write_text('Wake: private checkpoint prose')
    (run / 'watch.txt').write_text('opaque 3 stamp')
    assert list(w.registered(tmp_path)) == [dict(
        owner='parent', children=0, gate='UNKNOWN', idle=40, wake=[], nudges=3, alert='inspect')]
    (run / 'hold.json').touch()
    assert list(w.registered(tmp_path)) == []


def test_single_ignores_linked_private_metadata(tmp_path):
    db = sqlite3.connect(':memory:')
    db.executescript("""
        create table sessions(id,parent_session_id,started_at,ended_at);
        insert into sessions values ('parent',null,1,null);
    """)
    private = tmp_path / 'private'
    private.write_text('FIX 9 stamp\nWake: proc_private')
    for name in ('now.md', 'watch.txt'):
        (tmp_path / name).symlink_to(private)
    snap = w.single(db, 'parent', tmp_path, 1300, 'FIX: check')
    assert (snap['wake'], snap['nudges']) == ([], 0)


def test_child_completion_not_hidden_by_heartbeat_or_busy_sibling():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        create table sessions(id,parent_session_id,started_at,ended_at,last_activity_at);
        create table messages(session_id,role,timestamp,tool_name);
        insert into sessions values ('p',null,1,null,999),('a','p',55,300,300),('b','p',60,null,999);
        insert into messages values ('p','tool',100,'delegate_task'), ('p','tool',999,'read_file');
    """)
    assert w.inspect(db,'p',1000,['RESUME 9']) == ['refill:300']
    assert w.inspect(db,'p',1000,['RESUME 9 after 60']) == []
    assert w.inspect(db,'p',1000,['WAIT']) == []
    assert w.inspect(db,'p',1000,['ASK lane 17 blocked']) == ['blocked:300']
    db.execute("insert into messages values('p','tool',990,'delegate_task')")
    assert w.inspect(db,'p',1000,['START 1']) == []
    assert w.inspect(db,'p',1700,['START 1']) == ['silent:10']
    assert w.inspect(db,'p',2300,['LONG lane=3 elapsed=30m+\nWAIT']) == ['long:0:3:30']
    assert w.inspect(db,'p',2300,['START 1']) == ['silent:20']
    assert w.inspect(db,'p',2300,['DONE']) == []
    assert w.inspect(db,'p',2300,['WAIT\nSLOW lane=2 idle=20m+']) == ['slow:0:2:20']
    for calls in (50, 75):
        pressure = f'PRESSURE lane=2 calls={calls} tokens=5000'
        assert not w.inspect(db, 'p', 2300, [pressure])
        assert w.inspect(db, 'p', 2300, [pressure + '\nSLOW lane=2 idle=10m+']) == ['pressure-idle:0:2:10']
    db.execute("update sessions set ended_at=2200 where id='p'")
    db.execute('alter table sessions add column end_reason')
    assert w.inspect(db,'p',2300,['START 1']) == []
    db.execute("update sessions set end_reason='ws_orphan_reap' where id='p'")
    assert w.inspect(db,'p',2300,['START 1']) == ['orphan:2200']
    assert w.inspect(db,'p',2300,['DONE']) == []
