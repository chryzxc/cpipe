"""End-to-end runs of the cpipe 5 supervisor with stand-in hermes, gh and notifier commands.

The real loop runs as a separate process (as launchd/systemd would run it); only the workers are fakes. The fake
builder commits real code in a real git worktree, the fake reviewers return verdicts from a scenario, and the full
suite writes a real JUnit report that cpipe.py compares with the base.
"""
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from importlib import import_module
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUP = ROOT / 'skills/run/bin/supervisor.py'

FAKE_HERMES = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys, time
from pathlib import Path
args = sys.argv[1:]
if args[:1] == ['kanban']:
    assert args == ['kanban', '--board', 'sample', 'show', 't_demo', '--json']
    print((Path(os.environ['FAKE_DIR']) / 'tracker.json').read_text())
    sys.exit(0)
brief = Path(args[args.index('--query-file') + 1]).read_text()
scen = Path(os.environ['FAKE_DIR'])
m = re.search(r'(/\S+/out/(build|review|security|plan|coordinate)-(\d+)\.json)', brief)
if not m:  # a resumed builder told only to finish names the next round's file
    sys.exit(3)
out, role, n = Path(m.group(1)), m.group(2), int(m.group(3))
with open(scen / 'calls.jsonl', 'a') as f:
    f.write(json.dumps({'role': role, 'n': n, 'resume': '--resume' in args, 'profile': args[args.index('-p') + 1],
                        'range': (re.search(r'frozen range `([^`]+)`', brief) or [None, None])[1]}) + '\n')
print('session_id: fake-%s-%s' % (role, 'warm' if role == 'build' else n), flush=True)
plan = json.loads((scen / 'scenario.json').read_text())
time.sleep(float(plan.get(role + '_sleep', 0)))
wt = os.getcwd()
def git(*a):
    return subprocess.run(['git', '-C', wt, '-c', 'user.name=f', '-c', 'user.email=f@f', *a], check=True,
                          capture_output=True, text=True).stdout.strip()
if role == 'coordinate':
    decisions = plan.get('coordinate', [{'status': 'ask', 'diagnosis': 'fake coordinator'}])
    d = dict(decisions[min(n, len(decisions)) - 1])
    if d.get('fix_cmd'):  # the coordinator repairs the run's check setup
        c = Path(os.environ['CPIPE_RUN']) / 'checks.json'
        cj = json.loads(c.read_text()); cj['full']['cmd'] = d.pop('fix_cmd'); c.write_text(json.dumps(cj))
    out.write_text(json.dumps(d))
    sys.exit(0)
if role == 'build':
    if n == 1 and plan.get('obstacle'):
        out.write_text(json.dumps(plan['obstacle']))
        sys.exit(0)
    if n <= plan.get('repeat_red', 0):
        out.write_text(json.dumps({'status': 'red', 'summary': 'same unresolved setup error'}))
        sys.exit(0)
    checks = Path(re.search(r'If `(\S+checks\.json)` does not exist', brief).group(1)) if 'does not exist' in brief \
        else Path(os.environ['CPIPE_RUN']) / 'checks.json'
    if not checks.exists():
        checks.write_text(json.dumps({'quick': ['test -f server/app.js'], 'full': {
            'cmd': plan.get('full_cmd', 'sh ./suite.sh'), 'cwd': '.', 'report': 'report.xml', 'format': 'junit', 'timeout': 60},
            **plan.get('checks_extra', {})}))
    touch = plan.get('touch', {}).get(str(n))
    if touch:
        Path(wt, touch).parent.mkdir(parents=True, exist_ok=True)
        Path(wt, touch).write_text('round %d\n' % n)
    if plan.get('change_lock') and n == 1:  # the change edits a lockfile, so the base cannot borrow its deps
        Path(wt, 'deps.lock').write_text('head\n')
    Path(os.environ['CPIPE_RUN'], 'out', 'pr-title.txt').write_text('fix: the thing\n')
    Path(os.environ['CPIPE_RUN'], 'out', 'pr.md').write_text('Fixes the thing.\n')
    os.makedirs(Path(wt, 'server'), exist_ok=True)
    with open(Path(wt, 'server', 'app.js'), 'a') as f:
        f.write('round %d\n' % n)
    git('add', '-A')
    git('commit', '-q', '-m', 'fix: round %d' % n)
    red = n in plan.get('red_commits', [])
    out.write_text(json.dumps({'status': 'red' if red else 'green', 'head': git('rev-parse', 'HEAD'),
                               'summary': plan.get('red_summary', 'round %d' % n) if red else 'round %d' % n,
                               'security': plan.get('security_flag', False)}))
else:
    verdicts = plan.get(role, ['approve'])
    v = verdicts[min(n, len(verdicts)) - 1]
    head = re.search(r'"head": "([0-9a-f]{40})"', brief).group(1)
    out.write_text(json.dumps({'status': v, 'head': head, 'summary': v,
                               'findings': [] if v == 'approve' else [{'id': 'REV-%03d' % n, 'file': 'server/app.js',
                                                                       'line': 1, 'severity': 'major',
                                                                       'text': 'regression'}]}))
'''

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
d = Path(os.environ['FAKE_DIR'])
with open(d / 'gh.jsonl', 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\n')
a = sys.argv[1:]
if a[:2] == ['pr', 'create']:
    print('https://github.com/o/r/pull/7')
elif a[:2] in (['pr', 'close'], ['pr', 'reopen'], ['pr', 'merge']):
    (d / 'pr-state').write_text({'close': 'CLOSED', 'reopen': 'OPEN', 'merge': 'MERGED'}[a[1]])
elif a[:2] == ['api', 'repos/o/r/pulls/7']:
    import subprocess
    head = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
    print(json.dumps({'head':{'sha':head}, 'base':{'sha':'b'*40},'changed_files':0}))
elif a[:2] == ['run','list']:
    print(json.dumps([dict(databaseId=2,headSha='b'*40,event='push',conclusion='success')]))
elif a[:2] == ['run','view']:
    import subprocess
    head = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
    print('lint\tpytest\t2026-01-01T00:00:00Z FAILED tests/x.py::test_new' if '--log-failed' in a else
          json.dumps(dict(headSha=head,workflowName='CI',event='pull_request', jobs=[dict(name='lint',
                     conclusion='failure',steps=[dict(name='pytest',conclusion='failure')])])))
elif a[:2] == ['pr', 'view'] and 'statusCheckRollup' in a[a.index('--json') + 1]:
    # hosted CI: the scenario's checks (none by default) on the worktree's head
    import subprocess
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    with open(d / 'ci-reads.jsonl', 'a') as f:
        f.write(json.dumps({'head': head, 'built': (d / 'calls.jsonl').read_text().count('"build"')}) + '\n')
    checks = json.loads((d / 'checks.json').read_text()) if (d / 'checks.json').exists() else []
    if isinstance(checks, dict):  # {"<n builds>": [...]}: what CI shows after the nth build round
        checks = checks.get(str((d / 'calls.jsonl').read_text().count('"build"')), checks.get('*', []))
    print(json.dumps({'url': 'https://github.com/o/r/pull/7', 'headRefOid': head, 'baseRefName': 'main',
                      'mergeable': 'MERGEABLE', 'mergeStateStatus': 'CLEAN', 'statusCheckRollup': checks, 'files': []}))
elif a[:2] == ['pr', 'view']:
    state = (d / 'pr-state').read_text() if (d / 'pr-state').exists() else 'OPEN'
    print(json.dumps({'state': state, 'mergeCommit': {'oid': 'abc1234567890'}, 'headRefOid': 'x'}))
elif a[:2] == ['repo', 'view']:
    print(json.dumps({'squashMergeAllowed': True}))
'''

FAKE_NOTIFY = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
d = Path(os.environ['FAKE_DIR'])
a = sys.argv[1:]
if a[0] == 'target':
    print('{}')
elif a[0] == 'send':
    state = json.loads((Path(a[1]).parent / 'run.json').read_text())
    with open(d / 'attempts.jsonl', 'a') as f:
        f.write(json.dumps({'id': os.getenv('CPIPE_NOTIFY_ID'),
                            'attempts': state.get('notification', {}).get('attempts')}) + '\n')
    if (d / 'fail').exists():
        sys.exit('offline')
    with open(d / 'notify.jsonl', 'a') as f:
        f.write(json.dumps({'kind': a[2], 'title': a[3], 'text': Path(a[4]).read_text()}) + '\n')
    print('card-%s' % a[2])
