"""A cpipe run must not end because the model used final-sounding prose."""
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('completion_plugin', ROOT / '__init__.py')
assert SPEC is not None and SPEC.loader is not None
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    monkeypatch.setenv('HERMES_SESSION_ID', 'owner')
    monkeypatch.delenv('CPIPE_RUN', raising=False)
    monkeypatch.delenv('CPIPE_STEP', raising=False)
    monkeypatch.setitem(sys.modules, 'gateway.session_context', SimpleNamespace(
        bound_session_key=lambda: 'owner-route', get_session_env=lambda name: None))
    path = tmp_path / 'run'
    path.mkdir()
    (path / 'now.md').write_text('## Next\nFix the regression.\n')
    (path / 'spec.md').write_text('# Spec\n')
    results = path / 'results'
    results.mkdir()
    for tree in ('base', 'head'):
        (results / f'check.{tree}.json').write_text(json.dumps(dict(
            exit_code=0, attempt=1, kind='tests', passed=['keeps saved values'], failed=[], errors=[], skipped=[])))
    facts = plugin._facts()
    facts.track(path, 'add', ['verify', 'Keep the saved value'])
    facts.track(path, 'add', ['qa', 'Capture the requested screenshots'])
    facts.active(path)
    (path / 'refusal.txt').write_text('I can\'t help with creating accounts on that service.\n')
    return path, facts


def test_fresh_pending_run_does_not_inherit_an_older_registration(run, monkeypatch):
    path, _ = run
    monkeypatch.setattr(plugin, '_lineage', lambda sid: ['new', 'owner'])
    active = plugin._root() / 'cpipe' / 'active'
    (active / 'new.json').write_text(json.dumps({'pending': plugin.time.time()}))
    assert plugin._pending('new')
    assert plugin._run_dir({'session_id': 'new'}) is None
    assert str(path) not in plugin._pinned({'session_id': 'new'})


def test_selected_recovery_changes_strategy_then_stops(run):
    path, _ = run
    lane = path / '2'
    lane.mkdir()
    (lane / 'brief.md').write_text('# Issue #2')
    (path / 'selected-lanes.json').write_text('["2"]')
    chat = Chat()
    plugin.register(chat)
    for n in range(5):
        chat.turn(str(n), 'Still checking.', prompt='[cpipe watcher] resume')
    assert len(chat.queued) == 2
    assert 'independent' in chat.queued[-1]
    (lane / 'inbox.md').write_text('New decision')
    chat.turn('new', 'Checking.', prompt='[cpipe watcher] resume')
    assert len(chat.queued) == 3


class Chat:
    def __init__(self):
        self.hooks = {}
        self.queued = []
        self.accept = True

    def register_skill(self, *_):
        pass

    def register_hook(self, name, cb):
        self.hooks[name] = cb

    def inject_message(self, text, *, role, session_key):
        assert session_key == 'owner-route'
        assert role == 'user'
        if self.accept:
            self.queued.append(text)
        return self.accept

    def turn(self, turn_id, reply, prompt='Finish it.', post=False):
        # A Codex-style turn calls pre + transform, but not post. Compacted history has no step lines.
        data = dict(session_id='owner', turn_id=turn_id, user_message=prompt, conversation_history=[])
        self.hooks['pre_llm_call'](**data)
        rendered = self.hooks['transform_llm_output'](session_id='owner', turn_id=turn_id, response_text=reply) or reply
        if post and 'post_llm_call' in self.hooks:
            self.hooks['post_llm_call'](**data, assistant_response=rendered)
        return rendered


