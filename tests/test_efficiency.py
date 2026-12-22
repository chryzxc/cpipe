"""Cheap coordination without weaker delivery evidence: launcher validation, honest check status, honest report."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import types

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


facts = load('efficiency_facts', ROOT / 'skills/run/bin/cpipe.py')
plugin = load('efficiency_plugin', ROOT / '__init__.py')


@pytest.fixture(autouse=True)
def isolated_host(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path / 'home'))
    for key in ('HERMES_SESSION_ID', 'CPIPE_RUN', 'CPIPE_STEP'):
        monkeypatch.delenv(key, raising=False)


def launch(tmp_path, *fields):
    binary = tmp_path / 'hermes'
    binary.write_text(f'#!/bin/sh\ntouch "{tmp_path}/started"\nprintf "arg: %s\\n" "$@"\necho session_id: fixture\n')
    binary.chmod(0o755)
    env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}')
    return subprocess.run(['sh', str(ROOT / 'skills/run/bin/step.sh'), *fields], text=True,
                          capture_output=True, env=env, timeout=20)


def test_explicit_resume_new_requires_validation(tmp_path):
    run = tmp_path / 'run'; run.mkdir()
    (run / 'brief-plan-1.md').write_text('Plan this task.')
    result = launch(tmp_path, str(run), str(tmp_path), 'plan', '1', '10', '10', 'chat', '--resume', 'new')
    assert result.returncode == 2
    assert not (tmp_path / 'started').exists()


@pytest.mark.parametrize('who,extra', [
    (['hermes', 'chat'], []),
    (['hermes', '-p', 'planner', 'chat'], []),
    (['chat'], []),
    (['-p', 'planner'], []),
    (['hermes', '--profile', 'planner', 'chat'], []),
    (['hermes', 'chat'], ['--resume', 'earlier', '--reasoning', 'high']),
    (['hermes', '-p', 'planner', 'chat'], ['-m', 'chosen', '--resume', 'earlier', '--provider', 'chosen-provider']),
    (['hermes', 'chat'], ['--resume', 'earlier', '--model', 'chosen']),
    (['hermes', 'chat'], ['--model', 'chosen', '--provider', 'chosen-provider']),
])
def test_launcher_accepts_every_documented_form(tmp_path, who, extra):
    run = tmp_path / 'run'; run.mkdir()
    (run / 'brief-plan-1.md').write_text('Plan this task.')
    result = launch(tmp_path, str(run), str(tmp_path), 'plan', '1', '10', '10', *who, *extra)
    assert result.returncode == 0, result.stdout + result.stderr
    log = (run / 'logs/plan-1.txt').read_text()
    assert log.count('arg: chat\n') == 1
    if '--resume' in extra:
        assert 'arg: --resume\narg: earlier\n' in log
        assert 'arg: chosen' not in log
        assert not {'arg: -m', 'arg: --model', 'arg: --provider'}.intersection(log.splitlines())
    elif '--model' in extra:
        assert 'arg: --model\narg: chosen\narg: --provider\narg: chosen-provider\n' in log
    assert ('arg: --run-budget\n' in log) == ('--resume' not in extra)


@pytest.mark.parametrize('fields', [
    ['plan', 'one', '10', '10', 'hermes', 'chat'],
    ['plan', '1', 'hermes', '10', 'chat'],
    ['plan', '1', '10', '0', 'hermes', 'chat'],
    ['../plan', '1', '10', '10', 'hermes', 'chat'],
    ['plan', '1', '10', '10', 'hermes', '-p'],
    ['plan', '1', '10', '10', 'hermes', 'chat', '--resume'],
    ['plan', '1', '10', '10', 'hermes', 'chat', '--query-file', 'wrong'],
    ['plan', '1', '10', '10', 'hermes', 'chat', '-m', '--provider', 'wrong'],
    ['plan', '1', '10', '10', 'hermes', 'chat', '--resume', ''],
    ['plan', '1', '10', '10', 'hermes', 'chat', '--run-budget', '0'],
    ['plan', '1', '10', '00', 'hermes', 'chat'],
    ['plan', '1', '10'],
])
def test_launcher_rejects_a_malformed_launch_before_any_session(tmp_path, fields):
    run = tmp_path / 'run'; run.mkdir()
    result = launch(tmp_path, str(run), str(tmp_path), *fields)
    assert result.returncode == 2 and 'usage: step.sh' in result.stderr
    assert not (tmp_path / 'started').exists() and not (run / 'logs').exists()


def test_launcher_rejects_a_missing_run_dir(tmp_path):
    result = launch(tmp_path, str(tmp_path / 'absent'), str(tmp_path), 'plan', '1', '10', '10', 'hermes', 'chat')
    assert result.returncode == 2 and 'run dir not found' in result.stderr


def test_launcher_does_not_overwrite_or_relaunch_an_existing_round(tmp_path):
    run = tmp_path / 'run'; run.mkdir()
    brief = run / 'brief-plan-1.md'
    brief.write_text('Read the callers.')
    args = (str(run), str(tmp_path), 'plan', '1', '10', '10', 'hermes', 'chat')
    assert launch(tmp_path, *args).returncode == 0
    log = run / 'logs/plan-1.txt'
    original = log.read_text()
    brief.write_text('Same round with unrelated replacement.')
    result = launch(tmp_path, *args)
    assert result.returncode == 2 and 'round already recorded' in result.stderr
    assert log.read_text() == original
    assert 'Read the callers.' in (run / 'logs/query-plan-1.md').read_text()


def test_launcher_refuses_a_review_past_its_cap_before_any_session(tmp_path):
    run = tmp_path / 'run'; (run / 'logs').mkdir(parents=True)
    for n in (1, 2):
        (run / 'logs' / f'query-review-{n}.md').write_text('earlier review')
    (run / 'brief-review-3.md').write_text('Confirm the fix.')
    result = launch(tmp_path, str(run), str(tmp_path), 'review', '3', '10', '10', 'hermes', 'chat')
    assert result.returncode == 3 and 'CAP: review has run 2 times' in result.stderr
    assert not (run / 'logs/query-review-3.md').exists() and not (run / 'logs/review-3.txt').exists()
    assert not (tmp_path / 'started').exists()


def test_board_work_uses_separate_profile_launches_under_the_same_tracker(tmp_path):
    for lane, role, round_, profile in [(1, 'build', 1, 'builder'), (1, 'build', 2, 'builder'),
                                        (2, 'review', 1, 'reviewer')]:
        run = tmp_path / f'lane-{lane}'
        run.mkdir(exist_ok=True)
        (run / 'now.md').write_text('## Execution mode\nBoard: default\nTracking card: t_1234abcd\n')
        (run / f'brief-{role}-{round_}.md').write_text('Check the scoped example.')
        args = ['--resume', 'earlier-build'] if round_ == 2 else []
        result = launch(tmp_path, str(run), str(tmp_path), role, str(round_), '10', '10', '-p', profile, *args)
        assert result.returncode == 0, result.stdout + result.stderr
        query = (run / 'logs' / f'query-{role}-{round_}.md').read_text()
        assert 'Tracking card: default/t_1234abcd' in query
        assert 'Do not create or mutate any board card' in query
        log = (run / 'logs' / f'{role}-{round_}.txt').read_text()
        assert f'arg: {profile}\n' in log and 'arg: chat\n' in log and 'arg: kanban\n' not in log
        assert ('arg: earlier-build\n' in log) == bool(args)


@pytest.mark.parametrize('role', ['plan-review', 'custom_review'])
def test_launcher_does_not_restrict_a_users_role_names(tmp_path, role):
    run = tmp_path / 'run'; run.mkdir()
    (run / f'brief-{role}-1.md').write_text('Review the plan.')
    result = launch(tmp_path, str(run), str(tmp_path), role, '1', '10', '10', 'hermes', 'chat')
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('code', [0, 7, 124, 127])
def test_check_helper_exits_with_the_checks_own_status(tmp_path, code):
    command = tmp_path / 'check'
    command.write_text(f'#!/bin/sh\necho summary\necho diagnostic >&2\nexit {code}\n')
    command.chmod(0o755)
    log = tmp_path / 'logs/check.txt'
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/check.sh'), '10', str(log), str(command)],
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == code
    assert f'exit {code}' in result.stdout
    assert log.read_text() == f'summary\ndiagnostic\nexit {code}\n'


def test_check_helper_rejects_missing_arguments(tmp_path):
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/check.sh'), '10', str(tmp_path / 'x.txt')],
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 2 and 'usage: check.sh' in result.stderr


def test_check_helper_really_times_out_a_hanging_check(tmp_path):
    command = tmp_path / 'hang'
    command.write_text('#!/bin/sh\nsleep 60\n')
    command.chmod(0o755)
    log = tmp_path / 'timeout.txt'
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/check.sh'), '1', str(log), str(command)],
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == 124 and log.read_text().endswith('exit 124\n')


def test_check_does_not_start_if_its_log_cannot_be_written(tmp_path):
    command = tmp_path / 'check'
    marker = tmp_path / 'started'
    command.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
    command.chmod(0o755)
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/check.sh'), '10', str(tmp_path), str(command)],
                            text=True, capture_output=True, timeout=15)
    assert result.returncode != 0 and not marker.exists()


def prepared(run, step='qa'):
    (run / 'spec.md').write_text('# Spec\n')
    (run / 'results').mkdir()
    result = dict(exit_code=0, attempt=1, kind='tests', passed=['regression'], failed=[], errors=[], skipped=[])
    for tree in ('base', 'head'):
        (run / f'results/unit.{tree}.json').write_text(json.dumps(result))
    return facts.track(run, 'add', [step, 'Visible scrolling is smooth'])


def test_a_requirement_the_machine_could_not_run_is_not_reported_as_done(tmp_path):
    ident = prepared(tmp_path)
    facts.track(tmp_path, 'set', [ident, 'skip', 'machine: no isolated app instance to scroll'])
    assert facts.gate(tmp_path).startswith('PASS')  # the loop is finished: nothing more this machine can do
    skeleton = facts.report(tmp_path)
    assert skeleton.startswith(f'⚠️ Done except not verified here ({ident}): ')
    assert 'Visible scrolling is smooth | machine: no isolated app instance to scroll' in skeleton
    filled = re.sub(r'<[^<>\n]+>', 'written', skeleton)
    (tmp_path / 'report.md').write_text(filled.replace('⚠️ Done except not verified', '✅ Done'))
    assert facts.check_report(tmp_path).startswith('FIX:')
    (tmp_path / 'report.md').write_text(filled)
    assert facts.check_report(tmp_path).startswith('PASS')


def test_a_verified_requirement_still_reports_done(tmp_path):
    ident = prepared(tmp_path)
    facts.track(tmp_path, 'set', [ident, 'done', 'before/after scroll comparison: qa/scroll.txt'])
    assert facts.report(tmp_path).startswith('✅ Done: ')


@pytest.mark.parametrize('checks,note', [
    (None, 'CI not recorded'), ([], 'no checks reported'), ([{'name': 'unit', 'bucket': 'pass'}], 'unit pass'),
])
def test_the_gate_names_what_it_read_about_ci(tmp_path, checks, note):
    ident = prepared(tmp_path)
    facts.track(tmp_path, 'set', [ident, 'done', 'compared live'])
    if checks is not None:
        (tmp_path / 'results/ci.json').write_text(json.dumps(checks))
    assert facts.gate(tmp_path).endswith(note)


@pytest.mark.parametrize('resume', [False, True])
def test_every_brief_points_at_the_acceptance_contract(tmp_path, resume):
    (tmp_path / 'brief-build-1.md').write_text('Fix only the named regression.')
    (tmp_path / 'now.md').write_text('## Instructions\n- [ ] Preserve existing behavior\n')
    query = facts.brief(str(tmp_path), '/worktree', 'build', 1, resume=resume)
    assert f'{tmp_path}/spec.md' in query and f'{tmp_path}/plan.md' in query
    assert 'not-verified' in query and 'Fix only the named regression.' in query
    assert query.count('Preserve existing behavior') == 1
    assert 'do not retry, rephrase or reroute' in query and 'user-safe summary' in query


def test_the_watcher_stops_after_give_up_identical_nudges(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, 'gateway.session_context',
                        types.SimpleNamespace(get_session_env=lambda _: None))
    monkeypatch.setattr(plugin, '_run_dir', lambda _: tmp_path)
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: R1')
    monkeypatch.setattr(plugin, '_waiting', lambda _: False)
    monkeypatch.setattr(plugin, '_subagent', lambda _: False)
    (tmp_path / 'track.json').write_text('[]')
    sent = []
    ctx = types.SimpleNamespace(inject_message=lambda text, **_: sent.append(text) or True)
    history = [{'role': 'user', 'content': plugin.START.format(skill='s', root='r') + 'fix it'}]
    for _ in range(12):
        history.extend([{'role': 'user', 'content': 'go'}, {'role': 'assistant', 'content': 'Still pending.'}])
        plugin._watch(ctx, session_id='s', user_message='go', assistant_response='Still pending.',
                      conversation_history=history)
    assert len(sent) == plugin.GIVE_UP
    assert 'no change in the gate or the checklist' in sent[plugin.STUCK_AT - 1]
    assert 'no change in the gate' not in sent[0]


def test_watcher_does_not_treat_rewording_or_retry_logs_as_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, '_run_dir', lambda _: tmp_path)
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: R1 remains open')
    monkeypatch.setattr(plugin, '_subagent', lambda _: False)
    sent = []
    monkeypatch.setattr(plugin, '_queue', lambda *args: sent.append(args[-1]) or True)
    for n in range(plugin.GIVE_UP + 2):
        (tmp_path / 'track.json').write_text(json.dumps([{'id': 'R1', 'status': 'open',
            'text': f'Same item, wording {n}', 'evidence': f'Still failing, phrasing {n}', 'misses': {str(n): 'same'}}]))
        plugin._watch(None, session_id='s', turn_id=str(n), user_message='go', assistant_response='Still pending.')
    assert len(sent) == plugin.GIVE_UP


def test_read_only_route_needs_grounded_checklist_but_no_build(tmp_path):
    (tmp_path / 'now.md').write_text('## Execution mode\nRoute: inspect · locate the active configuration reader\n')
    assert facts.gate(tmp_path).startswith('FIX:')
    item = facts.track(tmp_path, 'add', ['inspect', 'Find active configuration reader'])
    facts.track(tmp_path, 'set', [item, 'done', 'src/config.py:22 reads the project config before defaults'])
    assert facts.gate(tmp_path).startswith('PASS:')
    assert facts.gate(tmp_path, before_ready=True).startswith('FIX:')
    assert '## Run graph' not in facts.report(tmp_path)
    facts.track(tmp_path, 'add', ['build', 'Change the config reader'])
    assert facts.gate(tmp_path).startswith('FIX:')


def test_bounded_edit_still_needs_check_results(tmp_path):
    (tmp_path / 'now.md').write_text('## Execution mode\nRoute: bounded · one local edit\n')
    item = facts.track(tmp_path, 'add', ['build', 'Verify the corrected spelling'])
    (tmp_path / 'spec.md').write_text('# Spec\n')
    facts.track(tmp_path, 'set', [item, 'done', 'diff reviewed'])
    assert 'no check results' in facts.gate(tmp_path)


def test_implemented_is_not_verified(tmp_path):
    ident = prepared(tmp_path)
    facts.track(tmp_path, 'set', [ident, 'implemented', 'Layout request removed; live QA is next'])
    assert ident in facts.track(tmp_path, 'open', [])
    assert facts.gate(tmp_path).startswith('FIX:')
    assert facts.report(tmp_path).startswith('not ready')
    facts.track(tmp_path, 'set', [ident, 'not-verified', 'machine: no isolated simulator'])
    assert facts.report(tmp_path).startswith('⚠️ Done except not verified here')


def test_unverified_is_only_for_a_machine_limitation(tmp_path):
    ident = prepared(tmp_path)
    with pytest.raises(SystemExit, match='machine:'):
        facts.track(tmp_path, 'set', [ident, 'not-verified', 'Too much work'])


def test_gate_cannot_call_unknown_or_baseline_failing_ci_green(tmp_path):
    ident = prepared(tmp_path)
    facts.track(tmp_path, 'set', [ident, 'done', 'Compared live'])
    path = tmp_path / 'results/ci.json'
    path.write_text('[{"name":"unit","bucket":"unrecognized"}]')
    assert facts.gate(tmp_path).endswith('unit unrecognized')
    path.write_text('[{"name":"unit","bucket":"fail"}]')
    (tmp_path / 'results/ci-base.json').write_text(path.read_text())
    verdict = facts.gate(tmp_path)
    assert verdict.startswith('PASS:') and verdict.endswith('unit fail')  # advisory, not falsely called baseline


def test_duplicate_callback_is_not_a_new_watch_turn(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, 'gateway.session_context',
                        types.SimpleNamespace(get_session_env=lambda _: None))
    monkeypatch.setattr(plugin, '_run_dir', lambda _: tmp_path)
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: R1')
    monkeypatch.setattr(plugin, '_waiting', lambda _: False)
    monkeypatch.setattr(plugin, '_subagent', lambda _: False)
    (tmp_path / 'track.json').write_text('[]')
    sent = []
    ctx = types.SimpleNamespace(inject_message=lambda text, **_: sent.append(text) or True)
    history = [{'role': 'user', 'content': plugin.START.format(skill='s', root='r') + 'fix it'}]
    for _ in range(4):
        plugin._watch(ctx, session_id='s', user_message='go', assistant_response='Still pending.',
                      conversation_history=history)
    assert len(sent) == 1
    history.extend([{'role': 'assistant', 'content': 'Still pending.'}, {'role': 'user', 'content': sent[-1]}])
    plugin._watch(ctx, session_id='s', user_message='go', assistant_response='Still pending.',
                  conversation_history=history)
    assert len(sent) == 2


@pytest.mark.parametrize('seconds', ['0', '00', '-1', 'not-a-time'])
def test_check_helper_rejects_an_unbounded_timeout(tmp_path, seconds):
    result = subprocess.run(['sh', str(ROOT / 'skills/run/bin/check.sh'), seconds,
                             str(tmp_path / 'log'), 'true'], text=True, capture_output=True, timeout=10)
    assert result.returncode == 2


def test_implemented_outcomes_survive_context_compaction(tmp_path, monkeypatch):
    ident = prepared(tmp_path)
    facts.track(tmp_path, 'set', [ident, 'implemented', 'Code changed; live check is still owed'])
    monkeypatch.setattr(plugin, '_run_dir', lambda _: tmp_path)
    monkeypatch.setattr(plugin, '_run_git', lambda _: tmp_path)
    monkeypatch.setattr(plugin, '_rules', lambda _: [])
    assert f'{ident} Visible scrolling is smooth' in plugin._pinned({'session_id': 'fixture'})
