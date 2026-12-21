"""Reach Christian's chat from a detached cpipe 5 supervisor, through Hermes' own Kanban notification path.

Runs under Hermes' Python (it imports hermes_cli), never the supervisor's, so the supervisor stays stdlib-only.

  python notify.py target                         print this chat's delivery target as JSON (run from the chat)
  python notify.py send <target.json> ask <title> <text-file>      ask Christian; prints the card id
  python notify.py send <target.json> report <title> <text-file>   final report; prints the card id
  python notify.py close <card>                   archive an answered ask card silently

Why a card per message: a card created ``blocked`` and unassigned is never dispatched (default_assignee only
claims *ready* rows). Classifying it (``block_task(kind="needs_input")``) emits a ``blocked`` event and
``complete_task`` a ``completed`` event; both are wake kinds. The subscription cursor lives in the Kanban DB, so a
wake raised while the gateway or desktop backend is down is delivered when it returns.
"""
import json
import os
import sys
from pathlib import Path

DB = os.environ.get("CPIPE_KANBAN_DB")  # tests point this at a scratch board


def _hermes_root():
    """Hermes' top-level modules (sqlite_support, ...) live beside hermes_cli in the source root, which is on the
    path only when Hermes starts from there; a detached supervisor starts this script from anywhere."""
    import importlib.util
    spec = importlib.util.find_spec("hermes_cli")
    if spec and spec.origin:
        root = str(Path(spec.origin).resolve().parent.parent)
        if root not in sys.path:
            sys.path.append(root)


_hermes_root()


def _conn():
    from hermes_cli.kanban_db_connect import connect
    return connect(Path(DB)) if DB else connect()


def target():
    """The chat that ran ``cpipe start``. A desktop chat's terminal inherits HERMES_SESSION_PLATFORM=local, which no
    notifier serves; desktop wakes go to the TUI poller as platform "tui" keyed by HERMES_SESSION_KEY, the same
    target the native kanban_create tool resolves inside the agent process."""
    env = os.environ.get
    platform, chat = env("HERMES_SESSION_PLATFORM", ""), env("HERMES_SESSION_CHAT_ID", "")
    key = env("HERMES_SESSION_KEY", "")
    profile = env("HERMES_SESSION_PROFILE", "") or "default"
    if platform in ("", "local", "tui", "desktop", "cli") and key:
        return {"platform": "tui", "session_key": key, "notifier_profile": profile}
    if not platform or not chat:
        raise SystemExit("notify: no chat to notify (run `cpipe start` from a Hermes chat)")
    out = {"platform": platform, "chat_id": chat, "notifier_profile": profile,
           "chat_type": env("HERMES_SESSION_CHAT_TYPE", "") or None,
           "thread_id": env("HERMES_SESSION_THREAD_ID", "") or None,
           "user_id": env("HERMES_SESSION_USER_ID", "") or None,
           "user_id_alt": env("HERMES_SESSION_USER_ID_ALT", "") or None}
    return {k: v for k, v in out.items() if v is not None}


def _sub_kwargs(t):
    if t["platform"] == "tui":
        key = t["session_key"]
        try:  # a compaction fork moves the chat to a new key; bind to the live continuation, as kanban_create does
            from tools.kanban_tools import _live_tui_session_key
            key = _live_tui_session_key(key, t.get("notifier_profile") or "default")
        except Exception:
            pass
        return dict(platform="tui", chat_id=key, notifier_profile=t.get("notifier_profile") or "default")
    kw = {k: t.get(k) for k in ("platform", "chat_id", "chat_type", "thread_id", "user_id", "user_id_alt",
                                 "notifier_profile")}
    kw["delivery_mode"] = "notify+wake"
    if t.get("chat_type"):
        kw["delivery_metadata"] = {"chat_type": t["chat_type"]}
    return kw


def send(target_file, kind, title, text_file):
    from hermes_cli import kanban_db as kb
    from hermes_cli import kanban_db_notify as kbn
    if kind not in ("ask", "report"):
        raise SystemExit("notify: kind is ask or report")
    t = json.loads(Path(target_file).read_text())
    text = Path(text_file).read_text().strip()
    c = _conn()
    card = kb.create_task(c, title=title[:200], body=text, assignee=None, initial_status="blocked",
                          created_by="cpipe-supervisor")
    sub = _sub_kwargs(t)
    if kind == "ask":
        sub["delivery_mode"] = "wake"  # the owning chat presents the form, not a duplicate text notification
    kbn.add_notify_sub(c, task_id=card, **sub)
    if kind == "ask":
        ok = kb.block_task(c, card, reason=text[:2000], kind="needs_input")
    else:
        ok = kb.complete_task(c, card, summary=text[:4000], result=text)
    if not ok:
        raise SystemExit(f"notify: card {card} did not take the {kind} transition")
    print(card)


def close(card):
    from hermes_cli import kanban_db as kb
    c = _conn()
    fn = getattr(kb, "archive_task", None)
    if fn is None:
        raise SystemExit("notify: this Hermes has no archive_task")
    fn(c, card)


def main(argv):
    if argv[:1] == ["target"]:
        print(json.dumps(target()))
    elif argv[:1] == ["send"] and len(argv) == 5:
        send(*argv[1:])
    elif argv[:1] == ["close"] and len(argv) == 2:
        close(argv[1])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