def test_codex_completion_loop_uses_open_proof_not_status_prose(run, monkeypatch):
    path, facts = run
    monkeypatch.setattr(plugin, '_waiting', lambda *_: True)  # unrelated background job
    chat = Chat()
    plugin.register(chat)
    reply = '## Checks\n\n⚠️ Done except the actual fix and screenshots.'
    assert chat.turn('t1', reply, 'Fix saved values and verify the result on desktop and mobile.', post=True) == (
        reply + '\n\ncpipe queued a follow-up; this is not the final report.')
    assert len(chat.queued) == 1
    wake = chat.queued.pop()
    assert 'Keep the saved value' in wake
    items = {item['text']: item['id'] for item in json.loads((path / 'track.json').read_text())}
    facts.track(path, 'set', [items['Keep the saved value'], 'done', 'base/head comparison'])
    assert 'queued a follow-up' in chat.turn('t2', '✅ Done: I fixed the code.', wake)
    wake = chat.queued.pop()
    assert 'Capture the requested screenshots' in wake
    facts.track(path, 'set', [items['Capture the requested screenshots'], 'done', 'desktop.png and mobile.png'])
    assert 'queued a follow-up' in chat.turn('t3', '✅ Done: skipped writing the report.', wake)
    wake = chat.queued.pop()
    assert 'write the report' in wake
    report = re.sub(r'<[^<>\n]+>', 'written', facts.report(path))
    (path / 'report.md').write_text(report)
    assert facts.check_report(path).startswith('PASS:')
    assert chat.turn('t4', report, wake, post=True) == report
    assert not chat.queued


def test_the_users_stop_is_read_by_the_model_not_a_word_list(run):
    """Any wording: the push after his turn puts his message first, and once the model holds the run
    (`active --hold`), nothing pushes it until he lifts it. Only /stop is read without the model."""
    path, _ = run
    chat = Chat()
    plugin.register(chat)
    for said in ('Please stop the run.', 'hang on, let me look at this first', 'Wait'):
        chat.queued.clear()
        chat.turn(f'stop-{said}', 'Stopping now.', said)
        assert said in chat.queued[-1] and '--hold' in chat.queued[-1]  # the model judges it, with his words
    (path / 'hold.json').write_text(json.dumps({'words': 'hang on, let me look at this first'}))
    chat.queued.clear()
    assert chat.turn('held', 'Held.', 'hang on, let me look at this first') == 'Held.'
    assert not chat.queued
    (path / 'hold.json').unlink()
    assert chat.turn('slash', 'Stopping now.', '/cpipe-stop', post=True) == 'Stopping now.'
    assert not chat.queued
    assert 'queued a follow-up' in chat.turn('finish', 'There is still work to do.', 'Finish everything. Do not stop on a partial fix.')
    assert len(chat.queued) == 1 and 'Finish everything' in chat.queued[-1]
    assert 'Finish everything' not in plugin._their_word(path, '[cpipe watcher] automatic recovery') + 'x'


def test_unrecorded_wait_reconciles_before_relaunch(run, monkeypatch):
    monkeypatch.setitem(sys.modules, 'agent.subagents.registry', SimpleNamespace(list_active_subagents=lambda: []))
    monkeypatch.setitem(sys.modules, 'hermes_cli.goals', SimpleNamespace(
        gather_background_processes=lambda **kw: [{'session_id': 'unrelated', 'notify_on_complete': True}]))
    chat = Chat()
    plugin.register(chat)
    wait = '⏳ 8/11 QA · waiting on screenshots · resumes on its own'
    assert 'queued a follow-up' in chat.turn('wait', wait)
    assert 'Wake:' in chat.queued[-1] and 'Do not duplicate' in chat.queued[-1]


def test_real_approval_or_armed_wait_do_not_restart_the_loop(run, monkeypatch):
    chat = Chat()
    plugin.register(chat)
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'NEEDS-USER: approval to publish')
    request = '⚠️ Approval required to publish.'
    assert request in chat.turn('ask', request)
    assert 'clarify tool' in chat.queued.pop()
    chat.hooks['pre_llm_call'](session_id='owner', turn_id='form', user_message='[cpipe watcher]')
    chat.hooks['post_tool_call'](session_id='owner', tool_name='clarify', result={'outcome': 'cancelled'})
    chat.hooks['transform_llm_output'](session_id='owner', turn_id='form', response_text='Decision pending.')
    assert chat.turn('wake', 'Decision pending.') == 'Decision pending.'
    assert chat.turn('repeat', 'May I run extra QA?') == 'May I run extra QA?'
    assert not chat.queued
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: run QA')
    path, _ = run
    (path / 'now.md').write_text('Wake: proc_1\n')
    monkeypatch.setattr(plugin, '_waiting', lambda sid, ids=(): ids == {'proc_1'})
    wait = '⏳ 8/11 QA · waiting on screenshots · resumes on its own'
    assert chat.turn('wait', wait, post=True) == wait
    assert not chat.queued


