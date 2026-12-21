import json
import subprocess

import pytest
from test_facts import facts


@pytest.fixture
def suite(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(['git', 'init', '-q'], check=True)
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=t@example.org',
                    'commit', '-qm', 'initial', '--allow-empty'], check=True)
    run = tmp_path / '.git' / 'cpipe'
    dest = run / 'results' / 'suite.head.json'

    def command(*args):
        return facts.main(['cpipe', 'results', str(dest), *args])

    def begin(part):
        assert command('--begin', '--shard', part) is None

    def collect(part, name, code=0):
        raw, log = run / 'raw.xml', run / 'check.log'
        failure = '<failure message="mismatch"/>' if code else ''
        raw.write_text(f'<testsuite><testcase name="{name}">{failure}</testcase></testsuite>')
        log.write_text(f'exit {code}\n')
        args = ['junit', str(raw), '--log', str(log)]
        if part:
            args.extend(['--shard', part])
        assert command(*args) is None

    for args in [('--begin', '--shard', '0/2'), ('junit', '--shard', '1/2'), ('--begin', '--shard', '3/2')]:
        assert command(*args) == 2
        assert not dest.exists()
    return dest, begin, collect


def test_interruption_preserves_completed_shards_not_a_pass(suite):
    dest, begin, collect = suite
    begin('1/2')
    collect('1/2', 'first', 1)
    with pytest.raises(ValueError, match='incomplete'):
        facts.compare(dest.parent.parent, 'suite')
    begin('2/2')
    with pytest.raises(SystemExit, match='inconclusive'):
        collect('2/2', 'second', 124)
    begin('2/2')
    collect('2/2', 'second')
    row = facts._result_record(dest)
    assert row['passed'] == ['::second'] and row['failed'] == ['::first']
    assert row['exit_code'] == 1 and row['diagnostics']['::first']
    assert facts.compare(dest.parent.parent, 'suite')['rerun-head'] == ['::first']


def test_no_skipping_replay_or_source_drift(suite):
    dest, begin, collect = suite
    with pytest.raises(SystemExit, match='unfinished'):
        begin('2/3')
    begin('1/3')
    collect('1/3', 'one')
    for part in ['3/3', '2/2']:
        with pytest.raises(SystemExit):
            begin(part)
    begin('2/3')
    for part, name in [(None, 'two'), ('3/3', 'three'), ('2/3', 'one')]:
        with pytest.raises(SystemExit):
            collect(part, name)
    collect('2/3', 'two')
    with pytest.raises(SystemExit):
        collect('2/3', 'more')
    (dest.parents[3] / 'changed').write_text('new input')
    with pytest.raises(SystemExit, match='source'):
        begin('3/3')
    assert json.loads(dest.read_text())['incomplete']
