import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest


def load():
    spec = importlib.util.spec_from_file_location('delivery_plugin', Path(__file__).parents[1] / '__init__.py')
    assert spec and spec.loader
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    return plugin


@pytest.fixture
def chat(monkeypatch, tmp_path):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.delenv('CPIPE_STEP', raising=False)
    monkeypatch.setitem(sys.modules, 'gateway', types.ModuleType('gateway'))
    monkeypatch.setitem(sys.modules, 'gateway.session_context', types.SimpleNamespace(
        get_session_env=lambda k: 'owner' if k == 'HERMES_SESSION_ID' else None))
    def start():
        tools, hooks = {}, {}
        ctx = types.SimpleNamespace(register_tool=lambda **kw: tools.update({kw['name']: kw['handler']}),
                                    register_hook=lambda name, fn: hooks.update({name: fn}))
        commands = {}
        ctx.register_command = lambda name, fn, **kw: commands.update({name: fn})
        hooks['sent'] = []
        ctx.inject_message = lambda text, **kw: hooks['sent'].append((text, kw)) or True
        load().register(ctx)
        hooks.update(commands)
        assert 'cpipe_delivery' in tools
        def call(action='show', **args):
            return json.loads(tools['cpipe_delivery'](dict(action=action, **args)))
        return call, hooks
    return start


def test_delivery_survives_restart_and_requires_all_proof(chat):
    call, _ = chat()
    initial = call('plan', target='project/branch', revision='base..one', outcomes=['merge', 'close'],
                   cases=['save', 'denied'], independent=True)
    call, _ = chat()
    assert call() == initial
    assert call('finish', token=initial['token'])['error']
    assert call('record', token=initial['token'], proof={'merge': 'merged'})['error']
    result = call('record', token=initial['token'], proof={'save': 'integration #1', 'denied': 'integration #2',
                  'owner-review': 'checked callers', 'independent-review': 'approved at one'})
    assert result['missing'] == ['merge', 'close']
    assert call('record', token=initial['token'], proof={'merge': 'old'})['error']
    merged = call('record', token=result['token'], proof={'merge': 'verified remote sha'})
    assert call('finish', token=merged['token'])['error']
    closed = call('record', token=merged['token'], proof={'close': 'read back done'})
    assert call('finish', token=closed['token'])['status'] == 'complete'


def test_guard_bounded_and_pause(chat):
    call, hooks = chat()
    def begin(turn, message):
        return hooks['pre_llm_call'](session_id='owner', turn_id=turn, user_message=message)
    def check():
        return hooks['pre_verify'](session_id='owner', final_response='done')
    begin('one', 'Engineer v2: fix')
    assert check()['action'] == 'continue'
    assert not check()
    state = call('plan', target='branch', revision='a..b', independent=False, cases=['save'], outcomes=['push'])
    assert check()['action'] == 'continue'
    assert not check()
    assert 'incomplete' in hooks['transform_llm_output'](session_id='owner', turn_id='one', response_text='done')
    call, hooks = chat()
    assert 'cpipe_delivery' in begin('two', 'new question')['context']
    assert not check()  # unrelated turns never auto-continue
    state = call('pause', token=state['token'], reason='native approval blocked')
    assert not check()
    assert call('finish', token=state['token'])['error']
    state = call('resume', token=state['token'])
    assert check()['action'] == 'continue'
    begin('three', '/stop')
    assert not check()


def test_invalidated_evidence(chat):
    call, _ = chat()
    state = call('plan', target='app', revision='a..b', independent=True, cases=['normal'], outcomes=['push'])
    state = call('record', token=state['token'], proof={'normal': 'test', 'owner-review': 'diff', 'independent-review': 'ok'})
    state = call('extend', token=state['token'], cases=['legacy'])
    assert state['missing'] == ['legacy', 'owner-review', 'independent-review', 'push']
    state = call('revise', token=state['token'], revision='a..c')
    assert not state['proof'] and 'normal' in state['missing']
    assert call('record', token=state['token'], proof={'normal': '  '})['error']
    assert call('plan', target='replace')['error']


