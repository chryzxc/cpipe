import fcntl
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

BIN = Path(__file__).resolve().parents[1] / 'skills/run/bin'
sys.path.insert(0, str(BIN))
import cpipe_events


def test_live_reader(tmp_path):
    db = sqlite3.connect(tmp_path/'state.db')
    db.executescript('''create table sessions(id,parent_session_id,ended_at,end_reason,started_at);
    create table messages(id integer primary key,session_id,role,content,timestamp);
    insert into sessions values ('old',null,1,'ws_orphan_reap',0),('new',null,null,null,1);''')
    folder = tmp_path/'cpipe'
    folder.mkdir()
    path = folder/'watch-old-new.sqlite'
    q = sqlite3.connect(path)
    now = time.time()
    def tick():
        cpipe_events.observe(db,q,'old','new',0,now)
    def probe(flag='--once'):
        return subprocess.run([sys.executable,str(BIN/'session_watch.py'),'old','new','--after','0',flag],env=dict(os.environ,HERMES_HOME=str(tmp_path)),capture_output=True,text=True,timeout=10)
    tick()
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        r = probe()
        assert r.returncode == 0 and 'CPIPE_SNAPSHOT' in r.stdout, r.stderr
        first = probe('--signal').stdout
        assert 'refill-check' in first
        db.execute("insert into messages values (1,'new','assistant','private',1)")
        tick()
        assert probe('--signal').stdout == first
        db.execute("insert into sessions values ('w','new',null,null,?)",(now,))
        db.execute("insert into messages values (2,'w','tool','provider refused private',?)",(now,))
        tick()
        signal = probe('--signal').stdout
        assert 'held=2' in signal and 'refill' not in signal and 'private' not in signal
        db.execute("update sessions set ended_at=? where id='w'",(now,))
        tick()
        assert 'refill-check' in probe('--signal').stdout
        q.execute('update audits set at=?',(now-200,))
        q.commit()
        stale = probe('--signal')
        assert 'stale' in stale.stdout and 'refill' not in stale.stdout
        assert probe().returncode != 0
        assert q.execute('select count(*) from audits').fetchone() == (1,)
    assert 'offline' in probe('--signal').stdout