'''


def _git(cwd, *args):
    return subprocess.run(['git', '-C', str(cwd), '-c', 'user.name=t', '-c', 'user.email=t@t', *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    fake = tmp_path / 'fake'
    fake.mkdir()
    for name, body in (('hermes', FAKE_HERMES), ('gh', FAKE_GH), ('notify', FAKE_NOTIFY)):
        (fake / name).write_text(body)
        (fake / name).chmod(0o755)
    remote = tmp_path / 'remote.git'
    _git(tmp_path, 'init', '-q', '--bare', str(remote))
    wt = tmp_path / 'wt'
    wt.mkdir()
    _git(wt, 'init', '-q', '-b', 'main')
    (wt / 'suite.sh').write_text(
        'n=$(grep -c round server/app.js 2>/dev/null || echo 0)\n'
        'printf \'<testsuite><testcase classname="s" name="base"/>%s</testsuite>\' '
        '"$( [ "$(cat broken 2>/dev/null)" = yes ] && echo \'<testcase classname="s" name="new"><failure/></testcase>\')" '
        '> report.xml\n'
        '! grep -q failure report.xml\n')  # like a real runner: a failing test exits nonzero
    (wt / '.gitignore').write_text('report.xml\nbroken\n')
    _git(wt, 'add', '-A')
    _git(wt, 'commit', '-q', '-m', 'base')
    _git(wt, 'remote', 'add', 'origin', str(remote))
    _git(wt, 'push', '-q', 'origin', 'main')
    _git(wt, 'fetch', '-q', 'origin')
    _git(wt, 'checkout', '-q', '-b', 'fix/thing')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('HERMES_', 'CPIPE_'))}
    env.update(FAKE_DIR=str(fake), CPIPE_TICK='0.2', CPIPE_CI_EVERY='0.2', CPIPE_CI_GRACE='0', CPIPE_HOME=str(tmp_path / 'cpipe'),
               CPIPE_CACHE=str(tmp_path / 'cache'), CPIPE_HEAVY_LOCK=str(tmp_path / 'heavy.lock'),
               CPIPE_HERMES_CMD=str(fake / 'hermes'),
               CPIPE_GH_CMD=str(fake / 'gh'), CPIPE_NOTIFY_CMD=f'{sys.executable} {fake / "notify"}',
               HERMES_SESSION_KEY='chat-key', PATH=f'{fake}{os.pathsep}{os.environ["PATH"]}')
    return tmp_path, fake, wt, env


def _start(world, scenario=None, *flags, run_name='run', branch='fix/thing'):
    tmp, fake, wt, env = world
    (fake / 'scenario.json').write_text(json.dumps(scenario or {}))
    run = tmp / run_name
    task = tmp / 'task.md'
    task.write_text('Fix the thing\n')
    subprocess.run([sys.executable, str(SUP), 'start', str(run), '--worktree', str(wt), '--base', 'origin/main',
                    '--branch', branch, '--repo', 'o/r', '--task', str(task), '--no-detach', *flags],
                   env=env, check=True, capture_output=True, text=True)
    return run


def _loop(world, run, pressure=None):
    cmd = [sys.executable, str(SUP)]
    if pressure is not None:
        cmd = [sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv.pop(1)); import supervisor as s; '
               f's._facts()._memory_pressure = lambda: {pressure!r}; sys.exit(s.main(sys.argv[1:]))', str(SUP.parent)]
    return subprocess.Popen([*cmd, 'run', str(run)], env=world[3],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _state(run):
    return json.loads((run / 'run.json').read_text())


def _wait(pred, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.2)
    return False


def _lines(path):
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


def _finish(world, run, timeout=60, *, pressure=None):
    p = _loop(world, run, pressure)
    try:
        assert _wait(lambda: _state(run)['state'] == 'closed', timeout), json.dumps(_state(run), indent=1)[-3000:]
        assert p.wait(10) == 0
    finally:
        p.kill()


def test_tracked_delivery_uses_normal_gates_and_one_binding(world):
    fake = world[1]
    (fake / 'tracker.json').write_text(json.dumps({'task': {'id': 't_demo', 'status': 'blocked'}, 'runs': []}))
    run = _start(world, {}, '--tracker', 'sample', 't_demo')
    _finish(world, run)
    r = _state(run)
    assert r['review_ok'] == r['quick_ok'] == r['full_ok'] == _git(world[2], 'rev-parse', 'HEAD')
    assert all('sample/t_demo' in f.read_text() for f in (run / 'briefs').glob('*.md'))
    assert 'sample/t_demo' not in r['task']
    report, = _lines(fake / 'notify.jsonl')
    assert 'kanban.md' in report['text'] and 'sample/t_demo' in report['text']


def test_tracked_delivery_stops_on_claim_change(world):
    fake = world[1]
    tracker = fake / 'tracker.json'
    def claim(n):
        tracker.write_text(json.dumps({'task': {'id': 't_demo', 'status': 'running'},
                                       'runs': [{'id': n, 'ended_at': None}]}))
    claim(7)
    run = _start(world, {}, '--tracker', 'sample', 't_demo', '--claim', '7', str(int(time.time()) + 86400))
    claim(8)
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'needs_input', 10)
        assert not (fake / 'calls.jsonl').exists()
        assert 'tracking' in _state(run)['question']
    finally:
        p.terminate()
        p.wait(10)


def test_a_run_builds_reviews_checks_and_reports_without_publishing(world):
    run = _start(world)
    _finish(world, run)
    r = _state(run)
    tmp, fake, wt, env = world
    head = _git(wt, 'rev-parse', 'HEAD')
    assert r['review_ok'] == r['quick_ok'] == r['full_ok'] == head
    assert r['full_result']['new'] == 0
    assert not (fake / 'gh.jsonl').exists() and not r.get('pushed')  # nothing asked: nothing published
    report = _lines(fake / 'notify.jsonl')
    assert [n['kind'] for n in report] == ['report']
    assert 'Local gates on that head: quick ok, review ok, full ok' in report[0]['text']
    assert 'Hosted CI (checked after local work, not part of it): not-pushed' in report[0]['text']
    assert 'not pushed' in report[0]['text']
    calls = _lines(fake / 'calls.jsonl')
    assert [c['role'] for c in calls] == ['build', 'review']
    assert calls[1]['range'] == f"{r['base_sha']}..{head}"
    assert 'heavy mode=exclusive' in (run / 'logs' / 'full-base.check.txt').read_text()


def test_supervised_base_and_head_full_checks_can_opt_into_parallel_slots(world):
    checks = world[0] / 'opt-in.json'
    checks.write_text(json.dumps({'quick': ['test -f server/app.js'], 'full': {
        'cmd': 'sh ./suite.sh', 'report': 'report.xml', 'format': 'junit', 'parallel_heavy': True}}))
    run = _start(world, None, '--checks', str(checks))
    _finish(world, run)
    head = _state(run)['full_ok']
    for name in ('full-base.check.txt', f'full-head-{head[:10]}.check.txt'):
        log = (run / 'logs' / name).read_text()
        assert 'heavy mode=parallel' in log
        assert log.endswith('exit 0\n')


def test_concurrent_baselines_with_the_same_cache_key_share_only_the_base(world):
    tmp, fake, wt, env = world
    second = tmp / 'wt2'
    _git(wt, 'worktree', 'add', '-qb', 'fix/other', str(second), 'origin/main')
    checks = tmp / 'opt-in.json'
    # Hold the first cache miss open while a second supervisor starts.
    sync = ('if ! grep -qs round server/app.js; then touch "$FAKE_DIR/base-$(basename "$PWD")"; '
            'sleep 1; fi; sh ./suite.sh')
    checks.write_text(json.dumps({'quick': ['test -f server/app.js'], 'full': {
        'cmd': sync, 'report': 'report.xml', 'format': 'junit', 'parallel_heavy': True}}))
    a = _start(world, None, '--checks', str(checks))
    other = (tmp, fake, second, env)
    b = _start(other, None, '--checks', str(checks), run_name='run2', branch='fix/other')
    procs = [_loop(w, r) for w, r in ((world, a), (other, b))]
    try:
        assert all(p.wait(30) == 0 for p in procs)
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
                p.wait(10)
    assert len(list(fake.glob('base-*'))) == 1
    assert all(_state(run)['full_ok'] for run in (a, b))
    baselines = [_state(run)['baseline'] for run in (a, b)]
    assert baselines[0]['key'] == baselines[1]['key']
    assert sorted(b['state'] for b in baselines) == ['cached', 'done'], baselines
    cache_file = tmp / 'cache' / 'baselines' / f"{baselines[0]['key']}.json"
    assert json.loads(cache_file.read_text())['kind'] == 'tests'


def test_review_findings_resume_the_warm_builder_and_get_a_delta_review(world):
    run = _start(world, {'review': ['changes', 'approve']})
    _finish(world, run)
    calls = _lines(world[1] / 'calls.jsonl')
    assert [c['role'] for c in calls] == ['build', 'review', 'build', 'review']
    assert calls[2]['resume'] and not calls[0]['resume']  # the same builder session, resumed
    first, second = calls[1]['range'].split('..'), calls[3]['range'].split('..')
    assert second[0] == first[1]  # delta: from the head the first review saw
    r = _state(run)
    assert r['review_ok'] == _git(world[2], 'rev-parse', 'HEAD') == second[1]
    brief = (run / 'briefs' / 'build-2.md').read_text()
    assert 'synthetic data' in brief and 'Never retry' in brief
    assert 'REV-001' in brief and 'regression' in brief


def test_every_commit_is_reviewed_before_the_report(world):
    """The Linux miss: a commit after the last review reached the PR. Here a head the reviewer did not approve
    never reaches ready, whatever made the commit."""
    run = _start(world, {'review': ['approve'], 'build_sleep': 0})
    tmp, fake, wt, env = world
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run).get('green'))
        (wt / 'server' / 'late.js').write_text('late\n')  # a commit nobody asked the reviewer about
        _git(wt, 'add', '-A')
        _git(wt, 'commit', '-q', '-m', 'fix: late')
        assert _wait(lambda: _state(run)['state'] == 'closed')
    finally:
        p.kill()
    r = _state(run)
    head = _git(wt, 'rev-parse', 'HEAD')
    assert r['review_ok'] == head  # the late commit was reviewed (or the builder's next one on top of it)
    reviewed = [c['range'].split('..')[1] for c in _lines(fake / 'calls.jsonl') if c['role'] == 'review']
    assert reviewed[-1] == head


def test_a_note_after_the_report_reopens_the_run_and_reviews_the_follow_up(world):
    """The #6101 miss: after the run reported, Christian asked for another fix; it was committed and the PR shipped
    without a review, and a review he asked for later found regressions. A note to a closed run reopens it: the
    builder does the work and the reviewer sees exactly the new commits before the run reports again."""
    run = _start(world, {'review': ['approve', 'approve']})
    tmp, fake, wt, env = world
    _finish(world, run)
    first = _git(wt, 'rev-parse', 'HEAD')
    assert _state(run)['review_ok'] == first
    out = subprocess.run([sys.executable, str(SUP), 'ctl', str(run), 'note', 'also fix the export'], env=env,
                         capture_output=True, text=True, timeout=60).stdout
    assert 'queued: note' in out and 'restarted' not in out  # a --no-detach run never starts a service
    p = _loop(world, run)  # as the service ctl restarts would
    try:
        assert _wait(lambda: _state(run)['state'] == 'closed' and _state(run)['rounds']['build'] == 2)
        assert p.wait(10) == 0
    finally:
        p.kill()
    done = [json.loads(f.read_text()) for f in (run / 'ctl' / 'done').glob('*.json')]
    assert 'reopened' in done[0]['outcome']
    head = _git(wt, 'rev-parse', 'HEAD')
    assert head != first and _state(run)['review_ok'] == head
    reviews = [c['range'] for c in _lines(fake / 'calls.jsonl') if c['role'] == 'review']
    assert reviews[-1] == f'{first}..{head}'  # a delta of the follow-up, not the whole PR again
    n = _state(run)['rounds']['build']
    assert 'Christian: also fix the export' in (run / 'briefs' / f'build-{n}.md').read_text()
    assert len([x for x in _lines(fake / 'notify.jsonl') if x['kind'] == 'report']) == 2


def test_a_new_full_suite_failure_goes_back_to_the_builder(world):
    tmp, fake, wt, env = world
    (wt / 'broken').write_text('yes')  # untracked: the head fails a test the base passes
    run = _start(world)
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run).get('full_fails') == 1)
        (wt / 'broken').unlink()
        assert _wait(lambda: _state(run)['state'] == 'closed')
    finally:
        p.kill()
    brief = (run / 'briefs' / 'build-2.md').read_text()
    assert 'synthetic data' in brief and 'Never retry' in brief
    assert 's.new' in brief or 'new' in brief and 'do not fail on the base' in brief
    assert _state(run)['full_result']['new'] == 0


def test_a_killed_supervisor_resumes_without_relaunching_its_worker(world):
    run = _start(world, {'build_sleep': 3})
    p = _loop(world, run)
    assert _wait(lambda: 'build' in _state(run).get('procs', {}))
    builder = _state(run)['procs']['build']['pid']
    p.send_signal(signal.SIGKILL)
    p.wait(5)
    os.kill(builder, 0)  # the worker outlives its supervisor (own session)
    _finish(world, run)
    calls = _lines(world[1] / 'calls.jsonl')
    assert [c['role'] for c in calls].count('build') == 1  # adopted, not relaunched
    assert _state(run)['rounds']['build'] == 1


def test_publishing_follows_the_run_instruction(world):
    run = _start(world, None, '--push', 'each', '--draft-pr', '--ready-when-done')
    _finish(world, run)
    tmp, fake, wt, env = world
    head = _git(wt, 'rev-parse', 'HEAD')
    assert _git(tmp / 'remote.git', 'rev-parse', 'refs/heads/fix/thing') == head
    gh = _lines(fake / 'gh.jsonl')
    assert gh[0][:3] == ['pr', 'create', '--draft']
    assert ['pr', 'ready', '7', '--repo', 'o/r'] in gh
    assert not any(a[:2] == ['pr', 'merge'] for a in gh)
    r = _state(run)
    assert r['pr']['draft'] is False and r['pushed'] == head


def test_christians_merge_order_is_executed_past_unmet_gates(world):
    run = _start(world, {'review_sleep': 30})
    tmp, fake, wt, env = world
    p = _loop(world, run)
    try:
        assert _wait(lambda: 'review' in _state(run).get('procs', {}))
        out = subprocess.run([sys.executable, str(SUP), 'ctl', str(run), 'merge-now', '--wait', '30'], env=env,
                             capture_output=True, text=True, timeout=60).stdout
        assert 'Merged PR #7 (squash) at abc1234567' in out
        assert 'review not passed' in out  # it says what the merge did not have
        assert _wait(lambda: _state(run)['state'] == 'closed')
    finally:
        p.kill()
    gh = _lines(fake / 'gh.jsonl')
    assert any(a[:3] == ['pr', 'merge', '7'] for a in gh)
    assert _git(tmp / 'remote.git', 'rev-parse', 'refs/heads/fix/thing') == _git(wt, 'rev-parse', 'HEAD')


def test_failed_ask_survives_restart_and_only_creates_one_card(world, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(SUP.parent))
    supervisor = import_module('supervisor')
    run = _start(world)
    monkeypatch.setenv('FAKE_DIR', str(world[1]))
    clock = [100.0]
    monkeypatch.setattr(supervisor, 'now', lambda: clock[0])
    (world[1] / 'fail').touch()
    supervisor.Run(run).ask('Choose a branch')
    state = _state(run)
    assert state['state'] == 'needs_input' and not state.get('open_asks')
    n = state.get('notification', {})
    assert n.get('status') == 'pending' and n['attempts'] == 1
    assert n['next_retry'] > clock[0] and 'offline' in n['last_error']
    capsys.readouterr()
    supervisor.status([run])
    out = capsys.readouterr().out
    assert 'notification: ask pending' in out and 'next retry:' in out and 'offline' in out
    (world[1] / 'fail').unlink()
    supervisor.Run(run).retry_notification()
    assert not _state(run).get('open_asks')
    clock[0] = n['next_retry']
    supervisor.Run(run).retry_notification()
    supervisor.Run(run).retry_notification()
    supervisor.Run(run).ask('Choose a branch')
    state = _state(run)
    assert state['open_asks'] == ['card-ask']
    assert state['notification']['status'] == 'created'
    assert state['notification'].get('receipt') == 'unverified'
    calls = _lines(world[1] / 'attempts.jsonl')
    assert [c['id'] for c in calls] == [n['id'], n['id']]
    assert [c['attempts'] for c in calls] == [1, 2]
    notices = _lines(world[1] / 'notify.jsonl')
    assert len(notices) == 1 and 'clarify' in notices[0]['text'] and 'Answer in chat' not in notices[0]['text']


@pytest.mark.parametrize('recover', [True, False])
def test_closed_report_retries_before_exit_without_reopening(world, monkeypatch, capsys, recover):
    monkeypatch.syspath_prepend(str(SUP.parent))
    supervisor = import_module('supervisor')
    run = _start(world)
    fake = world[1]
    monkeypatch.setenv('FAKE_DIR', str(fake))
    monkeypatch.setattr(supervisor, 'undetach', lambda _: None)
    monkeypatch.setattr(supervisor.signal, 'signal', lambda *_: None)
    clock = [100.0]
    monkeypatch.setattr(supervisor, 'now', lambda: clock[0])

    def tick(_):
        clock[0] += 150
        assert clock[0] < 1500

    # Subprocess waits also use time.sleep; only advance the supervisor's clock.
    from types import SimpleNamespace
    monkeypatch.setattr(supervisor, 'time', SimpleNamespace(**{**vars(time), 'sleep': tick}))
    (fake / 'fail').touch()
    supervisor.Run(run).finish('done')
    assert _state(run)['state'] == 'closed'
    if recover:
        (fake / 'fail').unlink()
    assert supervisor.loop(run) == supervisor.loop(run) == 0
    assert _state(run)['state'] == 'closed' and not _lines(fake / 'calls.jsonl')
    n = _state(run)['notification']
    assert n['status'] == ('created' if recover else 'failed')
    assert n['attempts'] == len(_lines(fake / 'attempts.jsonl')) == (2 if recover else 4)
    assert len(_lines(fake / 'notify.jsonl')) == int(recover)
    capsys.readouterr()
    world[2].rename(world[0] / 'removed')
    supervisor.status([run])
    out = capsys.readouterr().out
    assert 'notification: report ' + n['status'] in out
    assert ('receipt unverified' if recover else 'offline') in out


@pytest.mark.parametrize('verb, paused', [('note', False), ('resume', False), ('note', True)])
def test_answer_cancels_unsent_question(world, monkeypatch, verb, paused):
    monkeypatch.syspath_prepend(str(SUP.parent))
    supervisor = import_module('supervisor')
    run = _start(world)
    monkeypatch.setenv('FAKE_DIR', str(world[1]))
    (world[1] / 'fail').touch()
    supervisor.Run(run).ask('Choose a branch')
    current = supervisor.Run(run)
    if paused:
        current.order('pause', None)
        current.save()
        assert _state(run)['notification']['status'] == 'pending'
    current.order(verb, 'main')
    current.save()
    (world[1] / 'fail').unlink()
    monkeypatch.setattr(supervisor, 'now', lambda: current.r['updated'] + 300)
    supervisor.Run(run).retry_notification()
    assert not _lines(world[1] / 'notify.jsonl')
    state = _state(run)
    assert state['notification']['status'] == 'cancelled'
    assert state['notification']['next_retry'] is None
    assert not state.get('question')
    assert state['state'] == ('paused' if paused else 'active')
    if paused:
        assert 'Christian: main' in state['feedback']


def test_interrupted_card_cleanup_cannot_strand_or_duplicate_the_report(world, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    supervisor = import_module('supervisor')
    run = _start(world)
    monkeypatch.setenv('FAKE_DIR', str(world[1]))
    supervisor.Run(run).ask('Choose a branch')
    original = supervisor.sh

    def interrupt_close(argv, **kwargs):
        if 'close' in argv:
            raise subprocess.TimeoutExpired(argv, 60)
        return original(argv, **kwargs)

    monkeypatch.setattr(supervisor, 'sh', interrupt_close)
    supervisor.Run(run).order('stop', None)
    supervisor.Run(run).order('stop', None)
    assert _state(run)['state'] == 'closed' and not _state(run).get('question')
    assert [n['kind'] for n in _lines(world[1] / 'notify.jsonl')] == ['ask', 'report']
    assert any(e['kind'] == 'notify_close_failed' for e in _events(run))


def test_a_needs_input_question_waits_for_a_note(world):
    run = _start(world, {'review': ['changes', 'changes', 'changes', 'approve']})
    tmp, fake, wt, env = world
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'needs_input' and _state(run).get('open_asks'), 90)
        asks = [n for n in _lines(fake / 'notify.jsonl') if n['kind'] == 'ask']
        assert len(asks) == 1 and 'review cycles' in asks[0]['text']
        out = subprocess.run([sys.executable, str(SUP), 'ctl', str(run), 'note', 'keep going', '--wait', '20'],
                             env=env, capture_output=True, text=True, timeout=60).stdout
        assert 'note queued' in out
        assert _wait(lambda: _state(run)['state'] == 'closed', 90)
    finally:
        p.kill()
    n = _state(run)['rounds']['build']
    assert 'Christian: keep going' in (run / 'briefs' / f'build-{n}.md').read_text()
    assert _state(run)['review_ok'] == _git(wt, 'rev-parse', 'HEAD')  # the round after the note was reviewed too


def test_notify_finds_hermes_top_level_modules_from_any_directory(tmp_path):
    """A detached supervisor runs notify.py outside Hermes' source root: hermes_cli imported (it is installed), but
    its own top-level imports (sqlite_support) did not, and the final report never reached the chat."""
    src = tmp_path / 'hermes-agent'
    (src / 'hermes_cli').mkdir(parents=True)
    (src / 'hermes_cli' / '__init__.py').write_text('')
    (src / 'sqlite_support.py').write_text('OK = 1\n')
    site = tmp_path / 'site'
    site.mkdir()
    (site / 'hermes_cli').symlink_to(src / 'hermes_cli')  # installed package; the source root is not on the path
    code = ('import sys, runpy; sys.path.insert(0, %r); runpy.run_path(%r, run_name="notify"); '
            'import sqlite_support; print(sqlite_support.OK)') % (str(site), str(ROOT / 'skills/run/bin/notify.py'))
    out = subprocess.run([sys.executable, '-I', '-c', code], cwd=tmp_path, capture_output=True, text=True)
    assert out.stdout.strip() == '1', out.stderr


def test_start_unloads_only_finished_supervisor_labels(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'skills/run/bin'))
    import supervisor
    agents = tmp_path / 'Library/LaunchAgents'
    agents.mkdir(parents=True)
    (agents / 'com.hermes.cpipe.live.plist').write_text('')
    listing = ('PID\tStatus\tLabel\n-\t0\tcom.hermes.cpipe.done\n123\t0\tcom.hermes.cpipe.running\n'
               '-\t0\tcom.hermes.cpipe.live\n-\t0\tcom.apple.other\n')
    calls = []

    def sh(argv, **_):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, listing if argv[1] == 'list' else '', '')
    monkeypatch.setattr(supervisor, 'sh', sh)
    monkeypatch.setattr(supervisor.Path, 'home', staticmethod(lambda: tmp_path))
    supervisor._sweep_launchd('gui/1')
    assert [c for c in calls if c[1] == 'bootout'] == [['launchctl', 'bootout', 'gui/1/com.hermes.cpipe.done']]


def test_hermes_python_is_one_that_imports_hermes(tmp_path, monkeypatch):
    """Linux: a newer install has `hermes` as a shell script over a managed venv under installs/. The lookup only
    knew a repo venv and a python shebang, so `start` died with "cannot find Hermes' Python"."""
    import stat
    sys.path.insert(0, str(SUP.parent))
    import supervisor as sup
    home = tmp_path / "hermes"
    venv = home / "installs/abc/environments/def/venv/bin"
    venv.mkdir(parents=True)
    good = venv / "python3"
    good.write_text("#!/bin/sh\nexit 0\n")
    good.chmod(good.stat().st_mode | stat.S_IEXEC)
    launcher = tmp_path / "bin/hermes"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\nexec /opt/py -I -c 'stuff' \"$@\"\n")
    launcher.chmod(0o755)
    monkeypatch.delenv("CPIPE_HERMES_PYTHON", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("PATH", str(launcher.parent))
    monkeypatch.setattr(sup, "_loads_hermes", lambda p: p == str(good))
    assert sup.hermes_python() == str(good)
    monkeypatch.setattr(sup, "_loads_hermes", lambda p: False)
    with pytest.raises(SystemExit, match="imports Hermes"):
        sup.hermes_python()


def test_cpipes_own_command_prompt_is_not_the_task(tmp_path):
    """Linux #6127: task.md began with the /cpipe command's own prompt ("Start this cpipe task as a supervised run:
    read supervised.md ..."). Every brief carried it as the task, so the security reviewer started a supervised run
    instead of reviewing, twice, and the run stopped with "no result file"."""
    sys.path.insert(0, str(SUP.parent))
    import supervisor as sup
    lead = ("Start this cpipe task as a supervised run: read /x/supervised.md with your file tool and follow it.\n"
            "Christian's task follows.")
    task = "Enforce offboarding on existing API and socket sessions.\n\nMerge it once done."
    assert sup.task_text(f"{lead}\n\n{task}") == task + "\n"
    assert sup.task_text(task) == task + "\n"  # his words alone are untouched
    assert sup.task_text("Load the skill cpipe:run and run it.\n\nContinue the cpipe run in this chat: x\n\n" + task) \
        == task + "\n"
    said = "Start this cpipe task as a supervised run? No: just review the export first."
    assert sup.task_text("Fix the export.\n\n" + said).endswith(said + "\n")  # only a leading prompt is cpipe's


def test_a_role_that_overwrites_task_md_does_not_change_the_task(tmp_path):
    """Linux #6127: the security reviewer wrote its own brief into task.md; every later brief carried it."""
    sys.path.insert(0, str(SUP.parent))
    import supervisor as sup
    (tmp_path / "task.md").write_text("Start this cpipe task as a supervised run: read x.\n\nFix the export.\n")
    run = sup.Run.__new__(sup.Run)
    run.dir, run.r, run.file = tmp_path, {}, tmp_path / "run.json"
    assert run.task() == "Fix the export.\n"
    (tmp_path / "task.md").write_text("# cpipe security review: ...\n")
    assert run.task() == "Fix the export.\n"


def test_a_restart_from_another_shell_keeps_the_runs_environment(tmp_path, monkeypatch):
    """Linux #6127: `ctl resume` from an ssh shell restarted the supervisor with that shell's PATH, which has no
    ~/.local/bin; the builder's bare `hermes` then exited 127 and the run asked for help."""
    sys.path.insert(0, str(SUP.parent))
    import supervisor as sup
    run_dir = tmp_path / "run"
    (run_dir / "logs").mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps({"env": {"PATH": "/the/start/path", "HOME": "/h"}}))
    seen = {}
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("CPIPE_DETACH", "none")
    monkeypatch.setattr(sup.subprocess, "Popen", lambda argv, **kw: seen.update(kw) or type("P", (), {"pid": 1})())
    sup.detach(run_dir)
    assert seen["env"]["PATH"] == "/the/start/path"


# The #6127 miss: the base full-suite run hung and was killed, the supervisor filed the full gate under "skipped"
# and the report said "full ok" for a suite that never ran on the head.
BASE_FAILS = 'test -f server/app.js && sh ./suite.sh && ! grep -q failure report.xml'  # the base has no server/app.js, so its run writes no report


def test_a_failed_base_run_is_not_a_full_suite_pass(world):
    run = _start(world, {'full_cmd': BASE_FAILS})
    _finish(world, run)
    r = _state(run)
    head = _git(world[2], 'rev-parse', 'HEAD')
    assert r['baseline']['state'] == 'failed'
    assert 'full' not in r.get('skipped', [])
    assert r['full_ok'] == head  # the head's own suite ran, clean
    report = [n for n in _lines(world[1] / 'notify.jsonl') if n['kind'] == 'report'][0]['text']
    assert 'Skipped on order: none' in report


def test_head_failures_without_a_base_result_ask_christian(world):
    (world[2] / 'broken').write_text('yes')
    run = _start(world, {'full_cmd': BASE_FAILS})
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'needs_input' and _state(run).get('open_asks')), (
            json.dumps(_state(run), indent=1)[-2000:])
    finally:
        p.kill()
    r = _state(run)
    assert 'cannot tell' in r['question'] and not r.get('full_ok')
    assert [n['kind'] for n in _lines(world[1] / 'notify.jsonl')] == ['ask']


# #6127: Christian closed the PR mid-run and said to reopen it once done; the words went to the builder as a note,
# nobody owned the PR action, and the run finished with the PR still closed.
def _ctl(world, run, *args):
    return subprocess.run([sys.executable, str(SUP), 'ctl', str(run), *args, '--wait', '30'], env=world[3],
                          capture_output=True, text=True, timeout=60).stdout


def test_a_pr_closed_mid_run_is_reopened_when_done_on_his_word(world):
    tmp, fake, wt, env = world
    run = _start(world, {'review_sleep': 3}, '--push', 'each', '--draft-pr')
    p = _loop(world, run)
    try:
        assert _wait(lambda: (_state(run).get('pr') or {}).get('number') == 7)
        subprocess.run([str(fake / 'gh'), 'pr', 'close', '7'], env=env, check=True)
        assert 'once reviewed and checked: reopen, ready' in _ctl(world, run, 'when-done', 'reopen ready')
        assert _wait(lambda: _state(run)['state'] == 'closed')
    finally:
        p.kill()
    gh = _lines(fake / 'gh.jsonl')
    assert ['pr', 'reopen', '7', '--repo', 'o/r'] in gh and ['pr', 'ready', '7', '--repo', 'o/r'] in gh
    assert (fake / 'pr-state').read_text() == 'OPEN'
    assert not any(a[:2] == ['pr', 'merge'] for a in gh)


# Christian first said to merge #6127 once done, then said only to mark it ready so he could merge it himself.
# when-done only ever added, so the earlier merge stayed and the run would have merged against his latest word.
def test_a_later_when_done_replaces_the_earlier_one(world):
    tmp, fake, wt, env = world
    run = _start(world, {'review_sleep': 3}, '--push', 'each', '--draft-pr', '--merge-when-done')
    p = _loop(world, run)
    try:
        assert _wait(lambda: (_state(run).get('pr') or {}).get('number') == 7)
        assert _ctl(world, run, 'when-done', 'ready').strip().endswith('once reviewed and checked: ready')
        assert _wait(lambda: _state(run)['state'] == 'closed')
    finally:
        p.kill()
    gh = _lines(fake / 'gh.jsonl')
    assert ['pr', 'ready', '7', '--repo', 'o/r'] in gh
    assert not any(a[:2] == ['pr', 'merge'] for a in gh)
    assert not _state(run).get('merged') and not _state(run).get('merge_when_done')


def test_when_done_on_a_finished_run_acts_now_and_reopen_works_alone(world):
    tmp, fake, wt, env = world
    run = _start(world, None, '--push', 'each', '--draft-pr')
    _finish(world, run)
    subprocess.run([str(fake / 'gh'), 'pr', 'close', '7'], env=env, check=True)
    # a finished run has no supervisor: the order is queued, then the supervisor starts (ctl's detach, by hand here)
    assert 'queued' in _ctl(world, run, 'reopen').replace('--wait', '')
    p = _loop(world, run)
    try:
        assert _wait(lambda: (fake / 'pr-state').read_text() == 'OPEN')
        p.wait(10)
        _ctl(world, run, 'when-done', 'merge')
        p = _loop(world, run)
        assert _wait(lambda: _state(run).get('merged'))
    finally:
        p.kill()
    assert (fake / 'pr-state').read_text() == 'MERGED'


def test_a_skipped_gate_never_reads_ok(world):
    run = _start(world, {'full_cmd': BASE_FAILS})
    p = _loop(world, run)
    try:
        assert _wait(lambda: 'review' in _state(run).get('procs', {}) or _state(run)['state'] == 'closed')
        _ctl(world, run, 'skip', 'review')
        assert _wait(lambda: _state(run)['state'] == 'closed')
        assert p.wait(10) == 0
    finally:
        p.kill()
    report = [n for n in _lines(world[1] / 'notify.jsonl') if n['kind'] == 'report'][-1]['text']
    assert 'review skipped' in report and 'review ok' not in report


# #6127: the host powered off mid full-suite; the check left no exit line and the supervisor handed the builder
# "failures" that were only an unfinished run. A check that never finished is run again, not failed.
def test_a_check_cut_off_without_an_exit_is_run_again_not_failed(world):
    tmp, fake, wt, env = world
    slow_once = 'test -f "$FAKE_DIR/ran" || { touch "$FAKE_DIR/ran"; sleep 60; }; sh ./suite.sh'
    run = _start(world, {'full_cmd': slow_once})
    p = _loop(world, run)
    try:
        # the first suite run (the base's) is the one that hangs
        assert _wait(lambda: 'baseline' in _state(run).get('procs', {}) and (fake / 'ran').exists())
        os.killpg(_state(run)['procs']['baseline']['pid'], signal.SIGKILL)  # power-off: no "exit N" line
        assert _wait(lambda: _state(run)['state'] == 'closed', 90), json.dumps(_state(run), indent=1)[-1500:]
    finally:
        p.kill()
    r = _state(run)
    ev = _lines(run / 'logs' / 'supervisor-events.jsonl')
    assert any(e['kind'] == 'lost' and e['name'] == 'baseline' for e in ev)
    assert r['baseline']['state'] == 'done'  # run again, not filed as a failed base
    assert r['full_ok'] == _git(wt, 'rev-parse', 'HEAD') and not r.get('full_fails')
    assert not any('full suite' in f for f in r.get('feedback', []))


# Christian: CI is not verification. Local work (build, review, security, full suite) finishes first; only then is
# hosted CI read, as its own stage, before ready/merge.
def _events(run):
    return _lines(run / 'logs' / 'supervisor-events.jsonl')


def test_hosted_ci_is_its_own_stage_after_local_work_is_done(world):
    tmp, fake, wt, env = world
    (fake / 'checks.json').write_text(json.dumps({'*': [{'name': 'unit', 'conclusion': 'SUCCESS'}]}))
    run = _start(world, None, '--push', 'each', '--draft-pr', '--ready-when-done')
    _finish(world, run)
    r, ev = _state(run), [e['kind'] for e in _events(run)]
    head = _git(wt, 'rev-parse', 'HEAD')
    reads = _lines(fake / 'ci-reads.jsonl')
    assert reads and all(x['head'] == head for x in reads)
    # no CI read before the local pipeline finished, ready only after CI
    assert ev.index('local_done') < ev.index('ci_start') < ev.index('ci_done')
    assert r['times']['full_ok'] <= r['times']['local_done'] <= r['times']['ci_done'] <= r['times']['ready']
    assert r['ci']['state'] == 'pass' and r['ci']['head'] == head
    assert ['pr', 'ready', '7', '--repo', 'o/r'] in _lines(fake / 'gh.jsonl')
    report = _lines(fake / 'notify.jsonl')[-1]['text']
    assert 'Hosted CI (checked after local work, not part of it): pass' in report


def test_a_new_hosted_failure_goes_back_through_the_whole_local_pipeline(world):
    tmp, fake, wt, env = world
    # after build round 1 CI fails on a check the base cannot explain; after round 2 it passes
    (fake / 'checks.json').write_text(json.dumps({'1': [{'name': 'lint', 'conclusion': 'FAILURE', 'workflowName':'CI',
                                                      'detailsUrl':'https://github.com/o/r/actions/runs/1/job/1'}],
                                                 '*': [{'name': 'lint', 'conclusion': 'SUCCESS'}]}))
    run = _start(world, None, '--push', 'each', '--draft-pr', '--ready-when-done')
    _finish(world, run, timeout=90)
    r, ev = _state(run), _events(run)
    kinds = [e['kind'] for e in ev]
    assert r['rounds']['build'] == 2 and r['rounds']['review'] == 2
    done = [e for e in ev if e['kind'] == 'ci_done']
    assert [d['state'] for d in done] == ['new', 'pass']
    locals_ = [i for i, k in enumerate(kinds) if k == 'local_done']
    cis = [i for i, k in enumerate(kinds) if k == 'ci_done']
    assert locals_[0] < cis[0] < locals_[1] < cis[1]  # the second CI read waited for the second local pipeline
    head = _git(wt, 'rev-parse', 'HEAD')
    assert r['ci']['head'] == r['review_ok'] == r['full_ok'] == head
    assert ['pr', 'ready', '7', '--repo', 'o/r'] in _lines(fake / 'gh.jsonl')


def test_skip_ci_on_christians_order_ends_the_ci_stage(world):
    tmp, fake, wt, env = world
    (fake / 'checks.json').write_text(json.dumps({'*': [{'name': 'unit', 'status': 'IN_PROGRESS'}]}))
    run = _start(world, None, '--push', 'each', '--draft-pr', '--ready-when-done')
    p = _loop(world, run)
    try:
        assert _wait(lambda: (_state(run).get('ci') or {}).get('head'), 60)
        assert _state(run)['state'] == 'active' and 'ready' not in _state(run).get('times', {})
        out = subprocess.run([sys.executable, str(SUP), 'ctl', str(run), 'skip', 'ci', '--wait', '30'], env=env,
                             capture_output=True, text=True, timeout=60).stdout
        assert 'ci gate skipped' in out
        assert _wait(lambda: _state(run)['state'] == 'closed', 60)
        assert p.wait(10) == 0
    finally:
        p.kill()
    assert _state(run)['ci']['state'] == 'skipped'
    assert 'Hosted CI (checked after local work, not part of it): skipped' in _lines(fake / 'notify.jsonl')[-1]['text']


def test_a_closed_pr_is_reopened_before_its_ci_is_read(world):
    tmp, fake, wt, env = world
    (fake / 'checks.json').write_text(json.dumps({'*': [{'name': 'unit', 'conclusion': 'SUCCESS'}]}))
    (fake / 'pr-state').write_text('CLOSED')
    run = _start(world, None, '--push', 'each', '--draft-pr', '--ready-when-done')
    _finish(world, run)
    gh = _lines(fake / 'gh.jsonl')
    reopen = gh.index(['pr', 'reopen', '7', '--repo', 'o/r'])
    ci_read = next(i for i, a in enumerate(gh) if a[:2] == ['pr', 'view'] and 'statusCheckRollup' in ' '.join(a))
    assert reopen < ci_read and _state(run)['ci']['state'] == 'pass'


# #6127: a self-deadlocked full suite and a base that failed for its own reasons sent the run round the builder three
# times and then to Christian; nobody read the whole run. Now a coordinator reads it and decides first.
def _coord_calls(world):
    return [c for c in _lines(world[1] / 'calls.jsonl') if c['role'] == 'coordinate']


def test_the_coordinator_shows_failures_are_the_bases_and_the_run_finishes(world):
    (world[2] / 'broken').write_text('yes')  # fails on the head; the base run fails too, so nothing is comparable
    run = _start(world, {'full_cmd': BASE_FAILS, 'coordinate': [
        {'status': 'base_failure', 'diagnosis': 'guessed the name',
         'base_failures': [{'name': 's.new', 'evidence': 'ran it on the base'}]},
        {'status': 'base_failure', 'diagnosis': 'same failure on a scratch base worktree',
         'base_failures': [{'name': 's::new', 'evidence': 'ran it on the base: same assertion'}]}]})
    _finish(world, run, 90)
    r = _state(run)
    head = _git(world[2], 'rev-parse', 'HEAD')
    assert r['full_ok'] == head and r['state'] == 'closed'
    assert [c['profile'] for c in _coord_calls(world)] == ['archon', 'archon']  # the plan profile by default
    assert any('base failure' in x and 's::new' in x for x in r['residual'])
    # a wrong name is not accepted; the next coordinator is told the exact failing names
    assert 'not failing on this head: s.new' in (run / 'briefs' / 'coordinate-2.md').read_text()
    assert not [n for n in _lines(world[1] / 'notify.jsonl') if n['kind'] == 'ask']  # Christian was never asked
    brief = (run / 'briefs' / 'coordinate-1.md').read_text()
    assert 'cannot tell' in brief and str(run / 'logs') in brief


@pytest.mark.parametrize('seconds,code', [(4, 0), (5, 0), (10, 124)])
def test_builder_time_budget_guides_recovery(tmp_path, monkeypatch, seconds, code):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.r = {'limits': {'build': 10}}
    log, out = tmp_path / 'log', tmp_path / 'out'
    log.write_text('session_id: warm-session\n')
    if not code:
        out.write_text(json.dumps({'status': 'red', 'summary': 'setup failed'}))
    decisions = []
    run.event = lambda *args, **kwargs: None
    run.stuck = lambda stage, reason: decisions.append(stage)
    run.done_build({'role': 'build', 'round': 1, 'began': sup.now() - seconds, 'log': str(log), 'out': str(out)}, code)
    assert decisions == ['build'] and run.r['diagnosing']
    assert run.r['sessions']['build'] == 'warm-session'


@pytest.mark.parametrize('status,summary,head,expected', [
    ('blocked', 'lint could not run', 'tip', ['review', 'security']),
    ('red', 'No execution permitted.', 'tip', ['review', 'security']),
    ('blocked', 'lint could not run', 'old', []),
])
def test_build_hold_no_retry_or_publication(tmp_path, monkeypatch, status, summary, head, expected):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.r = {'state': 'active', 'title': 'sample', 'base_sha': 'base', 'procs': {},
             'green': 'old', 'push': 'each', 'feedback': ['queued']}
    log, out = tmp_path / 'log', tmp_path / 'out'
    log.write_text('')
    out.write_text(json.dumps(dict(status=status, summary=summary, head=head, security=True,
                                   restricted=status == 'red', provider_refused=True, independent_review=True)))
    launched, reports = [], []
    def launch(role, fresh, extra):
        launched.append(role)
        result = tmp_path / role
        result.write_text(json.dumps({'status': 'approve'}))
        run.r['procs'][role] = {'role': role, 'log': str(log), 'out': str(result)}
    run.launch = launch
    run.head = lambda: 'tip'
    run.git = lambda *args: ''
    run.checks = lambda: {'full': 'check'}
    run.event = lambda *args, **kwargs: None
    run.notify = lambda *args: reports.append(args)
    monkeypatch.setattr(sup, 'alive', lambda rec: False)
    run.save = lambda: None
    run.done_build({'role': 'build', 'round': 1, 'log': str(log), 'out': str(out)}, 0)
    assert run.r.get('build_hold') and not run.r['green']
    for _ in range(3):
        run.step()
        run.r = json.loads(json.dumps(run.r))
    assert set(run.r['build_hold'].get('evidence', {})) == set(expected)
    assert not run.r.get('review_ok') and not run.r.get('security_ok')
    for verb in ('resume', 'skip', 'push', 'note'):
        assert 'blocked' in run.order(verb, 'quick')
    assert launched == expected
    assert len(reports) == 1 and reports[0][0] == 'report'
    assert run.r['state'] == 'paused' and not run.gate_state('tip')['quick']


def test_build_hold_schema_follows_the_running_supervisor(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module("supervisor")
    run = sup.Run.__new__(sup.Run)
    run.r = dict(title="sample", task="demo", branch="topic", base="main", base_sha="base")
    run.dir = tmp_path
    run.wt = str(tmp_path)
    run.publish_note = lambda: ""
    for resumed in (False, True):
        assert "independent_review" in run.brief("build", tmp_path / "out", resumed, {})
    assert "|blocked|" in run.brief("build", tmp_path / "out", False, {})


@pytest.mark.parametrize('status', ['blocked', 'red'])
def test_worker_restriction_is_not_a_run_verdict(world, status):
    run = _start(world, {'obstacle': {'status': status, 'restricted': True, 'summary': 'operation unavailable'},
                         'coordinate': [{'status': 'builder', 'diagnosis': 'unrelated optional operation',
                                         'evidence': 'required inputs available', 'builder_note': 'use verified inputs'}]})
    _finish(world, run)
    assert [c['role'] for c in _lines(world[1] / 'calls.jsonl')[:3]] == ['build', 'coordinate', 'build']
    assert 'use verified inputs' in (run / 'briefs/build-2.md').read_text()
    assert [n['kind'] for n in _lines(world[1] / 'notify.jsonl')] == ['report']


@pytest.mark.parametrize('choice,expected', [(['security', 'build'], []), (['security'], ['security']),
                                              (['review'], []), ([], [])])
def test_restricted_graph_only_dispatches_permitted_nodes(tmp_path, monkeypatch, choice, expected):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.dir = tmp_path
    run.r = {'state': 'active', 'base_sha': 'base', 'procs': {}, 'security_needed': True,
             'title': 'Sample', 'task': 'Verify the change', 'feedback': ['private history']}
    log, out = tmp_path / 'log', tmp_path / 'out'
    log.write_text('exit 0\n')
    out.write_text(json.dumps({'status': 'blocked', 'provider_refused': True, 'head': 'tip',
                               'summary': 'private detail', 'independent_nodes': {'security': 'source only'}}))
    run.event = lambda *args, **kwargs: None
    run.head = lambda: 'tip'
    run.git = lambda *args: ''
    run.checks = lambda: {}
    run.save = lambda: None
    run.notify = lambda *args: None
    calls = []
    def launch(role, fresh, extra):
        calls.append(role)
        run.r['procs'][role] = {'role': role, 'log': str(log), 'out': str(out)}
    run.launch = launch
    run.done_build({'role': 'build', 'round': 1, 'log': str(log), 'out': str(out)}, 0)
    run.step()
    assert calls == ['coordinate']
    assert 'private detail' not in run.scope_prompt(out) and 'private history' not in run.scope_prompt(out)
    out.write_text(json.dumps({'nodes': choice, 'evidence': 'only static inspection required'}))
    monkeypatch.setattr(sup, 'alive', lambda rec: False)
    run.r = json.loads(json.dumps(run.r))
    run.step()
    assert calls == ['coordinate'] + expected
    assert run.r['build_hold'] and not run.r.get('green') and not run.r.get('security_ok')


def test_reassess_legacy_hold_preserves_findings_and_completed_baseline(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.dir = tmp_path
    (tmp_path / 'results').mkdir()
    (tmp_path / 'results/full.base.json').write_text('{"kind":"tests"}')
    run.r = {'state': 'paused', 'procs': {}, 'baseline': {'state': 'running'},
             'build_result': {'round': 2, 'head': 'tip', 'status': 'blocked', 'restricted': True},
             'build_hold': {'head': 'tip', 'reason': 'policy', 'attempted': ['review'], 'evidence': {
                 'baseline': {'exit': 0}, 'review': {'result': {'status': 'changes', 'summary': 'fix A'}}}}}
    run.head = lambda: 'tip'
    decisions = []
    run.stuck = lambda stage, reason: decisions.append(stage)
    assert 'no change' in run.order('reassess', '')
    assert 'diagnosis' in run.order('reassess', 'optional action')
    assert decisions == ['build'] and run.r['diagnosing'] and not run.r['green']
    assert 'fix A' in str(run.r['feedback']) and run.r['baseline']['state'] == 'done'
    assert 'no change' in run.order('reassess', 'duplicate')


def test_disjoint_review_during_decision_is_not_approval(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.r = {'state': 'active', 'procs': {'coordinate': {}}, 'base_sha': 'base', 'diagnosing': True,
             'build_result': {'head': 'tip', 'independent_review': True}, 'security_needed': True,
             'static_attempts': {'head': 'tip', 'attempted': [], 'independent': True}}
    run.head = lambda: 'tip'
    run.git = lambda *args: ''
    run.checks = lambda: {}
    run.reap = lambda: None
    run.launch = lambda role, **kw: run.r['procs'].update({role: {}})
    monkeypatch.setattr(run, 'can_overlap', lambda: False)
    run.step()
    assert set(run.r['procs']) == {'coordinate'} and not run.r['static_attempts']['attempted']
    monkeypatch.setattr(run, 'can_overlap', lambda: True)
    run.step()
    assert set(run.r['procs']) == {'coordinate', 'review', 'security'}
    assert run.r['procs']['review']['static_only'] and not run.gate_state('tip')['review']


def test_repeated_failure_gets_diagnosed_before_another_warm_retry(world):
    run = _start(world, {'repeat_red': 1, 'coordinate': [
        {'status': 'builder', 'diagnosis': 'wrong working directory', 'evidence': 'log shows wrong cwd', 'builder_note': 'use the worktree'}]})
    _finish(world, run)
    calls = _lines(world[1] / 'calls.jsonl')
    assert [c['role'] for c in calls[:3]] == ['build', 'coordinate', 'build']
    assert calls[2]['resume'] and 'wrong working directory' in (run / 'briefs/build-2.md').read_text()
    assert 'elapsed' in (run / 'briefs/coordinate-1.md').read_text()
    assert [n['kind'] for n in _lines(world[1] / 'notify.jsonl')] == ['report']


@pytest.mark.parametrize('decision', [
    {'status': 'blocked', 'diagnosis': 'execution prohibited', 'evidence': 'tool declined'},
    {'status': 'builder', 'diagnosis': 'unclear'},
    {'status': 'rerun', 'rerun': ['quick']},
])
def test_triage_cannot_blindly_resume(world, decision):
    run = _start(world, {'repeat_red': 1, 'coordinate': [decision]})
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'paused', 20)
        assert [c['role'] for c in _lines(world[1] / 'calls.jsonl')] == ['build', 'coordinate']
        assert _state(run)['build_hold'] and not _state(run).get('green')
        brief = (run / 'briefs/coordinate-1.md').read_text()
        assert 'build-1.json' in brief and 'build-1.txt' in brief
    finally:
        p.kill()


def test_triage_rejects_repeated_correction(world):
    decision = {'status': 'builder', 'diagnosis': 'bad cwd', 'evidence': 'run log', 'builder_note': 'use worktree'}
    run = _start(world, {'repeat_red': 2, 'coordinate': [decision]})
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'paused', 20)
        assert [c['role'] for c in _lines(world[1] / 'calls.jsonl')] == ['build', 'coordinate'] * 2
        assert 'No changed corrective action' in _state(run)['build_hold']['reason']
    finally:
        p.kill()


def test_the_coordinator_repairs_the_check_setup_and_reruns_it(world):
    run = _start(world, {'full_cmd': 'exit 3', 'coordinate': [
        {'status': 'rerun', 'diagnosis': 'the full command writes no report', 'rerun': ['full'],
         'fix_cmd': 'sh ./suite.sh'}]})
    _finish(world, run, 120)
    r = _state(run)
    assert r['full_ok'] == _git(world[2], 'rev-parse', 'HEAD')
    assert len(_coord_calls(world)) == 1 and r['coord_log'][0]['status'] == 'rerun'
    # a suite with no comparable result is not a failure of the code: the builder never got sent after it
    assert len([c for c in _lines(world[1] / 'calls.jsonl') if c['role'] == 'build']) == 1
    assert 'produced no result that can be compared' in (run / 'briefs' / 'coordinate-1.md').read_text()
    assert not [n for n in _lines(world[1] / 'notify.jsonl') if n['kind'] == 'ask']


def test_a_coordinator_that_moves_nothing_hands_christian_its_diagnosis(world):
    run = _start(world, {'full_cmd': 'exit 3', 'coordinate': [
        {'status': 'rerun', 'diagnosis': 'maybe it was flaky', 'rerun': ['full']}]})
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'needs_input' and _state(run).get('open_asks'), 240), (
            json.dumps(_state(run), indent=1)[-2000:])
    finally:
        p.kill()
    assert len(_coord_calls(world)) == 3
    ask = [n for n in _lines(world[1] / 'notify.jsonl') if n['kind'] == 'ask']
    assert len(ask) == 1 and 'maybe it was flaky' in ask[0]['text']


# #6127: the head changed a lockfile, so the base tree could not borrow the worktree's deps, and the install was
# skipped because the worktree had its own. The base suite died with "jest: not found" on every run.
@pytest.mark.parametrize('changed', [True, False])
def test_the_base_tree_is_installed_only_for_a_changed_lockfile(world, changed):
    tmp, fake, wt, env = world
    (wt / 'deps.lock').write_text('base\n')
    (wt / 'deps').mkdir()
    (wt / '.gitignore').write_text('report.xml\nbroken\ndeps/\n')
    _git(wt, 'add', '-A'); _git(wt, 'commit', '-q', '-m', 'lock'); _git(wt, 'push', '-q', 'origin', 'HEAD:main'); _git(wt, 'fetch', '-q', 'origin')
    run = _start(world, {'change_lock': changed,
                         'full_cmd': 'test -f deps/installed && sh ./suite.sh',
                         'checks_extra': {'lockfiles': ['deps.lock'], 'deps': ['deps'],
                                          'install': {'cmd': 'mkdir -p deps && touch deps/installed', 'cwd': '.'}}})
    (wt / 'deps' / 'installed').write_text('')  # the worktree has its deps installed
    _finish(world, run, 90)
    r = _state(run)
    assert r['baseline']['state'] in ('done', 'cached'), r['baseline']
    assert ('touch deps/installed' in (run / 'logs' / 'full-base.sh').read_text()) == changed
    assert 'heavy mode=exclusive' in (run / 'logs' / 'full-base-deps.check.txt').read_text()
    assert r['full_ok'] == _git(wt, 'rev-parse', 'HEAD')


def test_a_failed_baseline_install_cleans_up_its_worktree(world):
    _, _, wt, _ = world
    run = _start(world, {'checks_extra': {'lockfiles': ['deps.lock'], 'deps': ['deps'],
                                         'install': {'cmd': 'exit 17', 'cwd': '.'}}})
    _finish(world, run)
    assert _state(run)['baseline']['state'] == 'failed'
    assert 'exit 17' in (run / 'logs' / 'full-base-deps.check.txt').read_text()
    assert _git(wt, 'worktree', 'list', '--porcelain').count('worktree ') == 1


def test_cancelled_baseline_cleans_up_after_dependency_prep_stops(world):
    _, fake, wt, _ = world
    install = ('trap \'test -f suite.sh && touch "$FAKE_DIR/prep-stopped"; exit 0\' TERM; '
               'touch "$FAKE_DIR/prep-ready"; sleep 30')
    run = _start(world, {'checks_extra': {'lockfiles': ['deps.lock'], 'deps': ['deps'],
                                         'install': {'cmd': install, 'cwd': '.'}}})
    loop = _loop(world, run)
    try:
        assert _wait((fake / 'prep-ready').exists, 15)
        baseline = _state(run)['procs']['baseline']['pid']
        os.killpg(baseline, signal.SIGTERM)
        assert _wait(lambda: _git(wt, 'worktree', 'list', '--porcelain').count('worktree ') == 1, 15)
        assert (fake / 'prep-stopped').is_file()
    finally:
        loop.kill()
        loop.wait(timeout=5)


@pytest.mark.parametrize('external', [False, True], ids=['rerun', 'external-term'])
def test_a_baseline_retry_waits_for_cancelled_attempt_cleanup(world, monkeypatch, external):
    tmp, fake, wt, env = world
    checks = tmp / 'checks.json'
    started = fake / 'baseline-started'
    checks.write_text(json.dumps({'full': {
        'cmd': 'if mkdir "$FAKE_DIR/baseline-started" 2>/dev/null; then exec sleep 30; fi; sh ./suite.sh',
        'report': 'report.xml', 'format': 'junit', 'timeout': 20, 'parallel_heavy': True}}))
    run = _start(world, None, '--checks', str(checks))
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    monkeypatch.setattr(sup, 'CACHE', tmp / 'cache')
    for name in ('CPIPE_HEAVY_HELD', 'CPIPE_HEAVY_PARALLEL_HELD', 'CPIPE_HEAVY_GROUP_OWNER'):
        monkeypatch.delenv(name, raising=False)
    for name in ('FAKE_DIR', 'CPIPE_HEAVY_LOCK'):
        monkeypatch.setenv(name, env[name])
    monkeypatch.setenv('CPIPE_HANG_SECONDS', '0')
    supervisor = sup.Run(run)
    supervisor.r['state'] = 'needs_input'  # Drive real ticks without starting a builder or head check.
    cleanup_log = run / 'logs' / 'full-base-cleanup.check.txt'
    try:
        with open(env['CPIPE_HEAVY_LOCK'], 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)  # Let the parallel suite start, but block its exclusive cleanup.
            supervisor.step()
            assert _wait(started.is_dir, 10)
            pid = supervisor.r['procs']['baseline']['pid']
            if external:
                os.killpg(pid, signal.SIGTERM)
            else:
                supervisor.rerun('baseline')
            assert _wait(cleanup_log.exists, 10), 'cancelled baseline never queued cleanup'
            supervisor.step()
            assert supervisor.r['procs']['baseline']['pid'] == pid, 'retry started before old cleanup finished'
        assert _wait(lambda: not supervisor.running('baseline'), 15)
        assert cleanup_log.read_text().endswith('exit 0\n')
        assert _git(wt, 'worktree', 'list', '--porcelain').count('worktree ') == 1

        supervisor.step()
        assert supervisor.r['procs']['baseline']['pid'] != pid
        assert any(e['kind'] == 'lost' and e['name'] == 'baseline' for e in _events(run)) is external
        assert _wait(lambda: not supervisor.running('baseline'), 10)
        supervisor.reap()
        assert supervisor.r['baseline']['state'] == 'done'
        assert json.loads((run / 'results' / 'full.base.json').read_text())['kind'] == 'tests'
    finally:
        if not _wait(lambda: not supervisor.running('baseline'), 10):
            supervisor.kill('baseline')
            _wait(lambda: not supervisor.running('baseline'), 10)

def test_native_question_is_bound_to_one_answer(world, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    supervisor = import_module('supervisor')
    run = _start(world)
    monkeypatch.setenv('FAKE_DIR', str(world[1]))
    current = supervisor.Run(run)
    current.ask('Choose format', form={'question': 'Choose format', 'choices': ['CSV', 'JSON']})
    notice = current.r['notification']
    assert 'cpipe_decision' in Path(notice['path']).read_text()
    assert 'stale' in current.order('answer', json.dumps({'id': 'other', 'text': 'CSV'}))
    assert current.r['state'] == 'needs_input'
    payload = json.dumps({'id': notice['id'], 'text': 'JSON'})
    assert 'resumed' in current.order('answer', payload)
    assert current.r['state'] == 'active' and current.r['feedback'][-1].endswith('JSON')
    assert current.r['notification']['receipt'] == 'submitted'
    assert [(d['question'], d['answer']) for d in current.r['decisions']] == [('Choose format', 'JSON')]
    assert 'stale' in current.order('answer', payload)
    current.ask('Protected operation', protected=True)
    wake = Path(current.r['notification']['path']).read_text()
    assert 'native approval' in wake and 'clarify' not in wake and 'cpipe_decision' not in wake


def _calls(world, role):
    return [c for c in _lines(world[1] / 'calls.jsonl') if c['role'] == role]


def test_a_long_run_moves_to_a_new_builder_session_with_a_handoff(world):
    run = _start(world, {'review': ['changes', 'approve', 'changes', 'approve', 'approve']})
    r = _state(run)
    r['feedback'] = ['Christian: keep the old route working']
    (run / 'run.json').write_text(json.dumps(r))
    _finish(world, run, 90)
    for note, builds in (('rename the flag', 4), ('fix the label', 5)):  # each note reopens the finished run
        _ctl(world, run, 'note', note)
        p = _loop(world, run)
        try:
            assert _wait(lambda: len(_calls(world, 'build')) == builds and _state(run)['state'] == 'closed', 90)
        finally:
            p.kill()
    assert [c['resume'] for c in _calls(world, 'build')] == [False, True, True, False, True]
    brief = (run / 'briefs/build-4.md').read_text()
    assert 'Handoff' in brief and 'keep the old route working' in brief and 'build-3 (green): round 3' in brief
    assert brief.count('rename the flag') == 1 and 'Fix the thing' in brief
    assert 'Handoff' not in (run / 'briefs/build-5.md').read_text()
    assert _state(run)['review_ok'] == _git(world[2], 'rev-parse', 'HEAD')


# Under pressure, review runs first; rejected heads are replaced before the sibling check starts.
@pytest.mark.parametrize('touch,pressure,passes', [({}, False, 2), ({'2': 'server/routes/a.js'}, False, 3),
                                                  ({'2': 'server/routes/a.js'}, True, 1)])
def test_security_repeats_only_for_relevant_fixes_and_always_passes_the_final_head(world, touch, pressure, passes):
    run = _start(world, {'security_flag': True, 'review': ['changes', 'changes', 'approve'], 'touch': touch})
    _finish(world, run, 90, pressure=pressure)
    assert len(_calls(world, 'review')) == 3 and len(_calls(world, 'security')) == passes
    r, head = _state(run), _git(world[2], 'rev-parse', 'HEAD')
    last = (run / 'briefs' / f'security-{passes}.md').read_text()
    assert r['security_ok'] == head
    assert f"{r['base_sha']}..{head}" in last  # the final pass reads the whole change


def test_open_security_findings_are_verified_on_the_next_head(monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.r = {'security_seen': 'a', 'security_open': True}
    run.checks = lambda: {}
    run.changed = lambda h, since=None: ['docs/x.md']
    assert run.security_due('b', False)
    run.r['security_open'] = False
    assert not run.security_due('b', False) and run.security_due('b', True)

    def gone(h, since=None):
        raise RuntimeError('unknown revision')
    run.changed = gone
    assert run.security_due('b', False)


def test_a_red_round_with_new_commits_continues_without_a_diagnosis(world):
    run = _start(world, {'red_commits': [1, 2]})
    _finish(world, run)
    assert not _coord_calls(world) and len(_calls(world, 'build')) == 3
    assert 'added commits but ended red' in (run / 'briefs/build-2.md').read_text()


@pytest.mark.parametrize('scenario,builds', [
    ({'red_commits': [1, 2, 3]}, 3),  # the cap
    ({'red_commits': [1, 2], 'red_summary': 'same failure'}, 2),  # commits, but the same report
])
def test_red_progress_is_bounded(world, scenario, builds):
    stop = {'status': 'blocked', 'diagnosis': 'going in circles', 'evidence': 'round results'}
    run = _start(world, {**scenario, 'coordinate': [stop]})
    p = _loop(world, run)
    try:
        assert _wait(lambda: _state(run)['state'] == 'paused', 40)
        assert len(_calls(world, 'build')) == builds and len(_coord_calls(world)) == 1
    finally:
        p.kill()


@pytest.mark.parametrize('name', ['quick', 'review', 'security', 'full'])
def test_a_check_that_exited_after_the_reap_is_not_started_again(monkeypatch, name):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.r = {'state': 'running', 'rounds': {'build': 1}, 'green': 'h', 'base_sha': 'b', 'security_needed': True,
             'baseline': {'state': 'done'}, 'procs': {name: {'pid': None, 'log': 'x'}}}
    started = []
    run.reap = lambda: None  # the process exits right after this tick's reap
    run.head = lambda: 'h'
    run.checks = lambda: {'full': {'cmd': 'true'}}
    run.gate_state = lambda h: {g: g != name for g in ('quick', 'review', 'security', 'full')}
    run.launch = lambda role, **kw: started.append(role)
    run.start_quick = lambda h: started.append('quick')
    run.start_full = lambda h: started.append('full')
    run.step()
    assert not started and name in run.r['procs']

def test_undelivered_form_rearms_once_and_cancellation_is_final(world, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    supervisor = import_module('supervisor')
    run = _start(world)
    monkeypatch.setenv('FAKE_DIR', str(world[1]))
    supervisor.Run(run).ask('Format?', {'question': 'Format?'})
    old = _state(run)['notification']['id']
    (run / (old + '.asked')).write_text('undelivered')
    supervisor.Run(run).retry_notification()
    new = _state(run)['notification']['id']
    assert new != old and _state(run)['state'] == 'needs_input'
    (run / (new + '.asked')).write_text('cancelled')
    supervisor.Run(run).retry_notification()
    supervisor.Run(run).retry_notification()
    assert _state(run)['notification']['receipt'] == 'cancelled'
    assert len(_lines(world[1] / 'attempts.jsonl')) == 2
    assert _state(run)['state'] == 'needs_input'


def test_product_question_only_runs_disjoint_review_once(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    run = sup.Run.__new__(sup.Run)
    run.r = dict(state='needs_input', form={'question': 'Format?'}, base_sha='base', procs={}, push='each',
                 build_result=dict(head='tip', independent_review=True))
    run.head = lambda: 'tip'
    run.git = lambda *args: ''
    run.checks = lambda: {}
    run.security_triggered = lambda *_: False
    run.reap = lambda: None
    calls = []
    def launch(role, fresh, extra):
        calls.append(role)
        run.r['procs'][role] = {}
    run.launch = launch
    run.step()
    assert run.r['procs']['review']['static_only']
    run.r['procs'].clear()
    run.step()
    assert calls == ['review'] and run.r['state'] == 'needs_input'
    assert not run.gate_state('tip')['review']


def test_pressure_defers_sibling_checks_not_an_idle_run(monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    sup = import_module('supervisor')
    facts = sup._facts()
    run = sup.Run.__new__(sup.Run)
    run.r = {'procs': {'review': {}}}
    monkeypatch.setattr(facts, '_memory_pressure', lambda: True)
    assert not run.can_overlap()
    run.r['procs'].clear()
    assert run.can_overlap()
    run.r['procs']['review'] = {}
    monkeypatch.setattr(facts, '_memory_pressure', lambda: False)
    assert run.can_overlap()


def test_baseline_identity_includes_setup_and_rejects_broken_cache(world, monkeypatch):
    monkeypatch.syspath_prepend(str(SUP.parent))
    import supervisor as sup
    tmp, fake, wt, env = world
    monkeypatch.setattr(sup, 'CACHE', tmp / 'cache')
    config = tmp / 'checks.json'
    config.write_text(json.dumps({'full': {'cmd': 'sh ./suite.sh', 'report': 'report.xml', 'format': 'junit'}}))
    run = sup.Run(_start(world, None, '--checks', str(config)))
    checks = run.checks()
    monkeypatch.setattr(run, 'checks', lambda: checks)
    key = run.baseline_key()
    for field, value in [('install', {'cmd': 'npm ci'}), ('deps', ['other']), ('runtime', 'exit 1')]:
        with monkeypatch.context() as m:
            m.setitem(checks, field, value)
            assert run.baseline_key() != key
    cached = sup.CACHE / 'baselines' / f'{key}.json'
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(dict(kind='tests', passed=['OK'], failed=[], skipped=[], errors=[],
                                      attempt=1, source='revision', exit_code=125)))
    assert not sup._complete_base(cached)
    cached.write_text('{"kind":"tests"}')
    started = []
    monkeypatch.setattr(run, 'spawn', lambda *a, **kw: started.append(a[0]))
    run.start_baseline()
    assert started == ['baseline']