def test_questions_are_preserved_but_not_accepted_as_a_form(run, monkeypatch):
    chat = Chat()
    plugin.register(chat)
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'ASK: permission: extra QA | permission: separate PR')
    reply = '❓ Extra QA?\n❓ Separate PR?'
    assert chat.turn('questions', reply).startswith(reply)
    assert 'clarify tool' in chat.queued.pop()
    assert chat.hooks['pre_verify'](session_id='owner', final_response=reply)['action'] == 'continue'


def test_watcher_preserves_details_and_does_not_loop_on_the_same_decision(run, monkeypatch):
    chat = Chat()
    plugin.register(chat)
    gate = ['ASK: permission: mark PR ready']
    monkeypatch.setattr(plugin, '_gate', lambda *_: gate[0])
    detail = '14 checks passed.\n⚠️ One build failed on base too.\n❓ Mark ready?'
    assert chat.turn('initial', detail).startswith(detail)
    wake = chat.queued.pop()
    assert chat.turn('retry', detail, wake).startswith(detail)
    assert chat.turn('plain', detail, '[cpipe watcher] retry').startswith(detail)
    assert not chat.queued
    gate[0] = 'ASK: permission: merge PR'
    assert chat.turn('changed', detail, wake).startswith(detail)
    assert 'clarify tool' in chat.queued.pop()
    gate[0] = 'FIX: verify build'
    assert chat.turn('fix', detail).startswith(detail)
    chat.accept = False
    assert chat.turn('failed', detail).startswith(detail)


def test_refused_wake_is_visible_and_does_not_spend_recovery_budget(run):
    path, _ = run
    chat = Chat()
    plugin.register(chat)
    chat.accept = False
    text = chat.turn('denied', 'Partial fix.', post=True)
    assert text == ('Partial fix.\n\n'
                    'cpipe could not queue its next turn in Hermes. The run is still open.')
    assert not (path / 'watch.txt').exists()
    assert not chat.queued
    chat.accept = True
    assert 'queued a follow-up' in chat.turn('accepted', 'Partial fix.')
    assert len(chat.queued) == 1


def test_saved_provider_blocker_ends_wakes_without_completing_run(run):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    reply = 'Current-base verification remains unverified after the provider refusal.'
    (path / 'now.md').write_text('## Current\nPaused: provider refused account-creation verification; no rerouting.\nRefusal evidence: refusal.txt\n')
    assert plugin._unfinished(session_id='owner', final_response=reply) is None
    chat.accept = False
    assert 'could not queue' in chat.turn('busy', reply, 'Continue')
    chat.accept = True
    assert 'independent' in chat.turn('blocked', reply, 'Continue')
    first = chat.queued.pop()
    assert 'verify-1' in first and 'qa-1' in first and 'never retry' in first
    assert chat.turn('unchanged', 'That item is still blocked.', first) == 'That item is still blocked.'
    assert not chat.queued and facts.gate(path).startswith('FIX:')
    # Updating the human-readable handoff must not turn a refusal into a retry.
    (path / 'now.md').write_text('## Current step\nWaiting for handoff.\nBlocker: provider-refused\nRefusal evidence: refusal.txt\n')
    assert chat.turn('handoff', reply, 'Continue') == reply
    assert not chat.queued
    facts.track(path, 'set', ['qa-1', 'done', 'Independent screenshot reviewed'])
    assert 'independent' in chat.turn('progress', reply, 'Continue')
    assert 'qa-1' not in chat.queued.pop()
    assert chat.turn('stop-loop', reply, 'Continue') == reply
    assert 'verify-1' in facts.gate(path) and not chat.queued
    (path / 'now.md').write_text('## Current\nRun the independent checks.\n## History\nBlocker: provider-refused\nRefusal evidence: refusal.txt\nPaused: provider refused an earlier action.\n')
    assert 'queued a follow-up' in chat.turn('active', reply, 'Continue')


