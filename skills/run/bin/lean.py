"""Small, stateless context receipts. Never rewrite a transcript or cache its contents."""
import argparse
import hashlib
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import cpipe


def receipt(*parts):
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:20]


def read(args):
    start, end = args.lines.split(":")
    lo, hi = int(start), int(end) if end else None
    if lo < 1 or (hi is not None and hi < lo):
        raise ValueError("expected inclusive lines START:END")
    lines = args.path.read_text(encoding="utf-8").splitlines()
    body = "".join(f"{n}|{line}\n" for n, line in enumerate(lines[lo-1:hi], lo))
    key = receipt(str(args.path.resolve()), args.lines, body)
    return "unchanged" if key == args.seen else f"seen {key}\n{body}".rstrip("\n")


def counters(sid):
    home = Path(os.getenv("HERMES_HOME") or Path.home() / ".hermes")
    store = (home / "state.db").resolve()
    if not sid or not store.is_file():
        return None
    try:
        with closing(sqlite3.connect(store.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            row = db.execute("SELECT api_call_count,input_tokens,output_tokens,cache_read_tokens "
                             "FROM sessions WHERE id=?", (sid,)).fetchone()
    except sqlite3.Error:
        return None
    if not row or not all(isinstance(n, int) and n >= 0 for n in row):
        return None
    return row


def meter(args):
    sid = os.getenv("HERMES_SESSION_ID")
    row = counters(sid)
    if row is None:
        return "usage unavailable"
    calls, fresh, output, cached = row
    tokens = fresh + output
    scope = receipt(os.getenv("HERMES_HOME"), sid, args.stage)
    result = f"mark {scope}:{calls}:{tokens} calls={calls} in={fresh} out={output} cached={cached}"
    if args.since:
        previous, start, used = args.since.split(":")
        if previous != scope or not 0 <= int(start) <= calls or not 0 <= int(used) <= tokens:
            return result + " baseline reset"
        count, spend = calls - int(start), tokens - int(used)
        result += f" delta={count}/{spend}"
    else:
        return result
    return result + (" PRESSURE" if count >= args.calls or spend >= args.tokens else "")


def worker(args):
    """Bundle the lane inputs, not the contents of any path named by those inputs."""
    parts = []
    for name in ("brief.md", "inbox.md", "writes", "run"):
        try:
            text = (args.path / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            if name == "brief.md":
                raise
            continue
        parts.append((name, text))
    key = receipt(str(args.path.resolve()), parts)
    body = "unchanged" if args.seen == key else "\n".join(f"--- {n} ---\n{v}" for n, v in parts)
    return f"seen {key}\n{meter(args)}\n{body}"


def slow_lane(lane, sid, now, alerts=None):
    # Never use the session heartbeat as proof of forward motion.
    session = cpipe._session(sid)
    if not session or not session['running']:
        return None
    try:
        last = max(session['started'], float(cpipe._read(lane / 'started') or 0))
        # Total elapsed still matters when a worker keeps producing logs without delivery.
        if alerts is not None:
            for limit in (120, 60, 30):
                if now-last >= limit*60:
                    alerts.append(f"LONG lane={lane.name} elapsed={limit}m+")
                    break
        if now-last < 600:
            return None
        evidence = cpipe._lane_evidence(lane)
        if evidence is None:
            return None
        target = cpipe._read(lane / 'run')
        run = Path(target) if target else None
        last = max([last] + [f.stat().st_mtime for f in evidence if cpipe.progress_file(f, run)])
    except (OSError, ValueError, TypeError):
        return None
    return next((m for m in (40, 20, 10) if now-last >= m*60), None)


def batch(args):
    key = None

    def context(stalled, workers):
        nonlocal key
        key = receipt(str(args.path.resolve()), stalled)
        lines = ([f"ASK unchanged: {len(stalled)}"] if stalled and key == args.seen
                 else [f"ASK {q}" for q in stalled])
        for lane, sid in workers.items():
            if minutes := slow_lane(args.path / lane, sid, time.time(), lines):
                lines.append(f"SLOW lane={lane} idle={minutes}m+")
            row = counters(sid)
            if row:
                calls, fresh, output, _ = row
                if calls >= 50 or fresh + output >= 100000:
                    lines.append(f"PRESSURE lane={lane} calls={calls} tokens={fresh + output}")
        return lines

    if args.at_once is not None and args.at_once < 1:
        raise ValueError("expected positive concurrency")
    text = cpipe.lanes(args.path, args.at_once, record=args.record, compact=True,
                       render_context=context, dispatch=args.dispatch)
    return f"seen {key}\n{text}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    file = commands.add_parser("read")
    file.add_argument("path", type=Path)
    file.add_argument("--lines", default="1:")
    file.add_argument("--seen")
    file.set_defaults(run=read)
    usage = commands.add_parser("meter")
    usage.add_argument("stage")
    usage.add_argument("--since")
    usage.add_argument("--calls", type=int, default=50)
    usage.add_argument("--tokens", type=int, default=100000)
    usage.set_defaults(run=meter)
    start = commands.add_parser("worker")
    start.add_argument("path", type=Path)
    start.add_argument("--seen")
    start.add_argument("--stage", default="entry")
    start.set_defaults(run=worker, since=None)
    lanes = commands.add_parser("batch")
    lanes.add_argument("path", type=Path)
    lanes.add_argument("--seen")
    lanes.add_argument("--record", action="store_true")
    lanes.add_argument("--dispatch", action="append", metavar="LANE",
                       help="with --record, acknowledge only this lane (repeat for more)")
    lanes.add_argument("--at-once", type=int)
    lanes.set_defaults(run=batch)
    args = parser.parse_args()
    try:
        print(args.run(args))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
