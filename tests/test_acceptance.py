import os

import pytest
from test_facts import closed, facts, put


@pytest.mark.parametrize('outcome', ['missing', 'broken', 'not-finished'])
def test_new_attempt_replaces_old_green_until_verified(tmp_path, outcome):
    closed(tmp_path)
    dest = tmp_path / 'results/unit.head.json'
    raw = tmp_path / 'raw.xml'
    facts.begin_results(dest, before_run=True)
    log = tmp_path / 'check.log'
    log.write_text('exit 0\n')
    raw.write_text('<testsuite><testcase name="ok"/></testsuite>')
    facts.results(dest, 'junit', [raw], '.', log)
    assert facts.gate(tmp_path).startswith('PASS:')
    if outcome == 'not-finished':
        facts.main(['cpipe.py','results',str(dest),'--begin'])
    else:
        facts.begin_results(dest, before_run=True)
        log.touch()
        if outcome == 'missing':
            raw.unlink()
        else:
            raw.write_text('<suite')
        with pytest.raises(SystemExit):
            facts.results(dest,'junit',[raw],'.',log)
    assert facts.gate(tmp_path).startswith('FIX:')
    assert not facts.check_report(tmp_path, close=False).startswith('PASS:')
    facts.begin_results(dest, before_run=True)
    log = tmp_path / 'check.log'
    log.write_text('exit 0\n')
    raw.write_text('<testsuite><testcase name="ok"/></testsuite>')
    facts.results(dest,'junit',[raw],'.',log)
    assert facts.gate(tmp_path).startswith('PASS:')


@pytest.mark.parametrize('observed', ['skipped','absent','failed','passed'])
def test_promised_test_must_actually_pass(tmp_path, observed):
    closed(tmp_path)
    ident = facts.track(tmp_path,'add',['qa','Middle-of-draft gesture'])
    facts.track(tmp_path,'bind',[ident,'ui','chat::middle'])
    facts.track(tmp_path,'set',[ident,'done','verified gesture'])
    put(tmp_path,'ui.base.json',passed=['chat::middle'])
    record = dict(passed=['other'], skipped=['unrelated'])
    if observed != 'absent': record.setdefault(observed,[]).append('chat::middle')
    put(tmp_path,'ui.head.json',**record)
    verdict = facts.gate(tmp_path)
    if observed == 'passed':
        assert verdict.startswith('PASS:')
    else:
        assert verdict.startswith('FIX:') and ident in verdict and 'chat::middle' in verdict


def test_retry_guidance_is_per_unresolved_example(tmp_path):
    closed(tmp_path)
    a = facts.track(tmp_path,'add',['qa','Caret after mention'])
    for attempt in ('build-1','build-1','build-2'):
        facts.track(tmp_path,'miss',[a,attempt,'caret moved'])
    (tmp_path/'brief-build-3.md').write_text(f'{a}: test insertion')
    query = facts.brief(tmp_path,'/work','build',3,resume=True)
    assert '2 distinct attempts' in query and 'caret moved' in query
    (tmp_path/'brief-build-3.md').write_text('qa-10: unrelated fix')
    assert '2 distinct attempts' not in facts.brief(tmp_path,'/work','build',3,resume=True)
    facts.track(tmp_path,'set',[a,'done','real input passed'])
    (tmp_path/'brief-build-3.md').write_text(a)
    assert '2 distinct attempts' not in facts.brief(tmp_path,'/work','build',3,resume=True)


@pytest.mark.parametrize('role,criterion', [('plan','closest wrong result'), ('build','owning code'), ('qa','real entry point'), ('review','wrong implementation')])
def test_role_contract_survives_profile_and_resume(tmp_path, role, criterion):
    example = 'Middle-of-draft mention: next character stays before the suffix.'
    (tmp_path/f'brief-{role}-1.md').write_text(example)
    for flags in ({'bare':True}, {}, {'card':True}, {'resume':True}):
        query = facts.brief(tmp_path,'.',role,1,**flags)
        assert criterion in query and example in query


def test_a_new_attempt_cannot_adopt_the_previous_raw_output(tmp_path):
    dest = tmp_path / 'results/unit.head.json'
    raw = tmp_path / 'old.xml'
    facts.begin_results(dest, before_run=True)
    log = tmp_path / 'check.log'
    log.write_text('exit 0\n')
    raw.write_text('<testsuite><testcase name="ok"/></testsuite>')
    os.utime(raw,(1,1))
    facts.main(['cpipe.py','results',str(dest),'--begin'])
    log.touch()
    with pytest.raises(SystemExit, match='predates'):
        facts.results(dest,'junit',[raw],'.',log)