def test_new_independent_requirement_wakes_open_run_without_another_user_turn(run):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    (path / 'now.md').write_text('## Current\nBlocker: provider-refused\nRefusal evidence: refusal.txt\n')
    # A checkpoint written by the previous release had already checked both open IDs.
    (path / 'watch-independent.json').write_text(json.dumps(['qa-1', 'verify-1']))
    review = facts.track(path, 'add', ['review', 'Review the finished diff independently'])
    automatic = '[cpipe watcher] Check the open run after the last result.'
    chat.turn('new-work', 'The task is still open.', automatic)
    assert len(chat.queued) == 1
    follow_up = chat.queued.pop()
    assert review in follow_up and 'never retry it' in follow_up
    assert 'verify-1' in facts.gate(path)

    chat.turn('unchanged', 'Still open.', follow_up)
    assert not chat.queued
    # A reopened item already considered is not a new reason to start the same review loop.
    facts.track(path, 'set', [review, 'done', 'Independent verdict on the frozen diff'])
    chat.turn('verified', 'The independent review is recorded.', automatic)
    assert len(chat.queued) == 1 and review not in chat.queued.pop()
    facts.track(path, 'set', [review, 'open'])
    chat.turn('same-item', 'Still open.', automatic)
    assert not chat.queued


def test_checklist_repair_gets_a_turn_even_when_refusal_and_open_ids_are_unchanged(run):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    (path / 'now.md').write_text('## Instructions\n- [ ] Save the approved screenshots.\n\n'
                                 '## Current\nBlocker: provider-refused\nRefusal evidence: refusal.txt\n')
    (path / 'watch-independent.json').write_text(json.dumps({'seen': ['qa-1', 'verify-1'], 'settled': []}))
    assert 'instruction not on the checklist' in facts.gate(path)
    chat.turn('recovery', 'The run is blocked.', '[cpipe watcher] Automatic continuation.')
    assert len(chat.queued) == 1
    follow_up = chat.queued.pop()
    assert 'Reconcile the untracked instructions' in follow_up and 'never retry it' in follow_up
    chat.turn('unchanged', 'Still open.', follow_up)
    assert not chat.queued


def test_local_evidence_repair_continues_on_results_without_manual_steering(run):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    (path / 'now.md').write_text('## Current\nBlocker: provider-refused\nRefusal evidence: refusal.txt\n')
    (path / 'watch-independent.json').write_text(json.dumps({'seen': ['qa-1', 'verify-1'], 'settled': []}))
    results = path / 'results'
    fresh = (results / 'check.head.json').read_text()
    old = json.loads(fresh)
    del old['exit_code']
    for check in ('first', 'second'):
        (results / f'{check}.head.json').write_text(json.dumps(old))
    automatic = '[cpipe watcher] Automatic continuation.'
    assert 'first.head.json: missing runner evidence' in facts.gate(path)
    chat.turn('recover', 'The run is blocked.', automatic)
    assert len(chat.queued) == 1
    first = chat.queued.pop()
    assert 'first.head.json' in first and 'second.head.json' in first and 'never retry it' in first
    # A real check result arrives, but no checklist rows were added or closed.
    (results / 'first.head.json').write_text(fresh)
    chat.turn('check-completed', 'One result repaired.', '[IMPORTANT: Background process completed.]')
    assert len(chat.queued) == 1
    second = chat.queued.pop()
    assert 'second.head.json' in second and 'first.head.json' not in second
    chat.turn('same-result', 'Still open.', second)
    assert not chat.queued
    (results / 'second.head.json').write_text(fresh)
    chat.turn('last-check-completed', 'Both results repaired.', '[IMPORTANT: Background process completed.]')
    assert len(chat.queued) == 1
    follow_up = chat.queued.pop()
    assert 'verify-1' in follow_up and 'second.head.json' not in follow_up
    chat.turn('no-more-independent-work', 'Only the refused task remains.', follow_up)
    assert not chat.queued
    assert 'verify-1' in facts.gate(path)


def test_finish_question_checks_existing_evidence_without_rearming_refused_work(run, monkeypatch):
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: verify account-creation evidence')
    chat = Chat()
    plugin.register(chat)
    for n in range(plugin.GIVE_UP):
        chat.turn(f'wake-{n}', 'Incomplete.', '[cpipe watcher] automated turn')
    question = 'So what do we do now to finish it?'
    ctx = chat.hooks['pre_llm_call'](session_id='owner', turn_id='q', user_message=question)
    assert 'FIX: verify account-creation evidence' in ctx['context']
    assert 'not new authorization' in ctx['context']
    reply = 'Existing checks do not prove the requested behavior; verification remains blocked.'
    assert chat.turn('q', reply, question) == reply
    assert len(chat.queued) == plugin.GIVE_UP


