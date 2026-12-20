import sqlite3, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/run/bin'))
import cpipe_events as events


def test_scheduled_workers_without_monitor_feedback():
    db = sqlite3.connect(':memory:')
    q = sqlite3.connect(':memory:')
    db.executescript("""create table sessions(id,parent_session_id,ended_at,end_reason,started_at,source);
    create table messages(id integer primary key,session_id,role,content,timestamp);
    create table session_admissions(target_session_id,principal_id,request_id);
    insert into sessions values ('job',null,null,null,1,'cron'),('child','job',null,null,1,'subagent'),
        ('nested','child',null,null,1,'subagent'),('other',null,null,null,1,'cron'),
        ('foreign','other',null,null,1,'subagent');
    insert into session_admissions values ('other','cron-owner','cron:abc1:tick'),('other','user','cron:abc:tick');
    insert into messages values (2,'job','tool','provider refused',2),(3,'nested','tool','provider refused',2),
        (4,'foreign','tool','provider refused',2),(5,'old','tool','ok',2);""")
    def tick(t):
        return events.observe(db,q,'old','new',1,t,job='abc')
    tick(3)
    assert list(q.execute('select id from observed')) == [(5,)]
    db.execute("insert into session_admissions values ('job','cron-owner','cron:abc:tick')")
    db.execute("insert into messages values (6,'child','tool','ok',4)")
    assert ('nested',3,'hold') in tick(65)
    assert list(q.execute('select id from observed order by id')) == [(3,),(5,),(6,)]
    assert dict(q.execute('select * from states'))['@workers'] == 'busy'
    assert not tick(66)


def test_reconcile_after_restart(tmp_path):
    db = sqlite3.connect(':memory:')
    db.executescript("""create table sessions(id,parent_session_id,ended_at,end_reason,started_at);
    create table messages(id integer primary key,session_id,role,content,timestamp);
    insert into sessions values ('w','new',null,null,1);
    insert into messages values (4,'w','tool','provider refused',2),(5,'w','tool','secret',3);""")
    path = tmp_path/'legacy.sqlite'
    q = sqlite3.connect(path)
    q.executescript("""create table observed(id integer primary key,sid text,kind text);
        insert into observed values (5,'w','exit');""")
    assert ('w',4,'hold') in events.observe(db,q,'old','new',1,200)
    q.close()
    q = sqlite3.connect(path)
    db.execute("insert into messages values (6,'w','tool','ok',201)")
    assert not events.observe(db,q,'old','new',1,202)
    assert q.execute('select status from transitions where sid=? order by seq',('w',)).fetchall() == [('silent',),('active',)]
    assert q.execute('select mid,state from incidents order by mid').fetchall() == [(4,'held'),(5,'open')]
    db.execute("insert into messages values (7,'w','tool',?,203)", ("{\"exit_code\":1,\"error\":\"NameError: name 'cmd' is not defined\"}",))
    events.observe(db,q,'old','new',1,265)
    assert q.execute('select cause from findings where mid=7').fetchone() == ('missing-helper',)
    assert q.execute('select repaired from audits order by rowid').fetchall() == [(1,),(0,)]
    assert 'secret' not in str(list(q.iterdump()))


def test_live_handoff(tmp_path):
    db = sqlite3.connect(':memory:')
    db.executescript("""create table sessions(id,parent_session_id,ended_at,end_reason,started_at);
    create table messages(id integer primary key,session_id,role,content,timestamp);
    insert into sessions values ('old',null,1,'ws_orphan_reap',0),('new',null,null,null,1),('worker','new',null,null,2),('outside',null,null,null,2);
    insert into messages values (1,'outside','tool','blocked',2),(2,'worker','tool','{"exit_code":1,"output":"oops"}',3);""")
    q = sqlite3.connect(tmp_path/'watch.db')
    def tick(t):
        return events.observe(db,q,'old','new',1,t,60)
    assert 'exit' in str(tick(4))
    assert not tick(5)
    assert 'silent' in str(tick(65))
    assert not tick(66)
    db.execute("update sessions set ended_at=70,end_reason='crash' where id='worker'")
    assert 'empty' in str(tick(71))
    db.execute("insert into sessions values ('next','new',null,null,72)")
    db.execute("insert into messages values (3,'next','tool','CAP: coverage already attempted',73)")
    assert 'reconcile-coverage' in str(tick(74))
    assert q.execute('select id from observed order by id').fetchall()==[(2,),(3,)]
    assert 'oops' not in str(list(q.iterdump()))
    db.execute("insert into messages values (4,'next','tool',?,75)", ('{"exit_code":0,"output":"if failed: raise Exception"}',))
    assert not tick(76)
    db.execute("insert into messages values (5,'next','tool',?,77)", ('{"exit_code":0,"output":"FIX: new failure"}',))
    assert 'diagnose' in str(tick(78))


