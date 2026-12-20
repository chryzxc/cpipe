import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time


BIN = Path(__file__).resolve().parents[1] / 'skills/run/bin/lean.py'


def batch(home, *args):
    return subprocess.check_output([sys.executable, BIN, 'batch', home, '--at-once', '1', *args],
                                   env=dict(os.environ, HERMES_HOME=str(home)), text=True).splitlines()


def lane(home, n, started=True):
    path = home / str(n)
    path.mkdir()
    (path / 'brief.md').write_text(f'# Issue #{n}')
    if started:
        (path / 'started').write_text('1')
        run = home / f'run-{n}'
        run.mkdir()
        (path / 'run').write_text(str(run))
        return run


def test_delivery_evidence_beats_setup_but_not_a_prerequisite(tmp_path):
    lane(tmp_path, 1)
    run = lane(tmp_path, 2)
    (run / 'track.json').write_text(json.dumps([
        dict(id='build-1', step='build', text='feature', status='done', evidence='green')]))
    lane(tmp_path, 3, False)
    lane(tmp_path, 4, False)
    preview = batch(tmp_path)
    assert 'RESUME 2' in preview and 'ALTERNATIVES 1 3 4' in preview
    assert (tmp_path / '2/started').read_text() == '1'
    (tmp_path / '4/waits-on').write_text('3')
    preview = batch(tmp_path)
    assert 'START 3' in preview and 'ALTERNATIVES 2 1' in preview
    assert 'RESUME 2' in batch(tmp_path, '--record', '--dispatch', '2')
    assert 'WAIT' in batch(tmp_path)
    assert (tmp_path / '1/started').read_text() == '1'

def test_busy_owner_with_only_logs_or_pending_ci_needs_diagnosis_not_relaunch(tmp_path):
    run = lane(tmp_path, 1)
    lane(tmp_path, 2, False)
    now = time.time()
    (tmp_path / '1/session').write_text('worker')
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('create table sessions(id, started_at, ended_at, end_reason, last_activity_at, model_config)')
        db.execute('insert into sessions values(?,?,NULL,NULL,?,?)',
                   ('worker', now-1300, now, json.dumps({'_delegate_from': True})))
    (run / 'logs').mkdir()
    (run / 'logs/build.log').write_text('still trying')
    (run / 'track.json').write_text('[]')
    (run / 'results').mkdir()
    (run / 'results/unit.head.json').write_text('{}')
    (run / 'results/ci.json').write_text(json.dumps({'checks': [{'status': 'pending'}]}))
    status = batch(tmp_path)
    assert 'SLOW lane=1 idle=20m+' in status and 'WAIT' in status
    assert not (tmp_path / '2/started').exists()
    (run / 'results/unit.head.json').write_text(json.dumps({'passed': ['test_case']}))
    assert not any(line.startswith('SLOW') for line in batch(tmp_path))

def test_terminal_results_prioritize_recovery_not_a_stalled_hold(tmp_path):
    lane(tmp_path, 1)
    for n in (2, 3):
        run = lane(tmp_path, n)
        (run / 'results').mkdir()
        result = run / 'results/unit.head.json'
        result.write_text(json.dumps({'passed': ['case']}))
    (tmp_path / '3/stalls').write_text('1')
    (tmp_path / '3/started').write_text(str(time.time() - 2000))
    os.utime(result, (1, 1))
    preview = batch(tmp_path)
    assert 'RESUME 2' in preview and 'ALTERNATIVES 1' in preview
    assert any(line.startswith('ASK lane 3') for line in preview)
    assert 'RESUME 2' in batch(tmp_path, '--record')
    assert (tmp_path / '1/started').read_text() == '1'

def test_recovery_keeps_one_slot_through_continuation(tmp_path):
    lane(tmp_path, 1)
    run = lane(tmp_path, 2)
    (run / 'results').mkdir()
    (run / 'results/unit.head.json').write_text(json.dumps({'passed': ['case']}))
    (tmp_path / '2/session').write_text('previous')
    now = time.time()
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('create table sessions(id, started_at, ended_at, end_reason, last_activity_at, model_config)')
        db.execute('insert into sessions values(?,?,?,?,?,?)',
                   ('previous', now-3000, now-10, 'agent_close', now-10, json.dumps({'_delegate_from': True})))
    assert 'RESUME 2' in batch(tmp_path, '--record')
    assert (tmp_path / '2/last-session').read_text().strip() == 'previous'
    assert 'WAIT' in batch(tmp_path)
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('update sessions set ended_at=NULL, end_reason=NULL, last_activity_at=?', (time.time(),))
    status = batch(tmp_path)
    assert 'WAIT' in status and any('running=1' in line for line in status)
    assert (tmp_path / '1/started').read_text() == '1'