@pytest.mark.parametrize('prompt', [
    'The missing proof is still yours to obtain.',
    'The policy decision is already recorded; take care of everything it unblocks.',
    'This is dragging. I need the actual outcome, not another checkpoint.',
])
def test_unchanged_gate_pause_gives_user_turn_context_without_restarting_wakes(run, monkeypatch, prompt):
    path, _ = run
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: same gate')
    chat = Chat()
    plugin.register(chat)
    for n in range(plugin.GIVE_UP):
        chat.turn(f'wake-{n}', 'The gate is still blocked.')
    assert len(chat.queued) == plugin.GIVE_UP
    stamp = (path / 'watch.txt').read_text()
    assert stamp.split()[-1] == 'exhausted'

    reply = '## Blockers\n\n1. Missing screenshots.\n2. Circular completion gate.'
    assert chat.turn('paused', reply, '[cpipe watcher] automatic recovery') == (
        reply + f'\n\ncpipe paused after {plugin.GIVE_UP} recovery attempts. Still open: FIX: same gate')
    assert len(chat.queued) == plugin.GIVE_UP
    assert (path / 'watch.txt').read_text() == stamp

    context = chat.hooks['pre_llm_call'](session_id='owner', turn_id='resume', user_message=prompt)
    assert 'FIX: same gate' in context['context']
    assert 'exhausted' in context['context']
    assert chat.turn('resume', 'Still incomplete.', prompt) == 'Still incomplete.'
    assert len(chat.queued) == plugin.GIVE_UP
    assert (path / 'watch.txt').read_text() == stamp
    assert chat.hooks['pre_llm_call'](session_id='owner', user_message='/stop') is None
    assert '--hold' in chat.hooks['pre_llm_call'](session_id='owner', user_message='stop')['context']


def test_exact_valid_report_ends_wakes_even_without_shell_session_id(run, monkeypatch):
    path, facts = run
    for row in facts._items(path): facts.track(path,'set',[row['id'],'done','checked'])
    report = re.sub(r'<[^<>\n]+>', 'written', facts.report(path))
    (path/'report.md').write_text(report)
    monkeypatch.delenv('HERMES_SESSION_ID')
    chat = Chat()
    plugin.register(chat)
    assert 'queued a follow-up' in chat.turn('different','Done, looks good')
    chat.queued.clear()
    assert chat.turn('deliver',report) == report
    assert not chat.queued and not plugin._run_dir({'session_id':'owner'})

def test_users_finish_all_restarts_paused_recovery(run, monkeypatch):
    """Linux report #4: "finish all the remaining" after a pause got one turn, then eight [SILENT] wakes. The model
    reads his words and records `active --resume`, which starts the recovery budget over; no phrase list decides."""
    path, _ = run
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: RESUME 1, RESUME 2')
    chat = Chat()
    plugin.register(chat)
    for n in range(plugin.GIVE_UP + 1):
        chat.turn(f'wake-{n}', '[SILENT]', '[cpipe watcher] automatic recovery')
    assert len(chat.queued) == plugin.GIVE_UP
    said = 'ok now get all of it over the line'
    chat.turn('ignored', 'Lane 1 resumed.', said)
    assert len(chat.queued) == plugin.GIVE_UP  # the model has not recorded what he meant
    (path / 'now.md').write_text(f'## Instructions\n- [ ] "{said}"\n## Next\nx\n')
    (path / 'hold.json').write_text('{"words": "wait"}')
    print(plugin._facts().active(str(path), resume=said))
    assert not (path / 'hold.json').exists() and not (path / 'watch.txt').exists()
    chat.turn('finish', 'Lane 1 resumed.', said)
    assert len(chat.queued) == plugin.GIVE_UP + 1
    assert 'never answer [SILENT]' in chat.queued[-1]
    with pytest.raises(SystemExit):
        plugin._facts().active(str(path), resume='words he never said')


