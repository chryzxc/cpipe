"""Read-only batch watchdog. No transcript bodies, network calls or dispatch writes."""
import re
from pathlib import Path


def inspect(db, parent, now, snapshots):
    owner = db.execute('select started_at,ended_at from sessions where id=?', (parent,)).fetchone()
    if not owner:
        return []
    if owner[1] is not None:
        reason = db.execute('select end_reason from sessions where id=?', (parent,)).fetchone()
        if reason == ('ws_orphan_reap',) and any(re.search(r'^(?:(?:RESUME|START) [0-9]+|.*\brunning=[1-9].*)$', text, re.M) for text in snapshots):
            return [f'orphan:{int(owner[1])}']
        return []
    last, checked = db.execute("""select max(timestamp),
        max(case when tool_name='delegate_task' then timestamp end)
        from messages where session_id=? and role in ('assistant','tool','user')""", (parent,)).fetchone()
    completed, launched = db.execute('select max(ended_at),max(started_at) from sessions where parent_session_id=?',
                                     (parent,)).fetchone()
    flags = []
    if any(re.search(r'^(?:RESUME|START) [0-9]+$', text, re.M) for text in snapshots):
        if completed and completed > max(checked or 0, launched or 0) and now-completed >= 180:
            flags.append(f'refill:{int(completed)}')
        for limit in (40, 20, 10):
            if now-(last or owner[0]) >= limit*60:
                flags.append(f'silent:{limit}')
                break
    if completed and any(re.search(r'^ASK lane [0-9]+', text, re.M) for text in snapshots):
        # One stable event per completion, even while a sibling is busy.
        flags.append(f'blocked:{int(completed)}')
    for index, text in enumerate(snapshots):
        for lane, minutes in re.findall(r'^LONG lane=(\d+) elapsed=(\d+)m\+$', text, re.M):
            flags.append(f'long:{index}:{lane}:{minutes}')
        for lane, minutes in re.findall(r'^SLOW lane=(\d+) idle=(\d+)m\+$', text, re.M):
            pressure = re.search(rf'^PRESSURE lane={lane} calls=\d+ tokens=\d+$', text, re.M)
            kind = 'pressure-idle' if pressure else 'slow'
            flags.append(f'{kind}:{index}:{lane}:{minutes}')
    return flags


def single(db, parent, run, now, verdict=None):
    """Stable diagnostics only; a late wake never authorizes a restart."""
    def _read(path):
        try:
            return path.read_text() if not path.is_symlink() and path.is_file() else ''
        except OSError:
            return ''
    owner = db.execute('select started_at,ended_at from sessions where id=?', (parent,)).fetchone()
    children = db.execute('select count(*) from sessions where parent_session_id=? and ended_at is null',
                          (parent,)).fetchone()[0]
    wake = re.search(r'(?m)^Wake: (proc_[A-Za-z0-9_-]+(?: +proc_[A-Za-z0-9_-]+)*)$', _read(run / 'now.md'))
    try:
        nudges = int(_read(run / 'watch.txt').split()[1])
    except (IndexError, ValueError):
        nudges = 0
    evidence = [run / name for name in ('track.json','spec.md','plan.md','report.md')]
    evidence += [run.parent / 'logs/HEAD', *run.glob('results/*'), *run.glob('logs/*')]
    last = owner[0] if owner else now
    for path in evidence:
        try:
            if path.is_file() and not path.is_symlink():
                last = max(last, path.stat().st_mtime)
        except OSError:
            continue
    idle = next((m for m in (40,20,10) if now-last >= m*60), 0)
    held = (run / 'hold.json').exists() or (verdict is not None and not verdict.startswith(('FIX:', 'WAIT:')))
    try:
        repeated = nudges >= 2 and (run / 'watch.txt').stat().st_mtime >= last
    except OSError:
        repeated = False
    alert = 'inspect' if (idle or repeated) and owner and owner[1] is None and not children and not held else None
    return dict(owner=parent, children=children, gate=verdict.partition(':')[0] if verdict else 'UNKNOWN', idle=idle,
                wake=wake[1].split() if wake else [], nudges=nudges, alert=alert)


def registered(home):
    """Local exception stream for ordinary top-level runs. Never start a worker here."""
    import json
    import sqlite3
    import time

    with sqlite3.connect((home / 'state.db').resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as db:
        for (sid,) in db.execute('select id from sessions where parent_session_id is null and ended_at is null order by id'):
            if not re.fullmatch(r'[a-zA-Z0-9_-]+', sid):
                continue
            marker = home / 'cpipe/active' / (sid+'.json')
            if not marker.is_file() or marker.is_symlink():
                continue
            try:
                run = Path(json.loads(marker.read_text())['run_dir'])
                if not run.is_absolute() or not (run / 'track.json').is_file() or (run/'hold.json').exists():
                    continue
                # Gate evaluation can read transcripts. Idle metadata warrants inspection only.
                result = single(db, sid, run, time.time())
                if result['alert']:
                    yield result
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, SystemExit):
                yield dict(owner=sid,alert='check registration')


if __name__ == '__main__':
    import os
    import json
    for row in registered(Path(os.environ.get('HERMES_HOME') or Path.home()/'.hermes')):
        print(json.dumps(dict(row, nudges=min(2, row.get('nudges', 0))),sort_keys=True))
