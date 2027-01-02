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
        load().register(ctx)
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
