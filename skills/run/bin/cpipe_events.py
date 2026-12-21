"""Opt-in incident queue. Retain IDs and categories only, never transcript text."""

import json, re, sqlite3, time, os, subprocess, argparse, sys
from pathlib import Path

problem = re.compile(
    r"CAP:|timed out|unwritten cell|blocked|refus|denied|fail|not delivered|not verified|unverified|exception|no (?:active |live |lane )*worker|stalled|not pushed|unreviewed|nothing was pushed|timeout|traceback|lifecycle guard|not recorded",
    re.I,
)


def init(q):
    q.execute(
        "create table if not exists wakes(owner text primary key, last_at real, through_id integer)"
    )
    q.execute(
        "create table if not exists events(owner text,id integer,kind text,primary key(owner,id))"
    )
    q.execute(
        "create table if not exists receipts(owner text primary key,through_id integer)"
    )


def message_content(db):
    # Keep the ID for receipts. Only trusted assistant metadata marks a summary;
    # older stores without this column must still surface possible refusals.
    if any(col[1] == '_compressed_summary' for col in db.execute('pragma table_info(messages)')):
        return "case when role='assistant' and _compressed_summary=1 then null else content end"
    return 'content'


def scan(db, q, owner, start):
    cursor = (
        q.execute("select max(id) from events where owner=?", (owner,)).fetchone()[0]
        or start
    )
    rows = db.execute(
        "with recursive family(id) as (select ? union select s.id from sessions s join family f on s.parent_session_id=f.id) select id,role," + message_content(db) + " from messages where id>? and session_id in family order by id",
        (owner, cursor),
    )
    with q:
        for mid, role, text in rows:
            label = incident(role, text)
            kind = "hold" if label == "hold" else "problem" if label else role
            q.execute("insert or ignore into events values(?,?,?)", (owner, mid, kind))


def pending(q, owner):
    ids = [
        str(i)
        for (i,) in q.execute(
            "select id from events where owner=? and id>coalesce((select through_id from receipts where owner=?),0) order by id limit 500",
            (owner, owner),
        )
    ]
    return "pending=" + ",".join(ids) if ids else ""


def ack(q, owner, mid):
    if not q.execute(
        "select 1 from events where owner=? and id=?", (owner, mid)
    ).fetchone():
        raise ValueError("unknown event")
    with q:
        q.execute(
            "insert into receipts values(?,?) on conflict(owner) do update set through_id=max(through_id,excluded.through_id)",
            (owner, mid),
        )


def due(q, owner, now):
    mid = q.execute(
        "select max(id) from events where owner=? and kind in ('problem','hold') and id>coalesce((select through_id from receipts where owner=?),0)",
        (owner, owner),
    ).fetchone()[0]
    if not mid:
        return None
    prior = q.execute(
        "select last_at,through_id from wakes where owner=?", (owner,)
    ).fetchone()
    if prior and now - prior[0] < (15 if mid > prior[1] else 180):
        return None
    return mid


def sent(q, owner, now, mid):
    with q:
        q.execute("insert or replace into wakes values(?,?,?)", (owner, now, mid))


RULES = [
    (re.compile(pattern, re.I), label)
    for pattern, label in [
        (r"lifecycle guard|refused|prior refusal|provider refusal|permission denied|approval required|please approve|(?m:^\s*HOLD\b)", "hold"),
        (r"CAP: coverage already attempted", "reconcile-coverage"),
        (r"CAP: (review|security) has run", "focused-checks"),
        (r"unwritten cell", "report-template"),
        (r"unreviewed", "review"),
        (r"no (?:active |live |lane )*worker|stalled", "idle"),
        (r"credential|authentication", "access"),
        (r"timeout|timed out", "timeout"),
    ]
]


def classify(text):
    return next((name for pattern, name in RULES if pattern.search(text)), None)


# A successful wrapper can print instructions or source as well as inner failures.
SIGNAL = re.compile(
    r'^\s*(?:FIX:|CAP:|BLOCKED\b|ERROR\b(?!\.value\s*=(?!=))|FAIL(?:ED)?(?=[:\s]|$)|Traceback|UNREVIEWED\b|'
    r'HOLD\b|approval required|please approve|provider refus(?:ed|al)|refused\b|permission denied|lifecycle guard|'
    r'exit\s+[-+]?[1-9]\d*\b)|\b[1-9]\d*\s+(?:failed|errors?)\b', re.I | re.M,
)


