"""Add scoped evidence pointers to a review query; never issue review receipts."""
import hashlib
from pathlib import Path
import re
import sys

from cpipe import _fold, _launch_files, _review_receipts, reply


def findings(log):
    # Match location drift independently of an optional cross-caller cause key.
    issues, causes = [], set()
    pattern = (r'(?im)^[ \t]*(?:[-*] )?Finding:[ \t]*([^\n]+)'
               r'(?:\n[ \t]*Cause: ([a-z0-9][a-z0-9-]{0,47})[ \t]*$)?')
    for line, cause in re.findall(pattern, reply(log)):
        if not line.strip():
            continue
        issue = re.sub(r':\d+(?::\d+)?(?= )', '', _fold(line), count=1)
        ident = hashlib.sha256(issue.encode()).hexdigest()[:12]
        if ident in issues:
            ident += '-' + str(len(issues) + 1)
        issues.append(ident)
        if cause:
            causes.add('cause:' + cause.lower())
    return issues, causes


def approach(query):
    fields = re.findall(r'(?m)^Changed approach: (.*)$', query.read_text())
    if len(fields) == 1:
        repair, _, check = fields[0].partition('|')
        if repair.strip() and check.strip():
            return _fold(repair).casefold()
    return None


def check_progress(logs, role, history, candidate):
    # Only compare consecutive completed reviews of the same scope. A clean one resets the streak.
    tried = set()
    proposed = approach(candidate)
    previous = set()
    for index, (n, _) in enumerate(reversed(history)):
        issues, causes = findings(logs / f'{role}-{n}.txt')
        if not issues:
            break
        current = set(issues) | causes
        if not index:
            print('Finding IDs: ' + ', '.join(issues) + ' (prior log order; verify each disposition).')
        tried.add(approach(logs / f'query-{role}-{n}.md'))
        if (index >= 2 or previous & current) and (not proposed or proposed in tried):
            raise SystemExit('Repeated finding or three open rounds; reconcile prior evidence and supply '
                             'Changed approach: different repair or diagnostic | focused check and result')
        previous = current


def guide(run, tree, role, gap, candidate):
    rounds = (n for _, _, kind, n in _launch_files(run) if kind == role)
    scope = _fold(gap).casefold()
    history = [(n, head) for n, (head, label, status) in
               zip(rounds, _review_receipts(run, tree, role))
               if status == 'done' and label == scope]
    if history:
        check_progress(Path(run) / 'logs', role, history, Path(candidate))
        n, head = history[-1]
        print(f'\nPrior evidence: logs/{role}-{n}.txt (HEAD {head}, see archived query for scope). '
              'Reuse only checks whose inputs and coverage are unchanged; never reuse a verdict.')
    print('Review the requested scope independently. Begin each open finding with a stable line '
          '“Finding: path:line problem”. On the next line add “Cause: short-kebab-key”; reuse it only '
          'for the same defect across callers. Return all findings together. Do not label resolved items or a clean result as findings.')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--ids':
        ids, _ = findings(sys.argv[2])
        if ids:
            print('Finding IDs: ' + ', '.join(ids) + ' (log order)')
    else:
        guide(*sys.argv[1:])