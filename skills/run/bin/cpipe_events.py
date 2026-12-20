"""Opt-in incident queue. Retain IDs and categories only, never transcript text."""

import re, sqlite3, time, os, subprocess, argparse, sys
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


def scan(db, q, owner, start):
    cursor = (
        q.execute("select max(id) from events where owner=?", (owner,)).fetchone()[0]
        or start
    )
    rows = db.execute(
        "with recursive family(id) as (select ? union select s.id from sessions s join family f on s.parent_session_id=f.id) select id,role,content from messages where id>? and session_id in family order by id",
        (owner, cursor),
    )
    with q:
        for mid, role, text in rows:
            kind = (
                "problem"
                if role in ("assistant", "tool") and problem.search((text or ""))
                else role
            )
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
        "select max(id) from events where owner=? and kind='problem' and id>coalesce((select through_id from receipts where owner=?),0)",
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
        (r"lifecycle guard|refused|permission denied|approval required", "hold"),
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


def triage(db, q, owner):
    # Read each complete scoped result locally. Never send message text to a command.
    batch = pending(q, owner)
    if not batch:
        return {}
    ids = tuple(map(int, batch.split("=")[1].split(",")))
    rows = db.execute(
        "with recursive family(id) as (select ? union select s.id from sessions s join family f on s.parent_session_id=f.id) select id,role,content from messages where session_id in family and id between ? and ? order by id",
        (owner, ids[0], ids[-1]),
    )
    result = {}
    for mid, role, text in rows:
        if mid not in ids or role not in ("assistant", "tool"):
            continue
        text = text or ""
        label = classify(text)
        if label or problem.search(text):
            result[mid] = label or "diagnose"
    return result


def cycle(db, q, owner, start, now, held, dispatch):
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
    if not pending(q, owner):
        return "quiet"
    with q:
        q.execute("begin immediate")
        mid = due(q, owner, now)
        if not mid:
            return "waiting"
        plan = triage(db, q, owner)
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


def observe(db, q, owner, recovery, after, now, silence=180):
    """Private journal per handoff. Follow both trees, not the first pending page."""
    import json

    q.execute('create table if not exists observed(id integer primary key,sid text,kind text)')
    q.execute('create table if not exists states(sid text primary key,status text)')
    cursor = q.execute('select max(id) from observed').fetchone()[0] or after
    family = """with recursive family(id) as (
        select ? union select ? union select s.id from sessions s join family f on s.parent_session_id=f.id)
        """
    roots = (owner, recovery)
    alerts = []
    live = 0
    with q:
        for mid, sid, role, body in db.execute(family +
                'select id,session_id,role,content from messages where id>? and session_id in family order by id',
                (*roots, cursor)):
            label = None
            if sid != recovery and role in ('assistant','tool'):
                text = body or ''
                if role == 'tool':
                    try:
                        data = json.loads(text)
                    except (ValueError, RecursionError):
                        data = None
                    if isinstance(data, dict):
                        if data.get('exit_code') not in (None, 0) or data.get('success') is False or data.get('error'):
                            label = 'exit'
                        text = str(data.get('error') or data.get('output') or '')
                        if not label and data.get('exit_code') == 0:
                            text = '\n'.join(line for line in text.splitlines() if re.match(
                                r'(?i)^\s*(?:FIX:|CAP:|BLOCKED\b|ERROR\b|FAIL(?:ED)?\b|Traceback|approval required|UNREVIEWED\b)', line))
                label = classify(text) or label
                if not label and problem.search(text):
                    label = 'diagnose'
            q.execute('insert or ignore into observed values(?,?,?)', (mid,sid,label or role))
            if label:
                alerts.append((sid,mid,label))

        def transition(sid, status):
            previous = q.execute('select status from states where sid=?',(sid,)).fetchone()
            if previous != (status,):
                q.execute('insert or replace into states values(?,?)',(sid,status))
                if status not in ('active','busy'):
                    alerts.append((sid,0,status))

        rows = db.execute(family + 'select s.id,s.ended_at,s.end_reason,s.started_at from sessions s where s.id in family and (s.ended_at is null or s.id in (?,?) or exists(select 1 from messages m where m.session_id=s.id and m.id>?))', (*roots,*roots,after))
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
    child = None

    def dispatch(owner, plan):
        nonlocal child
        if child is not None and child.poll() is None:
            return False
        if "report-template" in plan.values() and args.report_run:
            import cpipe

            print(
                "report gate",
                list(verify_reports(args.report_run, cpipe.check_report).values()),
                flush=True,
            )
        child = subprocess.Popen(
            [args.hermes, "cron", "run", args.job],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print("review requested", sorted(set(plan.values())), flush=True)
        return True

    while True:
        if child is not None and child.poll() is not None:
            print("review exit", child.returncode, flush=True)
            child = None
        held = any(
            not path.is_dir() or path.is_symlink() or (path / "hold.json").exists()
            for path in args.run
        )
        cycle(db, q, args.owner, args.after, time.time(), held, dispatch)
        time.sleep(1)


if __name__ == "__main__":
    main()
