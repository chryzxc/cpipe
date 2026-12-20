from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import re
import subprocess
import time

import pytest


BIN = Path(__file__).resolve().parents[1] / 'skills/run/bin'


def env(tmp_path, **extra):
    return dict(PATH=os.environ['PATH'], CPIPE_HEAVY_LOCK=str(tmp_path / 'lock'), **extra)


def check(log, mode, *command):
    return ['sh', str(BIN / 'check.sh'), mode, '1', str(log), *command]


@pytest.mark.parametrize('stage', ['slot', 'admission', 'primary'])
def test_wait_visible_and_bounded_before_command(tmp_path, stage):
    queue = tmp_path / 'lock.d'
    queue.mkdir(mode=0o700)
    paths = {'slot': [queue / 'slot-1', queue / 'slot-2'],
             'admission': [queue / 'admission'], 'primary': [tmp_path / 'lock']}
    log, marker = tmp_path / 'log', tmp_path / 'ran'
    with ExitStack() as locks:
        for path in paths[stage]:
            path.touch(mode=0o600)
            holder = locks.enter_context(path.open('r+'))
            fcntl.flock(holder, fcntl.LOCK_EX)
        job = subprocess.Popen(check(log, '--parallel-heavy', 'touch', str(marker)),
                               env=env(tmp_path, CPIPE_HEAVY_WAIT_SECONDS='1'))
        try:
            deadline = time.monotonic() + .8
            while time.monotonic() < deadline and not (log.exists() and log.stat().st_size):
                time.sleep(.01)
            assert f'state=waiting stage={stage}' in log.read_text()
            assert job.poll() is None
            assert job.wait(timeout=3) == 124
        finally:
            locks.close()
            job.wait(timeout=8)
    assert not marker.exists()
    assert 'state=queue_timeout' in log.read_text()
    assert log.read_text().endswith('run_s=0.000\nexit 124\n')

def test_fast_command_does_not_spend_runtime_on_watchdog_sleep(tmp_path):
    log = tmp_path / 'quick'
    result = subprocess.run(check(log, '-h', 'sh', '-c', 'exit 17'), env=env(tmp_path), timeout=9)
    assert result.returncode == 17
    assert 'state=running mode=exclusive' in log.read_text()
    runtime = re.search(r'run_s=([\d.]+)', log.read_text())
    assert runtime and float(runtime[1]) < .8


@pytest.mark.parametrize('condition', ['healthy', 'low', 'pressure', 'missing'])
def test_auto_only_overlaps_on_healthy_samples(tmp_path, condition):
    # Substitute a private proc tree in a disposable wrapper, not a runtime override.
    proc = tmp_path / 'proc'
    pressure = proc / 'pressure'
    pressure.mkdir(parents=True)
    available = 100 if condition == 'low' else 100000
    (proc / 'meminfo').write_text(f'MemAvailable: {available} kB\n')
    for resource in ('cpu', 'memory', 'io'):
        if resource == 'memory' and condition == 'missing':
            continue
        value = 90 if condition == 'pressure' and resource == 'io' else 0
        (pressure / resource).write_text(f'some avg10={value}.00 avg60=0.00 avg300=0.00 total=0\n')
    for name in ('check.sh', 'preview.sh', 'limit.pl'):
        (tmp_path / name).write_text((BIN / name).read_text().replace('/proc/', './proc/'))
    jobs = []
    logs = [tmp_path / f'{i}.log' for i in range(2)]
    for log in logs:
        cmd = check(log, '--auto-heavy', 'perl', '-MTime::HiRes=time,sleep', '-e',
                    'print time(), " "; sleep .35; print time(), "\\n"')
        cmd[1] = './check.sh'
        jobs.append(subprocess.Popen(cmd, cwd=tmp_path, env=env(tmp_path, CPIPE_HEAVY_MIN_AVAILABLE_MB='50')))
    assert [job.wait(timeout=5) for job in jobs] == [0, 0]
    spans = []
    for log in logs:
        mode = 'parallel' if condition == 'healthy' else 'exclusive'
        assert f'state=running mode={mode}' in log.read_text()
        span = next(line for line in log.read_text().splitlines() if line[:1].isdigit())
        spans.append(tuple(map(float, span.split())))
    assert (max(a for a, b in spans) < min(b for a, b in spans)) == (condition == 'healthy')


def test_auto_without_floor_waits_for_existing_reader(tmp_path):
    log, marker = tmp_path / 'log', tmp_path / 'ran'
    with (tmp_path / 'lock').open('w') as reader:
        fcntl.flock(reader, fcntl.LOCK_SH)
        result = subprocess.run(check(log, '--auto-heavy', 'touch', str(marker)),
                                env=env(tmp_path, CPIPE_HEAVY_WAIT_SECONDS='1'), timeout=4)
    assert result.returncode == 124
    assert 'state=queue_timeout stage=primary mode=exclusive' in log.read_text()
    assert not marker.exists()
    subprocess.run(check(log, '-h', 'true'), env=env(tmp_path), timeout=4, check=True)
