"""Exercise the real launcher with an isolated role executable and Git history."""
import pytest

from test_facts import _commit, _git, facts
from test_review_convergence import launch


@pytest.mark.parametrize('role', ['review', 'security'])
def test_exact_delta_requires_confirmation_after_gap(launch, monkeypatch, role):
    tree, run, start = launch
    assert start(1, 'Reviewed all changes', role=role).returncode == 0
    base = _git(tree, 'rev-parse', 'HEAD')
    _commit(tree, 'app.js', 'delta')
    _commit(tree, 'other.js', 'also required')
    target = _git(tree, 'rev-parse', 'HEAD')
    assert start(2, 'Checked app.js', role=role, gap='delta').returncode == 0
    assert facts.unreviewed(run, tree, role) == (base, ['app.js', 'other.js'])
    monkeypatch.setenv('CPIPE_REVIEW_DELTA', f'{base}..{target}')
    assert start(3, 'Checked app.js only', role=role).returncode == 0
    assert facts.unreviewed(run, tree, role) == (base, ['app.js', 'other.js'])
    span = f'{base}..{target}'
    digest = facts.review_digest(tree, base, target)
    ack = f'cpipe_covered: {role} {span} {digest}'
    result = start(4, 'Reviewed both files.\n' + ack, role=role)
    assert result.returncode == 0, result.stderr
    assert not facts.unreviewed(run, tree, role)
    assert facts._reviewed_head(run, tree, role) == target
    assert facts.cap(run, role, tree)
    log = run / f'logs/{role}-4.txt'
    query = run / f'logs/query-{role}-4.md'
    original = log.read_text()
    assert query.read_text().rstrip().endswith(ack)
    for bad in (original.replace(digest, '0'*64), original.replace(base, target),
                original.replace('exit 0', 'exit 1'), 'provider refusal\n' + original,
                original.replace('cpipe_delta:', 'cpipe_gap:'),
                original.replace(f'cpipe_delta: {span}\n', ''),
                original.replace('session_id:', 'More to review\nsession_id:')):
        log.write_text(bad)
        assert facts.unreviewed(run, tree, role)
    log.write_text(original)
    _commit(tree, 'app.js', 'next')
    assert facts.unreviewed(run, tree, role) == (target, ['app.js'])
    query.write_text('Review app.js only')
    assert facts._reviewed_head(run, tree, role) == base

def test_delta_requires_explicit_role_baseline(launch, monkeypatch):
    tree, run, start = launch
    assert start(1, 'Reviewed all changes').returncode == 0
    base = _git(tree, 'rev-parse', 'HEAD')
    _commit(tree, 'app.js', 'delta')
    target = _git(tree, 'rev-parse', 'HEAD')
    for span in (f'{base[:8]}..{target}', f'{base}..{base}',
                 f'{_git(tree, "rev-parse", "HEAD~~")}..{target}'):
        monkeypatch.setenv('CPIPE_REVIEW_DELTA', span)
        assert start(2).returncode != 0
    monkeypatch.setenv('CPIPE_REVIEW_DELTA', f'{base}..{target}')
    assert start(2, role='security').returncode != 0
    assert start(2, gap='one path').returncode != 0
    (run / 'logs/review-1.txt').write_text(f'APPROVE\ncpipe_head: {base}\n')
    assert start(2).returncode != 0
    assert not (run / 'logs/query-review-2.md').exists()

def test_delta_resume_recovery_preserves_range(launch, monkeypatch):
    tree, run, start = launch
    assert start(1, 'Reviewed all changes').returncode == 0
    base = _git(tree, 'rev-parse', 'HEAD')
    _commit(tree, 'app.js', 'delta')
    target = _git(tree, 'rev-parse', 'HEAD')
    span = f'{base}..{target}'
    session = 'local-' + 'a'*64
    log = run / 'logs/review-2.txt'
    (run / 'logs/query-review-2.md').write_text('Review delta')
    log.write_text('Error: Resume retains gateway session policy; creation overrides are unsupported on resume. '
                   "-m/--model, --provider differ from this session's launch: resume without them and use /model "
                   'after resuming to switch.\n'
                   f'cpipe_profile: tester\ncpipe_resume: {session}\ncpipe_delta: {span}\ncpipe_head: {target}\nexit 2\n')
    monkeypatch.setenv('CPIPE_BRIEF_PROFILE', 'tester')
    monkeypatch.setenv('CPIPE_BRIEF_RESUME', session)
    assert not facts._same_preflight(run, 'review', log, tree)
    monkeypatch.setenv('CPIPE_REVIEW_DELTA', span)
    assert facts._same_preflight(run, 'review', log, tree)
    assert facts.unreviewed(run, tree)

def test_malformed_gap_cannot_become_baseline(launch):
    tree, run, start = launch
    assert start(1, 'Full review').returncode == 0
    base = _git(tree, 'rev-parse', 'HEAD')
    _commit(tree, 'app.js', 'delta')
    assert start(2, 'Only one check', gap='one check').returncode == 0
    log = run / 'logs/review-2.txt'
    log.write_text(log.read_text().replace('cpipe_gap: one check', 'cpipe_gap:   '))
    assert facts.unreviewed(run, tree) == (base, ['app.js'])
