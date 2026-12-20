import sqlite3, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/run/bin"))
import cpipe_events as events


def test_wake_on_problem_not_every_heartbeat():
    q = sqlite3.connect(":memory:")
    events.init(q)

    def add(mid, kind):
        q.execute("insert into events values(?,?,?)", ("owner", mid, kind))

    add(1, "assistant")
    assert not events.due(q, "owner", 100)
    add(2, "problem")
    assert events.due(q, "owner", 101)
    events.sent(q, "owner", 101, 2)
    assert not events.due(q, "owner", 102)
    add(3, "problem")
    assert not events.due(q, "owner", 103)
    assert events.due(q, "owner", 117)
    events.sent(q, "owner", 117, 3)
    assert events.due(q, "owner", 301)
    events.ack(q, "owner", 3)
    assert not events.due(q, "owner", 302)