def incident(role, text):
    if role == 'user' and re.match(r'^\s*(?:please\s+)?(?:stop|halt|pause|cancel)\b', text or '', re.I):
        return 'hold'
    if role not in ('assistant', 'tool'):
        return None
    text = text or ''
    fallback = None
    if role == 'tool':
        try:
            body = text.lstrip()
            data, end = json.JSONDecoder().raw_decode(body)
            # Only discard the known diagnostic trailer, not arbitrary trailing errors.
            tail = body[end:].strip()
            if tail and not tail.startswith('LSP diagnostics'):
                data = None
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict):
            status = data.get('status')
            if data.get('approval_required') is True or status in (
                'hold', 'refused', 'pending_approval', 'approval_required',
            ):
                return 'hold'
            error = data.get('error')
            text = '\n'.join(str(data[k]) for k in ('error', 'message', 'output') if data.get(k))
            if (error or data.get('exit_code') not in (None, 0) or data.get('success') is False
                    or status in ('failed', 'error')):
                fallback = 'exit'
            elif data.get('exit_code') == 0 or data.get('success') is True or status == 'success':
                text = '\n'.join(line for line in text.splitlines() if SIGNAL.search(line))
                if text:
                    fallback = 'diagnose'
    return classify(text) or fallback or ('diagnose' if problem.search(text) else None)


def triage(db, q, owner):
    # Read each complete scoped result locally. Never send message text to a command.
    batch = pending(q, owner)
    if not batch:
        return {}
    ids = tuple(map(int, batch.split("=")[1].split(",")))
    rows = db.execute(
        "with recursive family(id) as (select ? union select s.id from sessions s join family f on s.parent_session_id=f.id) select id,role," + message_content(db) + " from messages where session_id in family and id between ? and ? order by id",
        (owner, ids[0], ids[-1]),
    )
    result = {}
    for mid, role, text in rows:
        if mid in ids and (label := incident(role, text)):
            result[mid] = label
    return result


def recovery_signal(batches):
    """Read-only hint; dispatch remains the registered supervisor's responsibility."""
    import cpipe
    selected = []
    for i, batch in enumerate(batches):
        if not batch.is_dir() or batch.is_symlink() or (batch/'hold.json').exists():
            return ''
        taken = {}
        text = cpipe.lanes(batch, record=False, compact=True, taken=taken)
        selected.extend(f'{i}:TAKEN:{name}:{key}' for name, key in taken.items() if name.isdecimal())
        actions = re.findall(r'^(START|RESUME) (\d+)$', text, re.M)
        slots = len(actions)
        alternatives = re.findall(r'^ALTERNATIVES ([0-9 ]+)$', text, re.M)
        if slots and alternatives:
            actions.extend(('ALT', n) for n in alternatives[0].split())
        for op, name in actions:
            lane = batch/name
            target = cpipe._read(lane/'run')
            if (lane/'hold.json').exists() or (target and (Path(target)/'hold.json').exists()):
                continue
            selected.append(f'{i}:{op}:{name}:{cpipe._read(lane/"started")}')
            slots -= 1
            if not slots:
                break
    return ','.join(selected)


def cycle(db, q, owner, start, now, held, dispatch, recovery=''):
    if held:
        return "held"
    row = db.execute("select ended_at from sessions where id=?", (owner,)).fetchone()
    if row is None:
        return "held"
    if row[0] is not None:
        # A transport reap permits external incident review, never an automatic chat restart.
        try:
            reason = db.execute(
                "select end_reason from sessions where id=?", (owner,)
            ).fetchone()
        except sqlite3.OperationalError:
            return "held"
        if reason != ("ws_orphan_reap",):
            return "held"
    scan(db, q, owner, start)
    # A review is not a dispatch slot. Live supervisors may review stale ownership,
    # but only an orphan can request reconciliation of START/RESUME actions.
    entries = recovery.split(',')
    reviews = [item for item in entries if re.fullmatch(r'\d+:TAKEN:\d+:[0-9a-f]{20}', item)]
    signal = ','.join(item for item in entries if item not in reviews) if row[0] is not None else ''
    if not signal and not reviews and not pending(q, owner):
        return "quiet"
    with q:
        q.execute("begin immediate")
        # A refusal can be beyond triage's first 500 pending IDs.
        if q.execute(
            "select 1 from events where owner=? and kind='hold' and id>"
            "coalesce((select through_id from receipts where owner=?),0) limit 1",
            (owner, owner),
        ).fetchone():
            return "held"
        mid = due(q, owner, now)
        if not mid:
            orphan = False
            if signal:
                q.execute('create table if not exists handoffs(owner text primary key, ended real, signal text)')
                previous = q.execute('select ended, signal from handoffs where owner=?', (owner,)).fetchone()
                orphan = previous != (row[0], signal)
            if reviews:
                q.execute('create table if not exists owner_reviews(owner text, receipt text, primary key(owner, receipt))')
                reviews = [key for key in reviews if not q.execute(
                    'select 1 from owner_reviews where owner=? and receipt=?', (owner, key)).fetchone()]
            if not orphan and not reviews:
                return 'waiting'
            if not dispatch(owner, {0: 'orphan-reconcile' if orphan else 'taken-owner-review'}):
                return 'deferred'
            if orphan:
                q.execute('insert or replace into handoffs values(?,?,?)', (owner, row[0], signal))
            if reviews:
                q.executemany('insert into owner_reviews values(?,?)', [(owner, key) for key in reviews])
            return 'requested'
        plan = triage(db, q, owner)
        if "hold" in plan.values():  # Queues created before holds had a separate kind.
            return "held"
        if not dispatch(owner, plan):
            return "deferred"
        sent(q, owner, now, mid)
    return "requested"


