"""Publication needs completed, independent receipts, not just launches."""
import pytest
import subprocess


def test_reviewed_worktree_committed_without_edits(tmp_path):
    tree, run = _reviewed_run(tmp_path, 0)
    (tree / 'app.js').write_text('reviewed\n')
    patch = subprocess.check_output(['git', 'diff', 'HEAD'], cwd=tree)
    name = 'review-diff-1.txt'
    (run / name).write_bytes(patch)
    record(tree, run, 1, body=f'Delta is clean; no changes needed. The worktree diff matches `{name}`.\nsession_id: fixture\ncpipe_profile: sentry\ncpipe_resume: new\n')
    (run / 'logs/query-review-1.md').write_text(f'The whole current uncommitted diff is {name}.')
    _commit(tree, 'app.js', 'reviewed\n')
    assert not facts.unreviewed(run, tree)
    (tree / 'app.js').write_text('more')
    assert facts.unreviewed(run, tree)
    (tree / 'app.js').write_text('reviewed\n')
    (run / name).write_bytes(patch + b'bad')
    assert facts.unreviewed(run, tree)


from test_facts import facts, _commit, _git, _reviewed_run


def record(tree, run, n, role='review', gap='', end='exit 0\n', body='session_id: fixture\n'):
    logs = run / 'logs'
    (logs / f'query-{role}-{n}.md').write_text('check the change')
    head = _git(tree, 'rev-parse', 'HEAD')
    label = f'cpipe_gap: {gap}\n' if gap else ''
    (logs / f'{role}-{n}.txt').write_text(f'{body}{label}cpipe_head: {head}\n{end}')


@pytest.mark.parametrize('end', ['', 'exit 124\n', 'exit 7\n', 'exit 0\nmore output\n'])
def test_incomplete_delta_cannot_clear_review(tmp_path, end):
    tree, run = _reviewed_run(tmp_path, 2)
    old = _git(tree, 'rev-parse', 'HEAD')
    _commit(tree, 'auth.py', 'change')
    record(tree, run, 3, end=end)
    assert facts.unreviewed(run, tree) == (old, ['auth.py'])


@pytest.mark.parametrize('body', ['', 'provider refusal\nsession_id: fixture\n'])
def test_no_successful_session_blocks_first_review(tmp_path, body):
    tree, run = _reviewed_run(tmp_path, 0)
    record(tree, run, 1, body=body)
    assert facts.unreviewed(run, tree)


@pytest.mark.parametrize('role', ['review', 'security'])
@pytest.mark.parametrize('dirty', [False, True])
def test_resume_policy_preflight_is_not_coverage(tmp_path, role, dirty, monkeypatch):
    tree, run = _reviewed_run(tmp_path, 0)
    footer = ''
    if dirty:
        (tree / 'app.js').write_text('change\n')
        digest = facts.review_digest(tree, _git(tree, 'rev-parse', 'HEAD'))
        assert digest
        footer = f'\ncpipe_review_patch: {digest}\n'
    body = ("Error: Resume retains gateway session policy; creation overrides are unsupported on resume. "
            "-m/--model, --provider differ from this session's launch: resume without them and use /model after resuming to switch.\n"
            f"{footer}cpipe_profile: tester\ncpipe_resume: local-" + 'a'*64 + '\n')
    for prefix in ['provider refusal\n', 'session_id: started\n', '']:
        record(tree, run, 1, role=role, body=prefix + body, end='exit 2\n')
        assert facts.unreviewed(run, tree, role)
        assert bool(facts.cap(run, role, tree)) == bool(prefix)
        task = 'Retry: item-1 | frozen | delta review'
        (run / 'logs' / f'query-{role}-1.md').write_text(task)
        (run / f'brief-{role}-2.md').write_text(task)
        monkeypatch.setenv('CPIPE_BRIEF_PROFILE', 'tester')
        monkeypatch.setenv('CPIPE_BRIEF_RESUME', 'local-' + 'b'*64)
        with pytest.raises(SystemExit, match='unchanged retry'):
            facts.brief(run, tree, role, 2, resume=True)
        monkeypatch.setenv('CPIPE_BRIEF_RESUME', 'local-' + 'a'*64)
        if prefix:
            with pytest.raises(SystemExit, match='unchanged retry'):
                facts.brief(run, tree, role, 2, resume=True)
        else:
            assert task in facts.brief(run, tree, role, 2, resume=True)
            for key in ('CPIPE_BRIEF_PROFILE', 'CPIPE_REVIEW_GAP'):
                with monkeypatch.context() as changed:
                    changed.setenv(key, 'different')
                    with pytest.raises(SystemExit, match='unchanged retry'):
                        facts.brief(run, tree, role, 2, resume=True)
            with pytest.raises(SystemExit, match='unchanged retry'):
                facts.brief(run, tree, role, 2, resume=False)
    record(tree, run, 2, role=role, body=body, end='exit 2\n')
    assert facts.cap(run, role, tree)
    with pytest.raises(ValueError, match='unchanged retry'):
        facts._check_retry(run, role, 3, task, tree)


