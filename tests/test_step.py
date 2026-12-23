import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('status', [0, 7, 124, 127])
def test_role_launcher_preserves_exit_status(tmp_path, status):
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'now.md').write_text('## Instructions\n## Step\nBuild\n')
    (run / 'brief-build-1.md').write_text('Test brief')
    binary = tmp_path / 'hermes'
    binary.write_text(f'#!/bin/sh\necho session_id: fixture\nexit {status}\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}', HERMES_HOME=str(tmp_path))
    for key in ('HERMES_SESSION_ID', 'CPIPE_RUN', 'CPIPE_STEP'):
        env.pop(key, None)
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path),
                             'build', '1', '10', '10', 'hermes', 'chat'],
                            env=env, text=True, capture_output=True, timeout=20)
    assert f'exit {status}' in result.stdout
    assert 'session_id: fixture' in result.stdout
    assert result.returncode == status


def test_role_launcher_records_profile_and_session(tmp_path):
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'now.md').write_text('## Instructions\n## Step\nBuild\n')
    (run / 'brief-build-1.md').write_text('Test brief')
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho session_id: fixture\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}', HERMES_HOME=str(tmp_path))
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path),
                             'build', '1', '10', '10', 'hermes', '-p', 'builder', 'chat'],
                            env=env, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0
    log = (run / 'logs' / 'build-1.txt').read_text()
    assert 'cpipe_profile: builder' in log
    assert 'session_id: fixture' in log


@pytest.mark.parametrize('profile,args', [('default', []), ('builder', ['--resume', 'earlier'])])
def test_launcher_records_inherited_profile_and_resume(tmp_path, profile, args):
    run = tmp_path / 'run'; run.mkdir()
    (run / 'now.md').write_text('## Instructions\n## Step\nBuild\n')
    (run / 'brief-build-1.md').write_text('Test brief')
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho session_id: fixture\n'); binary.chmod(0o755)
    home = tmp_path / 'home' if profile == 'default' else tmp_path / 'home/profiles/builder'
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}', HERMES_HOME=str(home))
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path),
                             'build', '1', '10', '10', 'hermes', 'chat', *args],
                            env=env, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0
    assert f'cpipe_profile: {profile}' in result.stdout
    assert f'cpipe_resume: {"earlier" if args else "new"}' in result.stdout


@pytest.mark.parametrize('child,expected', [(0, 9), (7, 7)])
def test_diagnostics_do_not_hide_child_failure(tmp_path, child, expected):
    run = tmp_path / 'run'; run.mkdir()
    for name, script in [('hermes', f'#!/bin/sh\necho session_id: fixture\nexit {child}\n'),
                         ('python3', f'#!/bin/sh\n[ "$2" = preview ] && exec "{sys.executable}" "$@"\n[ "$2" = rounds ] && exit 9\nprintf "query\\n"\n')]:
        binary = tmp_path / name; binary.write_text(script); binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}')
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path),
                             'build', '1', '10', '10', 'hermes', 'chat'],
                            env=env, text=True, capture_output=True, timeout=20)
    assert result.returncode == expected
    assert f'exit {child}' in result.stdout


def test_wait_returns_once_every_step_log_has_its_exit_line(tmp_path):
    (tmp_path / 'logs').mkdir()
    done, late = tmp_path / 'logs/review-1.txt', tmp_path / 'logs/security-1.txt'
    done.write_text('the reply\nsession_id: a\nexit 0\n')
    late.write_text('working\n')
    gave_up = subprocess.run(['sh', str(ROOT / 'skills/run/bin/wait.sh'), str(tmp_path), '1', str(done), str(late)],
                             text=True, capture_output=True, timeout=20)
    assert gave_up.returncode == 3 and gave_up.stdout.strip() == f'still running: {late}'
    wait = subprocess.Popen(['sh', str(ROOT / 'skills/run/bin/wait.sh'), str(tmp_path), '60', str(done), str(late)],
                            text=True, stdout=subprocess.PIPE)
    with pytest.raises(subprocess.TimeoutExpired):
        wait.wait(timeout=2)  # security still runs
    late.write_text('working\nsession_id: b\nexit 2 (no query: see the line above)\n')
    out, _ = wait.communicate(timeout=20)
    assert 'the reply' in out and 'exit 2 (no query' in out and out.rstrip().splitlines()[-1].startswith('Rounds')


