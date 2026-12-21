import json
import subprocess
from types import SimpleNamespace

import pytest
from test_facts import facts, closed, put


def test_published_falls_back_to_rest_for_unsupported_base_field():
    url = 'https://github.com/example/project/pull/9'
    def run(args, **kwargs):
        if args[:3] == ['gh', 'pr', 'view']:
            if 'baseRefOid' in args[-1]:
                return SimpleNamespace(returncode=1, stdout='', stderr='Unknown JSON field: "baseRefOid"')
            return SimpleNamespace(returncode=0, stderr='', stdout=json.dumps({'url': url, 'headRefOid': '1' * 40, 'body': 'QA'}))
        assert args == ['gh', 'api', 'repos/example/project/pulls/9']
        return SimpleNamespace(returncode=0, stderr='', stdout=json.dumps({
            'html_url': url, 'head': {'sha': '1' * 40}, 'base': {'sha': '2' * 40}, 'body': 'QA'}))
    result = facts._published(url, 'url,headRefOid,baseRefOid,body', run)
    assert result == {'url': url, 'headRefOid': '1' * 40, 'baseRefOid': '2' * 40, 'body': 'QA'}


def test_published_rejects_inconsistent_rest_head():
    url = 'https://github.com/example/project/pull/9'
    def run(args, **kwargs):
        if args[:3] == ['gh', 'pr', 'view']:
            if 'baseRefOid' in args[-1]:
                return SimpleNamespace(returncode=1, stderr='Unknown JSON field: "baseRefOid"')
            return SimpleNamespace(returncode=0, stdout=json.dumps({'url': url, 'headRefOid': '1' * 40}))
        return SimpleNamespace(returncode=0, stdout=json.dumps({'html_url': url, 'head': {'sha': '3' * 40}, 'base': {'sha': '2' * 40}}))
    with pytest.raises(ValueError, match='changed during read'):
        facts._published(url, 'url,headRefOid,baseRefOid', run)


@pytest.mark.parametrize('change', [{'body': 'edited'}, {'head': None}, {'base': None},
                                    {'base': {'sha': 'invalid'}}, {'html_url': 'wrong'}])
def test_legacy_pr_read_rejects_stale_or_incomplete_data(change):
    url = 'https://github.com/example/project/pull/9'
    head = '1' * 40
    replies = iter([SimpleNamespace(returncode=1, stderr='Unknown JSON field: "baseRefOid"'),
                    SimpleNamespace(returncode=0, stdout=json.dumps(dict(url=url, headRefOid=head, body='QA'))),
                    SimpleNamespace(returncode=0, stdout=json.dumps({
                        'html_url': url, 'head': {'sha': head}, 'base': {'sha': '2' * 40}, 'body': 'QA', **change}))])
    with pytest.raises(ValueError):
        facts._published(url, 'headRefOid,baseRefOid,body', lambda *a, **kw: next(replies))


def test_legacy_pr_read_does_not_retry_unrelated_errors():
    replies = iter([SimpleNamespace(returncode=1, stderr='permission denied')])
    with pytest.raises(ValueError):
        facts._published('9', 'headRefOid,baseRefOid', lambda *a, **kw: next(replies))


def test_published_pr_proof_follows_real_body_images_head_and_qa(tmp_path, monkeypatch):
    closed(tmp_path)
    for tree in ("base", "head"):
        put(tmp_path, f"unit.{tree}.json", passed=["ok"])
    monkeypatch.chdir(tmp_path)
    subprocess.run(['git', 'init', '-q'], check=True)
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'base', '--allow-empty'], check=True)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    url = 'https://github.com/example/project/pull/9'
    image = '![Android after](https://example.invalid/upload/screen.png)'
    qa = 'Android passed; the iOS keyboard cycle was not verified.'
    remote = dict(url=url, headRefOid=head, baseRefOid="2"*40, statusCheckRollup=[dict(name="unit", conclusion="SUCCESS")], files=[{'path': 'View.vue'}], body=qa)
    run = lambda *a, **k: SimpleNamespace(stdout=json.dumps(remote), returncode=0, stderr='')
    facts.ci(tmp_path, url, run=run)
    assert facts.gate(tmp_path).startswith('PASS:')  # CI status does not register a publication
    expected = tmp_path / 'body.md'
    note = tmp_path / 'qa.md'
    note.write_text(qa)
    upload = tmp_path / 'upload.json'
    upload.write_text(json.dumps({'images': [{'file': 'after.png', 'markdown': image}], 'missing': []}))
    def check():
        return facts.pr_proof(tmp_path, url, expected, note, upload, run=run)
    for body in ['Screenshots not attached: QA in progress.', qa, qa + '\n```\n' + image + '\n```']:
        remote['body'] = body
        expected.write_text(body)
        with pytest.raises(ValueError):
            check()
    for path in ('api/service.py', 'View.vue'):
        remote.update(files=[{'path': path}], body=qa)
        expected.write_text(qa)
        assert facts.pr_proof(tmp_path, url, expected, note, run=run).startswith('PASS')
    with pytest.raises(ValueError, match='screenshots'):
        facts.pr_proof(tmp_path, url, expected, note, require_screenshots=True, run=run)
    remote['body'] = qa + '\nScreenshots not attached: optional.'
    expected.write_text(remote['body'])
    with pytest.raises(ValueError, match='placeholder'):
        facts.pr_proof(tmp_path, url, expected, note, run=run)
    expected.write_text(qa + '\n## Screenshots\n' + image)
    with pytest.raises(ValueError):
        check()  # local draft differs from the PR
    remote['body'] = expected.read_text()
    with pytest.raises(ValueError, match='screenshots'):
        facts.pr_proof(tmp_path, url, expected, note, run=run)  # a published screenshot section needs an upload receipt
    complete = upload.read_text()
    upload.write_text(json.dumps(dict(images=[dict(markdown=image)], missing=['before.png'])))
    with pytest.raises(ValueError, match='screenshots'):
        check()
    upload.write_text(complete)
    check()
    with monkeypatch.context() as m:
        original = facts._published
        m.setattr(facts, '_published', lambda pr, fields, _: original(pr, fields, run))
        assert facts.gate(tmp_path).startswith('PASS')
        remote['baseRefOid'] = '3'*40
        assert 'published PR base changed' in facts.gate(tmp_path, before_merge=True)
        remote['baseRefOid'] = '2'*40
        remote['body'] = qa
        assert 'repeat pr-proof' in facts.gate(tmp_path)
    facts.track(tmp_path, 'add', ['qa', 'keyboard cycle'])
    assert 'pr-proof' in facts.gate(tmp_path)
    remote['headRefOid'] = '0' * 40
    with pytest.raises(ValueError):
        check()
    assert 'pr-proof' in facts.gate(tmp_path)
