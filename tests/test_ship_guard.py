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


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repo with a cpipe worktree whose run dir sits in .git/worktrees/<name>/cpipe, as on Linux."""
    monkeypatch.setenv('HERMES_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('CPIPE_STEP', raising=False)
    monkeypatch.delenv('CPIPE_RUN', raising=False)
    monkeypatch.setattr(plugin, '_lineage', lambda sid: [sid])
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
                                  'Undraft it, no need to review'])
def test_christians_own_order_ships_unreviewed_code(world, said):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    assert _ship('gh pr merge 6101 --squash', wt, said=said) is None


@pytest.mark.parametrize('said', ['Fix the export and merge once done', 'mark it ready when it passes',
                                  'looks good, carry on'])
def test_merge_once_done_still_means_reviewed(world, said):
    wt, run = world
    _review(run, _commit(wt, 'app.js', 'two\n'))
    _commit(wt, 'app.js', 'three\n')
    assert _ship('gh pr merge 6101 --squash', wt, said=said)['action'] == 'block'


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
