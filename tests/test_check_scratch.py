"""Exercise the public check wrapper, not just the storage helper."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

CHECK = Path(__file__).resolve().parents[1] / 'skills/run/bin/check.sh'


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux disposable checks')
@pytest.mark.parametrize('active', [True, False])
def test_watchdog_spares_command_but_stops_idle_worker(tmp_path, active):
    log = tmp_path / 'watchdog.log'
    env = dict(PATH=os.defpath, CPIPE_HEAVY_LOCK=str(tmp_path / 'lock'),
               CPIPE_HANG_SECONDS='1', CPIPE_SCRATCH_VAR='FIXTURE_SCRATCH')
    # Without a root scratch.py execs the command instead of supervising it.
    args = ['env', f'FIXTURE_SCRATCH={tmp_path}'] if active else []
    script = ('import signal, subprocess, time; '
              'status = subprocess.call(["sleep", "8"]); '
              'assert status == -signal.SIGTERM, status; time.sleep(3)')
    result = subprocess.run(['sh', str(CHECK), '-h', '14', str(log), *args,
                             sys.executable, '-c', script], cwd=tmp_path, env=env, timeout=21)
    assert result.returncode == 0, log.read_text()
    assert log.read_text().count('stopped hung process') == 1


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux disposable checks')
@pytest.mark.parametrize('code', [0, 7])
def test_check_uses_private_scratch_and_keeps_proof(tmp_path, code):
    parent = tmp_path / 'existing data'
    parent.mkdir(mode=0o700)
    sibling = parent / 'unowned'
    sibling.write_text('keep')
    log = tmp_path / 'logs/check.txt'
    observed = tmp_path / 'observed'
    cmd = ['sh', str(CHECK), '-h', '10', str(log), 'env', '-u', 'UNUSED',
           f'FIXTURE_SCRATCH={parent}', sys.executable, '-c',
           'import os, sys, pathlib; root = pathlib.Path(os.environ["FIXTURE_SCRATCH"]); '
           'pathlib.Path(sys.argv[1]).write_text(str(root)); (root / "fixture").touch(); '
           'print("fixture ran"); sys.exit(int(sys.argv[2]))', str(observed), str(code)]
    check = subprocess.run(cmd, cwd=tmp_path, timeout=20, env=dict(
        os.environ, CPIPE_SCRATCH_VAR='FIXTURE_SCRATCH', CPIPE_HEAVY_LOCK=str(tmp_path / 'lock')))
    assert check.returncode == code
    child = Path(observed.read_text())
    assert parent in child.parents and not child.exists()
    assert sibling.read_text() == 'keep'
    assert 'fixture ran' in log.read_text() and log.read_text().endswith(f'exit {code}\n')
