"""Run as a background process belonging to the recovery chat. No chat injection."""
import argparse
import fcntl
import os
import sqlite3
import time
from pathlib import Path
from cpipe_events import observe


def snapshot(journal, args):
    # A concurrent reader must never consume the daemon's next alert.
    with sqlite3.connect(journal.as_uri()+'?mode=ro', uri=True, timeout=2) as q:
        q.execute('begin')
        audit = q.execute('select at from audits order by rowid desc limit 1').fetchone()
        if not audit or not 0 <= time.time()-audit[0] <= 150:
            return 'stale'
        status = dict(q.execute('select sid,status from states'))
        if not {args.owner,args.recovery,'@workers'} <= status.keys():
            return 'incomplete'
        epoch = q.execute('select max(seq) from transitions').fetchone()[0]
        held, pending = q.execute("""select max(case when state='held' then mid end),
            max(case when state in ('open','investigating') then mid end) from incidents""").fetchone()
        workers = status['@workers']
        check = 'refill-check' if workers == 'empty' and status[args.owner] == 'orphan' else 'inspect'
        return (f'CPIPE_SNAPSHOT {check} workers={workers} epoch={epoch} '
                f'silent={sum(v == "silent" for v in status.values())} '
                f'held={held or 0} pending={pending or 0}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('owner')
    parser.add_argument('recovery')
    parser.add_argument('--after', required=True, type=int)
    parser.add_argument('--job', help='Also observe workers delegated by this supervisor job')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--once', action='store_true')
    mode.add_argument('--signal', action='store_true', help='Read stable monitor state; never dispatch')
    args = parser.parse_args()
    os.umask(0o077)
    home = Path(os.environ.get('HERMES_HOME', Path.home()/'.hermes'))
    db = sqlite3.connect((home/'state.db').as_uri()+'?mode=ro', uri=True)
    for sid in (args.owner, args.recovery):
        if not sid or Path(sid).name != sid or not db.execute('select 1 from sessions where id=?',(sid,)).fetchone():
            parser.error('invalid session')
    journal = home/'cpipe'/f'watch-{args.owner}-{args.recovery}.sqlite'
    journal.parent.mkdir(exist_ok=True)
    lock = journal.with_suffix('.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if not (args.once or args.signal):
            parser.error('watcher already running')
        try:
            result = snapshot(journal, args)
        except sqlite3.Error:
            result = 'unavailable'
        print(result)
        if args.once and not result.startswith('CPIPE_SNAPSHOT '):
            raise SystemExit(2)
        return
    if args.signal:
        print('offline')
        return
    q = sqlite3.connect(journal)
    first = True
    while True:
        alerts = observe(db,q,args.owner,args.recovery,args.after,time.time(),job=args.job)
        if first or alerts:
            count, last = q.execute('select count(*),max(id) from observed').fetchone()
            print('CPIPE_EVENT' if alerts else 'CPIPE_READY', 'checked', count, 'through',last,
                  'signals',len(alerts), 'latest',alerts[-5:],flush=True)
        first = False
        if args.once:
            break
        time.sleep(1)


if __name__ == '__main__':
    main()
