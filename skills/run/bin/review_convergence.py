"""Add scoped evidence pointers to a review query; never issue review receipts."""
from pathlib import Path
import re
import sys

from cpipe import _fold, _launch_files, _review_receipts, reply


def findings(log):
    return {_fold(line) for line in re.findall(r'(?im)^[ \t]*(?:[-*] )?Finding:[ \t]*(.+)$', reply(log))
            if line.strip()}


def approach(query):
    fields = re.findall(r'(?m)^Changed approach: (.*)$', query.read_text())
    if len(fields) == 1:
        repair, _, check = fields[0].partition('|')
        if repair.strip() and check.strip():
            return _fold(repair).casefold()
    return None


def check_progress(logs, role, history, candidate):
    # Only compare consecutive completed reviews of the same scope. A clean one resets the streak.
    common = None
    tried = set()
    proposed = approach(candidate)
    for index, (n, _) in enumerate(reversed(history)):
        current = findings(logs / f'{role}-{n}.txt')
        common = current if common is None else common & current
        if not common:
            break
        tried.add(approach(logs / f'query-{role}-{n}.md'))
        if index and (not proposed or proposed in tried):
            raise SystemExit('Repeated finding; reconcile prior evidence and supply '
                             'Changed approach: different repair or diagnostic | focused check and result')


def guide(run, tree, role, gap, candidate):
    rounds = (n for _, _, kind, n in _launch_files(run) if kind == role)
    scope = _fold(gap).casefold()
    history = [(n, head) for n, (head, label, status) in
               zip(rounds, _review_receipts(run, tree, role))
               if status == 'done' and label == scope]
    if len(history) >= 2:
        check_progress(Path(run) / 'logs', role, history, Path(candidate))
    if history:
        n, head = history[-1]
        print(f'\nPrior evidence: logs/{role}-{n}.txt (HEAD {head}, see archived query for scope). '
              'Reuse only checks whose inputs and coverage are unchanged; never reuse a verdict.')
    print('Review the requested scope independently. Begin each open finding with a stable line '
          '“Finding: path:line problem”. Do not label resolved items or a clean result as findings.')


if __name__ == '__main__':
    guide(*sys.argv[1:])