def test_compaction_and_fork(chat, monkeypatch, tmp_path):
    import sqlite3
    call, _ = chat()
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('CREATE TABLE sessions(id, parent_session_id, model_config)')
        db.executemany('INSERT INTO sessions VALUES(?,?,?)', [('owner', None, '{}'), ('next', 'owner', '{}'),
                       ('child', 'owner', '{"_delegate_from":"owner"}')])
    state = call('plan', target='app', revision='a..b', independent=True, cases=['normal'], outcomes=['push'])
    session = sys.modules['gateway.session_context']
    monkeypatch.setattr(session, 'get_session_env', lambda k: 'next')
    assert call() == state
    monkeypatch.setattr(session, 'get_session_env', lambda k: 'child')
    assert 'token' not in call()
    monkeypatch.setattr(session, 'get_session_env', lambda k: 'stranger')
    assert call()['status'] == 'empty'


def test_stale_complete_and_inspection(chat):
    call, hooks = chat()
    state = call('plan', target='repo', revision='a..b', cases=['qa'], outcomes=['release'], independent=False)
    state = call('record', token=state['token'], proof={'qa': 'test', 'owner-review': 'checked'})
    state = call('record', token=state['token'], proof={'release': 'read back release'})
    call('finish', token=state['token'])
    hooks['pre_llm_call'](session_id='owner', turn_id='next', user_message='Engineer v2: inspect')
    assert call()['status'] == 'complete'
    assert hooks['pre_verify'](session_id='owner')['action'] == 'continue'
    assert call('inspect')['status'] == 'untracked'
    assert not hooks['transform_llm_output'](session_id='owner', turn_id='next', response_text='review')


def test_evidence_regression_reopens_review(chat):
    call, _ = chat()
    state = call('plan', target='repo', revision='a..b', cases=['qa'], outcomes=['release'], independent=False)
    state = call('record', token=state['token'], proof={'qa': 'test', 'owner-review': 'checked'})
    state = call('invalidate', token=state['token'], reason='failed rerun')
    assert state['missing'] == ['qa', 'owner-review', 'release']
    assert state['invalidated'] == 'failed rerun'
    assert call('record', token=state['token'], revision='a..c', proof={'qa': 'stale'})['error']
    assert call('inspect')['error']


def plan(call):
    return call('plan', target='repo', revision='a..b', cases=['qa'], outcomes=['release'], independent=False)


@pytest.mark.parametrize('edge', ['_branched_from', '_reset_from'])
def test_separate_chat(chat, monkeypatch, tmp_path, edge):
    import sqlite3
    call, _ = chat()
    state = plan(call)
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('CREATE TABLE sessions(id, parent_session_id, model_config)')
        db.execute('INSERT INTO sessions VALUES(?,?,?)', ('other', 'owner', json.dumps({edge: 'owner'})))
    monkeypatch.setattr(sys.modules['gateway.session_context'], 'get_session_env', lambda k: 'other')
    assert call()['status'] == 'empty'
    assert 'error' in call('pause', token=state['token'], reason='not mine')


def test_routed_home(chat, monkeypatch, tmp_path):
    call, hooks = chat()
    other = tmp_path / 'profiles' / 'other'
    monkeypatch.setitem(sys.modules, 'hermes_constants', types.SimpleNamespace(get_hermes_home=lambda: other))
    state = plan(call)
    assert (other / 'cpipe/delivery.sqlite3').is_file()
    assert not (tmp_path / 'cpipe/delivery.sqlite3').exists()
    monkeypatch.setattr(sys.modules['hermes_constants'], 'get_hermes_home', lambda: tmp_path)
    assert call()['status'] == 'empty'
    assert not hooks['pre_verify'](session_id='owner')


def test_stop_and_passive_read(chat):
    call, hooks = chat()
    hooks['pre_llm_call'](session_id='owner', turn_id='a', user_message='Engineer v2: test')
    plan(call)
    hooks['agent_loop_stopped'](session_id='owner')
    assert not hooks['pre_verify'](session_id='owner')
    hooks['pre_llm_call'](session_id='owner', turn_id='b', user_message='other question')
    assert call()['status'] == 'active'
    assert not hooks['pre_verify'](session_id='owner')
    assert not hooks['transform_llm_output'](session_id='owner', turn_id='b', response_text='unrelated')
    assert 'paused' in hooks['cpipe-stop']('')
    assert call()['status'] == 'paused'


