import os
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/run/bin/scratch.py'
REPORT = 'FIXTURE_SCRATCH'
GENERIC = 'CPIPE_DISPOSABLE_SCRATCH'
pytestmark = pytest.mark.skipif(sys.platform != 'linux', reason='Linux child subreaper')


def launch(root, code, *prefix, **settings):
    env = os.environ.copy()
    for key in (REPORT, GENERIC):
        env.pop(key, None)
    env['CPIPE_SCRATCH_VAR'] = REPORT
    env.update(settings)
    return subprocess.run([sys.executable, SCRIPT, *prefix, sys.executable, '-c',
                           'import os, sys, pathlib; Path = pathlib.Path\n' + code],
                          cwd=root, env=env, capture_output=True, text=True, timeout=8)


@pytest.mark.parametrize('status', [0, 23])
def test_private_report_data(tmp_path, status):
    (tmp_path / 'legacy').touch()
    result = launch(tmp_path, """
p = Path(os.environ['FIXTURE_SCRATCH'])
assert p.parent == Path.cwd() and p.stat().st_mode & 0o777 == 0o700
(p / 'db').mkdir()
(p / 'db/WiredTiger').touch()
(p / 'db/mongod.log').write_text('evidence')
print(p)
sys.exit(STATUS)
""".replace('STATUS', str(status)), 'env', '-u', 'UNUSED', f'{REPORT}={tmp_path}')
    assert result.returncode == status, result.stderr
    data = Path(result.stdout.strip()) / 'db'
    assert not (data / 'WiredTiger').exists()
    assert (data / 'mongod.log').read_text() == 'evidence'
    assert (tmp_path / 'legacy').exists()

@pytest.mark.parametrize('orphan', [False, True])
def test_mongo_descendant_lifetime(tmp_path, orphan):
    # A detached helper has no inherited pipes and is outside the job group.
    result = launch(tmp_path, """
import subprocess
p = Path(os.environ['FIXTURE_SCRATCH'])
(p / 'db').mkdir()
print(p)
subprocess.Popen([sys.executable, '-c', '''
import pathlib, time, sys
p = pathlib.Path(sys.argv[1])
time.sleep(0.15)
if (p / 'db').exists():
    (p / 'helper.log').touch()
if sys.argv[2] == 'True':
    for _ in range(100):
        if pathlib.Path('stop').exists(): break
        time.sleep(0.05)
''' , str(p), 'ORPHAN'], start_new_session=True,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
""".replace('ORPHAN', str(orphan)), **{REPORT: str(tmp_path)})
    (tmp_path / 'stop').touch()
    assert result.returncode == 0, result.stderr
    p = Path(result.stdout.strip())
    assert (p / 'helper.log').exists()
    assert (p / 'db').exists() == orphan
    if orphan:
        assert 'retained' in result.stderr

def test_generic_opt_in(tmp_path):
    root = tmp_path / 'new root'
    result = launch(tmp_path, """
p = Path(os.environ['CPIPE_DISPOSABLE_SCRATCH'])
assert str(p) == os.environ['TMPDIR']
(p / 'data').touch()
print(p)
""", 'env', f'{GENERIC}={root}')
    assert result.returncode == 0, result.stderr
    p = Path(result.stdout.strip())
    assert p.parent == root and root.is_dir() and not p.exists()


def test_unset_report_no_generic(tmp_path):
    result = launch(tmp_path, "print(os.environ['TMPDIR'])", 'env', '-u', REPORT,
                    **{REPORT: str(tmp_path), 'TMPDIR': str(tmp_path)})
    assert result.stdout.strip() == str(tmp_path)
    assert not list(tmp_path.iterdir())


def test_swapped_directory(tmp_path):
    result = launch(tmp_path, """
p = Path(os.environ['FIXTURE_SCRATCH'])
(p / 'owned').touch()
p.rename('moved')
p.symlink_to(Path.cwd())
sys.exit(11)
""", **{REPORT: str(tmp_path)})
    assert result.returncode == 11
    assert (tmp_path / 'moved/owned').exists()
    assert 'retained' in result.stderr


def test_symlink_root_refused(tmp_path):
    alias = tmp_path / 'alias'
    alias.symlink_to(tmp_path)
    result = launch(tmp_path, "Path('ran').touch()", **{REPORT: str(alias / 'data')})
    assert result.returncode == 125
    assert list(tmp_path.iterdir()) == [alias]


def test_links_and_logs(tmp_path):
    (tmp_path / 'legacy').touch()
    result = launch(tmp_path, """
p = Path(os.environ['FIXTURE_SCRATCH'])
(p / 'db').symlink_to(Path.cwd())
(p / 'mongod.log.1').touch()
(p / 'logs').mkdir()
(p / 'logs/output').touch()
print(p)
""", **{REPORT: str(tmp_path)})
    assert result.returncode == 0
    p = Path(result.stdout.strip())
    assert (tmp_path / 'legacy').exists()
    assert (p / 'mongod.log.1').exists() and (p / 'logs/output').exists()

@pytest.mark.parametrize('owned', [True, False])
def test_missing_command(tmp_path, owned):
    result = launch(tmp_path, 'pass', './missing', **{REPORT: str(tmp_path) if owned else ''})
    assert result.returncode == 127
    assert not list(tmp_path.iterdir())


def test_child_signal(tmp_path):
    result = launch(tmp_path, 'os.kill(os.getpid(), 15)', **{REPORT: str(tmp_path)})
    assert result.returncode == -15
    assert not list(tmp_path.iterdir())


def test_reject_unprotected_shared_root(tmp_path):
    tmp_path.chmod(0o777)
    result = launch(tmp_path, 'pass', **{REPORT: str(tmp_path)})
    assert result.returncode == 125

def test_refuse_mount_crossing(tmp_path, monkeypatch):
    import runpy
    mod = runpy.run_path(str(SCRIPT))
    db = tmp_path / 'db'
    db.mkdir()
    (db / 'unowned').touch()
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        monkeypatch.setitem(mod['prune'].__globals__, 'mount_id', lambda d: d == fd)
        with pytest.raises(OSError):
            mod['prune'](fd)
        assert (db / 'unowned').is_file()
    finally:
        os.close(fd)