@pytest.mark.parametrize('decision', [False, True])
def test_checkpoint_blocker_only_wakes_for_independent_progress(run, decision, monkeypatch):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    monkeypatch.setattr(plugin, '_ASKED_FOR', {})
    monkeypatch.setattr(plugin, '_ASKED', {})
    if decision:
        facts.note(path, step='Blocked on interface contract decision')
        plugin._clarified('clarify', {'outcome': 'timed_out'}, 'owner')
    else:
        facts.note(path, step='blocked on provider-refused independent review')
        logs = path / 'logs'
        logs.mkdir(exist_ok=True)
        (logs / 'query-review-1.md').write_text('Review')
        log = logs / 'review-1.txt'
        log.write_text('Approval required by host guard')
        assert not plugin._provider_pause(path)
        log.write_text('The provider denied a command.\nsession_id: example\nexit 0')
    assert plugin._unfinished(session_id='owner', final_response='Blocked.') is None
    chat.turn('first', 'Blocked.', '[cpipe watcher] Automatic continuation.')
    assert len(chat.queued) == 1
    msg = chat.queued.pop()
    assert ('documented contracts' if decision else 'never retry it') in msg
    chat.turn('again', 'Still blocked.', msg)
    assert not chat.queued


def test_a_guard_block_reported_as_a_refusal_does_not_stop_the_run(run):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    (path / 'qa.txt').write_text('Approval needed by coordinator: the guard refused `check.sh 100 node -` with the '
                                 'probe on stdin. BLOCKED: this command is too long or complex for the approval guard.\n')
    reply = 'Required independent verification is blocked by a provider refusal.'
    for current in ('## Current\nBlocker: provider-refused\nRefusal evidence: qa.txt\n',
                    '## Current\nBlocker: provider-refused\n',
                    '## Current\nBlocker: provider-refused\nRefusal evidence: missing.txt\n'):
        (path / 'now.md').write_text(current)
        assert not plugin._provider_pause(path)
        follow = plugin._unfinished(session_id='owner', final_response=reply)
        assert follow and follow['action'] == 'continue'
        assert 'not a provider refusal' in follow['message'] and 'smaller commands it can read' in follow['message']
        assert 'never move it into a file' in follow['message']
    (path / 'now.md').write_text('## Current\nBlocker: provider-refused\nRefusal evidence: qa.txt\n')
    automatic = chat.turn('guard', reply, '[cpipe watcher] Automatic continuation.')
    queued = chat.queued.pop()
    assert 'not a provider refusal' in queued and 'never retry it' not in queued
    (path / 'now.md').write_text('## Current\nBlocker: provider-refused\nRefusal evidence: refusal.txt\n')
    assert plugin._provider_pause(path) and plugin._unfinished(session_id='owner', final_response=reply) is None

def test_mixed_questions_survive_dispatch_and_transport_failure(run, monkeypatch):
    path, _ = run
    chat = Chat()
    plugin.register(chat)
    monkeypatch.setattr(plugin, '_ASKED', {})
    monkeypatch.setattr(plugin, '_ASKED_FOR', {})
    gate = "FIX: START 2 (parallel.md, A lane's result) · ASK: lane 1 (#1): choose format"
    monkeypatch.setattr(plugin, '_gate', lambda *_: gate)
    chat.turn('dispatch', 'Checking.')
    wake = chat.queued.pop()
    assert 'refill' in wake and 'clarify tool' in wake
    plugin._clarified('clarify', {'outcome': 'undelivered'}, 'owner')
    assert not plugin._asked('owner', gate)
    plugin._clarified('clarify', {'outcome': 'cancelled'}, 'owner')
    assert plugin._asked('owner', gate)
    plugin._ASKED.clear()
    plugin._ASKED_FOR.clear()
    assert plugin._asked('owner', 'ASK: lane 1 (#1): choose format (parallel.md, Stalled)')
    assert not plugin._asked('owner', 'ASK: lane 1 (#1): choose size')
    assert not plugin._ANSWERED.get('owner')
    chat.turn('dispatch-again', 'Checking.')
    assert 'refill' in chat.queued[-1] and 'clarify tool' not in chat.queued[-1]


