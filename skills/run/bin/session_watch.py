"""Run as a background process belonging to the recovery chat. No chat injection."""
import argparse
import fcntl
import os
import sqlite3
import time
from pathlib import Path
from cpipe_events import observe


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('owner')
    parser.add_argument('recovery')
    parser.add_argument('--after', required=True, type=int)
    parser.add_argument('--once', action='store_true')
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
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    q = sqlite3.connect(journal)
    first = True
    while True:
        alerts = observe(db,q,args.owner,args.recovery,args.after,time.time())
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