def test_tool_results_agree_across_watchers():
    import json

    db = sqlite3.connect(':memory:')
    db.executescript("""create table sessions(id,parent_session_id,ended_at,end_reason,started_at);
        create table messages(id integer primary key,session_id,role,content,timestamp);
        insert into sessions values ('root',null,null,null,1),('worker','root',null,null,2);""")
    q = sqlite3.connect(':memory:')
    events.init(q)

    def success(output):
        return json.dumps(dict(status='success', exit_code=0, output=output))

    diagnostics = '\n\nLSP diagnostics introduced by your earlier edit of example.py:\nERROR: sample'
    cases = [
        (success('No provider grants or refused diagnostics.'), None),
        (success('# Recovery on a failed check\nNever retry a provider-refused action.'), None),
        (success('102 passed, 0 failed, 0 skipped, 0 errors'), None),
        (success('failed": [],\n "errors": [],'), None),
        (success('No refused diagnostics.') + diagnostics, None),
        (success(' FAIL  |unit| example') + diagnostics, 'diagnose'),
        (success(' FAIL  |integration| example\nTests 1 failed\nexit 1'), 'diagnose'),
        (success('exit 1'), 'diagnose'),
        (success('102 passed, 1 failed'), 'diagnose'),
        (success('No refused diagnostics.\nexit 1'), 'diagnose'),
        (success("  error.value = 'Unable to sign in'"), None),
        (success("  error.value = ''\nERROR: failed check"), 'diagnose'),
        (success('approval required'), 'hold'),
        (success('Please approve this action'), 'hold'),
        ('{"approval_required":true}', 'hold'),
        ('{"exit_code":1,"error":"failed","output":"provider refused"}', 'hold'),
        (success('HOLD: awaiting review'), 'hold'),
        (success('CAP: prior refusal; do not retry'), 'hold'),
        ('{"status":"pending_approval","message":"Please approve"}', 'hold'),
        (success('Provider refused. CAP: review has run'), 'hold'),
        ('{"exit_code":1,"output":"oops"}', 'exit'),
        ('{"success":false,"error":"permission denied"}', 'hold'),
    ]
    for mid, (body, label) in enumerate(cases, 1):
        db.execute("insert into messages values (?, 'worker', 'tool', ?, 3)", (mid, body))
        events.scan(db, q, 'root', 0)
        assert events.due(q, 'root', 4) == (mid if label else None), mid
        assert events.triage(db, q, 'root') == ({mid: label} if label else {}), mid
        assert events.observe(db, q, 'root', 'handoff', 0, 4) == (
            [('worker', mid, label)] if label else []), mid
        events.ack(q, 'root', mid)


def test_unacknowledged_refusal_never_dispatches():
    db = sqlite3.connect(':memory:')
    db.executescript("""create table sessions(id,parent_session_id,ended_at);
        create table messages(id integer primary key,session_id,role,content);
        insert into sessions values ('root',null,null);
        insert into messages values (1,'root','tool','CAP: prior refusal; do not retry'),
                                    (2,'root','tool','exit failure');""")
    q = sqlite3.connect(':memory:')
    events.init(q)
    calls = []
    for now in (1, 200):
        assert events.cycle(db, q, 'root', 0, now, False, lambda *args: calls.append(args)) == 'held'
    assert not calls
    assert events.triage(db, q, 'root') == {1: 'hold', 2: 'diagnose'}
    events.ack(q, 'root', 2)
    db.executemany("insert into messages values (?, 'root','tool','ok')", ((i,) for i in range(3, 503)))
    db.execute("insert into messages values (503,'root','tool','provider refused')")
    assert events.cycle(db, q, 'root', 0, 400, False, lambda *args: calls.append(args)) == 'held'
    assert not calls


def test_only_runtime_assistant_summaries_are_context():
    db = sqlite3.connect(':memory:')
    db.executescript("""create table sessions(id,parent_session_id,ended_at,end_reason,started_at);
        create table messages(id integer primary key,session_id,role,content,timestamp,_compressed_summary);
        insert into sessions values ('root',null,null,null,1),('worker','root',null,null,2);""")
    q = sqlite3.connect(':memory:')
    events.init(q)
    text = '[PRIOR CONTEXT — for reference only; not a new message]\nProvider refused'
    db.executemany("insert into messages values (?, 'worker', ?, ?, 3, ?)", [
        (1, 'assistant', text, 1), (2, 'assistant', text, 0),
        (3, 'tool', 'Provider refused', 1), (4, 'user', 'Stop now', 1),
    ])
    events.scan(db, q, 'root', 0)
    assert events.pending(q, 'root') == 'pending=1,2,3,4'
    assert events.triage(db, q, 'root') == {2: 'hold', 3: 'hold', 4: 'hold'}
    assert events.observe(db, q, 'root', 'handoff', 0, 4) == [
        ('worker', i, 'hold') for i in (2, 3, 4)]