def verify_reports(runs, check):
    # Recheck only saved reports, never close the session or edit lane evidence.
    outcomes = {}
    for run in runs:
        if run.is_symlink() or (run / "hold.json").exists():
            continue
        report = run / "report.md"
        if report.is_symlink() or not report.is_file():
            continue
        result = check(run, close=False)
        outcomes[run] = "verified" if result.startswith("PASS:") else "unresolved"
    return outcomes


def observe(db, q, owner, recovery, after, now, silence=180, job=None):
    """Private journal per handoff. Follow both trees, not the first pending page."""
    q.execute('create table if not exists observed(id integer primary key,sid text,kind text)')
    q.execute('create table if not exists states(sid text primary key,status text)')
    cursor = q.execute('select max(id) from observed').fetchone()[0] or after
    roots = (owner, recovery)
    params = roots
    family = 'with recursive family(id) as (select ? union select ? '
    if job is not None:
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', job):
            raise ValueError('invalid supervisor job')
        # Include delegated workers, never the supervisor reading its own alerts.
        family += """union select w.id from session_admissions a
            join sessions p on p.id=a.target_session_id and p.source='cron'
            join sessions w on w.parent_session_id=p.id and w.source='subagent'
            where a.principal_id='cron-owner' and a.request_id glob ? """
        params += (f'cron:{job}:?*',)
    family += 'union select s.id from sessions s join family f on s.parent_session_id=f.id) '
    alerts = []
    live = 0
    with q:
        q.execute('create table if not exists transitions(seq integer primary key,sid text,status text,at real)')
        q.execute('create table if not exists audits(at real,through_id integer,checked integer,repaired integer)')
        q.execute('''create table if not exists findings(seq integer primary key,mid integer,at real,
            cause text not null,action text not null,evidence text not null,
            outcome text check(outcome in ('open','investigating','noise','verified')) not null,
            unique(mid,cause,action,evidence,outcome))''')
        q.execute('''create view if not exists incidents as select id mid,sid,kind,
            case when kind='hold' then 'held' else coalesce((select outcome from findings
            where mid=observed.id order by seq desc limit 1),'open') end state
            from observed where kind not in ('user','assistant','system','tool','developer')''')
        audit = q.execute('select at from audits order by rowid desc limit 1').fetchone()
        content = message_content(db)

        def record(mid, sid, role, body):
            label = incident(role, body) if sid != recovery else None
            q.execute('insert into observed values(?,?,?)', (mid,sid,label or role))
            if not label:
                return
            alerts.append((sid,mid,label))
            cause = label
            if role == 'tool' and label == 'exit' and "NameError: name 'cmd' is not defined" in (body or ''):
                cause = 'missing-helper'
            q.execute('insert into findings(mid,at,cause,action,evidence,outcome) values(?,?,?,?,?,?)',
                      (mid,now,cause,'recorded',f'message:{mid}','open'))

        if not audit or not 0 <= now-audit[0] < 60:
            # Compare IDs, not bodies. Late-linked children can predate the cursor.
            known = {r[0] for r in q.execute('select id from observed')}
            checked = repaired = 0
            for mid, sid in db.execute(family + 'select id,session_id from messages where id>? and id<=? and session_id in family order by id', (*params,after,cursor)):
                checked += 1
                if mid in known:
                    continue
                role, body = db.execute('select role,' + content + ' from messages where id=? and session_id=?',(mid,sid)).fetchone()
                record(mid,sid,role,body)
                repaired += 1
            q.execute('insert into audits values(?,?,?,?)',(now,cursor,checked,repaired))
        for mid, sid, role, body in db.execute(family +
                'select id,session_id,role,' + content + ' from messages where id>? and session_id in family order by id',
                (*params, cursor)):
            record(mid,sid,role,body)

        def transition(sid, status):
            previous = q.execute('select status from states where sid=?',(sid,)).fetchone()
            if previous != (status,) or not audit:
                q.execute('insert into transitions(sid,status,at) values(?,?,?)',(sid,status,now))
            if previous != (status,):
                q.execute('insert or replace into states values(?,?)',(sid,status))
                if status not in ('active','busy'):
                    alerts.append((sid,0,status))

        rows = db.execute(family + 'select s.id,s.ended_at,s.end_reason,s.started_at from sessions s where s.id in family and (s.ended_at is null or s.id in (?,?) or exists(select 1 from messages m where m.session_id=s.id and m.id>?))', (*params,*roots,after))
        for sid, end, reason, start in rows:
            if end is not None:
                transition(sid, 'orphan' if reason=='ws_orphan_reap' else 'ended')
            elif sid not in roots:
                live += 1
                last = db.execute('select max(timestamp) from messages where session_id=?',(sid,)).fetchone()[0]
                transition(sid,'silent' if now-(last or start or now)>=silence else 'active')
            else:
                transition(sid,'active')
        transition('@workers','busy' if live else 'empty')
    return alerts


