import json
import subprocess
from pathlib import Path

import pytest
from test_facts import facts, closed

BIN = Path(__file__).resolve().parents[1] / 'skills/run/bin'


def capture(run, side, cases, status=0):
    dest = run / 'results' / f'unit.{side}.json'
    facts.begin_results(dest, before_run=True)
    raw = run / 'raw.xml'
    raw.write_text('<testsuite>' + cases + '</testsuite>')
    log = run / 'check.log'
    log.write_text(f'exit {status}\n')
    facts.main(['cpipe', 'results', str(dest), 'junit', str(raw), '--log', str(log)])


OK = '<testcase name="example"/>'
FAIL = '<testcase name="example"><failure message="bad rounding"/></testcase>'


def test_empty_suite_and_process_disagreement_never_pass(tmp_path):
    closed(tmp_path)
    capture(tmp_path, 'base', OK)
    for cases, status in [('', 5), ('', 0), (OK, 124), (OK, 1)]:
        with pytest.raises(SystemExit):
            capture(tmp_path, 'head', cases, status)
        assert facts.gate(tmp_path).startswith('FIX:')


def test_same_name_requires_matching_diagnostic(tmp_path):
    closed(tmp_path)
    capture(tmp_path, 'base', FAIL, 1)
    capture(tmp_path, 'head', FAIL, 1)
    assert facts.gate(tmp_path).startswith('PASS:')
    for other in [FAIL.replace('bad rounding', 'missing field'), '<testcase name="example"><failure/></testcase>']:
        capture(tmp_path, 'head', other, 1)
        assert facts.gate(tmp_path).startswith('FIX:')


def test_older_group_and_alone_do_not_clear_new_primary(tmp_path):
    closed(tmp_path)
    capture(tmp_path, 'base', OK)
    capture(tmp_path, 'head', FAIL, 1)
    capture(tmp_path, 'head-alone', OK)
    capture(tmp_path, 'head-group', OK)
    assert facts.compare(tmp_path, 'unit')['flaky']
    capture(tmp_path, 'head', FAIL, 1)
    assert facts.compare(tmp_path, 'unit')['rerun-head']
    assert facts.gate(tmp_path).startswith('FIX:')


def test_preview_is_bounded_and_keeps_exit(tmp_path):
    log = tmp_path / 'single.log'
    p = subprocess.run(['sh', BIN/'check.sh', '10', log, 'python3', '-c', 'print("X" * 65536); raise SystemExit(7)'], capture_output=True)
    assert p.returncode == 7 and p.stdout.endswith(b'exit 7\n')
    assert len(p.stdout) <= 4096 and str(log).encode() in p.stdout and log.stat().st_size > 65536


def test_confirmed_no_ci_skips_sleep_only_for_empty_rollup(tmp_path):
    item = facts.track(tmp_path, 'add', ['ci', 'applicability'])
    facts.track(tmp_path, 'set', [item, 'skip', 'n/a: verified repository checks and branch requirements'])
    def read(*args, **kwargs):
        return subprocess.CompletedProcess([], 0, json.dumps(dict(url='pr', headRefOid='a'*40, baseRefOid='b'*40, statusCheckRollup=[])))
    waits = []
    code, note = facts.ci(tmp_path, '1', run=read, sleep=waits.append)
    assert code == 0 and 'no checks' in note and waits == []

def test_changed_dirty_source_cannot_supply_rerun(tmp_path, monkeypatch):
    tree = tmp_path / 'repo'
    tree.mkdir()
    def git(*args):
        subprocess.run(['git', '-C', tree, *args], check=True, capture_output=True)
    git('init', '-q')
    src = tree / 'input.txt'
    src.write_text('first')
    git('add', '.')
    git('-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
    monkeypatch.chdir(tree)
    closed(tmp_path)
    capture(tmp_path, 'base', OK)
    src.write_text('second')
    capture(tmp_path, 'head', FAIL, 1)
    src.write_text('third')  # same commit, different dirty source
    capture(tmp_path, 'head-alone', OK)
    assert facts.compare(tmp_path, 'unit')['rerun-head']

def test_truncated_role_reply_preserves_resume_identity_and_footer(tmp_path):
    log = tmp_path / 'review-7.txt'
    log.write_text('header\n' + 'A' * 6000 + '\nsession_id: abc-123\n' + 'B' * 6000 + '\ncpipe_profile: reviewer\ncpipe_resume: new\nexit 0\n')
    result = facts.preview(log)
    assert len(result) <= 4096 and b'session_id: abc-123' in result and result.endswith(b'cpipe_resume: new\nexit 0\n')