def test_wait_returns_on_a_background_checks_own_log(tmp_path):
    """Dec 21-22 lanes polled long suites with the process tool, which a 180-second terminal timeout cuts."""
    run = tmp_path / 'run'
    (run / 'logs').mkdir(parents=True)
    log = run / 'logs/verify-related.txt'
    check = subprocess.Popen(['sh', str(ROOT / 'skills/run/bin/check.sh'), '30', str(log), 'sh', '-c',
                              'sleep 2; echo 1 failing; exit 3'], stdout=subprocess.DEVNULL)
    waited = subprocess.run(['sh', str(ROOT / 'skills/run/bin/wait.sh'), str(run), '60', str(log)],
                            env=dict(os.environ, CPIPE_WAIT_GRACE='1'), text=True, capture_output=True, timeout=30)
    assert check.wait(timeout=10) == 3
    assert waited.returncode == 0 and '1 failing' in waited.stdout and 'exit 3' in waited.stdout


def test_a_profile_on_the_chats_model_gets_its_speed_and_role_criteria(tmp_path):
    run = tmp_path / 'run'; run.mkdir()
    (run / 'now.md').write_text('## Instructions\n## Step\nBuild\n')
    (run / 'brief-build-1.md').write_text('Test brief')
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho "tier=$HERMES_SERVICE_TIER args=$*"\necho session_id: fixture\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}', HERMES_HOME=str(tmp_path / 'home'))
    env.pop('HERMES_SERVICE_TIER', None)
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path), 'build', '1',
                             '10', '10', 'hermes', '-p', 'forge', 'chat', '-m', 'm1', '--provider', 'p1',
                             '--service-tier', 'priority'], env=env, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert 'tier=priority args=-p forge chat -m m1 --provider p1 -Q' in result.stdout
    assert 'Tests first' in (run / 'logs' / 'query-build-1.md').read_text()

def _run(tmp_path):
    run = tmp_path / 'run'; run.mkdir()
    (run / 'now.md').write_text('## Instructions\n## Step\nBuild\n')
    (run / 'brief-build-2.md').write_text('Test brief')
    return run


def _env(tmp_path, home):
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}', HERMES_HOME=str(home))
    for key in ('HERMES_SESSION_ID', 'CPIPE_RUN', 'CPIPE_STEP', 'HERMES_SERVICE_TIER'):
        env.pop(key, None)
    return env


def test_resume_last_takes_the_runs_newest_session_of_that_profile(tmp_path):
    run = _run(tmp_path)
    (run / 'logs').mkdir()
    (run / 'logs/build-1.txt').write_text('done\nsession_id: local-forge-long-id\ncpipe_profile: forge\nexit 0\n')
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho "args=$*"\necho session_id: local-forge-long-id\n'); binary.chmod(0o755)
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path), 'build', '2', '10',
                             '10', 'hermes', '-p', 'forge', 'chat', '--resume', 'last'],
                            env=_env(tmp_path, tmp_path / 'home'), text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert '--resume local-forge-long-id' in (run / 'logs/build-2.txt').read_text()
    assert 'cpipe_resume: local-forge-long-id' in result.stdout


def test_a_mistyped_resume_id_is_refused_before_a_round_and_wait_reports_it(tmp_path):
    import sqlite3
    run = _run(tmp_path)
    (run / 'logs').mkdir()
    (run / 'logs/build-1.txt').write_text('done\nsession_id: local-5feae6d506ae8ea16ad144c1\ncpipe_profile: forge\nexit 0\n')
    home = tmp_path / 'home'; (home / 'profiles/forge').mkdir(parents=True)
    db = sqlite3.connect(home / 'profiles/forge/state.db')
    db.execute('CREATE TABLE sessions (id TEXT, title TEXT)')
    db.execute("INSERT INTO sessions VALUES ('local-5feae6d506ae8ea16ad144c1', NULL)"); db.commit(); db.close()
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho should-not-run\n'); binary.chmod(0o755)
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tmp_path), 'build', '2', '10',
                             '10', 'hermes', '-p', 'forge', 'chat', '--resume', 'local-5feae6d506ae8ea1c1'],
                            env=_env(tmp_path, home), text=True, capture_output=True, timeout=20)
    assert result.returncode == 2
    assert 'did you mean local-5feae6d506ae8ea16ad144c1' in result.stderr
    assert not (run / 'logs/build-2.txt').exists() and not (run / 'logs/query-build-2.md').exists()
    waited = subprocess.run(['sh', str(ROOT / 'skills/run/bin/wait.sh'), str(run), '60', str(run / 'logs/build-2.txt')],
                            text=True, capture_output=True, timeout=20)
    assert waited.returncode == 4 and waited.stdout.startswith(f'not started: {run}/logs/build-2.txt: resume refused')


def test_wait_stops_on_a_step_no_one_launched(tmp_path):
    (tmp_path / 'logs').mkdir()
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/wait.sh'), str(tmp_path), '30',
                             str(tmp_path / 'logs/build-4.txt')], env=dict(os.environ, CPIPE_WAIT_GRACE='1'),
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 4 and 'no launch of it is recorded' in result.stdout


