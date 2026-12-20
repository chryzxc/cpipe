import json
import subprocess

import pytest
from test_facts import closed, facts


@pytest.fixture
def evidence(tmp_path):
    tree = tmp_path / 'delivery'
    subprocess.run(['git', 'init', '-q', tree], check=True)
    subprocess.run(['git', '-C', tree, '-c', 'user.name=Test', '-c', 'user.email=t@example.org',
                    'commit', '-qm', 'initial', '--allow-empty'], check=True)
    run = tree / '.git' / 'cpipe'
    run.mkdir()
    closed(run)

    def capture(check, cases, code=0):
        dest = run / 'results' / f'{check}.json'
        facts.begin_results(dest, before_run=True, root=tree)
        raw, log = run / 'suite.xml', run / 'log'
        raw.write_text(f'<testsuite>{cases}</testsuite>')
        log.write_text(f'exit {code}\n')
        facts.results(dest, 'junit', [raw], tree, log)
        return dest

    cases = '<testcase name="other"/><testcase name="target"/>'
    red = capture('red.head', cases.replace('target"/>', 'target"><failure/></testcase>'), 1)
    (tree / 'fix').write_text('corrected')
    capture('red.head-alone', '<testcase name="target"/>')
    green = capture('suite.head', cases + '<testcase name="extra"/>')
    return run, tree, red, green


def supersede(run, replacement='suite'):
    return facts.main(['cpipe', 'supersede', str(run), 'red', replacement])


def test_explicit_full_primary_preserves_red_and_proves_bound_test(evidence):
    run, _, red, green = evidence
    before = red.read_bytes(), green.read_bytes()
    name = json.loads(before[0])['failed'][0]
    facts.track(run, 'bind', ['verify-1', 'red', name])
    assert facts.compare(run, 'red')['rerun-head'] == [name]
    assert facts.gate(run).startswith('FIX:')
    assert supersede(run) is None
    result = facts.compare(run, 'red')
    assert result['superseded'] == ['suite'] and not result['flaky'] and not result['rerun-head']
    assert facts.gate(run).startswith('PASS:')
    assert 'red: superseded by suite' in facts.report(run)
    assert before == (red.read_bytes(), green.read_bytes())

@pytest.mark.parametrize('case', [
    'future', 'older', 'partial', 'unrelated', 'same-source', 'wrong-tree', 'missing-source', 'child',
    'static', 'nonzero', 'skip', 'failure', 'error', 'incomplete', 'missing-parent', 'bad-attempt',
])
def test_rejects_ineligible_replacement(evidence, case):
    run, _, red, green = evidence
    old, new = (json.loads(p.read_bytes()) for p in (red, green))
    changes = {
        'future': dict(attempt=10**24), 'older': dict(attempt=old['attempt'] - 1),
        'partial': dict(passed=old['failed']), 'unrelated': dict(passed=['other']),
        'same-source': dict(source=old['source']), 'wrong-tree': dict(source='a' * 64),
        'missing-source': dict(source=None), 'child': dict(parent=old['attempt']),
        'static': dict(kind='static'), 'nonzero': dict(exit_code=1), 'skip': dict(skipped=['x']),
        'failure': dict(failed=['x']), 'error': dict(errors=['x']), 'incomplete': dict(incomplete=True),
        'bad-attempt': dict(attempt='later'), 'missing-parent': {},
    }
    new.update(changes[case])
    if case == 'missing-parent':
        del new['parent']
    green.write_text(json.dumps(new))
    with pytest.raises(SystemExit):
        supersede(run)
    assert not list(green.parent.glob('*.supersession.json'))
    assert facts.gate(run).startswith('FIX:')


@pytest.mark.parametrize('case', ['source', 'red', 'green', 'receipt', 'missing-red', 'missing-green'])
def test_revalidates_receipt_on_every_gate(evidence, case):
    run, tree, red, green = evidence
    supersede(run)
    if case == 'source':
        (tree / 'fix').write_text('changed')
    elif case.startswith('missing-'):
        (red if case == 'missing-red' else green).unlink()
    elif case == 'receipt':
        (red.parent / 'red.supersession.json').write_text('{}')
    else:
        path = red if case == 'red' else green
        path.write_bytes(path.read_bytes() + b' ')
    assert facts.gate(run).startswith('FIX:')
    with pytest.raises(ValueError):
        facts.compare(run, 'red')

def test_receipt_is_idempotent_and_does_not_clear_other_checks(evidence):
    run, _, red, green = evidence
    other = red.with_name('other.head.json')
    other.write_bytes(red.read_bytes())
    supersede(run)
    receipt = red.parent / 'red.supersession.json'
    before = receipt.read_bytes()
    supersede(run)
    assert 'other: run' in facts.gate(run)
    green.write_bytes(green.read_bytes() + b' ')
    with pytest.raises(SystemExit):
        supersede(run)
    assert receipt.read_bytes() == before
    assert 'invalid or stale' in facts.gate(run)
