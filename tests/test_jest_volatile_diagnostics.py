import json

import pytest

from test_facts import facts


def test_jest_generated_object_ids_preserve_identity_and_fixed_values(tmp_path):
    def capture(name, text):
        path = tmp_path / name
        path.write_text(json.dumps({"startTime": 1700000000000, "success": False, "testResults": [{
            "name": "/repo/test.js", "status": "failed", "startTime": 1700000000000,
            "endTime": 1700000010000, "assertionResults": [{"ancestorTitles": ["scope"],
            "title": "failure", "status": "failed", "failureMessages": [text]}]}]}))
        return facts._jest([path], '/repo')['diagnostics']['test.js::scope failure']

    one = 'Expected: {"_id": "6553f101aaaaaaaaaaaa0001", "owner": "6553f101aaaaaaaaaaaa0001"}; Number of calls: 0'
    same = 'Expected: {"_id": "6553f102bbbbbbbbbbbb0002", "owner": "6553f102bbbbbbbbbbbb0002"}; Number of calls: 0'
    distinct = 'Expected: {"_id": "6553f102bbbbbbbbbbbb0002", "owner": "6553f102bbbbbbbbbbbb0003"}; Number of calls: 0'
    assert capture('one.json', one) == capture('same.json', same)
    assert capture('one.json', one) != capture('distinct.json', distinct)
    assert capture('one.json', one) != capture('different.json', same.replace('calls: 0', 'calls: 1'))
    fixed1 = one.replace('6553f101aaaaaaaaaaaa0001', '000000000000000000000001')
    fixed2 = one.replace('6553f101aaaaaaaaaaaa0001', '000000000000000000000002')
    assert capture('fixed1.json', fixed1) != capture('fixed2.json', fixed2)
    assert facts._jest_generated_ids(one, {}) == one
    assert facts._jest_generated_ids(one, {'startTime': 0, 'endTime': 1700000010000}) == one
    assert facts._jest_generated_ids(one, {'startTime': 1700000010000, 'endTime': 1700000000000}) == one


def test_reparse_shards_checks_source_inventory_and_preserves_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(facts, '_source', lambda root: 'same-source')
    result = tmp_path / 'full.head.json'
    raw, log = tmp_path / 'one.raw.json', tmp_path / 'one.log'
    raw.write_text(json.dumps({'success': False, 'testResults': [{
        'name': '/repo/test.js', 'status': 'failed', 'startTime': 1700000000000,
        'endTime': 1700000010000, 'assertionResults': [{'ancestorTitles': [],
        'title': 'bad', 'status': 'failed', 'failureMessages': ['id 6553f101aaaaaaaaaaaa0001']}]}]}))
    log.write_text('exit 1\n')
    original = {'kind': 'tests', 'source': 'same-source', 'attempt': 1, 'exit_code': 1,
                'shards': [1], 'parent': None, 'passed': [], 'skipped': [], 'errors': [],
                'failed': ['test.js::bad'], 'diagnostics': {
                    k: sorted(v) for k, v in facts._jest([raw], '/repo', generated_ids=False)['diagnostics'].items()}}
    green, green_log = tmp_path / 'green.json', tmp_path / 'green.log'
    green.write_text(json.dumps({'success': True, 'testResults': [{
        'name': '/repo/ok.js', 'status': 'passed', 'assertionResults': [
            {'ancestorTitles': [], 'title': 'ok', 'status': 'passed'}]}]}))
    green_log.write_text('exit 0\n')
    original.update(shards=[1, 2], passed=['ok.js::ok'])
    pairs = [(raw, log), (green, green_log)]
    result.write_text(json.dumps(original))
    facts.reparse_jest_shards(result, pairs, '/repo')
    changed = json.loads(result.read_text())
    assert {**changed, 'diagnostics': original['diagnostics']} == original
    assert changed['diagnostics'] != original['diagnostics']
    before = result.read_bytes()
    raw.write_text(raw.read_text().replace('id 6553f101', 'changed 6553f101'))
    with pytest.raises(SystemExit, match='diagnostics'):
        facts.reparse_jest_shards(result, pairs, '/repo')
    assert result.read_bytes() == before
    raw.write_text(raw.read_text().replace('changed 6553f101', 'id 6553f101'))
    raw.write_text(raw.read_text().replace('"bad"', '"different"'))
    with pytest.raises(SystemExit, match='identities'):
        facts.reparse_jest_shards(result, pairs, '/repo')
    assert result.read_bytes() == before
    monkeypatch.setattr(facts, '_source', lambda root: 'changed-source')
    with pytest.raises(SystemExit, match='source'):
        facts.reparse_jest_shards(result, pairs, '/repo')
    assert result.read_bytes() == before
