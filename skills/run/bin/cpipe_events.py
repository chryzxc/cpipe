"""Opt-in incident queue. Retain IDs and categories only, never transcript text."""

import re

problem = re.compile(
    r"blocked|refus|denied|fail|not delivered|not verified|unverified|exception|no (?:active |live |lane )*worker|stalled|not pushed|unreviewed|no .*merged|timeout|traceback|lifecycle guard|not recorded",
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
            "select id from events where owner=? and id>coalesce((select through_id from receipts where owner=?),0) order by id limit 200",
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
