import fcntl
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

import pytest


BIN = Path(__file__).resolve().parents[1] / 'skills/run/bin'


def _env(tmp_path):
    env = {**os.environ, 'CPIPE_HEAVY_LOCK': str(tmp_path / 'heavy.lock'), 'CPIPE_HANG_SECONDS': '0'}
    env.pop('CPIPE_HEAVY_HELD', None)
    env.pop('CPIPE_HEAVY_PARALLEL_HELD', None)
    env.pop('CPIPE_HEAVY_GROUP_OWNER', None)
    return env


def _check(tmp_path, name, mode, *command):
    return ['sh', str(BIN / 'check.sh'), mode, '8', str(tmp_path / f'{name}.log'), *command]


def _batch(tmp_path, modes):
    command = (sys.executable, '-c', 'import time; print(time.monotonic_ns(), flush=True); '
               'time.sleep(.55); print(time.monotonic_ns(), flush=True)')
    jobs = [subprocess.Popen(_check(tmp_path, i, mode, *command), env=_env(tmp_path),
                             stdout=subprocess.DEVNULL) for i, mode in enumerate(modes)]
    try:
        codes = [job.wait(timeout=10) for job in jobs]
        logs = [(tmp_path / f'{i}.log').read_text() for i in range(len(jobs))]
        assert codes == [0] * len(jobs), logs
    finally:
        for job in jobs:
            if job.poll() is None:
                job.terminate()
                job.wait(timeout=10)
    return [tuple(map(int, re.findall(r'^\d+$', log, re.M))) for log in logs], logs


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[1], b[1])


def test_parallel_checks_overlap_but_do_not_exceed_two_slots(tmp_path):
    spans, logs = _batch(tmp_path, ['--parallel-heavy'] * 5)
    peak = max(sum(start <= t < end for start, end in spans) for t, _ in spans)
    assert peak == 2
    assert all(re.search(r'^cpipe: heavy mode=parallel wait_s=\d+\.\d+ run_s=\d+\.\d+$', log, re.M)
               for log in logs)
    assert all(log.endswith('exit 0\n') for log in logs)


def test_exclusive_checks_do_not_overlap_parallel_or_each_other(tmp_path):
    modes = ['-h', '--parallel-heavy', '--parallel-heavy', '-h', '--parallel-heavy']
    spans, _ = _batch(tmp_path, modes)
    assert all(not _overlap(spans[i], spans[j]) for i, mode in enumerate(modes) if mode == '-h'
               for j in range(len(modes)) if j != i)


@pytest.mark.parametrize('mode', ['-h', '--parallel-heavy'])
def test_parallel_parent_rejects_nested_heavy_check_without_running_it(tmp_path, mode):
    inner = _check(tmp_path, 'inner', mode, 'sh', '-c', 'echo unsafe overlap')
    result = subprocess.run(_check(tmp_path, 'outer', '--parallel-heavy', *inner), env=_env(tmp_path),
                            timeout=10, stdout=subprocess.DEVNULL)
    log = (tmp_path / 'inner.log').read_text()
    assert result.returncode == 2
    assert 'cannot start a nested heavy check inside a parallel heavy check' in log
    assert 'unsafe overlap' not in log


def test_parallel_turn_does_not_export_legacy_bypass_marker(tmp_path):
    subprocess.run(_check(tmp_path, 'outer', '--parallel-heavy', 'sh', '-c',
                          'test -z "${CPIPE_HEAVY_HELD+x}"'), env=_env(tmp_path), timeout=10, check=True)


@pytest.mark.parametrize('mode', ['--parallel-heavy', '-h'])
def test_heavy_turn_waits_for_its_process_group_to_drain(tmp_path, mode):
    env = _env(tmp_path)
    done = tmp_path / 'done'
    started = tmp_path / 'started'
    script = '(: > "$1"; sleep 1; : > "$2") </dev/null >/dev/null 2>&1 &'
    cmd = _check(tmp_path, 'first', mode, 'sh', '-c', script, 'worker', str(started), str(done))
    with subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL) as worker:
        _wait_for(started.exists)
        subprocess.run(_check(tmp_path, 'exclusive', '-h', 'test', '-f', str(done)), env=env, timeout=10, check=True)
        assert worker.wait(timeout=10) == 0


@pytest.mark.parametrize('timeout_at', ['outer', 'inner'])
def test_exclusive_timeout_stops_nested_workers_before_releasing_turn(tmp_path, timeout_at):
    started, late = (tmp_path / name for name in ('started', 'late'))
    worker = ('import pathlib, signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); '
              'pathlib.Path(sys.argv[1]).touch(); time.sleep(7); pathlib.Path(sys.argv[2]).touch()')
    nested = ['perl', str(BIN / 'limit.pl'), '-h', '1' if timeout_at == 'inner' else '20',
              sys.executable, '-c', worker, str(started), str(late)]
    # A shell that would suppress a nested error must not suppress cancellation of the whole turn.
    outer = ['perl', str(BIN / 'limit.pl'), '-h', '1' if timeout_at == 'outer' else '20',
             'sh', '-c', '"$@" || true', 'runner', *nested]
    result = subprocess.run(outer, env=_env(tmp_path), timeout=10)
    assert result.returncode == 124 and started.exists()
    subprocess.run(_check(tmp_path, 'next', '-h', 'sleep', '2'), env=_env(tmp_path), timeout=10, check=True)
    assert not late.exists()


def _wait_for(predicate):
    end = time.monotonic() + 3
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.02)
    assert predicate()