def test_recover_only_interrupted_registered_owner_once(run, monkeypatch):
    path, facts = run
    chat = Chat()
    plugin.register(chat)
    monkeypatch.setattr(plugin, '_facts', lambda: facts)
    monkeypatch.setattr(facts, '_session', lambda sid: dict(id=sid, chat=True, ended=None))
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: finish tests')
    chat.hooks['pre_llm_call'](session_id='owner', turn_id='lost', user_message='keep going')
    plugin._recover(chat, 'owner')  # process still alive
    assert not chat.queued
    monkeypatch.setattr(plugin, '_owner_gone', lambda pid: True)
    (path / 'hold.json').write_text('{}')
    plugin._recover(chat, 'owner')
    assert not chat.queued
    (path / 'hold.json').unlink()
    chat.accept = False
    plugin._recover(chat, 'owner')
    chat.accept = True
    plugin._recover(chat, 'other')
    assert not chat.queued
    plugin._recover(chat, 'owner')
    plugin._recover(chat, 'owner')
    assert len(chat.queued) == 1 and 'reconcile' in chat.queued[0].lower()
    chat.turn('normal', 'Still checking.')
    chat.queued.clear()
    plugin._recover(chat, 'owner')
    assert not chat.queued


def test_halt_cancels_recovery_ticket(run):
    chat = Chat()
    plugin.register(chat)
    chat.hooks['pre_llm_call'](session_id='owner', turn_id='interrupted', user_message='continue')
    assert plugin._flight('owner').is_file()
    chat.hooks['agent_loop_stopped'](session_key='owner-route')
    assert not plugin._flight('owner').exists()
    assert not chat.queued


def test_multiple_logical_questions_do_not_share_a_receipt(run, monkeypatch):
    monkeypatch.setattr(plugin, '_ASKED', {})
    monkeypatch.setattr(plugin, '_ASKED_FOR', {})
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'ASK: R1: format')
    plugin._clarified('clarify', {'outcome': 'cancelled'}, 'owner')
    assert plugin._asked('owner', 'ASK: R1: format')
    assert not plugin._asked('owner', 'ASK: R2: scope')
    assert plugin._asked('owner', 'FIX: tests · ASK: R1: format')


def test_only_dispatcher_opens_interactive_lane_decision(run, monkeypatch):
    monkeypatch.setattr(plugin, '_subagent', lambda sid: True)
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'ASK: export format')
    assert plugin._unfinished(session_id='owner', final_response='Decision relayed to parent.') is None


def test_form_receipts_follow_the_questions_not_the_next_gate(run, monkeypatch):
    path, _ = run
    chat = Chat()
    plugin.register(chat)
    questions = ['lane 1 (#1): choose format', 'lane 2 (#2): choose size']
    gate = ['ASK: ' + ' | '.join(questions)]
    monkeypatch.setattr(plugin, '_gate', lambda *_: gate[0])
    call = dict(session_id='owner', tool_name='clarify', tool_call_id='one',
                args={'questions': [{'question': q} for q in reversed(questions)]})
    chat.hooks['pre_tool_call'](**call)
    gate[0] = 'ASK: lane 3 (#3): choose name'
    chat.hooks['post_tool_call'](**call, result={'outcome': 'submitted', 'responses': [
        {'status': 'answered', 'user_response': 'private answer'}, {'status': 'skipped'}]})
    assert 'choose name' in plugin._unfinished(session_id='owner', final_response='Pending')['message']
    plugin._ASKED.clear()
    plugin._ASKED_FOR.clear()
    for question, status in zip(questions, ['open', 'answered']):
        assert plugin._asked('owner', 'ASK: ' + question)
        assert json.loads(plugin._receipt(path, 'owner', 'ASK: ' + question).read_text())['status'] == status
    assert all('private answer' not in p.read_text() for p in (path / 'decisions').iterdir())
    gate[0] += ' | ' + questions[0]
    prompt = plugin._unfinished(session_id='owner', final_response='Pending')['message']
    assert 'choose name' in prompt and 'choose format' not in prompt


