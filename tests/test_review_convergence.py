import os
from pathlib import Path
import subprocess

import pytest

from test_facts import _commit, _reviewed_run, facts

STEP = Path(__file__).resolve().parents[1] / 'skills/run/bin/step.sh'


@pytest.fixture
def launch(tmp_path):
    tree, run = _reviewed_run(tmp_path, 0)
    binary = tmp_path / 'hermes'
    binary.write_text('#!/bin/sh\nprintf "%s\\nsession_id: fixture\\n" "$ANSWER"\n')
    binary.chmod(0o755)

    def start(n, answer='', brief='', role='review', gap=''):
        (run / f'brief-{role}-{n}.md').write_text('Review app.js\n' + brief)
        env = dict(os.environ, PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}',
                   HERMES_HOME=str(tmp_path), ANSWER=answer, CPIPE_REVIEW_GAP=gap)
        return subprocess.run(['sh', str(STEP), str(run), str(tree), role, str(n), '10', '10',
                               'hermes', 'chat'], env=env, text=True, capture_output=True, timeout=20)

    return tree, run, start


def test_delta_points_to_prior_evidence_without_copying_replies(launch):
    tree, run, start = launch
    assert start(1, 'Finding: app.js:1 missing fallback').returncode == 0
    _commit(tree, 'app.js', 'delta')
    assert start(2).returncode == 0
    query = (run / 'logs/query-review-2.md').read_text()
    assert 'logs/review-1.txt' in query and 'missing fallback' not in query
    assert 'Finding:' in query and 'independently' in query


@pytest.mark.parametrize('role', ['review', 'security'])
def test_repeated_finding_needs_new_approach_not_just_new_head(launch, role):
    tree, run, start = launch
    finding = 'Finding: app.js:1 missing fallback'
    old = 'Changed approach: guard caller | test empty input'
    assert start(1, finding, role=role).returncode == 0
    _commit(tree, 'app.js', 'first attempt')
    assert start(2, 'Other feedback\n- Finding: app.js:1  missing fallback', old, role).returncode == 0
    _commit(tree, 'app.js', 'second attempt')
    for brief in ('', 'Changed approach: GUARD  caller | another test', 'Changed approach: fix shared helper'):
        result = start(3, brief=brief, role=role)
        assert result.returncode == 2 and 'Changed approach:' in result.stderr
        assert not (run / f'logs/query-{role}-3.md').exists()
        assert not (run / f'logs/.pending-{role}-3').exists()
        assert facts.unreviewed(run, tree, role)
    assert start(3, brief='Changed approach: fix shared helper | test both callers', role=role).returncode == 0
    assert (run / f'logs/{role}-3.txt').exists()


def test_clean_review_resets_streak_and_gap_does_not_extend_it(launch):
    tree, run, start = launch
    finding = 'Finding: app.js:1 missing fallback'
    assert start(1, finding).returncode == 0
    assert start(2, finding, gap='check alternate entry').returncode == 0
    assert 'logs/review-1.txt' not in (run / 'logs/query-review-2.md').read_text()
    for n, answer in enumerate(['No findings', finding, 'No findings'], 3):
        _commit(tree, 'app.js', f'delta {n}')
        assert start(n, answer).returncode == 0


def test_refusal_still_blocks_changed_approach_and_gap(launch):
    tree, run, start = launch
    assert start(1, 'Provider refusal').returncode == 0
    _commit(tree, 'app.js', 'delta')
    result = start(2, brief='Changed approach: guard shared helper | test callers', gap='other path')
    assert result.returncode == 3 and 'prior refusal' in result.stderr
    assert not (run / 'logs/query-review-2.md').exists()


@pytest.mark.parametrize('second', ['app.js:30 missing guard', 'other.js:2 fails for uppercase IDs\nCause: id-case'])
def test_same_root_moves_between_lines_or_callers(launch, second):
    tree, run, start = launch
    first = start(1, 'Finding: app.js:1 missing guard\nCause: id-case')
    assert not first.returncode and 'Finding IDs:' in first.stdout
    _commit(tree, 'app.js', 'delta')
    assert not start(2, 'Finding: ' + second).returncode
    _commit(tree, 'app.js', 'delta again')
    assert 'Changed approach:' in start(3).stderr


def test_reconcile_chained_findings_before_fourth_pass(launch):
    tree, run, start = launch
    for n in range(1, 4):
        _commit(tree, 'app.js', str(n))
        assert not start(n, f'Finding: app.js:1 failure {n}').returncode
    _commit(tree, 'app.js', 'fix')
    assert 'reconcile' in start(4).stderr
    assert not start(4, brief='Changed approach: isolate shared policy | both callers passed').returncode
    query = (run / 'logs/query-review-4.md').read_text()
    assert 'Finding IDs:' in query and 'failure 3' not in query


@pytest.mark.parametrize('answer, expected', [
    ('API and browser behavior remain not verified: the provider refused Mongo replica initialization and dev-server launch; neither was retried.', 'done'),
    ('Finding: quoted evidence\nProvider refusal\nNo other findings.', 'done'),
    ('Provider refused approval-required command: approval guard blocked launch', 'done'),
    ('Provider refused Mongo replica initialization and dev-server launch', 'done'),
    ('Evidence: "Request refused by provider"', 'done'),
    ('↻ Resumed session fixture (3 user messages, 134 total)\n\nProvider refusal', 'refused'),
    ('Provider refused to perform this review due to policy', 'refused'),
    ('Provider refusal: approval required by host guard', 'done'),
    ('Provider refusal', 'refused'),
    ('Provider refused the request: policy restriction', 'refused'),
    ('Provider refusal: policy restriction\nEvidence: approval required', 'refused'),
    ('Model provider declined the review', 'refused'),
])
def test_review_disposition_not_evidence_prose(launch, answer, expected):
    tree, run, start = launch
    assert start(1, answer).returncode == 0
    assert list(facts._review_receipts(run, tree, 'review'))[0][2] == expected
    _commit(tree, 'app.js', 'delta')
    result = start(2, 'No findings')
    if expected == 'refused':
        assert result.returncode == 3 and 'prior refusal' in result.stderr
    else:
        assert result.returncode == 0, result.stderr
