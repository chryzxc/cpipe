import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/run/bin'))
import cpipe
import cpipe_events as events
import lean


@pytest.fixture
def taken(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    lane, run = tmp_path / 'batch/1', tmp_path / 'run'
    lane.mkdir(parents=True)
    (run / 'results').mkdir(parents=True)
    now = time.time()
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.executescript('create table sessions(id,parent_session_id,started_at,ended_at,end_reason,last_activity_at,model_config);'
                         'create table messages(id integer primary key,session_id,role,content);')
        db.execute("insert into sessions values('chat',null,?,?,null,?,null)", (now-3600, now-700, now-700))
    for name, value in [('brief.md', '# 12 Feature'), ('session', 'chat'), ('run', str(run)), ('started', str(now-4000))]:
        (lane / name).write_text(value)
    return lane, run


def preview(lane, seen=None):
    return lean.batch(SimpleNamespace(path=lane.parent, seen=seen, record=False, at_once=None, dispatch=None))


def test_missing_evidence_asks_once_without_releasing_lane(taken):
    lane, run = taken
    (run / 'now.md').write_text('## Step\nQA')
    before = {p: p.read_bytes() for p in lane.iterdir()}
    text = preview(lane)
    assert 'taken=1' in text and 'ASK lane 1' in text and 'missing evidence' in text
    assert 'owner=chat' in text and 'ended' in text and 'explicit handback' in text
    assert text.endswith('WAIT') and 'RESUME' not in text
    again = preview(lane, text.split()[1])
    assert 'ASK unchanged: 1' in again and 'explicit handback' not in again
    with pytest.raises(ValueError, match='not eligible'):
        cpipe.lanes(lane.parent, dispatch=['1'])
    assert before == {p: p.read_bytes() for p in lane.iterdir()}


def test_only_work_receipts_reset_evidence_clock(taken):
    lane, run = taken
    with sqlite3.connect(run.parent / 'state.db') as db:
        db.execute('update sessions set ended_at=null, last_activity_at=?', (time.time(),))
    for name in ('report.md', 'watch.txt', 'now.md', 'results/noise.json', 'results/foo.head.json'):
        (run / name).write_text('{"incomplete":true}')
    (run / 'results/ci.json').write_text('{"checks":[{"status":"queued"}]}')
    track = run / 'track.json'
    track.write_text('[{"status":"pending"}]')
    assert 'missing evidence' in preview(lane)
    item = dict(status='implemented', evidence='commit abcd', evidence_at=time.time())
    track.write_text(json.dumps([item]))
    text = preview(lane)
    assert 'recent evidence' in text and 'track.json' in text and 'ASK' not in text
    old = time.time()-1500
    track.write_text(json.dumps([dict(item, evidence_at=old)]))
    assert 'stale evidence' in preview(lane) and 'owner=chat (active)' in preview(lane)
    result = run / 'results/foo.head.json'
    data = dict(kind='tests', passed=['case'], failed=[], errors=[], skipped=[], exit_code=0,
                attempt=int(old*1e9))
    result.write_text(json.dumps(data))
    assert 'stale evidence' in preview(lane)  # copied old result, new mtime
    result.write_text(json.dumps(dict(data, attempt=time.time_ns())))
    assert 'recent evidence' in preview(lane) and 'ASK' not in preview(lane)


@pytest.mark.parametrize('ended', [None, 1])
def test_review_only_once_per_receipt_and_honors_refusal(taken, ended):
    lane, run = taken
    signal = events.recovery_signal([lane.parent])
    assert ':TAKEN:1:' in signal and 'RESUME' not in signal
    db = sqlite3.connect(run.parent / 'state.db')
    db.execute("insert into sessions values('root',null,0,?,'ws_orphan_reap',0,null)", (ended,))
    q = sqlite3.connect(':memory:')
    events.init(q)
    calls = []

    def step(now, held=False):
        return events.cycle(db, q, 'root', 0, now, held, lambda _, plan: not calls.append(plan),
                            events.recovery_signal([lane.parent]))

    assert step(1, True) == 'held'
    assert step(2) == 'requested'
    (run / 'now.md').touch()
    assert step(400) == 'waiting'
    assert calls == [{0: 'taken-owner-review'}]
    track = run / 'track.json'
    item = dict(status='done', evidence='commit', evidence_at=time.time())
    track.write_text(json.dumps([item]))
    assert step(500) == 'quiet'
    track.write_text(json.dumps([dict(item, evidence_at=1)]))
    assert step(600) == 'requested'
    db.execute("insert into messages values(1,'root','tool','provider refused')")
    track.write_text(json.dumps([dict(item, evidence='new', evidence_at=2)]))
    assert step(700) == 'held' and len(calls) == 2
    assert (lane / 'session').read_text() == 'chat'


@pytest.mark.parametrize('where', ['batch', 'lane', 'run', 'refusal'])
def test_holds_do_not_escalate(taken, where):
    lane, run = taken
    if where == 'refusal':
        (run / 'logs').mkdir()
        (run / 'logs/query-review-1.md').write_text('review')
        (run / 'logs/review-1.txt').write_text('provider refused')
    else:
        ({'batch': lane.parent, 'lane': lane, 'run': run}[where] / 'hold.json').touch()
    text = preview(lane)
    assert 'held' in text and 'ASK' not in text and text.endswith('WAIT')
    assert not events.recovery_signal([lane.parent])


def test_unreadable_registered_owner_is_not_a_vacancy(taken):
    lane, run = taken
    (run / 'chats').write_text('chat\n')
    (run.parent / 'state.db').unlink()
    text = preview(lane)
    assert 'owner=chat (unknown)' in text and 'explicit handback' in text and text.endswith('WAIT')
    assert 'RESUME' not in events.recovery_signal([lane.parent])
    with pytest.raises(ValueError, match='not eligible'):
        cpipe.lanes(lane.parent, dispatch=['1'])


def test_gated_report_resolves_stale_owner(taken):
    from test_facts import lane_report
    lane, run = taken
    lane_report(run)
    assert preview(lane).endswith('reported=1\nDONE')
    assert not events.recovery_signal([lane.parent])


def test_receipt_not_arbitrary_log_or_poll(taken):
    lane, run = taken
    logs = run / 'logs'
    logs.mkdir()
    (logs / 'query-review-1.md').write_text('review')
    log = logs / 'review-1.txt'
    log.write_text('still going')
    (run / 'results/ci.json').write_text('{"checks":[{"status":"bogus"}]}')
    assert 'missing evidence' in preview(lane)
    log.write_text('APPROVE\nsession_id: reviewer\ncpipe_head: abc1234\nexit 0\n')
    text = preview(lane)
    assert 'recent evidence logs/review-1.txt' in text and 'ASK' not in text
    os.utime(log, (1, 1))
    assert 'stale evidence logs/review-1.txt' in preview(lane)


def test_legacy_checklist_evidence_needs_a_real_change(taken):
    lane, run = taken
    track = run / 'track.json'
    track.write_text(json.dumps([dict(id='1', status='done', evidence='commit')]))
    assert 'missing evidence' in preview(lane)
    cpipe.track(run, 'set', ['1', 'done', 'commit'])
    assert 'missing evidence' in preview(lane)
    cpipe.track(run, 'set', ['1', 'done', 'new commit'])
    assert 'recent evidence track.json' in preview(lane)


@pytest.mark.parametrize('rewrite', ['add', 'repeat', 'status'])
def test_checklist_rewrite_does_not_refresh_stale_evidence(taken, monkeypatch, rewrite):
    lane, run = taken
    ident = cpipe.track(run, 'add', ['qa', 'verify'])
    old = time.time() - 1500
    with monkeypatch.context() as clock:
        clock.setattr(cpipe.time, 'time', lambda: old)
        cpipe.track(run, 'set', [ident, 'implemented', 'commit'])
    first = events.recovery_signal([lane.parent])
    if rewrite == 'add':
        cpipe.track(run, 'add', ['qa', 'other'])
    else:
        status = 'done' if rewrite == 'status' else 'implemented'
        cpipe.track(run, 'set', [ident, status, 'commit'])
    assert 'stale evidence track.json' in preview(lane)
    assert cpipe._items(run)[0]['evidence_at'] == old
    assert first == events.recovery_signal([lane.parent])
    cpipe.track(run, 'set', [ident, 'done', 'new commit'])
    assert 'recent evidence track.json' in preview(lane)


def test_preview_age_changes_do_not_reask_or_consume_slots(taken, monkeypatch):
    lane, run = taken
    other = lane.parent / '2'
    other.mkdir()
    (other / 'brief.md').write_text('# 13 Other')
    (lane.parent / 'at-once').write_text('1')
    first = preview(lane)
    assert 'idle=' in first and first.endswith('WAIT')
    later = time.time() + 4000
    monkeypatch.setattr(cpipe.time, 'time', lambda: later)
    text = preview(lane, first.split()[1])
    assert 'ASK unchanged: 1' in text and 'START' not in text
    assert 'owner=chat' in text and 'missing evidence' in text