def test_repeated_context_is_scoped_and_recoverable(run):
    chat = Chat()
    plugin.register(chat)
    hook = chat.hooks['transform_tool_result']
    args = dict(tool_name='skill_view', args={'name': 'cpipe:run'}, session_id='owner', turn_id='t')
    text = json.dumps({'success': True, 'content': 'long rule ' * 500})
    assert hook(**args, result=text) in (None, text)
    assert len(hook(**args, result=text)) < 300
    assert hook(**args, result=text) in (None, text)
    assert hook(**args, result=text + ' ') in (None, text + ' ')
    for change in [dict(session_id='other'), dict(turn_id='next'), dict(args={'name': 'other'})]:
        assert hook(**(args | change), result=text) in (None, text)


def test_waiting_lanes_use_monitor_without_an_idle_model_retry(run, monkeypatch):
    chat = Chat()
    plugin.register(chat)
    monitors = []
    monkeypatch.setattr(plugin, '_monitor', lambda *args: monitors.append(args))
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'WAIT: lanes 1 running')
    monkeypatch.setattr(plugin, '_waiting', lambda *_: False)
    assert plugin._unfinished(session_id='owner', final_response='⏳ Waiting') is None
    chat.turn('one', '⏳ Waiting')
    assert monitors and not chat.queued


def test_unrelated_form_cannot_silence_live_question(run, monkeypatch):
    chat = Chat()
    plugin.register(chat)
    gate = 'WAIT: lanes active; preserve blockers: lane 2 (#2): choose size'
    monkeypatch.setattr(plugin, '_gate', lambda *_: gate)
    call = dict(session_id='owner', tool_name='clarify', tool_call_id='other',
                args={'questions': [{'question': 'How should the report look?'}]})
    chat.hooks['pre_tool_call'](**call)
    chat.hooks['post_tool_call'](**call, result={'outcome': 'cancelled'})
    assert not plugin._asked('owner', gate)


def test_repeated_completion_does_not_spend_a_retry_or_hide_changes(run, monkeypatch):
    path, _ = run
    chat = Chat()
    plugin.register(chat)
    gate = ['FIX: record proof']
    monkeypatch.setattr(plugin, '_gate', lambda *_: gate[0])
    notice = '[IMPORTANT: Background process proc_123 exited (exit code 0). ' + 'details ' * 50
    chat.turn('first', 'Checking.', notice)
    chat.turn('duplicate', 'Checking again.', notice)
    assert len(chat.queued) == 1
    chat.turn('different', 'Checking.', notice + 'changed result')
    assert len(chat.queued) == 2
    gate[0] = 'ASK: R1: which format?'
    chat.turn('changed', 'Checking.', notice + 'changed result')
    assert 'which format' in chat.queued[2]


def test_checkpoint_does_not_hide_a_second_live_decision(run, monkeypatch):
    path, facts = run
    facts.note(path, step='Blocked on interface contract decision')
    plugin._clarified('clarify', {'outcome': 'timed_out'}, 'owner')
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'ASK: lane 4 (#4): choose size')
    assert 'choose size' in plugin._unfinished(session_id='owner', final_response='Pending')['message']


def test_form_distinguishes_repeated_labels_in_parallel_lanes(run, monkeypatch):
    path, facts = run
    monkeypatch.setattr(facts, 'lanes', lambda *a, **kw: 'ASK lane 1 (#1): R1: format | R2: size\nASK lane 2 (#2): R1: other')
    gate = facts._batch_gate(path)
    monkeypatch.setattr(plugin, '_gate', lambda *_: gate)
    assert plugin._bind_form('owner', [{'question': 'Lane 2 R1?'}, {'question': 'Lane 1 R2?'},
                                      {'question': 'Lane 3 R2?'}]) == [
        plugin._receipt(path, 'owner', 'ASK: lane 2 (#2): R1: other'),
        plugin._receipt(path, 'owner', 'ASK: lane 1 (#1): R2: size'), None]


def test_real_checkpoint_question_matches_without_internal_path(run, monkeypatch):
    path, facts = run
    facts.note(path, step='Blocked on interface contract decision')
    monkeypatch.setattr(plugin, '_gate', lambda *_: 'FIX: pending')
    assert plugin._bind_form('owner', [{'question': 'Interface contract decision: which format?'}]) == [
        plugin._receipt(path, 'owner', plugin._checkpoint_question(path))]
    assert plugin._bind_form('owner', [{'question': 'Send a summary?'}]) == [None]