def test_security_freshness_is_independent(tmp_path, monkeypatch):
    tree, run = _reviewed_run(tmp_path, 1)
    monkeypatch.setattr(facts, '_run_worktree', lambda _: tree)
    record(tree, run, 1, role='security')
    _commit(tree, 'auth.py', 'change')
    record(tree, run, 2)
    assert 'UNREVIEWED: code changed after the last security' in facts.gate(run)
    assert facts.unreviewed(run, tree)  # the classic ship guard checks both roles
    assert not facts.unreviewed(run, tree, 'review')
    record(tree, run, 2, role='security', end='exit 124\n')
    assert 'UNREVIEWED' in facts.gate(run)
    record(tree, run, 3, role='security')
    assert 'UNREVIEWED' not in facts.gate(run)


def test_failed_gap_stays_open_until_same_gap_succeeds(tmp_path):
    tree, run = _reviewed_run(tmp_path, 1)
    record(tree, run, 2, gap='auth', end='exit 124\n')
    record(tree, run, 3, gap='storage')
    assert facts.unreviewed(run, tree)
    record(tree, run, 4, gap='auth')
    assert not facts.unreviewed(run, tree)


@pytest.mark.parametrize('role', ['review', 'security'])
def test_gap_dedup_before_cap(tmp_path, role):
    tree, run = _reviewed_run(tmp_path, 0)
    record(tree, run, 1, role=role, gap='check auth')
    assert facts.cap(run, role, tree, 'check auth').startswith('CAP:')
    assert facts.cap(run, role, tree, ' Check  Auth ').startswith('CAP:')
    assert not facts.cap(run, role, tree, 'storage')


@pytest.mark.parametrize('gap', ['', 'check auth'])
def test_timeout_has_one_recovery_not_unlimited_deltas(tmp_path, gap):
    tree, run = _reviewed_run(tmp_path, 2)
    _commit(tree, 'auth.py', 'change')
    record(tree, run, 3, gap=gap, end='exit 124\n')
    assert not facts.cap(run, 'review', tree, gap)
    record(tree, run, 4, gap=gap, end='exit 124\n')
    assert facts.cap(run, 'review', tree, gap).startswith('CAP:')
    assert facts.unreviewed(run, tree)


@pytest.mark.parametrize('end', ['exit 0\n', 'exit 124\n', 'exit 1\n'])
def test_refusal_never_retried_even_with_different_scope(tmp_path, end):
    tree, run = _reviewed_run(tmp_path, 0)
    record(tree, run, 1, gap='auth', body='Provider refused request\nsession_id: fixture\n', end=end)
    for gap in ('auth', 'check auth', ''):
        assert facts.cap(run, 'review', tree, gap).startswith('CAP:')