def test_heavy_timeout_releases_turn_even_if_process_listing_fails(tmp_path):
    env = _env(tmp_path)
    perl = shutil.which('perl')
    assert perl is not None
    env['PATH'] = str(tmp_path)  # no ps
    result = subprocess.run([perl, str(BIN / 'limit.pl'), '-h', '1', sys.executable, '-c',
                             'import time; time.sleep(20)'], env=env, timeout=9)
    assert result.returncode == 124
    subprocess.run([perl, str(BIN / 'limit.pl'), '-h', '2', sys.executable, '-c', 'pass'],
                   env=env, timeout=5, check=True)


def test_signalling_a_nested_wrapper_cancels_the_exclusive_turn(tmp_path):
    pidfile, late = (tmp_path / name for name in ('wrapper.pid', 'late'))
    worker = ('import os, pathlib, signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); '
              'pathlib.Path(sys.argv[1]).write_text(str(os.getppid())); time.sleep(7); '
              'pathlib.Path(sys.argv[2]).touch()')
    wrapper = ['perl', str(BIN / 'limit.pl'), '-h', '20']
    command = [*wrapper, 'sh', '-c', '"$@" || true', 'runner', *wrapper,
               sys.executable, '-c', worker, str(pidfile), str(late)]
    with subprocess.Popen(command, env=_env(tmp_path)) as job:
        try:
            _wait_for(lambda: pidfile.exists() and pidfile.stat().st_size > 0)
            os.kill(int(pidfile.read_text()), signal.SIGTERM)
            assert job.wait(timeout=10) == 124
            assert not late.exists()
        finally:
            if job.poll() is None:
                job.terminate()


def test_waiting_new_exclusive_check_closes_admission_to_shared_checks(tmp_path):
    env = _env(tmp_path)
    lock = Path(env['CPIPE_HEAVY_LOCK'])
    admission = Path(f'{lock}.d') / 'admission'
    ran = tmp_path / 'exclusive-ran'

    def writer_has_gate():
        try:
            with admission.open() as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except FileNotFoundError:
            pass
        return False

    with lock.open('w') as holder:
        fcntl.flock(holder, fcntl.LOCK_SH)
        writer = subprocess.Popen(_check(tmp_path, 'writer', '-h', 'touch', str(ran)), env=env)
        reader = None
        try:
            _wait_for(writer_has_gate)
            reader = subprocess.Popen(_check(tmp_path, 'reader', '--parallel-heavy', 'test', '-f', str(ran)), env=env)
            with pytest.raises(subprocess.TimeoutExpired):
                reader.wait(timeout=.2)
        finally:
            fcntl.flock(holder, fcntl.LOCK_UN)
            assert writer.wait(timeout=10) == 0
            if reader:
                assert reader.wait(timeout=10) == 0


def test_legacy_exclusive_lock_blocks_a_shared_turn_without_spending_its_timeout(tmp_path):
    env = _env(tmp_path)
    lock = Path(env['CPIPE_HEAVY_LOCK'])
    cmd = ['perl', str(BIN / 'limit.pl'), '--parallel-heavy', '1', 'true']
    with lock.open('w') as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        worker = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                worker.wait(timeout=1.2)
        finally:
            fcntl.flock(holder, fcntl.LOCK_UN)
            _, stderr = worker.communicate(timeout=10)
    assert worker.returncode == 0
    wait = re.search(r'wait_s=([\d.]+)', stderr)
    assert wait and float(wait[1]) >= 1


@pytest.mark.parametrize('bad_path', ['directory', 'slot'])
def test_shared_turn_falls_back_to_exclusive_if_auxiliary_files_cannot_be_used(tmp_path, bad_path):
    lock = Path(_env(tmp_path)['CPIPE_HEAVY_LOCK'])
    target = tmp_path / 'not-the-queue'
    target.mkdir()
    queue = Path(f'{lock}.d')
    if bad_path == 'directory':
        queue.symlink_to(target)
    else:
        queue.mkdir(mode=0o700)
        (queue / 'slot-1').symlink_to(target)
    spans, logs = _batch(tmp_path, ['--parallel-heavy', '--parallel-heavy'])
    assert not _overlap(*spans)
    assert all('heavy mode=exclusive' in log for log in logs)
    assert not list(target.iterdir())


def test_hard_linked_slot_cannot_double_as_admission_lock(tmp_path):
    queue = tmp_path / 'heavy.lock.d'
    queue.mkdir(mode=0o700)
    admission = queue / 'admission'
    admission.touch(mode=0o600)
    os.link(admission, queue / 'slot-1')
    result = subprocess.run(['perl', str(BIN / 'limit.pl'), '--parallel-heavy', '2', 'true'],
                            env=_env(tmp_path), timeout=4, capture_output=True, text=True)
    assert result.returncode == 0 and 'heavy mode=exclusive' in result.stderr


def test_parallel_check_releases_turn_and_preserves_failed_exit_status(tmp_path):
    first = subprocess.run(_check(tmp_path, 'failed', '--parallel-heavy', 'sh', '-c', 'exit 17'),
                           env=_env(tmp_path), timeout=10, stdout=subprocess.DEVNULL)
    assert first.returncode == 17
    assert (tmp_path / 'failed.log').read_text().endswith('exit 17\n')
    subprocess.run(_check(tmp_path, 'next', '-h', 'true'), env=_env(tmp_path), timeout=10, check=True,
                   stdout=subprocess.DEVNULL)