def test_key_only_interrupt(chat, monkeypatch):
    monkeypatch.setattr(sys.modules['gateway.session_context'], 'get_session_env',
                        lambda k: 'owner' if k == 'HERMES_SESSION_ID' else 'route')
    call, hooks = chat()
    hooks['pre_llm_call'](session_id='owner', turn_id='a', user_message='Engineer v2: test')
    plan(call)
    hooks['agent_loop_stopped'](session_key='route')
    assert not hooks['pre_verify'](session_id='owner')


@pytest.mark.parametrize('depth', [1, 50, 120])
def test_compacted_delivery_guard(chat, tmp_path, monkeypatch, depth):
    import sqlite3
    call, hooks = chat()
    ids = ['owner'] + [f'next-{i}' for i in range(depth)]
    with sqlite3.connect(tmp_path / 'state.db') as db:
        db.execute('CREATE TABLE sessions(id PRIMARY KEY, parent_session_id, model_config)')
        db.executemany("INSERT INTO sessions VALUES(?, ?, '{}')", zip(ids, [None] + ids))
    hooks['pre_llm_call'](session_id='owner', turn_id='a', user_message='Engineer v2: task')
    state = plan(call)
    monkeypatch.setattr(sys.modules['gateway.session_context'], 'get_session_env', lambda k: ids[-1])
    assert call() == state
    assert plan(call).get('error')
    hooks['pre_llm_call'](session_id=ids[-1], turn_id='a', user_message='compacted')
    assert hooks['pre_verify'](session_id=ids[-1])['action'] == 'continue'
    assert not hooks['pre_verify'](session_id='owner')
    assert 'incomplete' in hooks['transform_llm_output'](session_id=ids[-1], turn_id='a', response_text='done')
    assert not hooks['pre_verify'](session_id='owner')


def test_first_failed_mutation(chat):
    call, _ = chat()
    assert call('finish')['error']
    assert call()['status'] == 'empty'

def test_surface(chat, tmp_path):
    call, hooks = chat()
    assert {k for k in hooks if k.startswith('cpipe')} == {'cpipe', 'cpipe-parallel', 'cpipe-spec', 'cpipe-stop'}
    for raw in ('--classic task', '--budget small task', '--restart build', 'merge', 'skip qa', 'resume'):
        assert hooks['cpipe'](raw)
    assert not hooks['sent']
    hooks['cpipe']('--kanban --parallel --inherit task  one')
    hooks['cpipe-spec']('design')
    assert len(hooks['sent']) == 2
    for text, kw in hooks['sent']:
        assert text.startswith('Engineer v2:') and 'Mandatory second pass' in text
        assert kw == {'role': 'user', 'session_key': 'owner'}
    assert hooks['sent'][0][0].endswith('task  one')
    assert 'Kanban' in hooks['sent'][0][0]
    assert 'agreement' in hooks['sent'][1][0]
    assert not (tmp_path / 'cpipe').exists()


def test_standalone_prompt(monkeypatch, tmp_path):
    plugin = load()
    monkeypatch.setattr(plugin, 'SKILL', tmp_path / 'absent')
    assert 'Mandatory second pass' in plugin._engineer_prompt(set())
    assert 'cpipe_delivery' in plugin._engineer_prompt(set())
    body = (Path(__file__).parents[1] / 'skills/run/SKILL.md').read_text().split('# Engineer v2', 1)[1].strip()
    assert body == plugin.ENGINEER.strip()


def test_guarded_long_log(tmp_path):
    import subprocess
    wrapper = Path(__file__).parents[1] / 'skills/run/bin/check.sh'
    log = tmp_path / 'build-test.log'
    result = subprocess.run(['sh', str(wrapper), '20', str(log), sys.executable, '-c',
                             'print("x" * 9000); raise SystemExit(7)'], text=True, capture_output=True)
    assert result.returncode == 7 and log.stat().st_size > 9000
    assert result.stdout.endswith('exit 7\n') and len(result.stdout) <= 4096
