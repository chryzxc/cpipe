import os
from pathlib import Path
import subprocess
import sys

import pytest


LIMIT = Path(__file__).resolve().parents[1] / 'skills/run/bin/limit.pl'
pytestmark = pytest.mark.skipif(sys.platform != 'linux', reason='Linux worktree admission')


@pytest.fixture
def env(tmp_path):
    # Redirect host readings and the legacy lock, never touch a live queue.
    proc = tmp_path / 'proc'
    (proc / 'pressure').mkdir(parents=True)
    (proc / 'meminfo').write_text('MemAvailable: 8388608 kB\n')
    for resource in ('memory', 'io', 'cpu'):
        (proc / 'pressure' / resource).write_text('some avg10=0.00 avg60=0.00\n')
    script = LIMIT.read_text().replace('/proc/', f'{proc}/').replace(
        '/tmp/cpipe-heavy.lock', str(tmp_path / 'legacy.lock'))
    (tmp_path / 'limit.pl').write_text(script)
    return dict(HOME=str(tmp_path), PATH=os.defpath, TMPDIR=str(tmp_path),
                CPIPE_HANG_SECONDS='0', CPIPE_HEAVY_WAIT_SECONDS='2', CPIPE_HEAVY_MIN_DISK_MB='1')


def command(env, *args, mode='-h'):
    return ['perl', env['HOME'] + '/limit.pl', mode, '10', *args]


def probe(env, cwd, **kwargs):
    cmd = command(env, 'sh', '-c', 'echo "$CPIPE_HEAVY_HELD"; exit 17', **kwargs)
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=6)


def test_legacy_primary_preserves_lock_identity(tmp_path, env):
    env['CPIPE_QUEUE_SCOPE'] = 'worktree'
    lock = Path(probe(env, tmp_path).stdout.strip())
    inode = lock.stat().st_ino
    lock.chmod(0o664)
    assert probe(env, tmp_path).returncode == 17
    assert lock.stat().st_ino == inode and lock.stat().st_mode & 0o777 == 0o600


def test_nested_heavy_rejects_different_worktree_before_launch(tmp_path, env):
    env['CPIPE_QUEUE_SCOPE'] = 'worktree'
    other = tmp_path / 'other'
    other.mkdir()
    marker = tmp_path / 'worker-started'
    inner = command(env, 'touch', marker)
    outer = command(env, 'sh', '-c', 'cd "$1" && shift && exec "$@"', 'sh', other, *inner)
    result = subprocess.run(outer, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=6)
    assert not marker.exists()
    assert result.returncode == 2 and 'different heavy lock' in result.stderr


def test_scope_precedence(tmp_path, env):
    legacy = str(tmp_path / 'legacy.lock')
    assert probe(env, tmp_path).stdout.strip() == legacy
    config = tmp_path / '.config/cpipe/queue-scope'
    config.parent.mkdir(parents=True)
    config.write_text('worktree\n')
    local = probe(env, tmp_path)
    assert 'scope=worktree' in local.stderr and local.returncode == 17
    assert local.stdout.strip() != legacy
    env['CPIPE_QUEUE_SCOPE'] = 'global'
    assert probe(env, tmp_path).stdout.strip() == legacy
    env.update(CPIPE_QUEUE_SCOPE='worktree', CPIPE_HEAVY_LOCK=str(tmp_path / 'explicit'))
    assert probe(env, tmp_path).stdout.strip() == env['CPIPE_HEAVY_LOCK']


def test_linked_trees_overlap_but_subdirs_queue_even_with_git_wrapper(tmp_path, env):
    main, linked = tmp_path / 'main', tmp_path / 'linked tree'
    for args in (['init', '-q', main], ['-C', main, '-c', 'user.name=Test', '-c',
                 'user.email=test@example.invalid', 'commit', '-qm', 'fixture', '--allow-empty'],
                 ['-C', main, 'worktree', 'add', '-q', '--detach', linked]):
        subprocess.run(['git', *args], check=True, env=env)
    sub = linked / 'sub'
    sub.mkdir()
    wrapper = tmp_path / 'git'
    wrapper.write_text('#!/bin/sh\necho /incorrect/root\n')
    wrapper.chmod(0o700)
    env.update(PATH=f"{tmp_path}:{os.defpath}", CPIPE_QUEUE_SCOPE='worktree',
               CPIPE_HEAVY_WAIT_SECONDS='1')
    hold = command(env, 'sh', '-c', 'echo ready; read release', mode='--parallel-heavy')
    with subprocess.Popen(hold, cwd=linked, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as owner:
        try:
            assert owner.stdout.readline() == 'ready\n'
            assert probe(env, main).returncode == 17
            blocked = probe(env, sub, mode='--parallel-heavy')
            assert blocked.returncode == 124 and 'stage=primary' in blocked.stderr
        finally:
            owner.communicate('release\n', timeout=5)
    assert owner.returncode == 0
    assert probe(env, sub).returncode == 17


@pytest.mark.parametrize('resource,value', [('memory', 5), ('cpu', 75), ('io', 20),
                                             ('meminfo', None), ('disk', None)])
def test_pressure_consumes_queue_budget_not_runtime(tmp_path, env, resource, value):
    env.update(CPIPE_QUEUE_SCOPE='worktree', CPIPE_HEAVY_WAIT_SECONDS='1')
    if resource == 'disk':
        env['CPIPE_HEAVY_MIN_DISK_MB'] = '999999999'
    elif resource == 'meminfo':
        (tmp_path / 'proc/meminfo').write_text('MemAvailable: 1024 kB\n')
        resource = 'memory'
    else:
        (tmp_path / 'proc/pressure' / resource).write_text(f'some avg10={value}.00 avg60=0\n')
    result = probe(env, tmp_path, mode='--auto-heavy')
    assert result.returncode == 124 and not result.stdout
    assert f'state=queue_timeout stage=pressure_{resource}' in result.stderr
    assert 'run_s=0.000' in result.stderr and 'state=running' not in result.stderr
    env['CPIPE_HEAVY_LOCK'] = str(tmp_path / 'explicit')
    assert probe(env, tmp_path).returncode == 17


def test_scratch_measurement_retries_before_launch(tmp_path, env):
    scratch = tmp_path / 'scratch volume'
    env.update(CPIPE_QUEUE_SCOPE='worktree', TMPDIR=str(scratch), CPIPE_HEAVY_MIN_DISK_MB='1')
    with subprocess.Popen(command(env, 'true'), env=env, cwd=tmp_path,
                          stderr=subprocess.PIPE, text=True) as job:
        for line in job.stderr:
            if 'state=waiting stage=pressure_disk' in line:
                scratch.mkdir()
                break
        assert job.wait(timeout=5) == 0 and scratch.is_dir()


def test_existing_primary_in_private_directory(tmp_path, env):
    env['CPIPE_QUEUE_SCOPE'] = 'worktree'
    lock = Path(probe(env, tmp_path).stdout.strip())
    lock.chmod(0o644)  # Primary files created by the older wrapper with umask 022.
    assert probe(env, tmp_path).returncode == 17
    lock.parent.chmod(0o755)
    refused = probe(env, tmp_path)
    assert not refused.stdout and 'unsafe worktree queue' in refused.stderr