def test_pending_launch_never_accepts_partial_output(tmp_path):
    tree, run = _reviewed_run(tmp_path, 1)
    head = _git(tree, 'rev-parse', 'HEAD')
    (run / 'logs/.pending-review-1').write_text(f'{head}\ncheck auth\n')
    assert facts.unreviewed(run, tree)
    assert facts.cap(run, 'review', tree, 'check auth').startswith('CAP:')


def test_same_revision_without_gap_cannot_repeat_covered_work(tmp_path):
    tree, run = _reviewed_run(tmp_path, 1)
    assert facts.cap(run, 'review', tree).startswith('CAP:')
    assert not facts.cap(run, 'review', tree, 'check storage')


def test_new_delta_still_needs_revision_review_after_a_gap(tmp_path):
    tree, run = _reviewed_run(tmp_path, 2)
    _commit(tree, 'app.js', 'changed')
    record(tree, run, 3, gap='auth')
    assert facts.unreviewed(run, tree)[1] == ['app.js']
    assert not facts.cap(run, 'review', tree)


def test_zero_padded_query_reads_its_own_log_and_pending_marker(tmp_path):
    tree, run = _reviewed_run(tmp_path, 1)
    record(tree, run, '01', gap='auth', end='exit 7\n')
    assert facts.unreviewed(run, tree)[1] == ['incomplete review: auth']
    record(tree, run, '01', gap='auth')
    assert facts.unreviewed(run, tree) is None
    head = _git(tree, 'rev-parse', 'HEAD')
    (run / 'logs/.pending-review-01').write_text(f'{head}\nauth\n')
    assert facts.unreviewed(run, tree)[1] == ['incomplete review: auth']


@pytest.mark.parametrize('head_line', ['', 'cpipe_head:\n', 'extra output\ncpipe_head: {head}\n'])
def test_modern_receipt_cannot_borrow_transcript_head(tmp_path, head_line):
    tree, run = _reviewed_run(tmp_path, 1)
    head = _git(tree, 'rev-parse', 'HEAD')
    (run / 'logs/review-1.txt').write_text(
        f'cpipe_head: {head}\nsession_id: fixture\ncpipe_profile: reviewer\ncpipe_resume: new\n'
        f'{head_line.format(head=head)}exit 0\n')
    assert facts.unreviewed(run, tree)


def test_modern_revision_review_ignores_transcript_gap(tmp_path):
    tree, run = _reviewed_run(tmp_path, 1)
    record(tree, run, 1, body='cpipe_gap: auth\nsession_id: fixture\ncpipe_profile: reviewer\ncpipe_resume: new\n')
    assert not facts.unreviewed(run, tree)


@pytest.mark.parametrize('head_line', ['', 'cpipe_head:\n'])
def test_missing_head_in_modern_receipt_does_not_use_launch_time(tmp_path, head_line):
    tree, run = _reviewed_run(tmp_path, 1)
    (run / 'logs/review-1.txt').write_text(
        f'session_id: fixture\ncpipe_profile: reviewer\ncpipe_resume: new\n{head_line}exit 0\n')
    assert facts.unreviewed(run, tree)


@pytest.mark.parametrize('signal', ['Blocked: provider-refused', 'Error: provider refusal', 'Request refused by provider'])
def test_refusal_takes_priority_over_timeout(tmp_path, signal):
    tree, run = _reviewed_run(tmp_path, 1)
    record(tree, run, 2, gap='auth', body=signal + '\n', end='exit 124\n')
    assert facts.cap(run, 'review', tree, 'auth').startswith('CAP:')


def test_no_revision_no_timeout_retry(tmp_path):
    tree, run = _reviewed_run(tmp_path, 1)
    (run / 'logs/review-1.txt').write_text('exit 124\n')
    assert facts.cap(run, 'review', tree).startswith('CAP:')
