import subprocess
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / 'skills/run/bin'


def test_short_role_notification_uses_reply_not_raw_tail(tmp_path):
    log = tmp_path / 'review-1.txt'
    log.write_text('BLOCKED: unresolved\n' + '│ diff pane\n' * 80 + 'session_id: s1\nexit 1\n')
    out = subprocess.check_output(['sh', '-c', '. "$0"; preview "$1"', str(BIN / 'preview.sh'), str(log)])
    assert out == b'BLOCKED: unresolved\nsession_id: s1\nexit 1\n'
    assert 'diff pane' in log.read_text()
    log.write_text('⚠️ Approval required\nexit 1\n')
    assert 'Approval required' in subprocess.check_output(['python3', str(BIN / 'cpipe.py'), 'preview', str(log)], text=True)


def test_selective_reply_keeps_context_and_reports_missing(tmp_path):
    log = tmp_path / 'review-2.txt'
    log.write_text('│ REV.2 pane\nREVx2 unrelated\nbefore\nREV.2 finding\nafter\nother\nexit 0\n')
    cli = ['python3', str(BIN / 'cpipe.py'), 'reply', str(log), '--match']
    out = subprocess.check_output(cli + ['REV.2'], text=True)
    assert 'before' in out and 'REV.2 finding' in out and 'after' in out
    assert 'unrelated' not in out and 'pane' not in out and 'other' not in out
    assert subprocess.run(cli + ['missing']).returncode == 1
    assert subprocess.run(cli + [' ']).returncode == 2
    log.write_text('REV.2 ' + 'é' * 5000 + '\nexit 1\n')
    out = subprocess.check_output(cli + ['REV.2'])
    assert len(out) <= 4096 and 'truncated' in out.decode()