def wake(argv):
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=30)
        print('review exit', result.returncode, flush=True)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        print('wake failed', type(exc).__name__, flush=True)
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Recover active cpipe incidents using a fixed supervisor job"
    )
    parser.add_argument("owner")
    parser.add_argument("job")
    parser.add_argument("--after", type=int, required=True)
    parser.add_argument(
        "--home",
        type=Path,
        default=Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")),
    )
    parser.add_argument("--hermes", default="hermes")
    parser.add_argument("--run", type=Path, action="append", required=True)
    parser.add_argument("--report-run", type=Path, action="append", default=[])
    args = parser.parse_args()
    if not all(
        re.fullmatch("[a-zA-Z0-9_][a-zA-Z0-9_-]*", x) for x in (args.owner, args.job)
    ):
        parser.error("invalid identifier")
    os.umask(0o077)
    db = sqlite3.connect(
        (args.home / "state.db").resolve().as_uri() + "?mode=ro", uri=True
    )
    q = sqlite3.connect(args.home / "cpipe/message-events.sqlite")
    init(q)
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=1)
    child = None
    requested = None
    retry_at = 0

    def dispatch(owner, plan):
        nonlocal child, requested, retry_at
        key = (owner, tuple(sorted(plan.items())), signal if 0 in plan else '')
        if child is not None:
            if not child.done():
                return False
            success = child.result()
            child = None
            if not success:
                retry_at = time.monotonic() + (0 if 0 in plan else 30)
            elif requested == key:
                return True
        if time.monotonic() < retry_at:
            return False
        if "report-template" in plan.values() and args.report_run:
            import cpipe

            print(
                "report gate",
                list(verify_reports(args.report_run, cpipe.check_report).values()),
                flush=True,
            )
        requested = key
        child = pool.submit(wake, [args.hermes, 'cron', 'run', args.job])
        print('review requested', sorted(set(plan.values())), flush=True)
        return False  # Revalidate holds and acknowledge only a successful matching wake.

    next_probe = 0
    while True:
        held = any(
            not path.is_dir() or path.is_symlink() or (path / "hold.json").exists()
            for path in args.run
        )
        signal = ''
        if not held and time.monotonic() >= next_probe:
            next_probe = time.monotonic() + 60
            if db.execute("select 1 from sessions where id=? and (ended_at is null or "
                          "end_reason='ws_orphan_reap')", (args.owner,)).fetchone():
                try:
                    signal = recovery_signal(args.run)
                except (ValueError, OSError, sqlite3.Error) as exc:
                    print('recovery preview unavailable:', type(exc).__name__, flush=True)
        cycle(db, q, args.owner, args.after, time.time(), held, dispatch, signal)
        time.sleep(1)


if __name__ == "__main__":
    main()
