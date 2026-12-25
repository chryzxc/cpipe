"""The plugin's ready/merge check: a PR ships only at a reviewed head, also after its run reported (the #6101 miss).

#6101: the run reported, Christian asked for one more fix, the chat committed it and ran `gh pr ready`, and a review
he asked for afterwards found regressions in that commit. The run's own gate never saw the chat's later commands.
"""
import importlib.util
import json
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('ship_plugin', ROOT / '__init__.py')
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def _git(cwd, *a, **env):
    return subprocess.run(['git', '-C', str(cwd), *a], check=True, capture_output=True, text=True,
                          env={**__import__('os').environ, **env}).stdout.strip()


_actual_lineage = plugin._lineage


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repo with a cpipe worktree whose run dir sits in .git/worktrees/<name>/cpipe, as on Linux."""
    monkeypatch.setenv('HERMES_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('CPIPE_STEP', raising=False)
    monkeypatch.delenv('CPIPE_RUN', raising=False)
    monkeypatch.setattr(plugin, '_lineage', lambda sid, **kw: [sid])
    plugin._SAID.clear()
    repo, wt = tmp_path / 'repo', tmp_path / 'wt'
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    (repo / 'app.js').write_text('one\n')
    _git(repo, 'add', '.')
    _git(repo, '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', 'base')
    _git(repo, 'worktree', 'add', '-q', '-b', 'fix', str(wt))
    run = Path(_git(wt, 'rev-parse', '--absolute-git-dir')) / 'cpipe'
    (run / 'logs').mkdir(parents=True)
    (run / 'spec.md').write_text('# spec\n')
    return wt, run


def _commit(wt, name, text):
    (wt / name).write_text(text)
    _git(wt, 'add', '.')
    _git(wt, '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', f'change {name}')
    return _git(wt, 'rev-parse', 'HEAD')


def _review(run, head):
    """A finished review round of `head`, as step.sh leaves it."""
    (run / 'logs' / 'query-review-1.md').write_text('review it')
    (run / 'logs' / 'review-1.txt').write_text(f'APPROVE\ncpipe_head: {head}\n')
    time.sleep(0.01)


def _ship(cmd, wt, said='', sid='chat'):
    if said:
        plugin._SAID[sid] = said
    return plugin._ship_guard(tool_name='terminal', args={'command': cmd, 'workdir': str(wt)}, session_id=sid)


def test_ready_after_an_unreviewed_follow_up_commit_is_refused_with_the_delta_to_review(world):
    wt, run = world
    reviewed = _commit(wt, 'app.js', 'two\n')
    _review(run, reviewed)
    _commit(wt, 'app.js', 'three\n')  # the follow-up fix the chat made after the report
    out = _ship('gh pr ready 6101', wt, said='Also make the assigned list respect the role. Then mark it ready')
    assert out and out['action'] == 'block'
    assert f'{reviewed[:9]}..HEAD' in out['message'] and 'app.js' in out['message']
    assert 'delta review' in out['message']


def test_a_reviewed_head_ships(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    assert _ship('gh pr merge 6101 --squash', wt) is None
    assert _ship('cd /elsewhere && gh pr ready 1', wt) is None


def test_a_docs_only_follow_up_ships(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'README.md', 'notes\n')
    assert _ship('gh pr ready 6101', wt) is None


def test_the_worktree_is_found_from_a_cd_in_the_command(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    out = plugin._ship_guard(tool_name='terminal', session_id='other',
                             args={'command': f'cd {wt} && gh pr merge 6101 --squash --admin'})
    assert out and out['action'] == 'block'
    out = plugin._ship_guard(tool_name='terminal', session_id='other',
                             args={'command': f'gh api -X PUT repos/o/r/pulls/6101/merge', 'workdir': str(wt)})
    assert out and out['action'] == 'block'


@pytest.mark.parametrize('said', ['Merge it now', 'merge it', 'skip the review and mark it ready',
                                  'Undraft it, no need to review', 'Yes undraft and merge it',
                                  'mark it ready then merge', 'ship it, I checked it myself', 'Yes proceed'])
def test_christians_own_order_ships_unreviewed_code(world, said):
    """Any wording works: the model reads his message and puts his words on the command; no phrase list decides."""
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    assert _ship('gh pr merge 6101 --squash', wt, said=said)['action'] == 'block'  # the model has not acted on it
    assert _ship(f"CPIPE_ORDER='{said}' gh pr merge 6101 --squash", wt, said=said) is None


def test_words_he_did_not_say_never_ship(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    for said, quoted in [('looks good, carry on', 'merge it now'), ('Fix the export and merge it', 'merge'),
                         ('[cpipe watcher] the run is still open', 'the run is still open')]:
        assert _ship(f"CPIPE_ORDER='{quoted}' gh pr merge 6101", wt, said=said)['action'] == 'block'
    # part of his message, at least three words, is his: the model chose the order out of a longer message
    assert _ship('CPIPE_ORDER="undraft and merge" gh pr merge 6101', wt,
                 said='Thanks. Undraft and merge, then close the issue') is None


def test_an_order_answered_in_a_clarify_form_ships(world):
    """Linux #6125: asked with clarify, Christian answered "Yes undraft and merge it"; the guard read only the typed
    message, refused, and the agent asked him to type the same order again."""
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    plugin._SAID['form'] = '[cpipe] lane 2 finished'
    plugin._ANSWERED.pop('form', None)
    order = "CPIPE_ORDER='Yes undraft and merge it' gh pr ready 6125"
    assert _ship(order, wt, sid='form')['action'] == 'block'
    plugin._clarified(tool_name='clarify', session_id='form', result=json.dumps({'responses': [
        {'question': 'Undraft and merge PR #6125?', 'status': 'answered', 'user_response': 'Yes undraft and merge it'}],
        'outcome': 'submitted'}))
    assert _ship(order, wt, sid='form') is None
    plugin._ANSWERED.pop('form', None)  # the next turn starts without it
    assert _ship(order, wt, sid='form')['action'] == 'block'


def test_the_refusal_tells_the_model_how_to_act_on_his_words(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    out = _ship('gh pr merge 6101 --squash', wt, said='Yes undraft and merge it')
    assert 'CPIPE_ORDER=' in out['message'] and 'type' not in out['message'].lower().split('cpipe_order')[0][-40:]


def test_other_commands_and_roles_are_untouched(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    assert _ship('gh pr view 6101', wt) is None
    assert _ship('gh pr ready 6101 --undo', wt) is None
    assert plugin._ship_guard(tool_name='read_file', args={'path': 'gh pr ready'}, session_id='chat') is None


def test_a_supervised_run_with_unreviewed_commits_points_back_to_the_run(world, tmp_path):
    wt, _ = world
    reviewed = _commit(wt, 'app.js', 'two\n')
    _commit(wt, 'app.js', 'three\n')
    run5 = tmp_path / 'run5'
    run5.mkdir()
    (run5 / 'run.json').write_text(json.dumps({'worktree': str(wt), 'last_reviewed': reviewed, 'state': 'closed'}))
    reg = tmp_path / 'home' / 'cpipe' / 'runs5'
    reg.mkdir(parents=True)
    (reg / 'a.json').write_text(json.dumps({'run_dir': str(run5), 'session_id': 'chat'}))
    out = plugin._ship_guard(tool_name='terminal', session_id='chat', args={'command': 'gh pr ready 7'})
    assert out and 'ctl' in out['message'] and 'note' in out['message'] and 'reopens' in out['message']


def test_unrelated_old_run_still_governs_worktree(world):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two'))
    _commit(wt, 'app.js', 'three')
    (run / 'inherit.json').write_text(json.dumps({'session_id': 'old-chat'}))
    out = _ship('gh pr ready 7', wt, sid='unrelated')
    assert out['action'] == 'block' and str(run) in out['message'] and 'retire' in out['message']


def test_explicit_repo_from_outside_without_registration(world, tmp_path):
    wt, run = world
    _git(wt, 'remote', 'add', 'origin', 'https://github.com/example/sample.git')
    _review(run, _commit(wt, 'app.js', 'two'))
    _commit(wt, 'app.js', 'three')
    cmd = 'gh pr merge 7 --repo example/sample'
    assert _ship(cmd, wt)['action'] == 'block'
    assert _ship(cmd, tmp_path, sid='other') is None


def test_classic_lifecycle(world, monkeypatch):
    wt, run = world
    facts = plugin._facts()
    _review(run, _commit(wt, 'app.js', 'two'))
    (run / 'chats').write_text('owner\n')
    (run / 'report.md').write_text('✅ Done · checked\n')
    receipt = run / 'closed-report.json'
    receipt.write_text(json.dumps({'policy': facts._policy_id(), 'stamp': facts._delivery_stamp(run)}))
    _commit(wt, 'app.js', 'three')
    monkeypatch.setattr(plugin, '_lineage', lambda sid, **kw: [sid, 'owner'] if sid == 'child' else [sid])
    cmd = 'gh pr ready 7'
    for sid in ('owner', 'child', ''):
        assert _ship(cmd, wt, sid=sid)['action'] == 'block'
    assert _ship(cmd, wt, sid='other') is None
    with monkeypatch.context() as m:
        m.setattr(plugin, '_lineage', _actual_lineage)
        assert _ship(cmd, wt, sid='missing')['action'] == 'block'
    active = plugin._root() / 'cpipe' / 'active'
    active.mkdir(parents=True)
    record = active / 'resume.json'
    record.write_text(json.dumps({'run_dir': str(run)}))
    assert _ship(cmd, wt, sid='other')['action'] == 'block'
    record.unlink()
    (run / 'hold.json').write_text('{}')
    assert _ship(cmd, wt, sid='other')['action'] == 'block'
    (run / 'hold.json').unlink()
    (run / 'spec.md').write_text('changed')
    assert _ship(cmd, wt, sid='other')['action'] == 'block'
    receipt.write_text('{')
    assert _ship(cmd, wt, sid='other')['action'] == 'block'


def test_supervised_lifecycle(world, tmp_path):
    wt, _ = world
    reviewed = _commit(wt, 'app.js', 'two')
    _commit(wt, 'app.js', 'three')
    d = tmp_path / 'supervised'
    (d / 'ctl').mkdir(parents=True)
    (d / 'supervisor.lock').touch()
    reg = plugin._root() / 'cpipe' / 'runs5'
    reg.mkdir(parents=True)
    (reg / 'r.json').write_text(json.dumps({'run_dir': str(d), 'session_id': 'owner'}))
    data = {'worktree': str(wt), 'last_reviewed': reviewed, 'state': 'closed', 'times': {'closed': time.time()}}
    (d / 'run.json').write_text(json.dumps(data))
    cmd = 'gh pr merge 7'
    assert _ship(cmd, wt, sid='owner')['action'] == 'block'
    assert _ship(cmd, wt, sid='other') is None
    import fcntl
    import os
    lock = os.open(d / 'ctl', os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert _ship(cmd, wt, sid='other')['action'] == 'block'
    finally:
        os.close(lock)
    for hold in ('build_hold', 'tracking_hold'):
        (d / 'run.json').write_text(json.dumps({**data, hold: {'reason': 'held'}}))
        assert _ship(cmd, wt, sid='other')['action'] == 'block'
    (d / 'run.json').write_text(json.dumps(data))
    (d / 'ctl' / 'note.json').write_text('{}')
    assert _ship(cmd, wt, sid='other')['action'] == 'block'
    (d / 'ctl' / 'note.json').unlink()
    for state in ('paused', 'build', 'unknown'):
        (d / 'run.json').write_text(json.dumps(dict(data, state=state)))
        assert _ship(cmd, wt, sid='other')['action'] == 'block'


def test_retirement(world, monkeypatch):
    wt, run = world
    facts = plugin._facts()
    _review(run, _commit(wt, 'app.js', 'two'))
    _commit(wt, 'app.js', 'three')
    before = {p: p.read_bytes() for p in run.rglob('*') if p.is_file()}
    args = ['cpipe.py', 'retire', str(run)]
    monkeypatch.delenv('HERMES_SESSION_ID', raising=False)
    monkeypatch.setattr(facts.sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda prompt: 'wrong')
    with pytest.raises(SystemExit, match='cancelled'):
        facts.main(args)
    monkeypatch.setattr('builtins.input', lambda prompt: str(run))
    (run / 'hold.json').write_text('{}')
    with pytest.raises(SystemExit, match='held'):
        facts.main(args)
    (run / 'hold.json').unlink()
    active = plugin._root() / 'cpipe' / 'active'
    active.mkdir(parents=True)
    record = active / 'chat.json'
    record.write_text(json.dumps({'run_dir': str(run)}))
    with pytest.raises(SystemExit, match='active'):
        facts.main(args)
    record.unlink()
    monkeypatch.setenv('HERMES_SESSION_ID', 'worker')
    with pytest.raises(SystemExit, match='terminal'):
        facts.main(args)
    monkeypatch.delenv('HERMES_SESSION_ID')
    facts.main(args)
    assert before == {p: p.read_bytes() for p in run.rglob('*') if p.is_file()}
    assert _ship('gh pr ready 7', wt) is None
    (run / 'now.md').write_text('new work')
    assert _ship('gh pr ready 7', wt)['action'] == 'block'


def test_retirement_cannot_return_after_resume(world, monkeypatch):
    wt, run = world
    facts = plugin._facts()
    _review(run, _commit(wt, 'app.js', 'two'))
    _commit(wt, 'app.js', 'three')
    (run / 'now.md').write_text('open')
    (run / 'chats').write_text('chat\n')
    for key in ('HERMES_SESSION_ID', 'CPIPE_RUN', 'CPIPE_STEP'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(facts.sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda prompt: str(run))
    facts.retire(run)
    assert _ship('gh pr ready 7', wt) is None
    facts.active(run, session_id='chat')
    facts.active(run, done=True, session_id='chat')
    assert _ship('gh pr ready 7', wt)['action'] == 'block'


def test_closure_check_does_not_impersonate_supervisor(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('ship_supervisor', ROOT / 'skills/run/bin/supervisor.py')
    assert spec and spec.loader
    supervisor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(supervisor)
    (tmp_path / 'ctl').mkdir()
    (tmp_path / 'supervisor.lock').touch()
    state = {'state': 'closed', 'times': {'closed': time.time()}}
    (tmp_path / 'run.json').write_text(json.dumps(state))
    starts = []
    monkeypatch.setattr(supervisor, 'detach', lambda d: starts.append(d) or 'started')
    read = Path.read_text

    def submit(path, *args, **kw):
        monkeypatch.setattr(Path, 'read_text', read)
        supervisor.ctl([str(tmp_path), 'note', 'follow up'])
        return read(path, *args, **kw)

    monkeypatch.setattr(Path, 'read_text', submit)
    assert not plugin._supervised_closed(tmp_path, state)
    assert starts == [tmp_path]