def test_zero_padded_round_is_rejected_before_launch(tmp_path):
    from test_facts import _reviewed_run
    tree, run = _reviewed_run(tmp_path, 0)
    (run / 'brief-review-01.md').write_text('Review storage')
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho session_id: fixture\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}', HERMES_HOME=str(tmp_path))
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tree),
                             'review', '01', '10', '10', 'hermes', 'chat'],
                            env=env, text=True, capture_output=True, timeout=20)
    assert result.returncode == 2 and 'leading zero' in result.stderr
    assert not (run / 'logs/query-review-01.md').exists()


@pytest.mark.parametrize('gap', ['', 'check storage'])
def test_identical_review_launches_are_serialized(tmp_path, gap):
    from test_facts import facts, _commit
    from test_facts import _reviewed_run
    tree, run = _reviewed_run(tmp_path, 0)
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho started >> "$HERMES_HOME/starts"\nsleep 1\necho session_id: fixture\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}',
               HERMES_HOME=str(tmp_path), CPIPE_REVIEW_GAP=gap)
    (tree / 'app.js').write_text('delta')
    jobs = []
    for n in ('1', '2'):
        (run / f'brief-review-{n}.md').write_text('Review storage')
        jobs.append(subprocess.Popen(['sh', str(ROOT / 'skills/run/bin/step.sh'), str(run), str(tree),
                                      'review', n, '10', '10', 'hermes', 'chat'], env=env,
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
    output = [job.communicate(timeout=20) for job in jobs]
    assert sorted(job.returncode for job in jobs) == [0, 3], output
    assert (tmp_path / 'starts').read_text().splitlines() == ['started']
    assert len(list((run / 'logs').glob('query-review-*.md'))) == 1
    _commit(tree, 'app.js', 'delta')
    assert bool(facts.unreviewed(run, tree)) == bool(gap)
    _commit(tree, 'app.js', 'not reviewed')
    assert facts.unreviewed(run, tree)


@pytest.mark.parametrize('extra', [[], ['--model', 'wrong', '--provider', 'other']])
def test_inherit_pins_orchestrator_across_lanes_and_checks_resume(tmp_path, extra):
    import sqlite3
    import json
    tools = ROOT / 'skills/run/bin'
    run = tmp_path / 'run'; run.mkdir()
    (run / 'now.md').write_text('## Instructions\n## Step\nBuild\n')
    (run / 'brief-build-1.md').write_text('Test brief')
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\necho "args=$*"\necho session_id: fixture\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}',
               HERMES_HOME=str(tmp_path), HERMES_SESSION_ID='parent')
    active = tmp_path / 'cpipe/active'; active.mkdir(parents=True)
    (active / 'parent.json').write_text(json.dumps({'inherit': 'parent', 'pending': 1}))
    db = sqlite3.connect(tmp_path / 'state.db')
    db.execute('CREATE TABLE sessions(id, profile_name, model, billing_provider, model_config, parent_session_id)')
    db.executemany('INSERT INTO sessions VALUES(?,?,?,?,?,?)', [
        ('parent', 'default', 'primary', 'old', '{"provider":"current"}', None),
        ('lane', 'default', 'different', 'other', '{"_delegate_from":"parent"}', 'parent')])
    db.commit()
    batch = tmp_path / 'batch'; batch.mkdir(); (batch / 'now.md').touch()
    cli = ['python3', str(tools / 'cpipe.py')]
    subprocess.run(cli + ['active', str(batch)], env=env, check=True)
    (tmp_path / 'config.yaml').write_text('delegation:\n  model: different\n')
    conflict = subprocess.run(cli + ['lanes', str(batch)], env=env, capture_output=True, text=True)
    assert conflict.returncode and 'delegation.model conflicts' in conflict.stderr
    env['HERMES_SESSION_ID'] = 'lane'
    subprocess.run(cli + ['active', str(run), '--inherit'], env=env, check=True)
    step = ['sh', str(tools / 'step.sh'), str(run), str(tmp_path), 'build', '1', '10', '10',
            'hermes', '-p', 'builder', 'chat'] + extra
    result = subprocess.run(step, env=env, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert 'args=-p builder chat -m primary --provider current -Q' in result.stdout
    store = tmp_path / 'profiles/builder'; store.mkdir(parents=True)
    role = sqlite3.connect(store / 'state.db')
    role.execute('CREATE TABLE sessions(id, model, billing_provider, model_config)')
    role.execute("INSERT INTO sessions VALUES('fixture','other','current',NULL)"); role.commit()
    verify = cli + ['inherit', str(run), 'builder', 'fixture']
    assert subprocess.run(verify, env=env).returncode != 0
    role.execute("UPDATE sessions SET model='primary'"); role.commit()
    subprocess.run(verify, env=env, check=True)
    role.close(); db.close()
