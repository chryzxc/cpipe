import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('behavior_facts', Path(__file__).parents[1] / 'skills/run/bin/cpipe.py')
assert spec and spec.loader
facts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(facts)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    tree = tmp_path / 'repo'
    tree.mkdir()
    run = tmp_path / 'run'
    (run / 'results').mkdir(parents=True)
    (tmp_path / 'gitdir').write_text(str(tree / '.git'))

    def git(*args):
        return subprocess.check_output(['git', '-C', tree, *args], text=True).strip()

    git('init', '-q', '-b', 'target')
    git('config', 'user.email', 'test@example.invalid')
    git('config', 'user.name', 'Fixture')
    (tree / 'package.json').write_text('{"dependencies":{"transport":"1"}}')
    git('add', '.')
    git('commit', '-qm', 'base')
    git('switch', '-qc', 'candidate')
    return tree, run, git


def record(tree, run, names, skipped=()):
    data = dict(kind='tests', passed=names, skipped=skipped, failed=[], errors=[], attempt=1,
                source=facts._source(tree), exit_code=0)
    (run / 'results/focused.head.json').write_text(json.dumps(data))


def test_changed_tests_need_current_exact_execution_even_on_test_only_edits(project):
    tree, run, git = project
    (tree / 'ui').mkdir()
    (tree / 'ui/page.spec.js').write_text('test("opens", openPage)')
    git('add', '.')
    git('commit', '-qm', 'coverage')
    facts.route(run, diff=(tree, 'target'))
    name = 'ui/page.spec.js::opens'
    record(tree, run, ['other/page.spec.js::opens'], [name])
    assert 'changed test: ui/page.spec.js' in facts.gate(run)
    record(tree, run, [name])
    assert 'changed test:' not in facts.gate(run)
    git('commit', '--allow-empty', '-qm', 'new revision')
    assert 'changed test: ui/page.spec.js' in facts.gate(run)



def close(tree, run, item, title):
    facts.track(run, 'bind', [item['id'], 'focused', 'smoke.spec.js::' + title])
    facts.track(run, 'set', [item['id'], 'done', 'exercised ' + title])


def test_dependency_change_needs_real_distinct_bindings(project):
    tree, run, git = project
    (tree / 'package.json').write_text('{"dependencies":{"transport":"2"}}')
    git('commit', '-qam', 'upgrade')
    assert 'full' in facts.route(run, diff=(tree, 'target')).lower()
    proof = [i for i in facts._items(run) if i['text'].startswith('Behavior:')]
    assert len(proof) == 2 and 'transport' in proof[0]['text']
    for item in proof:
        close(tree, run, item, 'bundled')
    record(tree, run, ['smoke.spec.js::bundled'])
    assert 'distinct' in facts.gate(run)
    close(tree, run, proof[1], 'preserved')
    record(tree, run, ['smoke.spec.js::bundled', 'smoke.spec.js::preserved'])
    assert not facts._behavior_issues(run, facts._items(run))
    (tree / 'package.json').write_text('{}')
    assert facts._behavior_issues(run, facts._items(run))


def test_release_requires_pins_and_role_matrix_on_candidate(project):
    tree, run, git = project
    (tree / 'router.js').write_text('beforeEnter: checkRole()')
    git('add', '.')
    git('commit', '-qm', 'navigation')
    git('branch', 'incoming')
    git('switch', '-qc', 'release', 'target')
    git('merge', '--no-ff', '-qm', 'combined', 'incoming')
    facts.route(run, diff=(tree, 'target'), promote='incoming')
    issues = facts.gate(run)
    assert all(word in issues for word in ('allowed', 'denied', 'signed-out', 'both parents'))
    ledger = json.loads((run / 'promotion-history.json').read_text())
    assert ledger['incoming_only'] == [git('rev-parse', 'incoming')]
    assert not ledger['target_only']
    proof = [i for i in facts._items(run) if i['text'].startswith('Behavior:')]
    for item in proof:
        close(tree, run, item, item['id'])
    record(tree, run, ['smoke.spec.js::' + i['id'] for i in proof])
    assert not facts._behavior_issues(run, facts._items(run))
    (tree / 'untracked').touch()
    assert 'candidate must be clean' in facts.gate(run)
    git('branch', '-f', 'incoming', 'HEAD')
    assert 'release inputs moved' in facts.gate(run)


def test_non_runtime_metadata_stays_light(project):
    tree, run, git = project
    (tree / 'package.json').write_text('{"scripts":{},"dependencies":{"transport":"1"}}')
    facts.route(run, diff=(tree, 'target'))
    assert not facts._behavior_issues(run, facts._items(run))


def test_nested_jest_receipt_and_lock_only_change(project):
    tree, run, git = project
    root = tree / 'app'
    root.mkdir()
    (root / 'package-lock.json').write_text('{"packages":{"node_modules/transport":{"version":"2"}}}')
    test = root / 'send.test.ts'
    test.write_text('test("sends", send)')
    git('add', '.')
    git('commit', '-qm', 'lock only')
    facts.route(run, diff=(tree, 'target'))
    out = run / 'results/ui.head.json'
    facts.begin_results(out, before_run=True, root=root)
    raw, log = run / 'raw.json', run / 'run.log'
    raw.write_text(json.dumps({'testResults': [{'name': str(test), 'assertionResults': [
        {'title': 'sends', 'status': 'passed'}]}]}))
    log.write_text('exit 0\n')
    facts.results(out, 'jest', [raw], root, log)
    issues = facts._behavior_issues(run, facts._items(run))
    assert len(issues) == 2 and all('transport' in s for s in issues)
    (tree / 'other').touch()
    assert 'changed test: app/send.test.ts' in facts.gate(run)


def test_no_deployment_from_unmerged_head_or_unpinned_release(project):
    tree, run, git = project
    facts.route(run, given=['promotion=promote combined delivery today'])
    assert '--promote' in facts.gate(run)
    git('commit', '--allow-empty', '-qm', 'not merged')
    facts.route(run, diff=(tree, 'target'), promote='candidate')
    assert 'two-parent' in facts.gate(run)


def test_python_junit_module_and_class(project):
    tree, run, git = project
    (tree / 'test_example.py').write_text('class TestCases: pass')
    git('add', '.')
    git('commit', '-qm', 'test')
    facts.route(run, diff=(tree, 'target'))
    record(tree, run, ['test_example.TestCases::test_me'])
    assert not facts._behavior_issues(run, facts._items(run))
