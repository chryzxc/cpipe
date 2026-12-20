import sqlite3, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/run/bin'))
import cpipe_events as events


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
