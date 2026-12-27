import os
from pathlib import Path
import shutil
import subprocess
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'skills/run/bin'


def _env(tmp_path, **extra):
    # A private heavy lock, so a test never queues behind a real run's heavy job on this machine.
    return {**os.environ, 'CPIPE_HEAVY_LOCK': str(tmp_path / 'heavy.lock'), **extra}


def test_parent_already_established_the_worker_group(tmp_path):
    # Force the parent-first outcome and model Darwin refusing a second setpgrp.
    harness = """
        BEGIN {
            *CORE::GLOBAL::fork = sub () {
                my $pid = CORE::fork();
                POSIX::setpgid(0, 0) or die $! unless $pid;
                return $pid;
            };
            *CORE::GLOBAL::setpgrp = sub { die 'duplicate group setup' };
        }
        my $file = shift; do $file; die $@ || $!;
    """
    subprocess.run(['perl', '-e', harness, str(BIN / 'limit.pl'), '10', 'perl', '-e',
                    'exit(getpgrp() == $$ ? 0 : 1)'], env=_env(tmp_path), check=True, timeout=15)


def test_a_hung_process_inside_a_heavy_job_is_stopped_and_the_job_carries_on(tmp_path):
    script = tmp_path / 'runner.sh'
    script.write_text('sleep 1000 & wait; echo runner finished the rest\n')
    started = time.time()
    result = subprocess.run(['sh', str(BIN / 'check.sh'), '-h', '60', str(tmp_path / 'log.txt'), 'sh', str(script)],
                            capture_output=True, text=True, env=_env(tmp_path, CPIPE_HANG_SECONDS='3'), timeout=60)
    log = (tmp_path / 'log.txt').read_text()
    assert time.time() - started < 20
    assert 'stopped hung process' in log and 'sleep 1000' in log
    assert 'runner finished the rest' in log
    assert result.returncode == 0


def test_a_busy_process_is_never_taken_for_a_hung_one(tmp_path):
    result = subprocess.run(['perl', str(BIN / 'limit.pl'), '-h', '30', 'perl', '-e', '$t=time; 1 while time-$t<5'],
                            capture_output=True, text=True, env=_env(tmp_path, CPIPE_HANG_SECONDS='2'), timeout=60)
    assert result.returncode == 0
    assert 'stopped hung process' not in result.stderr


def test_a_heavy_job_that_ends_quickly_releases_its_turn_at_once(tmp_path):
    started = time.time()
    subprocess.run(['perl', str(BIN / 'limit.pl'), '-h', '30', 'true'], env=_env(tmp_path), timeout=60, check=True)
    assert time.time() - started < 5


@pytest.mark.skipif(not shutil.which('node'), reason='needs node')
def test_a_node_test_that_never_settles_fails_on_its_own_and_the_suite_report_is_complete(tmp_path):
    node = shutil.which('node')
    if '--test-timeout' not in subprocess.run([node, '--help'], capture_output=True, text=True).stdout:
        pytest.skip('this node has no --test-timeout')
    (tmp_path / 'hang.test.js').write_text(
        "const test = require('node:test');\n"
        "test('hangs', () => new Promise(() => { setInterval(() => {}, 1e6); }));\n")
    (tmp_path / 'good.test.js').write_text("require('node:test')('good', () => {});\n")
    report = tmp_path / 'report.xml'
    started = time.time()
    subprocess.run(['sh', str(BIN / 'check.sh'), '-h', '60', str(tmp_path / 'log.txt'), node, '--test',
                    '--test-reporter=junit', f'--test-reporter-destination={report}',
                    str(tmp_path / 'hang.test.js'), str(tmp_path / 'good.test.js')],
                   cwd=tmp_path, env=_env(tmp_path, CPIPE_TEST_TIMEOUT='2000'), timeout=60)
    xml = report.read_text()
    assert time.time() - started < 30
    assert 'name="good"' in xml
    assert 'timed out after 2000ms' in xml  # Node 20 fails the hung file (named by its path), 22+ the test itself
    assert 'hang.test.js' in xml or 'name="hangs"' in xml


def test_a_node_test_timeout_the_command_chose_is_kept(tmp_path):
    def fake(major):
        path = tmp_path / f'v{major}' / 'node'
        path.parent.mkdir()
        path.write_text(f'#!/bin/sh\n[ "$1" = -p ] && {{ echo {major}; exit 0; }}\necho "args: $*"\n')
        path.chmod(0o755)
        return str(path)

    def args(node, *rest):
        log = tmp_path / 'log.txt'
        subprocess.run(['sh', str(BIN / 'check.sh'), '5', str(log), node, '--test', *rest], env=_env(tmp_path), timeout=30)
        return log.read_text().splitlines()[0]

    v20, v24, v18 = fake(20), fake(24), fake(18)
    assert args(v20, 'x.js') == 'args: --test-timeout=300000 --test x.js'  # force-exit cuts Node 20's JUnit report
    assert args(v24, 'x.js') == 'args: --test-timeout=300000 --test-force-exit --test x.js'
    assert args(v24, '--test-timeout=9', 'x.js') == 'args: --test-force-exit --test --test-timeout=9 x.js'
    assert args(v18, 'x.js') == 'args: --test x.js'


def test_a_heavy_check_inside_a_heavy_check_runs_in_the_same_turn(tmp_path):
    # a checks.json command that itself goes through check.sh -h, wrapped again by the supervisor's check.sh -h
    inner = f"sh {BIN / 'check.sh'} -h 60 {tmp_path / 'inner.txt'} sh -c 'echo inner ran'"
    started = time.time()
    result = subprocess.run(['sh', str(BIN / 'check.sh'), '-h', '60', str(tmp_path / 'outer.txt'), 'sh', '-c', inner],
                            capture_output=True, text=True, env=_env(tmp_path, CPIPE_HANG_SECONDS='3'), timeout=60)
    assert result.returncode == 0, (tmp_path / 'outer.txt').read_text()
    assert time.time() - started < 10
    assert 'inner ran' in (tmp_path / 'inner.txt').read_text()
    assert 'stopped hung process' not in (tmp_path / 'outer.txt').read_text()


def test_a_separate_heavy_job_still_waits_for_the_turn(tmp_path):
    env = _env(tmp_path)
    first = subprocess.Popen(['perl', str(BIN / 'limit.pl'), '-h', '30', 'sleep', '3'], env=env)
    time.sleep(0.5)
    started = time.time()
    subprocess.run(['perl', str(BIN / 'limit.pl'), '-h', '30', 'true'], env=env, timeout=60, check=True)
    assert time.time() - started >= 2
    first.wait(10)
