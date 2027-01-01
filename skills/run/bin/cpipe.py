"""cpipe's facts: check results, comparisons, the step checklist and the run's verdict.

It reads files and prints data and verdicts. It never starts a model, picks a step or stops a run: the model runs
every step and acts on what this prints (skills/run/SKILL.md). Standard library only. A malformed call (an unknown
option, a missing argument, a run dir that does not exist) prints its usage and exits 2 before anything is written;
`<command> --help` prints one command's usage.

  python3 cpipe.py results <out.json> <junit|jest|tsc|eslint|lines> <file>... --log <check.sh log> [--root <dir>]
  python3 cpipe.py results <out.json> --begin [--shard I/N]
  python3 cpipe.py reparse-jest <out.json> <root> <raw.json> <check.log> [<raw.json> <check.log> ...]
  python3 cpipe.py track <run dir> bind <id> <check> <test-id> | miss <id> <attempt-id> <observation>
  python3 cpipe.py parity <run dir> <clean base tree> <executable probe>
  python3 cpipe.py compare <run dir> <check>
  python3 cpipe.py supersede <run dir> <red check> <corrected check>
  python3 cpipe.py track <run dir> add <step> <text> | set <id> <open|implemented|done|skip|user> [<evidence>, for user `<kind>: …`, a question `answer: R2: …`] [--after ready|merge] | open [<step>]
  python3 cpipe.py gate <run dir> [--before-ready | --before-merge]
  python3 cpipe.py pr-proof <run dir> <PR> <final body> <public QA summary> [upload-result.json] [--require-screenshots]
  python3 cpipe.py ci <run dir> <pull request> [--wait [--every <seconds>]]
  python3 cpipe.py report <run dir> [--draft] [--check]
  python3 cpipe.py active <run dir> [--inherit | --done | --hold|--resume "<the user's words>"]
  python3 cpipe.py retire <classic run dir>
  python3 cpipe.py chat [<profile>]
  python3 cpipe.py inherit <run dir> <profile> <session id | new>
  python3 cpipe.py brief <run dir> <worktree> <role> <round> [--resume] [--bare]
  python3 cpipe.py rounds <run dir>
  python3 cpipe.py hosted <run dir> <pr>
  python3 cpipe.py cap <run dir> <role>
  python3 cpipe.py grant <run dir> <role> <rounds> "<the user's words>" | grant <run dir> ci "<the user's words>"
  python3 cpipe.py session <run dir> <role> <profile> <session id | last>
  python3 cpipe.py context <run dir> <worktree> [--base <ref>] [<file or symbol>]...
  python3 cpipe.py route <run dir> [--inspect] [--signal <name>=<evidence>]... [--diff <worktree> <base> [--promote <incoming>]]
  python3 cpipe.py plan-check <run dir> [<worktree>]
  python3 cpipe.py note <run dir> [--step <text>] [--next <text>] [--wake <process ids>|""] [--log <line>]
  python3 cpipe.py preview <log>
  python3 cpipe.py reply <role log> [--match TEXT]
  python3 cpipe.py compacted <profile> <role log>
  python3 cpipe.py lanes <batch dir> [--at-once <n>] [--report <lane>] [--read-only | --dispatch <lane> ...]
  python3 cpipe.py cost <run dir> <worktree> [--start [--reopen] | --final]
  python3 cpipe.py port <source commit or from..to> <base> [--repo <source repository>]
"""

from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
import shutil
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

STATUSES = ("open", "implemented", "done", "not-verified", "skip", "user")
# What only the user may do (lifecycle.md, Unattended): how the code should behave, or which fix, is never one
USER_KINDS = ("credentials", "destructive", "external", "approval", "answer", "permission")
NOT_USER = ("{} is the loop's work, not the user's: `user` is only for " + ", ".join(USER_KINDS) +
            " (evidence `<kind>: …`); a choice between fixes or scope is decided by the run, but two of the "
            "user's own lines that cannot both hold are theirs to settle: ask it as a spec question "
            "(`answer: R2: …`, spec.md, Reconcile) and work on the rest")


# What `skip` may mean: the item does not exist in this change, or this machine cannot run it; never "too big" or
# "out of scope", and never a user's instruction (only the user drops one)
SKIP_KINDS = ("n/a", "machine")
NOT_SKIP = ("{} cannot be skipped: `skip` is only for " + ", ".join(SKIP_KINDS) + " (evidence `<kind>: …`: "
            "it does not exist in this change, or this machine cannot run it); anything else is the loop's work")
NOT_SKIP_TOLD = "{} is the user's instruction: only the user drops it, so it is done or still the loop's work"


def _kind(evidence, kinds):
    return evidence.split(":", 1)[0].strip().lower() in kinds


def _for_user(evidence):
    return _kind(evidence, USER_KINDS)


# A question for the user names the spec line it settles (spec.md, Questions): `answer: R2: <question>`
ASKS = re.compile(r"^answer:\s*([RC]\d+)\b", re.I)
NOT_ASK = ("{} is not a spec question: a question names the spec line it settles (`answer: R2: …`, the line in "
           "spec.md); any other choice is the run's")
SPEC_LINE = re.compile(r"^\s*-\s*\**([RCDNIL]\d+)\**\s*:(.*)$")
TRACED = "RCDL"  # the lines the delivery proves: requirements, constraints, the agreed design, what it is like
UNTRACED = "spec {} has no checklist item: `track add plan \"{}: <the line>\"`, closed with its proof"
UNLIKE = ("spec has no L line: name the existing feature of the same kind this change is like and what it matches "
          "(`- L1: <output> · like: <file:line> · matches: <fields, format, template, whose time zone>`), or "
          "`- L1: none · why: <nothing of its kind exists>` (spec.md, Like)")
UNSOURCED = "spec {} has no source in the user's words (` · from: \"<their exact words>\"`); a reading of yours is an I line"


def _spec(run_dir):
    """spec.md's lines by id: R requirements, C constraints, D the agreed design, N non-goals, I inferences, the run's own readings."""
    try:
        text = (Path(run_dir) / "spec.md").read_text()
    except OSError:
        return {}
    return {m.group(1).upper(): m.group(2).strip() for m in map(SPEC_LINE.match, text.splitlines()) if m}


def _drafting(run_dir):
    try:
        return bool(re.search(r"(?m)^Status: drafting", (Path(run_dir) / "spec.md").read_text()))
    except OSError:
        return False


def _traced(items, ident):
    """The checklist items that prove a spec line: their text starts with its id."""
    return [i for i in items if re.match(rf"\**{ident}\b", i["text"])]


def _asks(run_dir, evidence):
    m = ASKS.match(evidence.strip())
    return bool(m) and m.group(1).upper() in _spec(run_dir)


# The goal needs what a limit stops (a large refactor, a cap, the user's own limit): asked, never dropped (spec.md,
# Permission). `permission: <what the goal needs and what stops it> · recommended: <the run's advice>`
PERMITS = re.compile(r"^permission:\s*\S.*·\s*recommended:\s*\S", re.I | re.S)
NOT_PERMIT = ("{} needs `permission: <what the goal needs and the limit that stops it> · recommended: <your "
              "advice and why>` (spec.md, Permission)")
LINE_COL = re.compile(r"[:(]\d+(?:[:,]\d+)?\)?(?=[:\s]|$)")


def _rel(path, root):
    """A tree-independent id part: the base and delivery worktrees live in different folders."""
    path = str(path or "")
    try:
        return os.path.relpath(path, root) if os.path.isabs(path) else path
    except ValueError:
        return path


# Clock values a failure message carries (an HTTP Date header, a logged timestamp) differ on every run, so the
# same failure on the base and the delivery would otherwise never match.
VOLATILE = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{1,2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2} GMT\b"
                      r"|\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b")


def _unrooted(text, root):
    """Text with the checked tree's own folder removed: the base and delivery trees live in different folders."""
    text = str(text or '')
    for prefix in {str(Path(root).resolve()) + '/', str(Path(root).absolute()) + '/'}:
        text = text.replace(prefix, '')
    return text


def _diagnostic_detail(text):
    text = re.sub(r'\b(GENERATED|Report generated on) +(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) '
                  r'\d{1,2}, \d{4} \d{1,2}:\d{2} +[AP]M\b', r'\1 <time>', text)
    # Status assertions often include the request path. Number generated object
    # segments by first use so repeated and distinct references stay distinct.
    if re.fullmatch(r'/[\w./-]+\s+[1-5]\d\d\s+!==\s+[1-5]\d\d\s*', text):
        ids = {}

        def object_id(match):
            return f'<object:{ids.setdefault(match[0], len(ids))}>'

        text = re.sub(r'(?<=/)[a-f0-9]{24}(?=[/\s])', object_id, text)
    # Keep the fatal reason, signal, modules and relative offsets. Only the
    # process header, absolute frame addresses and register values vary per run.
    if 'Failed to launch the browser process:' in text and 'Received signal ' in text:
        text = re.sub(r'(?m)^\[\d+:\d+:\d{4}/\d{6}\.\d+:(?=FATAL:)', '[', text)
        text = re.sub(r'(?m)^(#\d+ )0x[\da-f]+(?= \([^)\n]+\+0x[\da-f]+\))', r'\1<addr>', text)
        text = re.sub(r'\b(r(?:[89]|1[0-5])|[abcd]x|[ds]i|[bsi]p|efl|cgf|erf|trp|msk|cr2): [\da-f]{16}\b',
                      r'\1: <reg>', text)
    return text


def _signature(out, name, detail, root):
    if detail and detail.strip():
        normalized = ' '.join(VOLATILE.sub('<time>', _unrooted(detail, root)).split())
        out.setdefault('diagnostics', {}).setdefault(name, set()).add(hashlib.sha256(normalized.encode()).hexdigest())


def _junit(files, root):
    out = {"passed": set(), "failed": set(), "skipped": set(), "errors": set()}
    for f in files:
        for case in ET.parse(f).iter("testcase"):
            where = _rel(case.get("file") or case.get("classname") or "", root)
            name = f"{where}::{_unrooted(case.get('name', ''), root)}"  # node names a failed file by its path
            kids = {child.tag for child in case}
            state = ("failed" if kids & {"failure", "error"} else "skipped" if "skipped" in kids else "passed")
            out[state].add(name)
            for child in case:
                if child.tag in ('failure', 'error'):
                    detail = child.get('message') or child.text
                    if detail:
                        detail = _diagnostic_detail(detail)
                        _signature(out, name, f"{child.tag}:{child.get('type', '')}:{detail}", root)
    return out


def _jest_generated_ids(detail, suite):
    """Canonicalize ObjectIds made during this suite while retaining identity relationships.

    Older IDs remain literal: a changed stored identifier can be the diagnostic.
    Without valid Jest timing, retain every value instead of guessing.
    """
    start, end = suite.get('startTime'), suite.get('endTime')
    if type(start) is not int or type(end) is not int or not 0 < start <= end:
        return detail
    ids = {}

    def replace(match):
        value = match.group()
        if not start // 1000 <= int(value[:8], 16) <= end // 1000:
            return value
        return f'<object:{ids.setdefault(value, len(ids))}>'

    return re.sub(r'(?<![a-fA-F0-9])[a-f0-9]{24}(?![a-fA-F0-9])', replace, detail)


def _jest(files, root, *, generated_ids=True):
    out = {"passed": set(), "failed": set(), "skipped": set(), "errors": set()}
    for f in files:
        data = json.loads(Path(f).read_text())
        if not isinstance(data, dict) or not isinstance(data.get("testResults"), list):
            raise ValueError("invalid Jest report")
        has_failure = False
        for suite in data["testResults"]:
            where = _rel(suite.get("name") or suite.get("testFilePath"), root)
            tests = suite.get("assertionResults") or suite.get("testResults") or []
            for t in tests:
                name = f"{where}::{_unrooted(' '.join([*t.get('ancestorTitles', []), t.get('title', '')]).strip(), root)}"
                status = t.get("status")
                if status == 'failed':
                    message = '\n'.join(t.get('failureMessages') or [])
                    _signature(out, name, _jest_generated_ids(message, suite) if generated_ids else message, root)
                    if re.search(r'Exceeded timeout of \d+ ms', message):
                        out.setdefault('timeouts', set()).add(name)
                has_failure |= status == "failed"
                out["passed" if status == "passed" else "failed" if status == "failed" else "skipped"].add(name)
            if suite.get("status") == "failed" and not any(t.get("status") == "failed" for t in tests):
                has_failure = True
                _signature(out, f"{where}::<suite failed to run>", suite.get('message'), root)
                out["errors"].add(f"{where}::<suite failed to run>")
        if data.get("success") is False and not has_failure:
            raise ValueError("inconclusive failed Jest run without failure details")
    return out


def _tsc(files, root):
    pattern = re.compile(r"^(.+?)(?:\(\d+,\d+\)|:\d+:\d+)\s*[-:]\s*error\s+(TS\d+):\s*(.*)$")
    errors = []
    for f in files:
        for line in Path(f).read_text(errors="replace").splitlines():
            m = pattern.match(line.strip())
            if m:
                errors.append(f"{_rel(m[1], root)}:{m[2]}:{m[3].strip()}")
    return {"passed": set(), "failed": set(), "skipped": set(), "errors": errors}


def _eslint(files, root):
    errors = []
    for f in files:
        for entry in json.loads(Path(f).read_text()):
            for m in entry.get("messages", []):
                if m.get("severity", 2) >= 2:
                    errors.append(f"{_rel(entry.get('filePath'), root)}:{m.get('ruleId') or 'parse'}:{m.get('message')}")
    return {"passed": set(), "failed": set(), "skipped": set(), "errors": errors}


def _lines(files, root):
    """One error per line, any tool: the line and column are dropped, since they move when code is added."""
    errors = []
    for f in files:
        for line in Path(f).read_text(errors="replace").splitlines():
            line = line.strip()
            if line:
                path, _, rest = line.partition(":")
                errors.append(LINE_COL.sub("", f"{_rel(path, root)}:{rest}" if rest else line))
    return {"passed": set(), "failed": set(), "skipped": set(), "errors": errors}


PARSERS = {"junit": ("tests", _junit), "jest": ("tests", _jest), "tsc": ("static", _tsc),
           "eslint": ("static", _eslint), "lines": ("static", _lines)}


def _source(root):
    """Revision plus staged/unstaged inputs; ignored reporter output is not source."""
    def git(*args):
        return subprocess.check_output(['git', '-C', root, *args], stderr=subprocess.DEVNULL)
    try:
        top = Path(os.fsdecode(git('rev-parse', '--show-toplevel')).rstrip('\n'))
    except subprocess.CalledProcessError:
        return None
    root = str(top)
    digest = hashlib.sha256(git('rev-parse', 'HEAD') + git('diff', '--cached', '--raw', '--no-abbrev', 'HEAD'))
    for name in sorted(set(git('ls-files', '--modified', '--others', '--exclude-standard', '-z').split(b'\0')) - {b''}):
        path = top / os.fsdecode(name)
        try:
            st = path.lstat()
            stamp = (st.st_mode, st.st_size, st.st_ctime_ns, st.st_mtime_ns, st.st_ino)
        except FileNotFoundError:
            stamp = None
        digest.update(name + b'\0' + repr(stamp).encode() + b'\0')
    return digest.hexdigest()


def _primary(path):
    m = re.fullmatch(r'(.+\.(?:head|base))-(?:alone[^/]*|group)\.json', path.name)
    return path.with_name(m[1] + '.json') if m else None


def _begin_shard(path, root, shard):
    """Only a fresh first shard or the next unfinished slot can start."""
    index, total = shard
    if index == 1:
        _write_json_atomic(path, dict(incomplete=True))
    source = _source(root)
    if not source or not re.search(r'\.(head|base)\.json$', path.name):
        raise SystemExit('shards require a primary test result in a source tree')
    if index == 1:
        marker = dict(incomplete=True, source=source, total=total, parts=[])
    else:
        marker = _load(path) or {}
        if (not marker.get('incomplete') or marker.get('total') != total
                or len(marker.get('parts', [])) != index - 1):
            raise SystemExit('begin the next unfinished shard with the original total')
        if source != marker.get('source'):
            raise SystemExit('source changed between shards; restart from shard 1')
    marker.update(start=time.time_ns(), shard=index)
    _write_json_atomic(path, marker)


def _collect_shard(path, marker, record):
    """Checkpoint validated results, never exposing a partial aggregate as a primary."""
    states = ('passed', 'failed', 'skipped', 'errors')
    parts = marker['parts']
    seen = {name for part in parts for state in states for name in part[state]}
    if any(seen.intersection(record[state]) for state in states):
        raise SystemExit('overlapping test identities across shards')
    if parts and parts[0].get('prefix', '') != record.get('prefix', ''):
        raise SystemExit('test root changed between shards; restart from shard 1')
    parts.append(record)
    if len(parts) < marker['total']:
        del marker['start'], marker['shard']
        _write_json_atomic(path, marker)
        return marker
    merged = dict(kind='tests', parent=None, source=marker['source'], attempt=parts[0]['attempt'],
                  exit_code=max(part['exit_code'] for part in parts),
                  diagnostics={k: v for part in parts for k, v in part['diagnostics'].items()},
                  shards=[part['attempt'] for part in parts])
    for state in states:
        merged[state] = sorted(name for part in parts for name in part[state])
    merged['prefix'] = parts[0].get('prefix', '')
    if any(part.get('timeouts') for part in parts):
        merged['timeouts'] = sorted(name for part in parts for name in part.get('timeouts', []))
    _write_json_atomic(path, merged)
    return merged


def begin_results(out, *, before_run=False, root='.', shard=None, baseline_key=None, reuse_from=None):
    path = Path(out)
    if baseline_key is not None or reuse_from:
        if not (before_run and not shard and path.name.endswith('.base.json') and baseline_key
                and baseline_key.strip() and (not reuse_from or Path(reuse_from).name == path.name)):
            raise SystemExit('baseline reuse requires matching <check>.base.json and a nonempty key')
        scope = subprocess.check_output(['git', '-C', root, 'rev-parse', '--path-format=absolute',
                                         '--git-common-dir', '--show-prefix'])
        baseline_key = hashlib.sha256(scope + baseline_key.encode()).hexdigest()
        if reuse_from:
            try:
                prior = _result_record(Path(reuse_from))
            except (OSError, ValueError):
                prior = None
            if (prior and prior.get('baseline_key') == baseline_key and prior.get('source')
                    and prior['source'] == _source(root) and prior.get('exit_code') in (0, 1, 2)):
                if Path(reuse_from).resolve() != path.resolve():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    _write_json_atomic(path, prior)
                return prior
    path.parent.mkdir(parents=True, exist_ok=True)
    if shard:
        return _begin_shard(path, root, shard)
    marker: dict = {'incomplete': True}
    path.write_text(json.dumps(marker))  # invalidate old evidence before inspecting inputs
    if before_run:
        if baseline_key:
            marker['baseline_key'] = baseline_key
        parent = _primary(path)
        marker.update(start=time.time_ns(), source=_source(root), parent=(_load(parent) or {}).get('attempt') if parent else None)
        path.write_text(json.dumps(marker))


def _runner_exit(log):
    with Path(log).open('rb') as stream:
        stream.seek(max(0, os.fstat(stream.fileno()).st_size - 64))
        match = re.search(rb'(?:^|\n)exit (\d+)\n?\Z', stream.read())
    if not match:
        raise SystemExit('no completed runner exit status')
    return int(match[1])


def reparse_jest_shards(out, raw_logs, root):
    """Recompute diagnostics from an existing complete sharded Jest attempt.

    Preserve the original receipt and all outcomes; fail closed on stale inputs,
    changed source, runner status, or an identity inventory mismatch.
    """
    path = Path(out)
    record = _result_record(path)
    if not record or record.get('kind') != 'tests' or not record.get('shards'):
        raise SystemExit('need an existing complete sharded test result')
    if record.get('source') != _source(root):
        raise SystemExit('source changed; rerun the check')
    if len(raw_logs) != len(record['shards']):
        raise SystemExit('supply one reporter and runner log for each shard, in order')
    states = ('passed', 'failed', 'skipped', 'errors')
    combined = {state: set() for state in states}
    diagnostics, original_diagnostics, exits = {}, {}, []
    for (raw, log), attempt in zip(raw_logs, record['shards']):
        if any(not Path(p).is_file() or Path(p).stat().st_mtime_ns < attempt for p in (raw, log)):
            raise SystemExit('reporter or runner log predates its shard attempt')
        status = _runner_exit(log)
        data = _jest([raw], root)
        failures = bool(data['failed'] or data['errors'])
        if status != int(failures) or not (data['passed'] or failures):
            raise SystemExit('inconclusive runner exit status')
        seen = set().union(*combined.values())
        if any(seen.intersection(data[state]) for state in states):
            raise SystemExit('overlapping test identities across shards')
        for state in states:
            combined[state].update(data[state])
        if data.get('diagnostics'):
            diagnostics.update(data['diagnostics'])
            original_diagnostics.update(_jest([raw], root, generated_ids=False).get('diagnostics', {}))
        exits.append(status)
    if max(exits) != record['exit_code'] or any(sorted(combined[s]) != record[s] for s in states):
        raise SystemExit('shard outcomes or test identities differ from the original receipt')
    current = {k: sorted(v) for k, v in diagnostics.items()}
    original = {k: sorted(v) for k, v in original_diagnostics.items()}
    if record.get('diagnostics') not in (original, current):
        raise SystemExit('reporter diagnostics differ from the original receipt')
    if record['source'] != _source(root):
        raise SystemExit('source changed; rerun the check')
    record['diagnostics'] = current
    _write_json_atomic(path, record)
    return record


def results(out, fmt, files, root, log=None, *, shard=None):
    path = Path(out)
    if any(Path(f).resolve() == path.resolve() for f in files):
        raise SystemExit('raw and normalized results need separate files')
    previous = _load(path) if path.is_file() else None
    marker = previous if isinstance(previous, dict) and previous.get('incomplete') else {}
    started = marker.get('start')
    if shard or 'parts' in marker:
        if (not shard or not started or not log or fmt not in ('junit', 'jest')
                or shard != (marker.get('shard'), marker.get('total'))):
            raise SystemExit('begin this test shard first and collect with matching --shard and --log')
    if not started:
        begin_results(out)
    named = re.search(r'\.(?:base|head)(?:-(?:alone.*|group))?\.json$', path.name)
    if named and (not started or not log):
        raise SystemExit('begin the check first and supply --log from check.sh')
    if not files or fmt not in PARSERS:
        raise SystemExit('results needs a supported format and reporter input')
    kind, parse = PARSERS[fmt]
    missing = [str(f) for f in files if not Path(f).is_file()]
    if missing:
        raise SystemExit(f"no results file {', '.join(missing)}: run the check again with its reporter writing it")
    if started is not None and any(Path(f).stat().st_mtime_ns < started for f in [*files, *([log] if log else [])]):
        raise SystemExit('reporter output predates this attempt: rerun with fresh raw output')
    try:
        data = parse(files, root)
    except (ET.ParseError, ValueError) as exc:
        raise SystemExit(f"results file cut off or unreadable ({exc}): run the check again with its reporter")
    signatures = data.pop('diagnostics', {})
    status = None
    if log:
        status = _runner_exit(log)
        failures = bool(data['failed'] or data['errors'])
        allowed = (1, 2) if fmt == 'tsc' else (1,)
        if (status == 0 and failures) or (status != 0 and (status not in allowed or not failures)):
            raise SystemExit(f'inconclusive runner exit {status}; inspect its log')
        if kind == 'tests' and not (data['passed'] or failures):
            raise SystemExit('required test check executed no tests')
        if started and marker['source'] != _source(root):
            raise SystemExit('source changed during check; rerun on stable inputs')
    record = {"kind": kind, **{k: sorted(v) for k, v in data.items()}}
    if named:
        if kind == 'tests' and marker.get('source'):
            record['prefix'] = _git_out(root, 'rev-parse', '--show-prefix')
        if marker.get('baseline_key'):
            record['baseline_key'] = marker['baseline_key']
        record.update(attempt=started, source=marker.get('source'), parent=marker.get('parent'), exit_code=status,
                      diagnostics={k: sorted(v) for k, v in signatures.items()})
    if shard:
        return _collect_shard(path, marker, record)
    Path(out).write_text(json.dumps(record, indent=1) + "\n")
    return record


def _load(path):
    return json.loads(path.read_text()) if path.is_file() else None


def _result_record(path, *, allow_raw=False, content=None):
    if not path.is_file():
        return None
    problem = f"{path.name}: invalid comparison record; regenerate it with results (keep raw reporter output separate)"
    try:
        data = _load(path) if content is None else json.loads(content)
    except (OSError, ValueError) as exc:
        raise ValueError(problem) from exc
    if isinstance(data, dict) and data.get('incomplete'):
        raise ValueError(f'{path.name}: latest attempt incomplete; collect fresh reporter output')
    if not isinstance(data, dict) or data.get("kind") not in ("tests", "static"):
        if allow_raw:
            return None
        raise ValueError(problem)
    if not all(isinstance(v := data.get(k), list) and all(isinstance(n, str) for n in v)
               for k in ("passed", "failed", "skipped", "errors")):
        raise ValueError(problem)
    if not isinstance(data.get('exit_code'), int) or not data.get('attempt'):
        raise ValueError(f'{path.name}: missing runner evidence; regenerate it with results --begin and --log')
    return data


def _bad(r):
    return set(r["failed"]) | set(r["errors"]) if r else set()


def _primary_link(run, check, replacement):
    """Validate both snapshots and the live delivery source before pinning their bytes."""
    d = run / 'results'
    problem = f'{check}: invalid or stale primary supersession'
    if not all(isinstance(key, str) and re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', key)
               for key in (check, replacement)):
        raise ValueError(problem)
    old, new = (d / f'{key}.head.json' for key in (check, replacement))
    if any(path.is_symlink() or not path.is_file() for path in (old, new)):
        raise ValueError(problem)
    original, corrected = old.read_bytes(), new.read_bytes()
    red = _result_record(old, content=original)
    green = _result_record(new, content=corrected)
    for row in (red, green):
        if (not row or row['kind'] != 'tests' or row.get('parent', False) is not None
                or type(row['attempt']) is not int or row['attempt'] <= 0
                or type(row['exit_code']) is not int or not isinstance(row.get('source'), str)
                or not re.fullmatch('[0-9a-f]{64}', row['source'])):
            raise ValueError(problem)
    names = _bad(red) | set(red['passed'] + red['skipped'])
    if (not _bad(red) or red['exit_code'] != 1 or green['exit_code'] != 0 or _bad(green)
            or green['skipped'] or green.get('diagnostics') != {} or not names.issubset(green['passed'])
            or not red['attempt'] < green['attempt'] <= time.time_ns() or red['source'] == green['source']):
        raise ValueError(problem)
    # Gate and recovery may be invoked from outside the delivery worktree.
    tree = _run_worktree(run) or run.parent.parent
    if (_git_out(tree, 'rev-parse', '--absolute-git-dir') != str(run.parent)
            or _source(tree) != green['source']):
        raise ValueError(problem)
    return dict(check=check, replacement=replacement, red_attempt=red['attempt'],
                green_attempt=green['attempt'], red_source=red['source'], green_source=green['source'],
                red_sha256=hashlib.sha256(original).hexdigest(),
                green_sha256=hashlib.sha256(corrected).hexdigest())


def _supersession(run_dir, check, replacement=None):
    """Record or replay a link between intact primary results, never an isolated rerun."""
    run = Path(run_dir).resolve()
    d = run / 'results'
    receipt = d / f'{check}.supersession.json'
    recording = replacement is not None
    if not recording and not receipt.exists():
        return None
    problem = f'{check}: invalid or stale primary supersession'
    try:
        if not recording:
            saved = _load(receipt)
            replacement = saved.get('replacement') if isinstance(saved, dict) else None
        link = _primary_link(run, check, replacement)
        if recording:
            _write_json_atomic(receipt, link, replace=False)
        if _load(receipt) != link:
            raise ValueError(problem)
        return replacement
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        raise ValueError(problem) from exc


def compare(run_dir, check):
    """Every failing name on the delivery is new, baseline, flaky or still to run alone: never undecided."""
    d = Path(run_dir) / "results"
    base, head = _result_record(d / f"{check}.base.json"), _result_record(d / f"{check}.head.json")
    out = {k: [] for k in ("new", "baseline", "fixed", "flaky", "rerun-head", "rerun-base", "rerun-group", "rerun-base-group")}
    if replacement := _supersession(run_dir, check):
        out['superseded'] = [replacement]
        return out
    if head is None:
        out["rerun-head"] = ["*"]
        return out
    out['fixed'] = sorted(_bad(base) & set(head['passed']))
    if not _bad(head):
        return out  # old reruns cannot add evidence to a clean primary
    static = head.get("kind") == "static"
    if static and base is not None:
        old, current = Counter(base['errors']), Counter(head['errors'])
        out['baseline'] = sorted((old & current).elements())
        out['new'] = sorted((current - old).elements())
        return out
    # Only records `results` wrote: a reporter's raw output saved next to them matches the glob too
    def rerun_record(path, primary):
        row = _result_record(path, allow_raw=True)
        return row if (row and primary and primary.get('source') and row.get('source') == primary['source']
                       and row.get('parent') == primary['attempt']) else None
    alone = {tree: [r for p in sorted(d.glob(f"{check}.{tree}-alone*.json")) if (r := rerun_record(p, primary))]
             for tree, primary in [('base', base), ('head', head)]}
    def same_failure(name, row, other):
        sig = row.get('diagnostics', {}).get(name) if row else None
        return bool(sig and other and sig == other.get('diagnostics', {}).get(name))
    base_bad = {n for r in [base, *alone['base']] if r for n in _bad(r) if same_failure(n, head, r)}
    base_ok = set(base["passed"]) if base else set()
    base_ok |= {n for r in alone["base"] for n in r["passed"]}
    # Run on the base and still not there: the delivery added it, so it can only be new
    base_seen = {n for r in [base, *alone["base"]] if r for k in ("passed", "failed", "skipped", "errors") for n in r[k]}
    head_alone_ok = {n for r in alone["head"] for n in r["passed"]}
    head_alone_bad = {n for r in alone["head"] for n in _bad(r)}
    group = {k: rerun_record(d / f'{check}.{k}-group.json', primary) for k, primary in [('head', head), ('base', base)]}
    for name in sorted(_bad(head)):
        if name in base_bad:
            out['baseline'].append(name)
        elif any(name in _bad(r) for r in [base, *alone['base']] if r):
            out['new'].append(name)  # same test, different or unproven diagnostic
        elif name in head_alone_ok and name not in head_alone_bad:
            if group['head'] and name in group['head']['passed'] and name not in _bad(group['head']):
                out['flaky'].append(name)
            elif name not in _bad(group['head']):
                out['rerun-group'].append(name)
            elif name in _bad(group['base']):
                key = 'baseline' if same_failure(name, head, group['base']) else 'new'
                out[key].append(name)
            elif group['base'] and (name in group['base']['passed'] or name not in base_seen):
                out['new'].append(name)
            else:
                out['rerun-base-group'].append(name)
        elif not static and name not in head_alone_bad:
            out["rerun-head"].append(name)
        elif name in base_ok or (static and base is not None) or (alone["base"] and name not in base_seen):
            out["new"].append(name)
        else:
            out["rerun-base"].append(name)
    return out


def _track_path(run_dir):
    return Path(run_dir) / "track.json"


def _items(run_dir):
    return _load(_track_path(run_dir)) or []


def track(run_dir, action, args):
    items = _items(run_dir)
    if action == "add":
        step, text = args[0], " ".join(args[1:])
        same = [i for i in items if i["step"] == step and i["text"] == text]
        if same:
            return same[0]["id"]
        n = 1 + sum(i["step"] == step for i in items)
        items.append({"id": f"{step}-{n}", "step": step, "text": text, "status": "open", "evidence": ""})
        result = items[-1]["id"]
    elif action in ('bind', 'miss'):
        if len(args) != 3 or not all(arg.strip() for arg in args):
            raise SystemExit(f'track {action} needs a checklist ID, check/attempt and test ID/observation')
        ident, key, value = args
        item = next((row for row in items if row['id'] == ident), None)
        if item is None:
            raise SystemExit(f'no item {ident}')
        if action == 'bind':
            if not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', key):
                raise SystemExit('use a check name, not a path')
            tests = item.setdefault('tests', [])
            if [key, value] not in tests:
                tests.append([key, value])
        else:
            item.setdefault('misses', {})[key] = value
            item.update(status='open', evidence='')
            item.pop('evidence_at', None)
        result = f'{ident}: {action} recorded'
    elif action == "set":
        after = None
        if "--after" in args:
            at = args.index("--after")
            after = args[at + 1] if at + 1 < len(args) else ""
            args = args[:at] + args[at + 2:]
            if after not in AFTER or len(args) < 2 or args[1] != "implemented":
                raise SystemExit("--after ready|merge goes with `implemented`: the PR action that is all that is "
                                 "left of the instruction, done after its gate")
        ident, status, evidence = args[0], args[1], " ".join(args[2:]).strip()
        if status not in STATUSES:
            raise SystemExit(f"status is one of {', '.join(STATUSES)}")
        if status != "open" and not evidence:
            raise SystemExit(f"{ident}: {status} needs its evidence (a result, a file, a count) or its reason")
        if status == "user" and not _for_user(evidence):
            raise SystemExit(NOT_USER.format(ident))
        if status == "user" and _kind(evidence, ("answer",)) and not _asks(run_dir, evidence):
            raise SystemExit(NOT_ASK.format(ident))
        if status == "user" and _kind(evidence, ("permission",)) and not PERMITS.match(evidence.strip()):
            raise SystemExit(NOT_PERMIT.format(ident))
        if status == "skip" and not _kind(evidence, SKIP_KINDS):
            raise SystemExit(NOT_SKIP.format(ident))
        if status == "not-verified" and not _kind(evidence, ("machine",)):
            raise SystemExit(f"{ident}: not-verified needs `machine: <what this machine cannot run>`")
        match = [i for i in items if i["id"] == ident]
        if not match:
            raise SystemExit(f"no item {ident}")
        if status == "skip" and _fold(match[0]["text"]) in map(_fold, _told(run_dir)):
            raise SystemExit(NOT_SKIP_TOLD.format(ident))
        if evidence != match[0].get('evidence', '').strip():
            if status in ('implemented', 'done'):
                match[0]['evidence_at'] = time.time()
            else:
                match[0].pop('evidence_at', None)
        match[0].update(status=status, evidence=evidence)
        if after:
            match[0]['after'] = after
        else:
            match[0].pop('after', None)
        if status == 'done':
            match[0].pop('misses', None)
        result = f"{ident} {status}"
    elif action == "open":
        step = args[0] if args else None
        return "\n".join(f"{i['id']} [{i['status']}] {i['text']}" for i in items
                         if i["status"] in ("open", "implemented") and
                         (step is None or i["step"] == step)) or "nothing open"
    else:
        raise SystemExit("unknown track action")
    _track_path(run_dir).write_text(json.dumps(items, indent=1) + "\n")
    return result


def _ci_bucket(ci):
    """`gh pr checks` gives a bucket; the check-runs API a conclusion, or a status while it runs."""
    return (ci.get("bucket") or ci.get("conclusion") or ci.get("state") or ci.get("status") or "").lower()


CI_RUNNING = ("pending", "in_progress", "queued", "waiting", "requested", "expected")
CI_TRIES = 10  # ponytail: consecutive failed reads before the wait says so; a GitHub blip (401, 502) passes well within


def _pr_record(run_dir, pr):
    match = re.fullmatch(r"(?:https://[^/\s]+/[^/\s]+/[^/\s]+/pull/)?([1-9]\d*)/?", str(pr))
    if not match:
        raise ValueError("use a pull request URL or number")
    return Path(run_dir) / "results" / f"pr-{match[1]}.json"


def _pr_qa(run_dir):
    return [i for i in _items(run_dir) if i['step'] in ('qa', 'verify', 'design')]


def _head(tree):
    return subprocess.check_output(['git', '-C', str(tree), 'rev-parse', 'HEAD'], text=True).strip()


def _images(markdown):
    visible = re.sub(r'<!--.*?(?:-->|\Z)|```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)|`[^`\n]*`', '', markdown, flags=re.S)
    return set(re.findall(r'!\[[^\]\n]*\]\((https://[^\s)]+)\)', visible)) | set(
        re.findall(r'''<img\b[^>]*?\bsrc=["'](https://[^"'\s]+)["']''', visible, re.I))


def _published(pr, fields, run):
    reply = run(['gh', 'pr', 'view', str(pr), '--json', fields], capture_output=True, text=True, timeout=20)
    if reply.returncode:
        if 'baseRefOid' not in fields.split(',') or 'Unknown JSON field: "baseRefOid"' not in reply.stderr:
            raise ValueError('cannot read the published pull request')
        requested = [f for f in fields.split(',') if f != 'baseRefOid']
        lookup = list(dict.fromkeys(requested + ['url', 'headRefOid']))
        view = run(['gh', 'pr', 'view', str(pr), '--json', ','.join(lookup)], capture_output=True, text=True, timeout=20)
        if view.returncode:
            raise ValueError('cannot read the published pull request')
        data = json.loads(view.stdout)
        if not isinstance(data, dict) or not all(f in data for f in lookup):
            raise ValueError('incomplete published pull request')
        match = re.fullmatch(r'https://github\.com/([\w-]+)/([\w.-]+)/pull/([1-9]\d*)', str(data['url']))
        if not match:
            raise ValueError('cannot identify the published pull request')
        owner, repo, number = match.groups()
        rest = run(['gh', 'api', f'repos/{owner}/{repo}/pulls/{number}'], capture_output=True, text=True, timeout=20)
        if rest.returncode:
            raise ValueError('cannot read the published pull request base')
        remote = json.loads(rest.stdout)
        if not isinstance(remote, dict) or not all(isinstance(remote.get(k), dict) for k in ('base', 'head')):
            raise ValueError('incomplete published pull request base or head')
        base = remote['base'].get('sha')
        if (remote.get('html_url') != data['url'] or remote['head'].get('sha') != data['headRefOid']
                or ('body' in requested and (remote.get('body') or '') != data['body'])
                or not all(isinstance(s, str) and re.fullmatch(r'[a-f0-9]{40}', s)
                           for s in (base, data['headRefOid']))):
            raise ValueError('published pull request changed during read')
        data['baseRefOid'] = base
        return {f: data[f] for f in fields.split(',')}
    return json.loads(reply.stdout)


def _body_hash(body):
    return hashlib.sha256(body.replace('\r\n', '\n').strip().encode()).hexdigest()


def pr_proof(run_dir, pr, body_file, qa_file, upload=None, *, require_screenshots=False, run=subprocess.run):
    """Read back one published PR. Never post, upload or change its state."""
    record = _pr_record(run_dir, pr)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text('{}\n')  # failed rechecks must invalidate an older success
    remote = _published(pr, 'url,headRefOid,baseRefOid,body', run)
    head = _head('.')
    if remote['headRefOid'] != head or (str(pr).startswith('https://') and remote['url'] != str(pr).rstrip('/')):
        raise ValueError('PR target or head differs from this delivery')
    body = remote['body'].replace('\r\n', '\n').strip()
    qa = Path(qa_file).read_text().strip()
    if body != Path(body_file).read_text().strip() or not qa or qa not in body:
        raise ValueError('published body does not match the final body and QA summary')
    if re.search(r'(?im)^[^\n]*(?:\bQA\b|verification|browser testing)[^\n]{0,50}\b(?:still in progress|is in progress|is pending)\b', body):
        raise ValueError('replace the provisional QA statement with final observed results and limitations')
    if re.search(r'(?im)^\s*(?:[-*]\s*)?screenshots? not attached\b', body):
        raise ValueError('omit the screenshot placeholder; describe unverified behavior in the QA summary')
    if require_screenshots or upload is not None or re.search(r'(?im)^#{1,6}\s+screenshots?\s*$', body):
        receipt = _load(Path(upload)) if upload else None
        entries = receipt.get('images') if isinstance(receipt, dict) else None
        linked = _images(body)
        if (not isinstance(entries, list) or not entries or not isinstance(receipt, dict) or receipt.get('missing') != []
                or not all(_images(e['markdown']) & linked for e in entries)):
            raise ValueError('missing published screenshots: attach the reviewed images and verify their upload URLs in the live PR')
    record.write_text(json.dumps(dict(head=head, base=remote['baseRefOid'], tree=str(Path.cwd()),
                                      qa=_pr_qa(run_dir), url=remote['url'], body=_body_hash(body))))
    return f"PASS: verified published PR at {head}"


def _checks(live):
    rows = live['statusCheckRollup']
    if not isinstance(rows, list) or len(rows) >= 100:
        raise ValueError('missing or potentially truncated checks')
    return [dict(name=c.get('name') or c['context'], bucket=_ci_bucket(c),
                   workflow=c.get('workflowName', '')) for c in rows]


def _no_ci(items):
    return any(i['step'] == 'ci' and i['status'] == 'skip' and _kind(i['evidence'], ('n/a',)) for i in items)


def ci(run_dir, pr, every=30, tries=CI_TRIES, run=subprocess.run, sleep=time.sleep, *, once=False):
    """Waits for the pull request's CI, saving results/ci.json on every read. `gh pr checks --watch` ends on the
    first failed request (a passing 401 or 502 from GitHub), so this reads again instead, and gives up only after
    `tries` failed reads in a row."""
    out, failed, err = Path(run_dir) / "results" / "ci.json", 0, ""
    out.parent.mkdir(parents=True, exist_ok=True)
    _pr_record(run_dir, pr)  # validate the target without creating a PR proof record
    once = once or bool(_ci_waived(run_dir))  # the user said not to wait for CI
    while True:
        try:
            live = _published(pr, 'url,headRefOid,baseRefOid,statusCheckRollup', run)
            if not all(re.fullmatch(r'[a-f0-9]{40}', live[k]) for k in ('headRefOid', 'baseRefOid')):
                raise ValueError('invalid CI revision')
            checks = _checks(live)
            snapshot = dict(url=live['url'], head=live['headRefOid'], base=live['baseRefOid'], checks=checks)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            out.unlink(missing_ok=True)  # never reuse a previous green read
            failed += 1
            if once:
                return 1, f'CI snapshot unavailable: {exc}'
            if failed >= tries:
                return 1, f'CI unreadable after {tries} tries: {exc}'
            sleep(every)
            continue
        out.write_text(json.dumps(snapshot, indent=1) + "\n")
        if once:
            return 0, _ci_summary(checks)
        if not checks and failed + 1 < tries and not _no_ci(_items(run_dir)):
            failed += 1
            sleep(every)
            continue
        failed = 0
        running = [c["name"] for c in checks if _ci_bucket(c) in CI_RUNNING]
        if not running:
            return 0, "CI done: " + (", ".join(f"{c['name']} {_ci_bucket(c)}" for c in checks) or "no checks")
        sleep(every)


# Failing test names in hosted logs: Swift Testing, XCTest, pytest, Jest/Vitest, Go.
_HOSTED_NAMES = [re.compile(p) for p in (
    r"✘ Test (\w+)\(.*?\) (?:recorded an issue|failed)", r"✘ Suite (\w+) failed",
    r"Test Case '-\[\S+?\.?(\w+) (\w+)\]' failed", r"^FAILED (\S+?)(?: - |$)", r"^\s*[✕×] (.+?)(?: \(\d+ ?m?s\))?$",
    r"^--- FAIL: (\S+)")]
HOSTED_BASE_RUNS = 5


def _ci_waived(run_dir):
    """The user's words that waive hosted CI for this run (`grant <run dir> ci "<their words>"`), or ''. The model
    judges what the user meant; this only keeps the words it recorded, checked against now.md's Instructions."""
    try:
        for g in _load(Path(run_dir) / "grants.json") or []:
            if g.get("role") == "ci" and g.get("words"):
                return g["words"]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return ''


def _hosted_diagnostics(log, step):
    """Require a complete Prettier inventory; a red step alone proves nothing."""
    log = re.sub(r'\x1b\[[0-9;]*m', '', log)
    text = [re.sub(r'^(?:[^\t]*\t[^\t]*\t)?\d{4}-\S+Z ', '', line) for line in log.splitlines()]
    if 'format:check' in step or 'prettier' in step.lower():
        warnings = [line[7:] for line in text if line.startswith('[warn] ')]
        if not warnings or any('[error]' in line for line in text):
            return []
        summary = re.match(r'Code style issues found in (\d+) files?\.', warnings.pop())
        if not summary or int(summary[1]) != len(set(warnings)) or len(warnings) != len(set(warnings)):
            return []
        return [('format', x.removeprefix('./')) for x in warnings]
    return [('test', group) for line in text for pat in _HOSTED_NAMES
            if (match := pat.search(line)) for group in match.groups() if group]


def _format_config(files, gh, endpoint):
    if any(path.startswith('.github/workflows/') or Path(path).name.startswith(
            ('.prettier', 'prettier.config', '.editorconfig', 'yarn.lock', 'pnpm-lock.')) for path in files):
        return True
    manifests = {p for p in files if Path(p).name in ('package.json', 'package-lock.json')}
    if not manifests:
        return False
    # A new unrelated package is not a formatter change. Missing/truncated patches are ambiguous.
    for row in json.loads(gh(['api', endpoint + '/files?per_page=100'])):
        if row['filename'] not in manifests:
            continue
        changes = [x[1:] for x in (row.get('patch') or '').splitlines() if x.startswith(('+', '-'))]
        if not changes or len(changes) != row['changes'] or any(
                not line.strip() or re.search(r'prettier|format:check|"scripts"|postinstall|preinstall', line, re.I)
                for line in changes):
            return True
        manifests.remove(row['filename'])
    return bool(manifests)


def _job_diagnostics(gh, repo, sha, workflow, job, step):
    # Only immutable, completed job ids. Every lane still checks live revisions,
    # run metadata and scope. Never cache decisions, unknowns or raw log bodies.
    key = json.dumps([3, repo, sha, workflow, job['databaseId'], job['name'], step])
    cache = Path(os.getenv('XDG_CACHE_HOME') or Path.home() / '.cache') / 'cpipe' / 'diagnostics'
    path = cache / (hashlib.sha256(key.encode()).hexdigest() + '.json')
    try:
        saved = json.loads(path.read_text())
        if saved['key'] == key and saved['items']:
            return saved['items']
    except (OSError, ValueError, TypeError, KeyError):
        pass
    # Display names are customizable. Bind the group to the failed step number
    # and its run interval; a same-second failure cannot be isolated reliably.
    endpoint = f"repos/{repo}/actions/jobs/{job['databaseId']}"
    meta = json.loads(gh(['api', endpoint]))
    if meta.get('id') != job['databaseId'] or meta.get('head_sha') != sha:
        return []
    numbers = [x.get('number') for x in job['steps'] if x.get('conclusion') == 'failure']
    failed = [x for x in meta['steps'] if x.get('conclusion') == 'failure']
    if len(failed) != 1 or not failed[0].get('number') or numbers != [failed[0]['number']] or failed[0]['name'] != step:
        return []
    start, end = (failed[0].get(k) or '' for k in ('started_at', 'completed_at'))
    if not start or start >= end:
        return []
    lines = gh(['api', endpoint + '/logs']).splitlines()
    def second(line):
        return line[:19] + 'Z'
    starts = [i for i, line in enumerate(lines) if second(line) == start and ' ##[group]Run ' in line]
    if len(starts) != 1 or not lines[starts[0]].endswith(' ##[group]' + step):
        return []
    body = []
    for line in lines[starts[0]+1:]:
        if ' ##[group]Run ' in line:
            return []
        if ' ##[error]Process completed with exit code ' in line:
            if second(line) != end:
                return []
            break
        body.append(line)
    else:
        return []
    log = '\n'.join(body)

    items = _hosted_diagnostics(log, step)
    if items:
        try:
            cache.mkdir(mode=0o700, parents=True, exist_ok=True)
            _write_json_atomic(path, dict(key=key, items=items))
        except OSError:
            pass
    return items


def _hosted_run(rid, gh, repo, sha, workflow):
    """Keep identities scoped to their job and step, including on older gh versions."""
    data = json.loads(gh(['run', 'view', str(rid), '--json', 'jobs,headSha,workflowName,event']))
    if data.get('headSha') != sha or data.get('workflowName') != workflow:
        raise ValueError('hosted run changed or belongs to a different workflow')
    failed, cancelled, complete = set(), set(), set()
    jobs = data['jobs']
    for job in jobs:
        name, result = job['name'], job.get('conclusion')
        if result in ('cancelled', 'timed_out', 'startup_failure'):
            cancelled.add(name)
        elif result in ('success', 'failure'):
            complete.add(name)
        elif result not in ('skipped', 'neutral'):
            failed.add((name, '', 'unknown', ''))
        if result != 'failure':
            continue
        steps = [x['name'] for x in job.get('steps') or [] if x.get('conclusion') == 'failure']
        if len(steps) != 1:
            failed.add((name, '', 'unknown', ''))
            continue
        step = steps[0]
        # gh run view --log-failed can silently return an empty string. Read the
        # specific job instead; a rerun gets a different job id. Never store raw logs.
        if job.get('databaseId'):
            identities = _job_diagnostics(gh, repo, sha, workflow, job, step)
        else:
            log = '\n'.join(x for x in gh(['run', 'view', str(rid), '--log-failed']).splitlines()
                            # --log-failed includes only failed steps; this job has exactly one.
                            if x.startswith((name + '\t' + step + '\t', name + '\tUNKNOWN STEP\t')))
            identities = _hosted_diagnostics(log, step)
        failed.update((name, step, kind, item) for kind, item in identities or [('unknown', '')])
    return failed, cancelled, complete, data['event']


def _check_run_id(check):
    m = re.search(r'/actions/runs/(\d+)', check.get('detailsUrl') or '')
    return int(m[1]) if m else None


def _latest_checks(checks):
    """A re-triggered workflow leaves its older (often cancelled) run in the rollup; only the newest run counts."""
    def key(c):
        return c.get('workflowName'), c.get('name') or c.get('context')
    newest = {}
    for c in checks:
        if (rid := _check_run_id(c)) and c.get('workflowName'):
            newest[key(c)] = max(newest.get(key(c), 0), rid)
    return [c for c in checks
            if not (rid := _check_run_id(c)) or not c.get('workflowName') or rid == newest[key(c)]]


HOSTED_TEST_STEP = re.compile(r'\b(tests?|specs?|e2e|jest|vitest|pytest|mocha|playwright|cypress)\b', re.I)


def _skipped_test_steps(checks, gh, sha):
    """Test jobs or steps a green workflow skipped (an `if: false`): such CI passed without running those tests."""
    names = {c.get('name') or c.get('context') or '' for c in checks if _ci_bucket(c) in ('skipping', 'skipped')}
    found = {n for n in names if HOSTED_TEST_STEP.search(n)}
    for rid in sorted({r for c in checks if (r := _check_run_id(c)) and _ci_bucket(c) in ('pass', 'success')}):
        try:
            data = json.loads(gh(['run', 'view', str(rid), '--json', 'jobs,headSha']))
        except (ValueError, TypeError, subprocess.SubprocessError):
            continue  # the note is advisory: an unreadable run never turns PASS into an error
        if data.get('headSha') != sha:
            continue
        for job in data.get('jobs') or []:
            for step in job.get('steps') or []:
                if step.get('conclusion') == 'skipped' and HOSTED_TEST_STEP.search(step.get('name') or ''):
                    found.add(f"{job.get('name')}/{step['name']}")
    return sorted(found)


def hosted(run_dir, pr, run=subprocess.run):
    """Only matched, out-of-scope identities on the current base are advisory."""
    repo = re.match(r'https://[^/]+/([^/]+/[^/]+)/pull/', str(pr))

    def gh(args):
        if repo and args[0] == 'run':
            args = [*args, '-R', repo[1]]
        r = run(['gh', *args], capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise ValueError(f"gh {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:200]}")
        return r.stdout
    live = json.loads(gh(['pr', 'view', str(pr), '--json',
                          'url,headRefOid,baseRefName,mergeable,mergeStateStatus,statusCheckRollup,files']))
    repo = repo or re.match(r'https://[^/]+/([^/]+/[^/]+)/pull/', live.get('url') or '')
    head, out = live['headRefOid'], Path(run_dir) / 'results' / 'hosted.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = _load(out) if out.exists() else {}
    seen = seen if isinstance(seen, dict) and seen.get('head') == head else {'head': head, 'reruns': []}
    checks = _latest_checks(live['statusCheckRollup'] or [])
    open_checks = [c.get('name') or c.get('context') or '?' for c in checks
                   if _ci_bucket(c) not in ('pass', 'success', 'skipping', 'skipped', 'neutral')]
    if open_checks and (said := _ci_waived(run_dir)):
        return 0, (f'WAIVED: you said "{said[:160]}": hosted CI never holds this PR ({", ".join(open_checks)} not '
                   f'passed on {head[:8]}). Merge when `gate --before-merge` says READY, respecting repository rules. Name these '
                   'checks once in the report.')
    if any(_ci_bucket(c) in CI_RUNNING for c in checks):
        return 3, f"WAIT: hosted checks still running on {head[:8]} ({live['url']})"
    bad = [c for c in checks if _ci_bucket(c) not in ('pass', 'success', 'skipping', 'skipped', 'neutral')]
    if not bad:
        if skipped := _skipped_test_steps(checks, gh, head):
            return 0, (f"PASS: every hosted check passed on {head[:8]}, but CI skipped these tests: {', '.join(skipped)}. "
                       'Green CI is no evidence for them; name them in the report and rely on the local results.')
        return 0, f"PASS: every hosted check passed on {head[:8]}"
    if not repo or not (number := re.search(r'/pull/(\d+)', live['url'])):
        return 3, 'WAIT: cannot resolve PR repository'
    endpoint = f'repos/{repo[1]}/pulls/{number[1]}'
    info = json.loads(gh(['api', endpoint]))
    base = info['base']['sha']
    files = {f['path'] for f in live.get('files') or []}
    if info['head']['sha'] != head or info['changed_files'] != len(files):
        return 3, 'WAIT: changed head or incomplete PR file inventory; refresh before comparing'
    runs = {}
    for c in bad:
        m = re.search(r'/actions/runs/(\d+)', c.get('detailsUrl') or '')
        if not m or not c.get('workflowName'):
            return 3, 'WAIT: incomparable hosted check: ' + str(c.get('name') or c.get('context'))
        runs[m[1]] = c['workflowName']
    head_failed, base_failed, cancelled, complete, base_ids = set(), set(), {}, {}, []
    for rid, workflow in runs.items():
        failed, cn, finished, event = _hosted_run(rid, gh, repo[1], head, workflow)
        head_failed.update((workflow, *entry) for entry in failed)
        cancelled.update({(workflow, event, name): rid for name in cn})
        for name in finished:
            key = workflow, event, name
            complete[key] = max(complete.get(key, 0), int(rid))
    head_cancelled = {'/'.join(key): rid for key, rid in cancelled.items() if complete.get(key, 0) <= int(rid)}
    for workflow in sorted({entry[0] for entry in head_failed}):
        listed = json.loads(gh(['run', 'list', '--branch', live['baseRefName'], '--workflow', workflow,
                                '--commit', base, '--status', 'completed', '--limit', str(HOSTED_BASE_RUNS),
                                '--json', 'databaseId,headSha,event,conclusion']))
        match = next((r for r in listed if r['headSha'] == base and r['event'] == 'push'
                      and r['conclusion'] in ('success', 'failure')), None)
        if not match:
            return 3, f'WAIT: no comparable {workflow} run on {base[:10]}; verify against that exact base'
        rid = match['databaseId']
        base_ids.append(str(rid))
        if match['conclusion'] == 'failure':
            entries, _, _, _ = _hosted_run(rid, gh, repo[1], base, workflow)
            base_failed.update((workflow, *entry) for entry in entries)
    touched = {Path(path).stem for path in files}
    config = any(x[3] == 'format' for x in head_failed) and _format_config(files, gh, endpoint)
    new_names, unexplained, inherited = set(), set(), set()
    for entry in head_failed:
        workflow, job, step, kind, item = entry
        if kind == 'unknown':
            # A summary job only aggregates the already accounted-for concrete jobs.
            if step == 'Require every job to pass' and any(x[0] == workflow and x[3] != 'unknown' for x in head_failed):
                continue
            if step == 'Require every job to pass' and head_cancelled:
                continue
            unexplained.add(f'{workflow}/{job}/{step}')
        elif (entry not in base_failed or item in files or (kind == 'format' and config)
              or (kind == 'test' and (item in touched or item.split('::')[0] in files))):
            new_names.add(item)
        else:
            inherited.add(item)
    current = json.loads(gh(['api', endpoint]))
    if current['head']['sha'] != head or current['base']['sha'] != base:
        return 3, 'WAIT: PR head or base changed during comparison; refresh'
    seen.update(base=base, base_runs=base_ids, names=sorted(inherited | new_names), new=sorted(new_names),
                baseline=sorted(inherited), unexplained=sorted(unexplained), cancelled=sorted(head_cancelled))
    _write_json_atomic(out, seen)
    if new_names:
        return 1, f'NEW: added or in scope on {head[:8]} vs {base[:8]}: ' + ', '.join(sorted(new_names))
    if unexplained:
        return 3, 'WAIT: failure identity unavailable; compare exact diagnostics: ' + ', '.join(sorted(unexplained))
    rerun = sorted(set(head_cancelled.values()) - set(seen['reruns']))
    if rerun:
        seen['reruns'] += rerun
        out.write_text(json.dumps(seen, indent=1) + "\n")
        return 3, (f"RERUN: {', '.join(sorted(head_cancelled))} cancelled without a result on {head[:8]}. Run "
                   + " && ".join(f"gh run rerun {r} --failed" for r in rerun) + " once, then wait and run hosted again.")
    if head_cancelled:
        return 3, (f"WAIT: {', '.join(sorted(head_cancelled))} cancelled again after a rerun on {head[:8]}; "
                   "report it as a hosted-runner limit, never as a failure of this change.")
    if not inherited:
        return 3, 'WAIT: no matching failure evidence'
    return 0, (f"BASELINE: {head[:8]} matches {live['baseRefName']}@{base[:10]} (runs {', '.join(base_ids)}): "
               + ', '.join(sorted(inherited)) + '. Report once; continue delivery. Respect repository rules.'
               + (' Update conflicting branch first.' if live.get('mergeable') == 'CONFLICTING' else ''))


def _run_pr(run_dir):
    """The run's pull request: the CI snapshot's URL, else the newest PR proof record."""
    results = Path(run_dir) / 'results'
    try:
        return json.loads((results / 'ci.json').read_text())['url']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    records = sorted(results.glob('pr-*.json'), key=lambda f: f.stat().st_mtime)
    return records[-1].stem[3:] if records else None


def _hosted_line(run_dir, pr):
    try:
        return hosted(run_dir, pr)[1]
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        return f"hosted: base comparison unavailable ({exc}); run `hosted <run dir> <pr>` again"


def _ci_summary(checks):
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return 'CI not recorded'
    try:
        details = ', '.join(f"{c.get('name', 'unnamed')} {_ci_bucket(c) or 'unknown'}" for c in checks)
    except (AttributeError, TypeError):
        return 'CI not recorded'
    return 'CI snapshot (advisory): ' + (details or 'no checks reported')


# An instruction whose only part left is the PR action itself ("... and merge it once done") is set `implemented`
# with evidence for the rest and `--after merge|ready` (`track set`). The model reads the user's words and decides
# which part follows the action; the gate reads only that field, never the instruction's wording.
AFTER = ("ready", "merge")


def _report_drafted(run_dir):
    """A checked draft report stands for the report before a PR action; the final one follows the action."""
    return check_report(run_dir, draft=True).startswith('DRAFT CHECKED')


def _execution_mode(run_dir):
    try:
        text = (Path(run_dir) / 'now.md').read_text()
    except OSError:
        return ''
    section = re.search(r'(?ms)^## Execution mode\s*\n(.*?)(?=^## |\Z)', text)
    return section[1] if section else ''


def _route(run_dir):
    routes = re.findall(r'^Route: (inspect|bounded|full) · \S.*$', _execution_mode(run_dir), re.M)
    return routes[0] if len(routes) == 1 else 'full'


def _check_issues(d, run_dir, items, *, require_checks=True):
    """Local runner and required test evidence used by both the gate and recovery."""
    fix = []
    checks = {p.name.rsplit(".", 2)[0] for suffix in ('base', 'head', 'supersession')
              for p in d.glob(f'*.{suffix}.json')}
    if not checks and require_checks:
        fix.append("no check results: save each check's results on the base and the delivery with results "
                   "(results/<check>.base.json, results/<check>.head.json)")
    promised = {}
    for item in items:
        if item['status'] == 'done':
            for check, name in item.get('tests', []):
                promised.setdefault(check, []).append((item['id'], name))
    for check in sorted(set(checks) | promised.keys()):
        try:
            c = compare(run_dir, check)
            if check in promised:
                effective = c.get('superseded', [check])[0]
                head = _result_record(d / f'{effective}.head.json')
                passed = set(head['passed']) - set(head['skipped']) - _bad(head) if head else set()
                fix += [f'{ident}: required test did not pass: {check}: {name}'
                        for ident, name in promised[check] if name not in passed]
        except ValueError as exc:
            fix.append(str(exc))
            continue
        fix += [f"{check}: new failure {n}" for n in c["new"]]
        fix += [f"{check}: run {n} alone on the delivery (results {check}.head-alone.json)" for n in c["rerun-head"]]
        fix += [f"{check}: run {n} on the base (results {check}.base-alone.json)" for n in c["rerun-base"]]
        for key, side in [('rerun-group', 'head'), ('rerun-base-group', 'base')]:
            fix += [f"{check}: rerun original group on {side} ({check}.{side}-group.json): {n}" for n in c[key]]
    return fix


def gate(run_dir, sid=None, *, before_ready=False, before_merge=False):
    """Check local work and explicit requirements, then user actions. Hosted CI is advisory."""
    if any((p / "brief.md").exists() for p in Path(run_dir).iterdir()):  # a --parallel batch: its lanes decide
        return _batch_gate(run_dir)
    if _drafting(run_dir):  # --spec: the user has not agreed to the spec yet
        return "SPEC: working out the spec with the user (spec.md, --spec)"
    fix, ask, user = [], [], []
    items = _items(run_dir)
    inspection = _route(run_dir) == 'inspect'
    if inspection and (before_ready or before_merge or any(
            item['step'] not in ('inspect', 'instruction', 'report') for item in items)):
        return 'FIX: inspection cannot satisfy edit, publication or independent delivery gates; reconcile the route first'
    if inspection and not any(i['step'] == 'inspect' for i in items):
        fix.append('no inspection evidence: track the requested observations with their source and revision')
    told = set(map(_fold, _told(run_dir)))
    drafted = None  # checked lazily: only a gate before a PR action with an open report item needs it
    if items and not inspection and not (Path(run_dir) / "spec.md").exists():  # a run from before spec.md
        fix.append("no spec.md: write it from the user's words (spec.md, Format), so a conflict between their "
                   "lines can be asked instead of looped on")
    if not items:  # a run from before track.json, or one that lost it: nothing is proven yet
        fix.append("no checklist: add each step's Done when, the user's instructions and the merge conditions "
                   "with track add, closing each with its evidence")
    for i in items:
        if i.get("step") == "ci" and _fold(i["text"]) not in told:
            continue  # legacy workflow-generated wait; an explicit instruction still holds
        if i.get("step") == "instruction" and _launch_text(i["text"]):  # cpipe's run text, tracked as if the user's
            continue
        # `--after merge` also follows a ready gate: a PR is marked ready before it is merged.
        follows = ('ready', 'merge') if before_ready else ('merge',) if before_merge else ()
        if i.get('after') in follows and i['status'] == 'implemented' and i['evidence']:
            continue  # everything but the action this gate precedes is done and evidenced
        if follows and i.get('step') == 'instruction' and i['status'] in ('open', 'implemented'):
            action = 'ready' if before_ready else 'merge'
            fix.append(f"{i['id']} {i['text']} (if all that is left of it, as you read the user's words, is this "
                       f"{action} itself: `track set {i['id']} implemented <evidence for the rest> --after {action}`, "
                       "and `done` after the action)")
            continue
        if (before_ready or before_merge) and i.get('step') == 'report' and i['status'] in ('open', 'implemented'):
            if drafted is None:
                drafted = _report_drafted(run_dir)
            if drafted:
                continue  # the final report comes after the action and carries its outcome
            fix.append(f"{i['id']}: check the draft report (`report {run_dir} --draft`, fill report-draft.md, then "
                       f"`report {run_dir} --draft --check`); the final report follows the action")
            continue
        if i["status"] in ("open", "implemented") or (i["status"] != "user" and not i["evidence"]):
            fix.append(f"{i['id']} {i['text']}")
        elif (before_ready or before_merge) and (i['status'] == 'not-verified' or
                (i['status'] == 'skip' and _kind(i['evidence'], ('machine',)))):
            fix.append(f"{i['id']}: verify required behavior before publication")
        elif i["status"] not in STATUSES:
            fix.append(f"{i['id']}: unknown checklist status {i['status']}")
        elif i["status"] == "not-verified" and not _kind(i["evidence"], ("machine",)):
            fix.append(f"{i['id']}: not-verified needs `machine: <what this machine cannot run>`")
        elif i["status"] == "user" and not _for_user(i["evidence"]):
            fix.append(f"{NOT_USER.format(i['id'])}: {i['text']}")
        elif i["status"] == "skip" and not _kind(i["evidence"], SKIP_KINDS):
            fix.append(f"{NOT_SKIP.format(i['id'])}: {i['text']}")
        elif i["status"] == "skip" and _fold(i["text"]) in told:
            fix.append(f"{NOT_SKIP_TOLD.format(i['id'])}: {i['text']}")
        elif i["status"] == "user" and _kind(i["evidence"], ("permission",)):
            if PERMITS.match(i["evidence"].strip()):
                ask.append(i["evidence"].strip())  # asked like a spec question: the run waits, never reports around it
            else:
                fix.append(NOT_PERMIT.format(i["id"]))
        elif i["status"] == "user" and _kind(i["evidence"], ("answer",)):
            if _asks(run_dir, i["evidence"]):
                ask.append(i["evidence"].split(":", 1)[1].strip())
            else:
                fix.append(NOT_ASK.format(i["id"]))
        elif i["status"] == "user":
            user.append(f"{i['id']} {i['evidence']}")
    spec = _spec(run_dir)
    sources = {k: v for k, v in spec.items() if k[0] in "RC"}
    said = _said(sid or os.environ.get("HERMES_SESSION_ID", ""), run_dir) if told or sources else None
    fix += [UNSAID.format(line) for line in told if said is not None and line not in said]
    fix += [UNTRACKED.format(line) for line in _untracked_instructions(told, items)]
    fix += [UNSOURCED.format(ident) for ident in _missing_sources(sources, said)]
    fix += [UNTRACED.format(ident, ident) for ident in spec if ident[0] in TRACED and not _traced(items, ident)]
    if any(k[0] == "R" for k in spec) and not any(k[0] == "L" for k in spec):
        fix.append(UNLIKE)
    d = Path(run_dir) / "results"
    proofs = []
    records = sorted(d.glob('pr-[0-9]*.json'))
    if inspection and records:
        return 'FIX: a publication receipt is not an inspection; reconcile the route first'
    for record in records:
        try:
            proof = _load(record)
            if isinstance(proof, dict) and proof['qa'] == _pr_qa(run_dir) and proof['head'] == _head(proof['tree']):
                proofs.append(proof)
                continue
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
            pass
        fix.append(f'{record.stem}: run pr-proof on the final published body, screenshots and QA')
    fix += _check_issues(d, run_dir, items, require_checks=not inspection)
    if not inspection:
        fix += _behavior_issues(Path(run_dir), items)
    if any(i["text"] == _IMPACT_REVIEW for i in items):
        tree = _run_worktree(run_dir)
        head = tree and _git_out(tree, "rev-parse", "HEAD")
        for check in (_PRESERVE, _IMPACT_REVIEW):
            if not head or not any(i["text"] == check and i["status"] == "done" and head in i["evidence"] for i in items):
                fix.append(f"impact: record proof with full final HEAD: {check}")
        rounds = [row for row in _review_receipts(run_dir, tree, "review", explicit=True, regression=True) if not row[1]]
        if not head or not rounds or rounds[-1] != (head, "", "done"):
            fix.append("impact: independent review receipt required from the configured reviewer on final HEAD "
                       "with cpipe_regression: clear (steps/review.md)")
        if not inspection:
            fix += _regression_issues(run_dir, items)
    elif _route(run_dir) == "bounded":
        tree = _run_worktree(run_dir)
        base = _read(Path(run_dir) / "route-base")
        if not tree or not base or "impact" in _measured(tree, base):
            fix.append("run route --diff on the actual worktree and target before closing a bounded edit")
    if not inspection and (left := unreviewed(run_dir, role="review")):
        fix.append(f"UNREVIEWED: code changed after the last review ({left[0][:9]}..HEAD: {', '.join(left[1][:8])}"
                   f"{' …' if len(left[1]) > 8 else ''}); launch a delta review of exactly that diff before reporting, "
                   "marking ready or merging (steps/review.md, Every change is reviewed)")
    if not inspection and (left := unreviewed(run_dir, role="security")):
        fix.append(f"UNREVIEWED: code changed after the last security review or security proof is incomplete "
                   f"({left[0][:9]}..HEAD: {', '.join(left[1][:8])}); reconcile security independently before publication")
    action = before_ready or before_merge
    if action and not fix and not proofs:
        fix.append('capture pr-proof for the final PR head and base')
    if fix:
        return "FIX: " + " | ".join(fix) + (" · ASK: " + " | ".join(ask) if ask else "")
    if ask:  # every other item is done: the run waits for the user's answer, never reports around it
        return "ASK: " + " | ".join(ask)
    if user:
        return "NEEDS-USER: " + " | ".join(user)
    try:
        snapshot = _load(d / 'ci.json')
    except (OSError, ValueError):
        snapshot = None  # a failed advisory read cannot turn the local gate into a failure
    ci_checks = snapshot.get('checks') if isinstance(snapshot, dict) else snapshot
    ci_note = _ci_summary(ci_checks)
    for proof in proofs:  # network only when the local gate would otherwise pass
        try:
            live = _published(proof['url'], 'body,headRefOid,baseRefOid', subprocess.run)
            if (action or proof.get('base')) and proof.get('base') != live['baseRefOid']:
                return 'FIX: published PR base changed or was not recorded; repeat pr-proof before delivery'
            if isinstance(snapshot, dict) and isinstance(ci_checks, list) and (
                    snapshot.get('url') != proof['url'] or snapshot.get('head') != live['headRefOid']
                    or snapshot.get('base') != live['baseRefOid']):
                ci_note = 'CI snapshot is for a different PR revision (advisory)'
            if live['headRefOid'] == proof['head'] and _body_hash(live['body']) == proof['body']:
                continue
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            pass
        return 'FIX: published PR changed or unreadable; repeat pr-proof before delivery'
    if before_ready or before_merge:
        return f"READY: prerequisites met for the authorized action only; verify its remote result, {ci_note}"
    return f"PASS: checklist settled with evidence or an explicit exception, no new failure, {ci_note}"


def report(run_dir, sid=None, *, draft=False):
    """The report's skeleton with the facts filled in; the model writes only the <...> cells (steps/report.md)."""
    verdict = gate(run_dir, sid)
    items = _items(run_dir)
    # A requirement this machine could not run was implemented, not verified: the status line says so
    unverified = [i["id"] for i in items if i["status"] == "not-verified" or
                  (i["status"] == "skip" and _kind(i["evidence"], ("machine",)))]
    status = (f"⚠️ Done except not verified here ({', '.join(unverified)}): <goal>"
              if verdict.startswith("PASS") and unverified
              else "✅ Done: <goal>" if verdict.startswith("PASS")
              else "⚠️ Done except " + verdict.split(": ", 1)[1] + ": <goal>" if verdict.startswith("NEEDS-USER")
              else f"not ready to report, the run waits on your answer: {verdict[5:]}" if verdict.startswith("ASK")
              else f"not ready to report, the loop has work: {verdict}")
    if draft:
        status = 'Draft: not delivered · <goal>'
    checks = []
    for p in sorted((Path(run_dir) / "results").glob("*.head.json")):
        check = p.name[: -len(".head.json")]
        try:
            c, head = compare(run_dir, check), _load(p)
        except ValueError as exc:
            checks.append(f'⚠️ {exc}')
            continue
        if c.get('superseded'):
            checks.append(f"{check}: superseded by {c['superseded'][0]}")
            continue
        mark = "✅" if not (any(c[k] for k in ("new", "rerun-head", "rerun-base", "rerun-group", "rerun-base-group"))) else "⚠️"
        checks.append(f"{mark} {check}: {len(head['passed'])} pass, {len(c['baseline'])} baseline, "
                      f"{len(c['new'])} new, {len(c['flaky'])} flaky, {len(c['fixed'])} fixed")
    for ident in (k for k in _spec(run_dir) if k[0] in TRACED):  # each spec line with what proves it
        for i in _traced(items, ident):
            mark = "✅" if i["status"] == "done" else "⚠️"
            checks.append(f"{mark} {i['text']} · {i['evidence'] or 'open'}")
    checks += [f"⚠️ {i['id']} {i['text']} · {i['evidence']}" for i in items if i['id'] in unverified]
    usage = (None if draft else _report_usage(run_dir)) or '<the frozen usage receipt>'
    if _route(run_dir) != 'full' and not draft:
        if _route(run_dir) == 'inspect':
            checks += [f"{i['text']} · {i['evidence']}" for i in items
                       if i['step'] == 'inspect' and i['status'] == 'done']
        return '\n'.join([status, '', '<Summary>', '', '## Proof', *checks,
                          '<Tests, QA, Review and Steps lines>', '',
                          'Risk: <limits of the evidence>', '## Cost', usage,
                          'Details: <revision and relevant reference>'])
    attention = [f"| {i['text']} | {i['evidence']} | <recommended> |" for i in items
                 if i["status"] in ("user", "skip", "not-verified")]
    parts = [status, "", "<Summary>", "", "## Test it", "App: <URL or command, worktree>",
             "| # | What to check | How | Expected |", "", "## Before and after",
             "| # | What | Before | After | QA |", ""]
    if attention:
        parts += ["## Needs attention", "| What | Why it matters | Recommended |", *attention, ""]
    log = Path(run_dir) / "run.md"
    decided = [line.split("Decided:", 1)[1].strip() for line in
               (log.read_text().splitlines() if log.exists() else []) if "Decided:" in line]
    if decided:  # each call the run made on its own, for the user to overrule (lifecycle.md, Turn limits)
        parts += ["## Decided on my own", *[f"- {d.replace(' · because ', ': ')} <in plain words>" for d in decided], ""]
    parts += ["## Proof", *checks, "<Tests, QA, Review and Steps lines>", "", "## Where to look", "| Where | Why |", "",
              "Risk: <blast radius> · Rollback: <how> · Confidence: <what it rests on; the weak spot>", "",
              "## Approach", "| Choice | Why | Instead of |", "", "## Run graph", "<the flow chart>", "",
              "## Cost", "Time: <minutes> min", usage, "",
              "Details: <one line>"]
    return "\n".join(parts)


REPORT_PARTS = ("## Test it", "## Proof", "## Run graph", "Risk: ", "## Cost", "Details: ")


def check_report(run_dir, *, sid=None, close=True, draft=False):
    """Whether <run dir>/report.md is the report: the skeleton's status and Proof facts kept, every <…> written."""
    path = Path(run_dir) / ("report-draft.md" if draft else "report.md")
    skeleton = report(run_dir, sid, draft=draft)
    if skeleton.startswith("not ready"):
        return "FIX: " + skeleton
    try:
        text = path.read_text()
    except OSError:
        return f"FIX: write the report to {path}, starting from `report {run_dir}{' --draft' if draft else ''}`"
    # A review's verdict line stands for the status line (steps/report.md, Status line).
    passed = skeleton.startswith("✅")
    status = ("✅ Done", "✅ Approved", "⚠️ Changes needed") if passed else ("⚠️ Done except", "⚠️ Changes needed")
    if draft:
        status = ('Draft: not delivered · ',)
    problems = [] if text.lstrip().startswith(status) else [f"the first line is not the status line `{status[0]}…`"]
    parts = ('## Proof', 'Risk: ', '## Cost', 'Details: ') if _route(run_dir) != 'full' and not draft else REPORT_PARTS
    problems += [f"missing `{part.strip()}`" for part in parts
                 if not re.search(rf"^{re.escape(part)}", text, re.M)]
    proof = skeleton.split("## Proof\n", 1)[1].split("<Tests, QA, Review and Steps lines>", 1)[0].splitlines()
    problems += [f"Proof line changed or missing: {line}" for line in proof if line not in text]
    if not draft and (usage := _report_usage(run_dir)) and usage not in text:
        problems.append('keep the frozen usage receipt verbatim')
    # Literal addresses in required evidence are not editable template fields.
    cells = set(re.findall(r"<[^<>\n]+>", skeleton))
    problems += [f"unwritten cell {cell}" for cell in sorted(cells)
                 if cell in text and not re.fullmatch(r"<[^@<>\s]+@[^@<>\s]+>", cell)]
    if problems:
        return "FIX: " + "; ".join(problems)
    if draft:
        return 'DRAFT CHECKED: report structure and current proof match; run remains open. Regenerate and check the final report after delivery.'
    # The run ends with its report: close it for this chat, so a later message is the user's own work.
    closed = "; the run is closed for this chat" if close and (sid or os.environ.get("HERMES_SESSION_ID")) else ""
    if closed:
        if text.startswith('✅ Done') and (stamp := _delivery_stamp(path.parent)):
            _write_json_atomic(path.parent / 'closed-report.json', {'policy': _policy_id(), 'stamp': stamp})
        active(run_dir, done=True, session_id=sid)
    return f"PASS: post {path} word for word as the final reply{closed}"


def hermes_root():
    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    return home.parent.parent if home.parent.name == "profiles" else home


def _tokens(n):
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"


COUNTERS = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens", "api_call_count")


def _usage_members(run_dir, coordinators=()):
    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    profile = _usage_store_key(home / "state.db", hermes_root())
    sid = os.environ.get("HERMES_SESSION_ID", "")
    chats = Path(run_dir) / "chats"
    ids = chats.read_text().split() if chats.is_file() else []
    if sid:
        ids.append(sid)
    enrolled = {tuple(pair) for pair in coordinators}
    known = {ident for _, ident in enrolled}
    enrolled.update((profile, ident) for ident in ids if ident == sid or ident not in known)
    members = set(enrolled)
    warnings, fresh = [], set()
    # A parallel run has one ledger. Follow only direct lane registrations, not arbitrary descendant sessions.
    sources = {Path(run_dir)}
    delegates = set()
    for brief in Path(run_dir).glob('*/brief.md'):
        lane = brief.parent
        if lane.is_symlink() or not lane.name.isdecimal():
            continue
        owners = {_read(lane / name) for name in ('session', 'last-session')} - {''}
        profiles = {}
        if pointer := _read(lane / 'run'):
            child = Path(pointer)
            if not child.is_absolute() or not child.is_dir():
                warnings.append('lane run unavailable')
            else:
                sources.add(child)
                owners.update(_read(child / 'chats').split())
                capture = child / 'usage-start.json'
                if capture.is_file():
                    try:
                        snapshot = _usage_snapshot(capture)
                        profiles = {ident: who for who, ident in snapshot['coordinators']}
                        owners.update(profiles)
                    except (OSError, ValueError, TypeError, KeyError, AttributeError):
                        warnings.append('lane usage capture unreadable')
        if not owners and (pointer or (lane / 'started').exists()):
            warnings.append('lane identity incomplete')
        delegates.update((profiles.get(ident, profile), ident) for ident in owners)
    delegates -= enrolled
    members.update(delegates)
    for log in (p for source in sources for p in (source / 'logs').glob('*.txt')):
        # step.sh saves the query next to the launch log. Legacy built-in role names need a trailer.
        launched = log.with_name(f"query-{log.stem}.md").is_file()
        if not launched and not re.fullmatch(r"(?:plan|build|qa|review|security|design|explore)(?:-\d+)?\.txt", log.name):
            continue
        try:
            with log.open("rb") as file:
                file.seek(max(0, log.stat().st_size - 16384))
                text = file.read().decode(errors="replace")
            profiles = re.findall(r"^cpipe_profile: (profiles/default|[\w.-]+)\s*$", text, re.M)
            sessions = re.findall(r"^session_id: (\S+)\s*$", text, re.M)
            if not launched and not (profiles or sessions or re.search(r"^cpipe_resume: ", text, re.M)):
                continue
            if profiles and profiles[-1] != "unknown" and sessions:
                pair = (profiles[-1], sessions[-1])
                members.add(pair)
                if re.search(r"^cpipe_resume: new\s*$", text, re.M):
                    fresh.add(pair)
            else:
                warnings.append("role launch identity incomplete")
        except OSError:
            warnings.append("role launch identity unreadable")
    return members, enrolled, warnings, fresh, delegates


def _usage_store_key(path, root):
    if path.resolve() == (root / "state.db").resolve():
        return "default"
    # Some installations have both physical stores. Neither may replace the other.
    return "profiles/default" if path.parent.name == "default" else path.parent.name


def _usage_read(tree, members, *, start):
    """Read-only, transaction-consistent counters per store; candidates are not run membership."""
    root = hermes_root()
    stores, warnings = {}, []
    paths = [root / "state.db", *sorted(root.glob("profiles/*/state.db"))]
    unique = {}
    for path in paths:
        if path.is_file():
            unique.setdefault(path.resolve(), _usage_store_key(path, root))
    for path, profile in unique.items():
        stamp = time.time()
        try:
            db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
            try:
                db.execute("BEGIN")
                columns = {r[1] for r in db.execute("PRAGMA table_info(sessions)")}
                if not {"id", "cwd", "started_at", "model"} <= columns:
                    raise sqlite3.DatabaseError("unsupported session schema")
                missing = [name for name in COUNTERS if name not in columns]
                names = ("id", "cwd", "started_at", "model", "parent_session_id", *COUNTERS)
                fields = ", ".join(name if name in columns else "NULL AS " + name for name in names)
                ids = [ident for who, ident in members if who == profile or
                       (profile == "profiles/default" and who == "default")]
                where = ["cwd = ? OR substr(cwd, 1, ?) = ?"] if start else []
                args = [tree, len(tree) + 1, tree + "/"] if start else []
                if ids:
                    where.append("id IN (" + ",".join("?" for _ in ids) + ")")
                    args += ids
                found = db.execute("SELECT " + fields + " FROM sessions WHERE " + " OR ".join(where or ["0"]), args).fetchall()
                ledger_columns = {r[1] for r in db.execute("PRAGMA table_info(session_model_usage)")}
                ledger_ok = {"session_id", "model", "task", "billing_provider", *COUNTERS} <= ledger_columns
                sessions = {}
                for ident, cwd, started, model, parent, *counts in found:
                    rows = {}
                    if ledger_ok:
                        for m, provider, task, *values in db.execute(
                                "SELECT model,billing_provider,task," + ",".join(COUNTERS) +
                                " FROM session_model_usage WHERE session_id = ?", (ident,)):
                            key = json.dumps([m or "?", provider or "?", task or "main"])
                            previous = rows.setdefault(key, [0] * len(COUNTERS))
                            for i, value in enumerate(values):
                                previous[i] += int(value or 0)
                    source = "ledger" if rows else "session"
                    if not rows:
                        rows[json.dumps([model or "?", "unknown", "unseparated"])] = [int(n or 0) for n in counts]
                    sessions[ident] = {"started": started or 0, "parent": parent, "source": source,
                                       "rows": rows, "missing": missing if source == "session" else []}
                stores[profile] = {"captured": stamp, "sessions": sessions}
            finally:
                db.close()
        except (sqlite3.Error, ValueError, OSError, TypeError):
            warnings.append(profile + ": store unavailable or unsupported")
    return stores, warnings


def _usage_snapshot(path, tree=None):
    data = json.loads(path.read_text())
    if (data["version"] not in (2, 3) or not isinstance(data["worktree"], str)
            or tree is not None and data["worktree"] != tree):
        raise ValueError("capture belongs to a different worktree or schema")
    if not isinstance(data["stores"], dict) or not isinstance(data["coordinators"], list):
        raise ValueError("invalid capture")
    import math
    def timestamp(value):
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 253402300799:
            raise ValueError("invalid timestamp")
    timestamp(data["captured"])
    if (not isinstance(data["errors"], list) or any(not isinstance(s, str) for s in data["errors"]) or
            any(not isinstance(pair, list) or len(pair) != 2 or
                any(not isinstance(s, str) for s in pair) for pair in data["coordinators"])):
        raise ValueError("invalid identities or coverage")
    for store in data["stores"].values():
        timestamp(store["captured"])
        for session in store["sessions"].values():
            timestamp(session["captured"])
            if session["source"] not in ("ledger", "session") or not isinstance(session["missing"], list):
                raise ValueError("invalid counter source")
            if any(name not in COUNTERS for name in session["missing"]):
                raise ValueError("invalid missing counter")
            for key, values in session["rows"].items():
                labels = json.loads(key)
                if not isinstance(labels, list) or len(labels) != 3 or any(not isinstance(s, str) for s in labels) or len(values) != len(COUNTERS):
                    raise ValueError("invalid counter row")
                if any(not isinstance(n, int) or n < 0 for n in values):
                    raise ValueError("invalid counters")
    return data


def _write_json_atomic(path, data, *, replace=True):
    _write_atomic(path, (json.dumps(data, sort_keys=True) + "\n").encode(), replace=replace)


def _write_atomic(path, data, *, replace=True):
    import tempfile
    fd, temp = tempfile.mkstemp(prefix=f".{path.stem}-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        if replace:
            os.replace(temp, path)
        else:
            try:
                os.link(temp, path)  # first final capture wins, without publishing a partial file
            except FileExistsError:
                pass
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _usage_receipt(snapshot, data):
    return snapshot.with_name(f"usage-final-{data['captured'] if data else 'legacy'}.json")


def _read_usage_receipt(receipt, tree):
    saved = json.loads(receipt.read_text())
    if saved['worktree'] != tree or not isinstance(saved['text'], str) or not saved['text']:
        raise ValueError('invalid receipt')
    return saved['text']


def _report_usage(run_dir):
    """Read a final receipt only; previews and report checks never freeze counters."""
    snapshot = Path(run_dir) / 'usage-start.json'
    try:
        if snapshot.is_file():
            tree = json.loads(snapshot.read_text())['worktree']
            data = _usage_snapshot(snapshot, tree)
        else:
            data = None
            tree = json.loads(_usage_receipt(snapshot, data).read_text())['worktree']
        return _read_usage_receipt(_usage_receipt(snapshot, data), tree)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None  # telemetry is not a quality gate; docs require disclosing coverage gaps


def cost(run_dir, worktree, start=False, *, final=False, reopen=False):
    """Capture a baseline, preview the ledger, or freeze usage for this delivery window."""
    tree = str(Path(worktree).resolve())
    snapshot = Path(run_dir) / "usage-start.json"
    data = None
    if snapshot.exists():
        try:
            data = _usage_snapshot(snapshot, tree)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return "Partial coverage: capture is unreadable or belongs to a different worktree/schema; preserved unchanged"
    receipt = _usage_receipt(snapshot, data)
    if reopen and (not start or final):
        raise ValueError("--reopen requires --start without --final")
    if start and final:
        raise ValueError("--start and --final are mutually exclusive")
    if start and receipt.exists():
        if not reopen:
            return "Usage already frozen for this delivery; use cost --start --reopen for a new window."
        data = None  # leave the prior delivery's dated receipt untouched
    if start:
        return _cost_live(run_dir, tree, snapshot, data, start=True)
    if not receipt.exists():
        text = (_cost_live(run_dir, tree, snapshot, data) if data is not None else
                "Coverage: partial; no start capture, no run totals available. Not a provider bill or quota debit.")
        if not final:
            if data is None:
                return _legacy_cost(run_dir, worktree) + "\nCoverage: legacy/lifetime selection, not exact run usage; capture with cost --start for future work"
            return text
        _write_json_atomic(receipt, {"worktree": tree, "text": text}, replace=False)
    try:
        return _read_usage_receipt(receipt, tree)
    except (OSError, ValueError, KeyError, TypeError):
        return "Partial coverage: final usage receipt is unreadable or belongs to a different worktree; preserved unchanged"


def _cost_live(run_dir, tree, snapshot, data, *, start=False):
    members, coordinators, warnings, fresh, delegates = _usage_members(run_dir, data["coordinators"] if data else ())
    current, errors = _usage_read(tree, members, start=start)

    def new_session(owner, session):
        # A delegate may have a parent. Only its own ledger (never inherited totals) starts at zero.
        return ((owner in fresh and not session['parent']) or
                (owner in delegates and session['source'] == 'ledger'))

    warnings += errors
    if start:
        before = json.dumps(data, sort_keys=True) if data else ""
        if data is None:
            data = {"version": 3, "worktree": tree, "captured": min((s["captured"] for s in current.values()), default=time.time()), "stores": {},
                    "coordinators": [], "errors": []}
        data["coordinators"] = sorted([list(pair) for pair in set(map(tuple, data["coordinators"])) | coordinators])
        for profile, store in current.items():
            baseline = data["stores"].setdefault(profile, {"captured": store["captured"], "sessions": {}})
            for ident, session in store["sessions"].items():
                if ident not in baseline["sessions"]:
                    captured = dict(session, captured=store["captured"])
                    if new_session((profile, ident), session) and session["started"] >= baseline["captured"]:
                        captured.update(rows={}, captured=baseline["captured"])
                    baseline["sessions"][ident] = captured
        data["errors"] = sorted(set(data["errors"] + warnings))
        if before != json.dumps(data, sort_keys=True):
            _write_json_atomic(snapshot, data)
        return "Usage capture saved; existing baselines preserved. Capture before work, including resumed roles." + (
            " Partial coverage: " + "; ".join(data["errors"]) if data["errors"] else "")
    assert data is not None
    warnings += data["errors"]
    rows = {}
    nested = current.get("profiles/default", {}).get("sessions", {})
    seen = set()
    for profile, ident in sorted(members):
        owner = (profile, ident)
        if profile == "default" and ident in nested:
            if ident not in current.get("default", {}).get("sessions", {}):
                profile = "profiles/default"
            elif ("profiles/default", ident) not in coordinators and owner not in coordinators:
                warnings.append("default: identity appears in two distinct stores")
                continue
        if (profile, ident) in seen:
            continue
        seen.add((profile, ident))
        if owner[0] == "default" and data["version"] == 2 and "profiles/default" in current:
            warnings.append("default: older baseline cannot distinguish the two stores")
            continue
        store = current.get(profile)
        session = store["sessions"].get(ident) if store else None
        if session is None:
            warnings.append(profile + ": session/store unavailable")
            continue
        captured_store = data["stores"].get(profile)
        baseline = captured_store["sessions"].get(ident) if captured_store else None
        if baseline is None:
            if session["parent"] and not new_session(owner, session):
                warnings.append(profile + ": inherited counters uncertain; missing baseline")
                continue
            if not captured_store or session["started"] < captured_store["captured"] or not new_session(owner, session):
                warnings.append(profile + ": missing baseline")
                continue
            baseline = {"source": session["source"], "rows": {}, "captured": captured_store["captured"]}
        if baseline["captured"] > captured_store["captured"]:
            warnings.append("some session baselines start later; earlier usage excluded")
        if baseline["source"] != session["source"] or not set(baseline["rows"]) <= set(session["rows"]):
            warnings.append(profile + ": counter source/model changed or rows disappeared")
            continue
        if session["source"] == "session":
            warnings.append(profile + ": legacy session counters; model history and auxiliary usage unseparated")
        missing = set(session["missing"]) | set(baseline.get("missing", []))
        if missing:
            warnings.append(profile + ": missing counter fields " + ", ".join(sorted(missing)))
        deltas = {key: [n - old for n, old in zip(values, baseline["rows"].get(key, [0] * len(COUNTERS)))]
                  for key, values in session["rows"].items()}
        if any(n < 0 for values in deltas.values() for n in values):
            warnings.append(profile + ": counter reset")
            continue
        who = "this chat" if owner in coordinators or (profile, ident) in coordinators else "@" + profile.removeprefix("profiles/")
        for key, values in deltas.items():
            group = (who, *json.loads(key))
            counts = rows.setdefault(group, [0] * len(COUNTERS))
            for i, n in enumerate(values):
                counts[i] = None if COUNTERS[i] in missing or counts[i] is None else counts[i] + n
    if not members:
        warnings.append("no verified run identities")
    start_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(data["captured"]))
    end_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    lines = [f"Usage since capture: {start_at} to {end_at} (excludes work before each session baseline).",
             "| Who | Model | Provider | Task | Non-cached input | Cache reads | Cache writes | Output | Calls |",
             "|---|---|---|---|---|---|---|---|---|"]
    for labels, values in sorted(rows.items()):
        cells = [str("?" if cell is None else cell).replace("|", "\\|").replace("\n", " ")
                 for cell in (*labels, *values)]
        lines.append("| " + " | ".join(cells) + " |")
    if rows:
        total = ["?" if any(r[i] is None for r in rows.values()) else sum(r[i] for r in rows.values())
                 for i in range(len(COUNTERS))]
        lines.append("| **Total** | | | | " + " | ".join(map(str, total)) + " |")
    lines.append("Coverage: " + ("partial; " + "; ".join(sorted(set(warnings))) if warnings else
                 "measured deltas for recorded run identities; main and auxiliary task rows separate") +
                 ". Not a provider bill or quota debit.")
    return "\n".join(lines)


def _legacy_cost(run_dir, worktree):
    st = Path(run_dir).stat()
    since = getattr(st, "st_birthtime", st.st_ctime)
    tree, sid = str(Path(worktree).resolve()), os.environ.get("HERMES_SESSION_ID", "")
    rows = {}
    root = hermes_root()
    for store in [root / "state.db", *sorted(root.glob("profiles/*/state.db"))]:
        try:
            db = sqlite3.connect(f"file:{store}?mode=ro", uri=True, timeout=1)
            try:
                found = db.execute(
                    "SELECT id, profile_name, model, input_tokens, output_tokens, cache_read_tokens, cwd, started_at "
                    "FROM sessions WHERE (cwd = ? OR cwd LIKE ?) AND started_at >= ? OR id = ?",
                    (tree, tree + "/%", since, sid)).fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            continue
        for ident, profile, model, inp, out, cached, *_ in found:
            who = "this chat" if ident == sid else "@" + (profile or store.parent.name)
            r = rows.setdefault((who, model or "?"), [0, 0, 0])
            for i, n in enumerate((inp, out, cached)):
                r[i] += n or 0
    if not rows:
        return "no sessions found: leave the tokens out"
    total = [sum(r[i] for r in rows.values()) for i in range(3)]

    def row(who, model, r):  # Hermes keeps uncached input and cache reads apart: the prompt is both
        prompt = r[0] + r[2]
        return f"| {who} | {model} | {_tokens(prompt + r[1])} | {r[2] * 100 // prompt if prompt else 0}% |"
    return "\n".join(["| Who | Model | Tokens | Cached |", "|---|---|---|---|",
                      *(row(w, m, r) for (w, m), r in sorted(rows.items(), key=lambda kv: -sum(kv[1]))),
                      row("**Total**", "", total)])


def active(run_dir, done=False, *, session_id=None, hold=None, resume=None, inherit=False):
    """Register this chat's run so the pinned rules find it after a compaction (__init__.py, _pinned). `hold`: the
    user told the run to wait, in these words (you judged that they meant it): it stays open and nothing pushes it
    on until they speak again."""
    if hold is not None:
        said = _fold(hold).strip('"')
        if not _theirs(run_dir, said):
            raise SystemExit(NOT_GRANTED.format(cmd="hold", said=said))
        (Path(run_dir) / "hold.json").write_text(json.dumps({"words": said, "at": time.time()}) + "\n")
        return f'run held for the user: "{said[:160]}" (`--resume "<their words>"` when they say go on)'
    if resume is not None:
        said = _fold(resume).strip('"')
        if not _theirs(run_dir, said):
            raise SystemExit(NOT_GRANTED.format(cmd="resume", said=said))
        (Path(run_dir) / "hold.json").unlink(missing_ok=True)
        (Path(run_dir) / "watch.txt").unlink(missing_ok=True)  # the recovery budget starts over
        return f'run resumed by the user: "{said[:160]}"'
    sid = session_id or os.environ.get("HERMES_SESSION_ID", "")
    if not sid:
        raise SystemExit("no HERMES_SESSION_ID in this shell: the pinned rules come from CPIPE_RUN instead")
    path = hermes_root() / "cpipe" / "active" / f"{sid}.json"
    if done:
        # The plugin finds a run through the chats this one was compacted from, so each of their records goes.
        for each in _lineage(sid, forks=False):
            record = _load(path.with_name(each + '.json'))
            if not record:
                continue
            if record.get('run_dir') != str(Path(run_dir).resolve()):
                break  # never close a different delivery or a pending registration
            for suffix in (".json", ".watch"):
                path.with_name(each + suffix).unlink(missing_ok=True)
        return f"run closed for {sid}"
    if not (Path(run_dir) / "now.md").is_file():  # a flag or a wrong path would leave the chat without its run
        raise SystemExit(f"no now.md in {run_dir}: give the run dir (setup.md), nothing was registered")
    path.parent.mkdir(parents=True, exist_ok=True)
    run = str(Path(run_dir).resolve())
    record = {"run_dir": run}
    pin = Path(run_dir) / "inherit.json"
    if not pin.exists():
        for parent in _lineage(sid):
            source = _load(path.with_name(parent + ".json"))
            if not source:
                continue
            if source.get("inherit"):
                if source.get("run_dir"):
                    if parent == sid or parent in _lineage(sid, forks=False):
                        break  # a different run in the same chat
                    binding = _load(Path(source["run_dir"]) / "inherit.json")
                    if not binding:
                        raise SystemExit("missing orchestrator model binding")
                else:
                    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
                    binding = _model_binding(home, source["inherit"])
                _write_atomic(pin, json.dumps(binding).encode())
            break
    if inherit and not pin.exists():
        if _lineage(sid) != _lineage(sid, forks=False):
            raise SystemExit("register the orchestrator before an inherited lane")
        home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
        _write_atomic(pin, json.dumps(_model_binding(home, sid)).encode())
    if pin.exists():
        record["inherit"] = sid
    # A fresh registration invalidates both kinds of prior close, even for a
    # returning owner whose chats file and evidence otherwise stay unchanged.
    directory = Path(run)
    if _retirement_path(directory).exists() or (directory / 'closed-report.json').exists():
        _write_json_atomic(directory / 'reactivated.json', {'session': sid, 'at': time.time_ns()})
    path.write_text(json.dumps(record) + "\n")
    # Every chat that ran it, kept after --done: a run continued in a new chat checks the user's words of all of them.
    chats = Path(run_dir) / "chats"
    if sid not in (chats.read_text().split() if chats.is_file() else []):
        with chats.open("a") as f:
            f.write(sid + "\n")
    out = f"run registered for {sid}"
    me = _session(sid)
    chat = bool(me and me["chat"])  # else a --parallel lane: a sub-agent of the dispatcher (parallel.md)
    for lane in (hermes_root() / "cpipe" / "lanes").glob("*/*/run"):
        if lane.read_text().strip() not in (run_dir, run):
            continue
        with _batch_lock(lane.parent.parent):
            if lane.parent.is_symlink() or _read(lane) not in (run_dir, run):
                continue
            marker = lane.parent / "session"
            own = _session(_read(marker))
            if own and own["running"] and own["id"] != sid:
                continue  # only a stopped lane can change hands
            _write_atomic(marker, (sid + "\n").encode())
        if chat:
            out += f"\nlane {lane.parent}: taken over by this chat; the dispatcher posts this run's report.md"
    if (chat or not me) and (line := _project(run_dir, sid)):
        out += "\n" + line
    return out


def _within(path, folder):
    return bool(path and folder) and (path == folder or path.startswith(folder.rstrip("/") + "/"))


def _project(run_dir, sid):
    """A `project:` line when this chat sits in none of the user's projects and one holds the run's repository
    (setup.md, This chat's project); a lane is filed by its launcher. Read-only, silent on anything missing."""
    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    try:
        common = subprocess.run(["git", "-C", str(run_dir), "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], capture_output=True, text=True, timeout=10).stdout.strip()
        repo = str(Path(common).parent) if common else ""
        db = sqlite3.connect(f"file:{home / 'projects.db'}?mode=ro", uri=True, timeout=1)
        try:
            folders = db.execute("SELECT p.name, f.path FROM projects p JOIN project_folders f ON f.project_id = p.id"
                                 " WHERE p.archived = 0 UNION SELECT name, primary_path FROM projects"
                                 " WHERE archived = 0 AND primary_path IS NOT NULL").fetchall()
        finally:
            db.close()
        db = sqlite3.connect(f"file:{home / 'state.db'}?mode=ro", uri=True, timeout=1)
        try:
            row = db.execute("SELECT cwd, git_repo_root FROM sessions WHERE id = ?", (sid,)).fetchone() or ("", "")
        finally:
            db.close()
    except (OSError, sqlite3.Error, subprocess.SubprocessError):
        return ""
    if any(_within(p, f) for p in row if p for _, f in folders):
        return ""  # already in a project, whichever it is
    holds = sorted((len(f), name) for name, f in folders if _within(repo, f))
    return (f"project: this chat is in no project, and project '{holds[-1][1]}' holds {repo}: move this chat into it"
            " with your tool for the user's projects (steps/setup.md, This chat's project)") if holds else ""


def _fold(text):
    return " ".join(str(text).split())


TOLD = re.compile(r'^- (?:\[.?\]|met:|not yet:)\s*(.*)$')  # `- [x] words`, or `- met: "words"` as SKILL.md words it


INSTRUCTIONS = re.compile(r"(?ms)^## Instructions\b[^\n]*\n(.*?)(?=^## |\Z)")


def _instructions(run_dir):
    """The body of now.md's `## Instructions` section, whatever follows the heading (`(verbatim)`), or ""."""
    try:
        found = INSTRUCTIONS.search((Path(run_dir) / "now.md").read_text())
    except OSError:
        return ""
    return found[1] if found else ""


def _told(run_dir):
    """The lines under now.md's Instructions: the user's instructions, word for word, without cpipe's own run
    text that /cpipe puts before the task (copied there, it is a line only the report could ever meet)."""
    lines = []
    for line in _instructions(run_dir).splitlines():
        if m := TOLD.match(line.strip()):
            words = m[1].strip()
            if len(words) > 1 and words[0] == words[-1] == '"':
                words = words[1:-1].replace('\\"', '"')
            if words and not _launch_text(words):
                lines.append(words)
    return lines


def _launch_text(line, *, routing=False):
    """True for a line of cpipe's own run text (__init__.py start and resume prompts), not the user's."""
    global _LAUNCH, _ENGINEER_TEXT
    if _LAUNCH is None:
        try:
            spec = importlib.util.spec_from_file_location("cpipe_plugin", Path(__file__).resolve().parents[3] / "__init__.py")
            plugin = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(plugin)
            # A template match alone must never dismiss an open instruction.
            # Only use Engineer text to require corroboration of routing claims.
            _ENGINEER_TEXT = _fold(getattr(plugin, "ENGINEER", "")).lower()
            _LAUNCH = _fold(" ".join((plugin.START, plugin.AUTO_START, plugin.SPEC_START, plugin.CONTINUE,
                                      plugin.INTERACTION, plugin._run_flow(),
                                      *getattr(plugin, "OLD_SCOPES", ()))))
        except (OSError, AttributeError, SyntaxError):
            _LAUNCH = ""
    if routing:
        return _fold(line).lower() in _ENGINEER_TEXT
    return len(_fold(line)) > 20 and _fold(line) in _LAUNCH


_LAUNCH = None
_ENGINEER_TEXT = ""


def unsaid(run_dir, sid=None):
    """Lines under now.md's Instructions the user never wrote in a chat of this run: a reading passed off as their
    words."""
    told = _told(run_dir)
    said = _said(sid or os.environ.get("HERMES_SESSION_ID", ""), run_dir) if told else None
    return [line for line in told if _fold(line) not in said] if said is not None else []


def unsourced(run_dir, sid=None):
    """R and C lines of spec.md whose `from: "…"` is missing or not the user's words: a limit the run made up."""
    spec = {k: v for k, v in _spec(run_dir).items() if k[0] in "RC"}
    if not spec:
        return []
    return _missing_sources(spec, _said(sid or os.environ.get("HERMES_SESSION_ID", ""), run_dir))


def _missing_sources(spec, said):
    out = []
    for ident, line in spec.items():
        quote = re.search(r'from:\s*"((?:[^"\\]|\\.)+)"', line)  # the user's own quotes come escaped: \"
        if not quote or (said is not None and _fold(quote.group(1).replace('\\"', '"')) not in said):
            out.append(ident)
    return out


def _chats(run_dir):
    """The chats that ran this run: its `chats` record (`active`) and the chats registered on it now."""
    try:
        ids = (Path(run_dir) / "chats").read_text().split()
    except OSError:
        ids = []
    run = str(Path(run_dir).resolve())
    for rec in (hermes_root() / "cpipe" / "active").glob("*.json"):
        try:
            if json.loads(rec.read_text()).get("run_dir") == run and rec.stem not in ids:
                ids.append(rec.stem)
        except (OSError, ValueError):
            pass
    return ids


def _user_body(content):
    # Engineer dispatch is stored as a user turn. Keep all task paragraphs.
    text = str(content).lstrip()
    if text.startswith("Engineer v2: Own delivery in this chat.") or (
            text.startswith("Load the skill cpipe:run with skill_view") and
            "Engineer v2: own this task" in text.partition("\n\n")[0]):
        return text.partition("\n\n")[2]
    return content


def _said(sid, run_dir=None):
    """Everything the user wrote in this chat, in every other chat of this run (a run continued in a new chat), and
    the chats each was compacted from, whitespace folded; None outside a Hermes chat (nothing to check against)."""
    db_path = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes") / "state.db"
    if not (sid and db_path.is_file()):
        return None
    said, seen = [], set()
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        for chat in [sid, *(_chats(run_dir) if run_dir else [])]:
            for each in _lineage(chat, db):
                if each in seen:
                    continue
                seen.add(each)
                said.extend(_fold(_user_body(c)) for (c,) in db.execute(
                    "SELECT content FROM messages WHERE session_id = ? AND role = 'user' AND content IS NOT NULL",
                    (each,)) if not str(c).lstrip().startswith((
                        "[cpipe watcher]", "[CONTEXT COMPACTION — REFERENCE ONLY]",
                        "[IMPORTANT: Background process ")))
    finally:
        db.close()
    for scope in _scopes():  # cpipe's own scope wording rides inside the user's message
        said = [line.replace(scope, " ") for line in said]
    return "\n".join(said)  # folded quotes cannot span separate messages


def _scopes():
    """cpipe's scope paragraph, current and earlier: a spec line quoting it quotes cpipe, not the user."""
    try:
        spec = importlib.util.spec_from_file_location("cpipe_plugin", Path(__file__).resolve().parents[3] / "__init__.py")
        plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)
        return [_fold(s) for s in (plugin.SCOPE, *getattr(plugin, "OLD_SCOPES", ()))]
    except (OSError, AttributeError, SyntaxError):
        return []


def _lineage(sid, db=None, forks=True):
    """This chat and the chats it was compacted from (a compaction continues the chat under a new id). A sub-agent's
    (a --parallel lane's) goes on to the chat that started it, where the user wrote, unless `forks` is False."""
    ids = []
    try:
        own = db is None
        if own:
            path = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes") / "state.db"
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            while sid and sid not in ids:
                ids.append(sid)
                row = db.execute("SELECT parent_session_id, model_config FROM sessions WHERE id = ?",
                                 (sid,)).fetchone()
                sid = row and (forks or '"_delegate_from"' not in (row[1] or "")) and row[0]
        finally:
            if own:
                db.close()
    except sqlite3.Error:
        pass
    return ids or [sid]


def _untracked_instructions(told, items):
    texts = [_fold(i['text']) for i in items]
    return sorted({line for line in map(_fold, told) if not any(t.startswith(line) for t in texts)})


UNTRACKED = "instruction not on the checklist: {} (record the user's exact words, then close only with evidence)"
UNSAID = "instruction not in the user's words: {} (write only what they wrote; your reading goes in the run log)"


def _model_binding(home, sid):
    """Read only routing fields, never the session's credentials or full config."""
    try:
        db = sqlite3.connect((home / "state.db").resolve().as_uri() + "?mode=ro", uri=True)
        try:
            row = db.execute("SELECT model, billing_provider, model_config FROM sessions WHERE id = ?",
                             (sid,)).fetchone()
        finally:
            db.close()
        if not row:
            raise SystemExit("cannot verify inherited session; start a fresh role on the pinned model")
        model, provider, raw = row
        config = json.loads(raw or "{}")
        provider = config.get("provider") or provider
    except (sqlite3.Error, ValueError, AttributeError) as exc:
        raise SystemExit("cannot verify inherited model and provider") from exc
    if not model or not provider:
        raise SystemExit("incomplete inherited model or provider; refusing profile fallback")
    return {"model": model, "provider": provider, "tier": config.get("service_tier") or ""}


def inherited(run_dir, profile, resume):
    pin = _load(Path(run_dir) / "inherit.json")
    if not pin:
        raise SystemExit("missing orchestrator binding")
    fields = [pin["model"], pin["provider"], pin["tier"] or "-"]
    if not all(re.fullmatch(r"[\w./:+@-]+", item) for item in fields) or any(x.startswith('-') for x in fields[:2]):
        raise SystemExit("invalid inherited model or provider")
    if resume != "new":
        root = hermes_root()
        home = root if profile == "default" else root / "profiles" / profile
        actual = _model_binding(home, resume)
        if any(pin[k] != actual[k] for k in ("model", "provider")):
            raise SystemExit("resume model or provider differs from orchestrator; start a fresh role with its handoff")
    return " ".join(fields)


def chat(profile=None):
    """The `hermes chat` command that runs a step on this chat's own profile, model and provider; with a profile,
    on that profile (its skills, rules and tools) with this chat's model and provider, for this invocation only
    (roles.md, This chat's model)."""
    sid = os.environ.get("HERMES_SESSION_ID", "")
    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    if not sid:
        raise SystemExit("no HERMES_SESSION_ID in this shell: run the step without -p/-m (the default profile)")
    db = sqlite3.connect(f"file:{home / 'state.db'}?mode=ro", uri=True)
    try:
        row = db.execute("SELECT profile_name, model, billing_provider, model_config FROM sessions WHERE id = ?",
                         (sid,)).fetchone()
    finally:
        db.close()
    if not row:
        raise SystemExit(f"session {sid} not found in {home / 'state.db'}")
    _, model, provider, config = row
    try:
        config = json.loads(config or "{}")
    except ValueError:
        config = {}
    provider = config.get("provider") or provider  # a /model switch stores it here
    profile = profile or row[0]
    flags = ["hermes", f"-p {profile}"] if profile else ["hermes"]
    flags += ["chat"] + ([f"-m {model}"] if model else [])
    flags += [f"--provider {provider}"] if provider else []
    tier = config.get("service_tier")  # this chat's speed (/fast), carried with its model (roles.md, This chat's model)
    flags += [f"--service-tier {tier}"] if tier and profile != row[0] else []
    return " ".join(flags)


def _retry_keys(text):
    keys = set()
    for line in text.splitlines():
        if not line.startswith('Retry: '):
            continue
        fields = line[7:].split('|', 2)
        if len(fields) != 3 or not all(field.strip() for field in fields):
            raise ValueError('Retry needs checklist IDs | frozen revision or diff identity | different evidence or check')
        ids, revision, proof = (_fold(field).casefold() for field in fields)
        keys.update((ident, revision, proof) for ident in ids.split())
    return keys


def _resume_preflight(text):
    return re.fullmatch(
        r"Error: Resume retains gateway session policy; creation overrides are unsupported on resume\. "
        r"-m/--model, --provider differ from this session's launch: resume without them and use /model after resuming to switch\.\n"
        r"(?:\ncpipe_review_patch: (?P<patch>[0-9a-f]{64})\n)?"
        r"cpipe_profile: (?P<profile>[\w-]+)\ncpipe_resume: (?P<session>local-[0-9a-f]{64})\n"
        r"(?:cpipe_delta: (?P<delta>[0-9a-f]{40}\.\.[0-9a-f]{40})\n)?"
        r"(?:cpipe_gap: (?P<gap>.+)\n)?cpipe_head: (?P<head>[0-9a-f]{40})\nexit 2", text)


def _same_preflight(run, role, log, tree):
    # Keep the launch in the cap ledger so a second non-start exhausts recovery.
    match = _resume_preflight(_read(log))
    if not match or role not in ('review', 'security') or not tree:
        return False
    gap = os.environ.get('CPIPE_REVIEW_GAP', '')
    return (match['profile'] == os.environ.get('CPIPE_BRIEF_PROFILE')
            and match['session'] == os.environ.get('CPIPE_BRIEF_RESUME')
            and (match['gap'] or '') == gap
            and (match['delta'] or '') == os.environ.get('CPIPE_REVIEW_DELTA', '')
            and match['head'] == _git_out(tree, 'rev-parse', 'HEAD')
            and (match['patch'] or '') == review_digest(tree, match['head'])
            and not cap(run, role, tree, gap))


def _check_retry(run, role, round_, task, resume_tree=None):
    keys = _retry_keys(task)
    for archived in (*run.glob(f'card-{role}-*.md'), *(run / 'logs').glob(f'query-{role}-*.md')):
        number = archived.stem.rsplit('-', 1)[-1]
        if not number.isdecimal() or int(number) >= int(round_):
            continue
        if archived.parent.name == 'logs' and _no_session(archived.with_name(f'{role}-{number}.txt')):
            continue  # Hermes refused it before a session started: nothing was tried, so a retry repeats nothing
        try:
            old = _retry_keys(archived.read_text())
        except (OSError, ValueError):
            continue  # old or incomplete launch data is not evidence of duplication
        if not keys and old:
            raise ValueError('missing Retry for an existing role handoff; identify the open criterion, revision and new evidence')
        if duplicate := keys & old:
            if (keys == old and resume_tree and archived.parent == run / 'logs'
                    and _same_preflight(run, role, archived.with_name(f'{role}-{number}.txt'), resume_tree)):
                continue
            raise ValueError('unchanged retry for ' + ', '.join(sorted({key[0] for key in duplicate})) +
                             '; reconcile the prior result or use a materially different check')


def brief(run_dir, worktree, role, round_, resume=False, bare=False):
    """A role's query: header.md's lines, filled in, then <run dir>/brief-<role>-<round>.md as the run wrote it.
    bare is retained for compatibility; all profiles receive the same role criteria."""
    skill = Path(__file__).resolve().parent.parent
    parts = dict(re.findall(r"(?ms)^## (\w+)\n(.*?)(?=^## |\Z)", (skill / "header.md").read_text()))
    told = _instructions(run_dir)
    if bad := unsaid(run_dir):  # a role takes these as settled, so a reading here decides the work
        raise SystemExit(" | ".join(UNSAID.format(line) for line in bad))
    criteria = "bounded" if role == "build" and _route(run_dir) == "bounded" else role
    stance = parts["Floor"] + parts[criteria] if criteria in parts else ""
    head = parts["Lean"] if resume else parts["Direct"] + stance + parts["Rules"] + parts["Lean"]
    focus = dict(line.split(': ', 1) for line in parts['Focus'].strip().splitlines())
    for key, value in (("<focus>", focus.get(role, 'Return evidence for the example in this brief.')), ("<worktree>", worktree), ("<run dir>", run_dir), ("<role>", role),
                       ("<skill dir>", str(skill)), ("<instructions>", told.strip() or "none")):
        head = head.replace(key, str(value))
    path = Path(run_dir) / f"brief-{role}-{round_}.md"
    if not path.exists():  # a run that started before briefs had their round in the name
        path = path.with_name(f"brief-{role}.md")
    task = path.read_text()
    try:
        _check_retry(Path(run_dir), role, round_, task, worktree if resume else None)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    guidance = [line] if (line := _context_line(run_dir, worktree)) else []
    if role == "review" and any(i["text"] == _IMPACT_REVIEW for i in _items(run_dir)):
        guidance.append("Independently compare base and final behavior for a real caller and an edge case the "
                        "builder might have missed. Cite the preservation check and result. End with a separate "
                        "line cpipe_regression: clear only if verified with no unresolved regressions or missing "
                        "proof; otherwise cpipe_regression: findings. Put it before any cpipe_covered line.")
    mode = _execution_mode(run_dir)
    boards = re.findall(r'^Board:[ \t]+([a-zA-Z0-9_-]+)[ \t]*$', mode, re.M)
    cards = re.findall(r'^Tracking card:[ \t]+(t[_-][a-zA-Z0-9_-]+)[ \t]*$', mode, re.M)
    if len(boards) == len(cards) == 1:
        guidance.append(f'Tracking card: {boards[0]}/{cards[0]} · Only the coordinator updates it. '
                        'Do not create or mutate any board card; return your evidence to the coordinator.')
    if resume:
        for item in _items(run_dir):
            misses = item.get('misses', {})
            if len(misses) >= 2 and re.search(rf"(?<![\w-]){re.escape(item['id'])}(?![\w-])", task):
                guidance.append(f"{item['id']}: {len(misses)} distinct attempts; last observation: "
                                f"{list(misses.values())[-1]}. Trace the failing entry point; test a different explanation.")
    procedure = skill / "briefs" / f"{role}.md"  # the role's fixed procedure: the coordinator writes only the fields
    if not resume and procedure.is_file():
        head = head.rstrip("\n") + "\n\n" + procedure.read_text().rstrip("\n") + "\n"
    return head + "\n" + "\n".join([*guidance, task])

REPLANS = 2  # recovery.md, Looping: a third re-plan is a loop, not a new approach
ROUND_CAPS = {"build": 3, "review": 2, "security": 3}  # recovery.md, Rounds: build since the last plan or review, the rest per run
UNREVIEWED_EXEMPT = re.compile(r"(^|/)(docs?|\.github)/|\.(md|mdx|txt|rst)$|(^|/)(CHANGELOG|LICENSE)[^/]*$", re.I)


def _run_worktree(run_dir):
    """The worktree a run dir under <repo>/.git/worktrees/<name>/cpipe belongs to, or None."""
    gitdir = _read(Path(run_dir).parent / "gitdir")
    return Path(gitdir.strip()).parent if gitdir and gitdir.strip() else None


def _delta_scope(tree, role, previous, span, target):
    if (not tree or not re.fullmatch(r"[0-9a-f]{40}\.\.[0-9a-f]{40}", span)
            or span != f"{previous}..{target}" or previous == target
            or _git_out(tree, "merge-base", previous, target) != previous):
        return ""
    digest = review_digest(tree, previous, target)
    if not digest:
        return ""
    return (f"Review every changed path and hunk in git diff --binary --full-index --no-textconv "
            f"--no-ext-diff --ignore-submodules=none {span} -- (no path filters). "
            "Only after reviewing the entire delta, end your reply with this exact line:\n"
            f"cpipe_covered: {role} {span} {digest}")


def delta_prompt(run, tree, role, span, target):
    receipts = list(_review_receipts(run, tree, role, explicit=True))
    previous = _reviewed_head(run, tree, role, receipts=receipts)
    scope = _delta_scope(tree, role, previous, span, target)
    if not scope or target != _git_out(tree, "rev-parse", "HEAD"):
        raise SystemExit("expected the last reviewed commit..HEAD as full hashes with a nonempty descendant diff")
    return "\n" + scope


HOST_BLOCK = re.compile(r"BLOCKED:|approval guard|\bguard (?:refused|blocked|rejected)|only a human may approve|"
                        r"pending approval|approval (?:needed|required|prompt|denied|timed out)|needs? approval|"
                        r"too long or complex", re.I)

# step.sh combines the role answer and diagnostics. A refusal is an opening
# disposition, not an arbitrary mention in the review or its quoted evidence.
_REVIEW_REFUSAL = re.compile(
    r"(?:(?:the )?(?:model )?provider[ _-]+(?:refusal|refused|denied|denial|declined)"
    r"(?: (?:to (?:perform |complete )?)?(?:the |this |a )?(?:request|review|task|work))?"
    r"|(?:(?:the )?(?:request|review) (?:was )?)?refused by (?:the )?(?:model )?provider"
    r"|refusal|refused)(?:[.:;!].*| [-—] .*| (?:due to|because|for policy) .*)?", re.I)


def _review_refused(text):
    first = _reply_text(text).lstrip().partition("\n")[0].strip()
    status = re.sub(r"^(?:blocked|blocker|error|paused):\s*", "", first, flags=re.I)
    return bool(_REVIEW_REFUSAL.fullmatch(status) and not HOST_BLOCK.search(status))


def _review_receipts(run_dir, tree, role, *, explicit=False, regression=False):
    """Yield (revision, coverage gap, outcome) in launch order, including unfinished attempts."""
    previous = None
    for t, _, kind, n in _launch_files(run_dir):
        if kind != role:
            continue
        logs = Path(run_dir) / "logs"
        pending = _read(logs / f".pending-{role}-{n}")
        if pending:
            head, _, gap = pending.partition("\n")
            yield head or None, _fold(gap).casefold(), "running"
            continue
        log = logs / f"{role}-{n}.txt"
        query = logs / f"query-{role}-{n}.md"
        text = _read(log) or ""
        footer = None
        if re.search(r"^cpipe_(?:profile|resume|delta):", text, re.M):
            # Only step.sh's contiguous footer owns the revision and scope, not quoted transcript lines.
            footer = re.search(r"^cpipe_profile: (?P<profile>\S+)\ncpipe_resume: \S+\n"
                               r"(?:cpipe_delta: (?P<span>\S+)\n|cpipe_gap: (?P<gap>.*\S.*)\n)?"
                               r"cpipe_head: (?P<head>[0-9a-f]{7,40})\nexit [0-9]+\Z", text, re.M)
            head = footer["head"] if footer else None
            gap = _fold(footer["gap"]).casefold() if footer and footer["gap"] else ""
        else:
            heads = re.findall(r"^cpipe_head: (.*)$", text, re.M)
            gaps = re.findall(r"^cpipe_gap: (.*)$", text, re.M)
            head = heads[-1] if heads and re.fullmatch(r"[0-9a-f]{7,40}", heads[-1]) else None
            gap = _fold(gaps[-1]).casefold() if gaps else ""
            if gaps and not gap:
                head = None
        outcome = "incomplete"
        if _review_refused(text):
            outcome = "refused"
        elif head and _resume_preflight(text):
            outcome = "resume-preflight"
        elif head and text.endswith("\nexit 124"):
            outcome = "timeout"
        elif re.search(r"(?m)^session_id: \S+\s*$", text) and text.endswith("\nexit 0"):
            # Only the legacy footer ended directly after the session id and exit status.
            if tree and not re.search(r"^cpipe_", text, re.M) and re.search(r"(?m)^session_id: \S+\nexit 0\Z", text):
                head = _git_out(tree, "rev-list", "-1", f"--before={int(t)}", "HEAD") or None
            if head:
                outcome = "done"
        elif head and text == f"APPROVE\ncpipe_head: {head}":
            outcome = "done"  # compact legacy approval, never a partial step.sh footer
        if outcome == "done" and not gap:
            prompt = _read(query) or ""
            span = footer and footer["span"]
            if span or "\ncpipe_covered:" in prompt:
                scope = _delta_scope(tree, role, previous, span or "", head)
                answer = text[:footer.start()].rstrip() if footer else ""
                if (not scope or not prompt.endswith("\n" + scope)
                        or not re.search(r"(?m)^" + re.escape(scope.splitlines()[-1]) + r"\n+session_id: \S+\Z", answer)):
                    outcome = "unconfirmed"
            if query.is_symlink() or log.is_symlink():
                outcome = "incomplete"
            if outcome == "done":
                # Legacy approvals remain readable but cannot anchor an exact delta chain.
                trusted = (footer and prompt and re.search(
                    r"(?m)^session_id: \S+\n+(?:cpipe_review_patch: [0-9a-f]{64}\n)?\Z", text[:footer.start()]))
                previous = head if trusted else None
                if explicit:
                    head = previous
                if regression and trusted:
                    own = Path(os.environ.get("HERMES_HOME") or hermes_root()) / "cpipe.yaml"
                    config = _read(own if own.exists() else hermes_root() / "cpipe.yaml")
                    reviewer = dict(re.findall(r"(?m)^[ \t]+(\w+):[ \t]*([\w.-]+)", config)).get("review")
                    if reviewer and footer["profile"] != reviewer:
                        previous = None  # a different profile cannot anchor a later delta
                    reply = text[:trusted.start()].rstrip()
                    if not previous or not re.search(
                            r"(?m)^cpipe_regression: clear(?:\n+cpipe_covered: [^\n]+)?\Z", reply):
                        outcome = "unconfirmed"
        yield head, gap, outcome


def _reviewed_head(run_dir, tree, role="review", *, receipts=None):
    """A narrow coverage check cannot stand in for the revision review."""
    if receipts is None:
        receipts = list(_review_receipts(run_dir, tree, role))
    return next((head for head, gap, outcome in reversed(receipts) if not gap and outcome == "done"), None)


def review_digest(tree, base, *target):
    """Binary-safe, tracked changes only. Never persist patch contents."""
    try:
        data = subprocess.check_output(["git", "-C", str(tree), "diff", "--binary", "--full-index",
                                        "--no-textconv", "--no-ext-diff", "--ignore-submodules=none",
                                        base, *target, "--"], stderr=subprocess.DEVNULL)
        return hashlib.sha256(data).hexdigest() if data else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _committed_snapshot(run_dir, tree, role, base, receipts):
    """Credit only the exact patch of a completed full round on the sole parent."""
    if not receipts or receipts[-1] != (base, "", "done"):
        return False
    rounds = [n for _, _, kind, n in _launch_files(run_dir) if kind == role]
    if len(rounds) != len(receipts):
        return False
    n = rounds[-1]
    root = Path(run_dir)
    query = root / "logs" / f"query-{role}-{n}.md"
    log = root / "logs" / f"{role}-{n}.txt"
    try:
        if query.is_symlink() or log.is_symlink() or _git_out(tree, "show", "-s", "--format=%P", "HEAD") != base:
            return False
        text = log.read_text()
        prompt = query.read_text()
        if not text.rstrip().endswith(f"cpipe_head: {base}\nexit 0"):
            return False
        git = ["git", "-C", str(tree)]
        if subprocess.check_output(git + ["status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none"]):
            return False
        diff = git + ["diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none"]
        marker = "cpipe_review_patch: "
        if marker in prompt:
            digest = review_digest(tree, base, "HEAD")
            return bool(digest and prompt.rstrip().endswith(marker + digest)
                        and text.rsplit("\ncpipe_profile: ", 1)[0].endswith("\n" + marker + digest))
        # Earlier runs had no digest. Require an explicit, contemporaneous reviewer
        # confirmation and the original complete text patch, not just a matching file name.
        name = f"{role}-diff-{n}.txt"
        saved = root / name
        if (saved.is_symlink() or not saved.is_file() or saved.stat().st_ctime_ns > query.stat().st_mtime_ns
                or f"whole current uncommitted diff is {name}" not in prompt
                or f"worktree diff matches `{name}`" not in text or "no changes needed" not in text):
            return False
        patch = subprocess.check_output(diff + [base, "HEAD"])
        return (patch.startswith(b"diff --git ") and b"Binary files " not in patch
                and b"Subproject commit " not in patch and patch == saved.read_bytes())
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return False


def unreviewed(run_dir, tree=None, role=None):
    """Publication checks both roles; a launch checks only its own freshness."""
    if role is None:
        return unreviewed(run_dir, tree, "review") or unreviewed(run_dir, tree, "security")
    tree = tree or _run_worktree(run_dir)
    if not tree or not Path(tree).is_dir():
        return None
    receipts = list(_review_receipts(run_dir, tree, role))
    if not receipts:
        return None
    reviewed = _reviewed_head(run_dir, tree, role, receipts=receipts)
    if not reviewed:
        return "unknown", [f"no completed {role} receipt"]
    if not _git_out(tree, "rev-parse", "--verify", f"{reviewed}^{{commit}}"):
        return reviewed, [f"unknown {role} revision"]
    changed = _git_out(tree, "diff", "--name-only", reviewed, "HEAD").splitlines()
    dirty = _git_out(tree, "diff", "--name-only", "HEAD").splitlines()
    files = sorted({f for f in changed + dirty if f and not UNREVIEWED_EXEMPT.search(f)})
    if changed and not dirty and _committed_snapshot(run_dir, tree, role, reviewed, receipts):
        files = []
    if not files:
        latest = {gap: status for _, gap, status in receipts}
        files = [f"incomplete {role}: {gap or 'revision review'}" for gap, status in latest.items() if status != "done"]
    return (reviewed, files) if files else None
SPEED_LAUNCHES = 10  # recovery.md, Speed budget: role launches in a whole run
SPEED_MINUTES = 90  # recovery.md, Speed budget: from the first role launch to the latest


def rounds(run_dir):
    """Build rounds since the latest plan round and review, security and QA rounds over the whole run (a re-plan
    never buys another review), from logs/query-<role>-<n>.md in launch order."""
    runs = _launches(run_dir)
    plans = [i for i, (_, _, role) in enumerate(runs) if role == "plan"]
    since = runs[plans[-1] + 1:] if plans else runs
    count = {role: sum(r == role for *_, r in (since if role == "build" else runs))
             for role in ("build", "review", "security", "qa")}
    builds = 0
    for *_, role in since:
        builds = 0 if role == "review" else builds + (role == "build")
    head = f"plan {runs[plans[-1]][1]}" if plans else "the start"
    line = (f"Rounds since {head}: build {count['build']} ({builds} since the last plan or review). "
            f"In the whole run: review {count['review']}, security {count['security']}, qa {count['qa']}.")
    full = [f"{role} at its cap of {cap}" for role, cap in ROUND_CAPS.items()
            if (builds if role == "build" else count[role]) >= cap]
    builds_all = sum(r == "build" for *_, r in runs)
    line += f" Plans {len(plans)}, builds {builds_all} in all."
    if runs:
        minutes = int(runs[-1][0] - runs[0][0]) // 60
        line += f" Launches {len(runs)} over {minutes} min."
        if len(runs) > SPEED_LAUNCHES or minutes >= SPEED_MINUTES:
            line += (f" OVER BUDGET ({SPEED_LAUNCHES} launches or {SPEED_MINUTES} min): brief no new build, plan, "
                     "QA or full review round; finish the smallest change the user's words need in this chat, run "
                     "its checks, then automatically send one delta review per new code change (recovery.md, Speed budget).")
            first = [role for role in ("review", "qa") if count[role] == 0]
            if first:
                line += (f" Not yet run: {' and '.join(first)}. The budget never removes a required gate: launch "
                         "the first one on the final diff now, never report it as forbidden.")
    if len(plans) > REPLANS:  # recovery.md, Looping: re-plans that keep the strategy are the loop itself
        line += (f" LOOPING: {len(plans) - 1} re-plans and {builds_all} builds have not closed it; change the "
                 "strategy, not its details (recovery.md, Looping).")
    if full:
        line += " Repeated-attempt limits (recovery.md): " + "; ".join(full) + "."
    extra = _granted(run_dir)
    if any(extra.values()):
        line += " Granted by the user past the caps: " + ", ".join(f"{n} {r}" for r, n in extra.items() if n) + "."
    if any(count[role] >= ROUND_CAPS[role] + extra[role] for role in ("review", "security")):
        line += (" The review cap is reached: step.sh refuses another full round. Code changed after the last review "
                 "requires automatic delta review without a grant before reporting, ready or merge "
                 "(steps/review.md, Every change is reviewed).")
    return line


def _launches(run_dir):
    """[(mtime, round, role)] of every role launch so far, oldest first (logs/query-<role>-<n>.md). A launch
    Hermes refused before any session started (`_no_session`) did no work, so it is no round."""
    return [(t, n, role) for t, n, role, _ in _launch_files(run_dir)]


def _launch_files(run_dir):
    """Sort numerically but retain the exact round suffix for older zero-padded filenames."""
    runs = []
    for q in (Path(run_dir) / "logs").glob("query-*-*.md"):
        if (m := re.fullmatch(r"query-(\w+)-(\d+)\.md", q.name)) and not _no_session(q.with_name(f"{m[1]}-{m[2]}.txt")):
            runs.append((q.stat().st_mtime, int(m[2]), m[1], m[2]))
    return sorted(runs)


def _no_session(log):
    """True when a role log shows Hermes refused the launch before any session started: a resume of a session id
    it does not know, with no session_id footer. Such a launch is no round and no earlier attempt (step.sh)."""
    try:
        text = Path(log).read_text(errors="replace")
    except OSError:
        return False
    return bool(re.search(r"^Session not found: ", text, re.M)) and not re.search(r"^session_id: \S", text, re.M)


def session(run_dir, role, profile, ident):
    """The session step.sh resumes: `last` is the newest session_id a <role> launch of <profile> in this run ended
    with, so no one copies a long id by hand; an id given is checked against every Hermes session store first, so
    a mistyped one is refused before it costs a round. Unreadable stores do not block the launch."""
    logs = Path(run_dir) / "logs"
    known = []  # (round, id) of this run's <role> sessions for <profile>
    for log in logs.glob(f"{role}-*.txt"):
        if not (m := re.fullmatch(rf"{re.escape(role)}-(\d+)\.txt", log.name)):
            continue
        try:
            text = log.read_text(errors="replace")
        except OSError:
            continue
        owners = re.findall(r"^cpipe_profile: (\S+)\s*$", text, re.M)
        ids = re.findall(r"^session_id: (\S+)\s*$", text, re.M)
        if ids and (not owners or owners[-1] == profile):
            known.append((int(m[1]), ids[-1]))
    known.sort()
    if ident == "last":
        if not known:
            raise SystemExit(f"no earlier {role} session of {profile} in this run: pass the session id from the "
                             "earlier run's log (its session_id: line), or start a new session")
        return known[-1][1]
    root, found, readable = hermes_root(), False, False
    for store in [root / "state.db", *sorted(root.glob("profiles/*/state.db"))]:
        if not store.is_file():
            continue
        try:
            db = sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
            try:
                columns = {r[1] for r in db.execute("PRAGMA table_info(sessions)")}
                where = "id = ? OR title = ?" if "title" in columns else "id = ?"
                args = (ident, ident) if "title" in columns else (ident,)
                found = db.execute(f"SELECT 1 FROM sessions WHERE {where} LIMIT 1", args).fetchone() is not None
                readable = True
            finally:
                db.close()
        except sqlite3.Error:
            continue
        if found:
            return ident
    if not readable:
        return ident
    import difflib
    near = difflib.get_close_matches(ident, [i for _, i in known], n=1, cutoff=0.6)
    hint = f"; did you mean {near[0]}? (`--resume last` takes this run's newest {role} session)" if near else \
        f"; `--resume last` takes this run's newest {role} session"
    raise SystemExit(f"resume session not found: {ident}{hint}")


NOT_BIG = ("ROUTE: {} names no big signal, so no specialist session starts. Security, auth, permission or data "
           "work, sensitive values, a merge request or a configured roster is bounded on its own: do it in this "
           "chat (lightweight.md, Bounded edit): `route <run dir>`. Only when you observed one of the big signals: "
           "`route <run dir> --signal <name>=<what you saw>` (names: `route --help`).")


# ── Routing policy: the one place a route is decided (SKILL.md, Route) ──────────────────────────────────────────
# Tiers, cheapest first. A run takes the cheapest tier its evidence allows and moves up only on observed evidence:
# a judged signal needs its evidence written out, a measured one comes from the actual diff. The decision is made
# by `route`, written to now.md and logged to run.md, never typed by hand.
ROUTE_TIERS = {
    "inspect": ("lightweight.md", "Inspect", "no edit, external write or independent gate"),
    "bounded": ("lightweight.md", "Bounded edit", "a code change with no big signal; done in this chat"),
    "full": ("SKILL.md", "Full delivery", "a big signal; plan, build, QA, review and the roles it needs"),
}
ROUTE_SIGNALS = {  # size signals; impact adds proof independently below
    "issues": ("judged", "several independent outcomes within this delivery, not sibling deliveries"),
    "open-requirement": ("judged", "a requirement the request, code and product leave open that changes what is built"),
    "cross-layer": ("judged+measured", "new behavior across layers: an endpoint, its data and its screen"),
    "contract": ("judged+measured", "a new or changed shared contract: API shape, schema, migration, shared component"),
    "unknown-cause": ("judged", "the root cause is still unknown after the trace"),
    "new-flow": ("judged", "a new screen or user flow that needs design"),
    "large-diff": ("measured", "beyond ~8 source files or ~300 changed lines"),
    "release": ("judged", "a package or artifact release"),
    "promotion": ("judged", "a branch promotion with a resolved candidate"),
    "user-asked": ("judged", "the user explicitly requires independent review, a specialist or full delivery; quote only that requirement, not mode flags"),
}
BIG_SIGNALS = tuple(ROUTE_SIGNALS)
ROUTE_SIGNALS["impact"] = ("judged+measured", "source changes or observed behavior risk; focused proof, not size")
_IMPACT_REVIEW = "Resolve independent review of the affected behavior on the final revision"
_PRESERVE = "Compare old and new behavior with the same inputs; verify intended change and preserved cases"

NOT_SIGNALS = ("security", "auth", "permission", "data", "sensitive", "merge", "ready", "roster")  # never on their own
LARGE_FILES, LARGE_LINES = 8, 300
_NOT_SOURCE = re.compile(r"(^|/)(tests?|__tests__|spec|cypress|e2e|docs?|fixtures?)/|\.(test|spec)\.[a-z]+$|"
                         r"\.(md|txt|snap|lock)$|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml)$", re.I)
_CONTRACT = re.compile(r"(^|/)(migrations?|schemas?|models?|proto|openapi|graphql)/|\.(proto|graphql|gql|prisma)$|"
                       r"(^|/)(openapi|swagger)\.(ya?ml|json)$", re.I)
_LAYERS = {"client": re.compile(r"^(client|frontend|web|ui|app|mobile)/", re.I),
           "server": re.compile(r"^(server|backend|api|services?)/", re.I),
           "data": re.compile(r"(^|/)(migrations?|schemas?|models?)/", re.I)}


_JS_FILE = re.compile(r"\.[cm]?[jt]sx?$")
_JS_TEST = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$", re.I)
_RELATIVE_IMPORT = re.compile(r"""(?:\brequire\s*\(|\bfrom\s+|\bimport\s*\(?|\.(?:mock|doMock|requireActual)\s*\()"""
                              r"""\s*['"](\.{1,2}/[^'"]+)['"]""")
_LOOSE_NULL = re.compile(r"(?<![=!<>])[!=]=(?!=)\s*(?:null|undefined)\b|\b(?:null|undefined)\s*[!=]=(?!=)")
_STRICT_NULL = re.compile(r"[!=]==\s*(?:null|undefined)\b|\b(?:null|undefined)\s*[!=]==")


def _changed_source(worktree, base):
    """JS/TS source files the delivery changed that existed on the merge base."""
    out = _git_out(worktree, "diff", "--name-only", "--no-renames", "--diff-filter=MD", "--merge-base", base)
    return [f for f in out.splitlines() if _JS_FILE.search(f) and not _NOT_SOURCE.search(f)]


def related_tests(worktree, base):
    """{test file: changed file} for existing JS/TS tests that import a changed file directly, read on the merge base."""
    changed = _changed_source(worktree, base)
    fork = _git_out(worktree, "merge-base", base, "HEAD")
    if not changed or not fork:
        return {}
    stem = lambda p: re.sub(r"\.[cm]?[jt]sx?$", "", p)
    targets = {stem(f): f for f in changed}
    targets.update({stem(f)[:-len("/index")]: f for f in changed if stem(f).endswith("/index")})
    grep = ["grep", "-I", "-n", "-F"]
    for name in {Path(t).name for t in targets}:
        grep += ["-e", name]
    hits = _git_out(worktree, *grep, fork, "--", "*.js", "*.jsx", "*.ts", "*.tsx", "*.mjs", "*.cjs")
    found = {}
    for line in hits.splitlines():
        parts = line.split(":", 3)  # <rev>:<path>:<line>:<text>
        if len(parts) < 4 or not _JS_TEST.search(parts[1]) or "node_modules/" in parts[1]:
            continue
        for spec in _RELATIVE_IMPORT.findall(parts[3]):
            module = stem(os.path.normpath(os.path.join(os.path.dirname(parts[1]), spec)))
            if module in targets and (Path(worktree) / parts[1]).is_file():
                found.setdefault(parts[1], targets[module])
    return dict(sorted(found.items()))


def null_drift(worktree, base, *, risks=None):
    """{file: (loose checks removed, strict checks added)} where `== null`, which also matched the other of
    null/undefined, gave way to strict checks that let it through."""
    out = _git_out(worktree, "diff", "-U0", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", "--merge-base", base, "--",
                   "*.js", "*.jsx", "*.ts", "*.tsx", "*.mjs", "*.cjs")
    counts, path = {}, None
    for line in out.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") and not _NOT_SOURCE.search(line[6:]) else None
        elif path and line[:1] in "+-" and not line.startswith("--- "):
            if risks is not None and not line[1:].lstrip().startswith(('//', '*', '/*')):
                risks.setdefault(path, []).append(line[1:])
            n = counts.setdefault(path, [0, 0, 0, 0])  # loose -, loose +, strict -, strict +
            side = line[0] == "+"
            n[side] += len(_LOOSE_NULL.findall(line))
            n[2 + side] += len(_STRICT_NULL.findall(line))
    return {f: (n[0] - n[1], n[3] - n[2]) for f, n in counts.items() if n[0] > n[1] and n[3] > n[2]}


def _parity_cases(changes):
    """Only changed selection logic involving scope or typed identifiers, not every filter."""
    cases = {}
    for path, lines in changes.items():
        code = '\n'.join(lines)
        scoped = re.search(r'\bscoped?|tenant|allowed\w*ids|permission|authorized', code, re.I)
        typed = re.search(r'\bObjectId\b', code, re.I)
        if not (scoped or typed) or not re.search(
                r'\.(?:filter|includes|has|equals|some|find|map)\s*\(|[!=]==|\$(?:lookup|match|in|and)\b|\bjoin\b', code, re.I):
            continue
        cases[path] = ['allowed'] + (['upper', 'mixed'] if typed else []) + (['denied'] if scoped else [])
    return cases


def verify_tree(run_dir, *unrelated):
    """Select a test checkout, never rebind the run or weaken publication checks."""
    import tempfile
    run = Path(run_dir)
    tree = _run_worktree(run)
    if not tree or not tree.is_dir():
        raise SystemExit('verify-tree: missing worktree')
    if (run / 'hold.json').exists():
        raise SystemExit('verify-tree: run is held')

    def git(root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).rstrip('\n')

    def dirty(root):
        return git(root, 'status', '--porcelain', '-z', '--no-renames', '-uall').split('\0')[:-1]

    head = _head(tree)
    entries = dirty(tree)
    if not entries:
        return str(tree)
    base = _read(run / 'route-base')
    fork = base and _git_out(tree, 'merge-base', base, head)
    paths = {entry[3:] for entry in entries}
    if not fork or paths != set(unrelated) or any(e[:2] not in (' M', '??') for e in entries):
        raise SystemExit('verify-tree: need a valid base and exact unrelated unstaged paths')
    changed = git(tree, 'diff', '--no-renames', '--name-only', '-z', fork, head).split('\0')
    if paths.intersection(changed):
        raise SystemExit('verify-tree: dirty delivery path; resolve before verification')
    marker = run / 'verify-tree.json'
    saved = json.loads(_read(marker) or '{}')
    if not isinstance(saved, dict) or (saved and not isinstance(saved.get('tree'), str)):
        raise SystemExit('verify-tree: malformed checkout marker')
    if saved.get('head') == head and Path(saved['tree']).is_dir():
        dest = Path(saved['tree'])
    else:
        scratch = hermes_root() / 'cache/scratch'
        scratch.mkdir(parents=True, exist_ok=True)
        dest = Path(tempfile.mkdtemp(prefix='cpipe-verify-', dir=scratch))
        git(tree, 'worktree', 'add', '-q', '--detach', str(dest), head)
    common = ('rev-parse', '--path-format=absolute', '--git-common-dir')
    if (dest.is_symlink() or git(dest, *common) != git(tree, *common) or _head(dest) != head
            or git(dest, 'rev-parse', '--abbrev-ref', 'HEAD') != 'HEAD' or dirty(dest)
            or _head(tree) != head or dirty(tree) != entries):
        raise SystemExit('verify-tree: checkout changed; preserve it and reconcile')
    _write_json_atomic(marker, {'tree': str(dest), 'head': head})
    return str(dest)


def _parity_stamp(tree, base, cases):
    fork = _git_out(tree, 'merge-base', base, 'HEAD')
    if not fork or subprocess.run(['git', '-C', str(tree), 'diff', '--quiet', 'HEAD', '--']).returncode:
        raise SystemExit('parity: need a clean tracked candidate and a valid merge base')
    return {'base': fork, 'head': _head(tree), 'cases': hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()}


def parity(run_dir, baseline, probe):
    """Explicit QA command only. Never run a probe from the watcher or retain its payload."""
    run, probe = Path(run_dir), Path(probe).resolve()
    receipt = run / 'parity.json'
    receipt.unlink(missing_ok=True)
    tree, base = _run_worktree(run), _read(run / 'route-base')
    if not tree or not base:
        raise SystemExit('parity: run route --diff first')
    changes = {}
    null_drift(tree, base, risks=changes)
    cases = _parity_cases(changes)
    if not cases:
        return 'No targeted parity cases'
    stamp = _parity_stamp(tree, base, cases)
    if not probe.is_file() or any(Path(p).resolve() in probe.parents for p in (tree, baseline)):
        raise SystemExit('parity: supply a trusted external probe')
    original = probe.read_bytes()

    def observe(root, expected):
        def check():
            if probe.read_bytes() != original or _git_out(root, 'rev-parse', 'HEAD') != expected or subprocess.run(
                    ['git', '-C', str(root), 'diff', '--quiet', 'HEAD', '--']).returncode:
                raise SystemExit('parity: wrong revision or dirty tracked files')
        check()
        try:
            result = subprocess.run([str(probe)], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, timeout=60, check=True)
            data = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            raise SystemExit('parity: probe failed, timed out or returned invalid JSON') from None
        check()
        if not isinstance(data, dict):
            raise SystemExit('parity: expected a JSON object')
        return data
    before = observe(baseline, stamp['base'])
    after = observe(tree, stamp['head'])
    for path, keys in cases.items():
        old, new = before.get(path), after.get(path)
        if not isinstance(old, dict) or not isinstance(new, dict):
            raise SystemExit(f'parity: missing scenarios for {path}')
        for key in keys:
            rows = old.get(key)
            if key == 'denied':  # restrictions may intentionally remove previously visible results
                if new.get(key) != []:
                    raise SystemExit(f'parity: denied control failed for {path}')
            elif (not isinstance(rows, list) or not rows or not all(isinstance(x, str) and x.strip() for x in rows)
                  or rows != old['allowed'] or new.get(key) != rows):
                raise SystemExit(f'parity: {key} missing, empty or changed for {path}')
    _write_json_atomic(receipt, stamp)
    return f'Parity passed: {len(cases)} source(s)'


def _ran_files(d):
    """Test files with at least one test that ran in a delivery result, as the reporter named them."""
    ran = set()
    for p in d.glob("*.head.json"):
        try:
            row = _result_record(p, allow_raw=True)
        except ValueError:
            continue
        for key in ("passed", "failed", "errors") if row else ():
            ran |= {n.split("::", 1)[0] for n in row[key]}
    return ran


def _current_passes(run, tree):
    """Exact test identities from completed, non-superseded primaries on this source."""
    stamp = _source(tree)
    for path in (run / 'results').glob('*.head.json'):
        check = path.name[:-len('.head.json')]
        try:
            row = _result_record(path)
            if (not stamp or not row or row['kind'] != 'tests' or row.get('source') != stamp
                    or _supersession(run, check)):
                continue
        except (ValueError, OSError):
            continue  # _check_issues reports malformed and incomplete comparisons
        for name in set(row['passed']) - set(row['skipped']) - _bad(row):
            file, sep, title = name.partition('::')
            if sep and file and title.strip():
                prefix = row.get('prefix', '')
                if '/' not in file and not _JS_TEST.search(file) and not file.endswith('.py'):
                    yield check, name, prefix.replace('/', '.') + file
                else:
                    yield check, name, os.path.normpath(os.path.join(prefix, file))


def _behavior_plan(tree, base):
    """Derive obligations again at the gate, including test-only and lock-only edits."""
    paths = subprocess.check_output(['git', '-C', tree, 'diff', '--name-only', '-z', '--no-renames',
                                     '--merge-base', base], text=True).split('\0')
    common = _git_out(tree, 'merge-base', base, 'HEAD')
    tests, needs, packages = set(), set(), {}
    for path in filter(None, paths):
        file = Path(tree) / path
        if _JS_TEST.search(path) or re.search(r'(?:^|/)test_[^/]+\.py$|_test\.py$', path):
            if file.is_file():
                tests.add(path)
            continue
        if file.name in ('package.json', 'package-lock.json'):
            before = _git_out(tree, 'show', f'{common}:{path}')
            after = _read(file) if not file.is_symlink() else 'invalid'
            try:
                old, new = (_runtime_versions(json.loads(s or '{}'), file.name) for s in (before, after))
                changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
            except (ValueError, AttributeError, TypeError):
                changed = ['unreadable dependency graph']
            if changed:
                packages.setdefault(file.parent.relative_to(tree), set()).update(k.removeprefix('node_modules/') for k in changed)
        elif re.search(r'\.[cm]?[jt]sx?$|\.vue$', path):
            if re.search(r'(?:^|/)(?:router|guards?)(?:[./]|$)', path, re.I):
                needs.update(('allowed navigation', 'denied navigation', 'signed-out navigation'))
            if re.search(r'authorization|permissions?|access[-_.]?policy|auth\.middleware', path, re.I):
                needs.update(('allowed operation', 'denied operation'))
            if re.search(r'(?:^|/)(?:http|upload)(?:\.service)?\.[jt]s$', path, re.I):
                needs.update(('shared interface consumer', 'preserved caller'))
    for folder, names in packages.items():
        scope = f'{folder}: ' + ', '.join(sorted(names))
        needs.update(('production-built consumer ' + scope, 'preserved workflow ' + scope))
    return tests, {'Behavior: ' + n for n in needs}


def _runtime_versions(data, name):
    if name == 'package.json':
        return {key: (group, version) for group in ('dependencies', 'optionalDependencies', 'peerDependencies')
                for key, version in data.get(group, {}).items()}
    return {key: value.get('version') for key, value in data.get('packages', data.get('dependencies', {})).items()
            if key and not value.get('dev')}


_RELEASE_PROOF = 'Behavior: resolved candidate preserves both parents'


def _release_inputs(tree, target, incoming):
    def resolve(ref):
        return _git_out(tree, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}')
    return dict(target=target, incoming=incoming, old=resolve(target), new=resolve(incoming), candidate=_head(tree))


def _release_issues(run, tree, base):
    path = run / 'promotion.json'
    if not path.exists():
        return ['release needs route --diff TREE TARGET --promote INCOMING']
    try:
        pins = _load(path)
    except (ValueError, OSError):
        return ['invalid release inputs; reroute']
    if not isinstance(pins, dict) or not all(isinstance(pins.get(k), str) and pins[k]
                                             for k in ('target', 'incoming', 'old', 'new', 'candidate')):
        return ['invalid release inputs; reroute']
    if not tree or base != pins['old'] or pins != _release_inputs(tree, pins['target'], pins['incoming']):
        return ['release inputs moved; recreate candidate and reroute']
    if _git_out(tree, 'show', '-s', '--format=%P', 'HEAD').split() != [pins['old'], pins['new']]:
        return ['release requires a resolved two-parent merge of target then incoming']
    state = subprocess.run(['git', '-C', tree, 'status', '--porcelain'], capture_output=True)
    return ['release candidate must be clean'] if state.returncode or state.stdout else []


def _behavior_issues(run, items):
    tree, base = _run_worktree(run), _read(run / 'route-base').strip()
    release = (run / 'promotion.json').exists() or any(i['text'] == _RELEASE_PROOF for i in items)
    issues = _release_issues(run, tree, base) if release else []
    if not tree or not base:
        if base or any(i['text'].startswith('Behavior: ') for i in items):
            issues.append('behavior: restore worktree and route --diff')
        return issues
    try:
        tests, needs = _behavior_plan(tree, base)
    except subprocess.CalledProcessError:
        return issues + ['behavior: refresh route --diff on the actual base']
    if release:
        needs.add(_RELEASE_PROOF)
    if not tests and not needs:
        return issues
    passed = {(check, name): (file, name.partition('::')[2]) for check, name, file in _current_passes(run, tree)}
    ran = {file for file, _ in passed.values()}
    # pytest's default JUnit format emits a dotted module and optional class, not a filename.
    for path in tests:
        if path.endswith('.py'):
            module = path[:-3].replace('/', '.')
            if any(file == module or file.startswith(module + '.') for file in ran):
                ran.add(path)
    issues.extend(f'changed test: {p} needs a passing case on current HEAD (steps/verify.md)' for p in sorted(tests - ran))
    used = set()
    for need in sorted(needs):
        bound = {tuple(pair) for i in items if i['text'] == need and i['status'] == 'done' for pair in i.get('tests', [])}
        proof = {passed[pair] for pair in bound if pair in passed} - used
        if not proof:
            issues.append(need + ' needs a distinct passing test on this revision (route --diff, track bind)')
        else:
            used.add(sorted(proof)[0])
    return issues


def _regression_issues(run_dir, items):
    """Existing tests of the changed files must run, and a loosened null check must be proven."""
    tree, base = _run_worktree(run_dir), _read(Path(run_dir) / "route-base")
    if not tree:
        return []
    if not base:
        edits = any(i["text"] == _IMPACT_REVIEW for i in items)
        return ["run route --diff <worktree> <target> so the gate can find the existing tests of the changed "
                "files"] if edits else []
    excused = lambda f, *words: any(
        f in i["text"] and all(w in i["text"].lower() for w in words) and i["status"] in ("done", "skip", "not-verified")
        and i["evidence"] for i in items)
    ran = _ran_files(Path(run_dir) / "results")
    fix = []
    for test, source in related_tests(tree, base).items():
        if not any(test == f or test.endswith("/" + f[2:] if f.startswith("./") else "/" + f) for f in ran) and not excused(test):
            fix.append(f"related test not run: {test} imports {source}; run it on the base and the delivery "
                       f"(results), or track it as skip with n/a: why it cannot reach this change")
    changes = {}
    for path, (loose, strict) in null_drift(tree, base, risks=changes).items():
        if not excused(path, "null"):
            fix.append(f"null check: {path} drops {loose} loose == null/undefined check(s) for {strict} strict one(s), "
                       "so null now gets through where it was skipped; track add verify \"Null input keeps its old "
                       f"behavior: {path}\" and close it with a test that sends null")
    if cases := _parity_cases(changes):
        try:
            stamp = _parity_stamp(tree, base, cases)
            valid = json.loads(_read(Path(run_dir) / 'parity.json') or 'null') == stamp
        except (ValueError, SystemExit):
            valid = False
        if not valid:
            fix.append('parity: run the focused comparison (steps/qa.md): ' +
                       '; '.join(f'{p}: {", ".join(keys)}' for p, keys in cases.items()))
    return fix


def _measured(worktree, base):
    """{signal: evidence} the actual diff establishes against <base>."""
    out = subprocess.run(["git", "-C", str(worktree), "diff", "--numstat", "--merge-base", base],
                         capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(f"route: cannot diff {worktree} against {base}: {out.stderr.strip()}")
    rows = [line.split("\t", 2) for line in out.stdout.splitlines() if line.count("\t") >= 2]
    source = [(a, d, f) for a, d, f in rows if not _NOT_SOURCE.search(f)]
    lines = sum(int(a) + int(d) for a, d, _ in source if a.isdigit() and d.isdigit())
    found = {}
    if len(source) > LARGE_FILES or lines > LARGE_LINES:
        found["large-diff"] = f"{len(source)} source files, {lines} changed lines against {base}"
    if contract := sorted(f for *_, f in source if _CONTRACT.search(f)):
        found["contract"] = "changes " + ", ".join(contract[:3]) + (" …" if len(contract) > 3 else "")
    layers = sorted(n for n, rx in _LAYERS.items() if any(rx.search(f) for *_, f in source))
    if len(layers) >= 3 or {"client", "server"} <= set(layers):
        found["cross-layer"] = "touches " + ", ".join(layers)
    if source:
        found["impact"] = "source change in " + source[0][2]
    return found


def decide(edit, signals):
    """(tier, signal, evidence) from the policy: the cheapest tier the evidence allows, in ROUTE_SIGNALS order."""
    for name in BIG_SIGNALS:
        if name in signals:
            return "full", name, signals[name]
    return ("bounded", "", "") if edit else ("inspect", "", "")


def route(run_dir, inspect=False, given=(), diff=None, promote=None):
    """Decide the run's route, write it under now.md's ## Execution mode, log it in run.md and print it."""
    run = Path(run_dir)
    signals = {}
    for item in given:
        name, _, evidence = item.partition("=")
        name, evidence = name.strip(), evidence.strip()
        if name not in ROUTE_SIGNALS:
            hint = " (never a big signal on its own)" if any(w in name.lower() for w in NOT_SIGNALS) else ""
            raise SystemExit(f"route: unknown signal {name!r}{hint}; one of: {', '.join(ROUTE_SIGNALS)}")
        if ROUTE_SIGNALS[name][0] == "measured":
            raise SystemExit(f"route: {name} is measured from the diff: pass --diff <worktree> <base>")
        if len(evidence.split()) < 3:
            raise SystemExit(f"route: {name} needs what you observed (file, behavior or the user's words), "
                             f"at least a few words: --signal {name}=<evidence>")
        if _RULE_CITED.search(evidence):
            raise SystemExit(f"route: {name} cites a rule, not an observation: rules apply as checks inside the "
                             "route and never add specialists. Give what the code, the diff or the user's words show.")
        if name == "user-asked" and not _quoted_instruction(run, evidence, scope=True):
            raise SystemExit("route: user-asked needs the user's own words, quoted (\"...\", 3+ words), as saved "
                             "under '## Instructions' in now.md; a rule or an inference is not the user asking")
        signals[name] = evidence
    if promote and not diff:
        raise SystemExit('--promote requires --diff TREE TARGET')
    if promote or 'promotion' in signals:
        track(run, 'add', ['verify', _RELEASE_PROOF])
    if diff:
        measured = _measured(*diff)
        if promote:
            pins = _release_inputs(*diff, promote)
            if not pins['old'] or not pins['new']:
                raise SystemExit('cannot resolve both promotion refs')
            old, new = pins['old'], pins['new']
            history = dict(candidate=pins['candidate'])
            for side, span in [('incoming_only', f'{old}..{new}'), ('target_only', f'{new}..{old}')]:
                history[side] = subprocess.check_output(
                    ['git', '-C', diff[0], 'rev-list', span], text=True).splitlines()
            _write_json_atomic(run / 'promotion-history.json', history)
            _write_json_atomic(run / 'promotion.json', pins)
            signals['promotion'] = 'check resolved merge ' + pins['candidate']
        _, needs = _behavior_plan(*diff)
        for need in sorted(needs):
            track(run, 'add', ['verify', need])
        if needs:
            measured.setdefault('contract', sorted(needs)[0])
        (run / "route-base").write_text(_git_out(diff[0], "rev-parse", "--verify", diff[1]))
        for name, evidence in measured.items():
            signals.setdefault(name, "measured: " + evidence)
    if "impact" in signals:
        track(run, "add", ["verify", _PRESERVE])
        track(run, "add", ["review", _IMPACT_REVIEW])
    impact = any(i["text"] == _IMPACT_REVIEW for i in _items(run))
    tier, signal, evidence = decide(impact or not inspect or bool(diff), signals)
    before = _route(run) if re.search(r"^Route: ", _execution_mode(run), re.M) else None
    note = ""
    if before == "full" and tier != "full" and _launches(run):
        tier, signal, evidence = "full", "kept", "specialist sessions already ran; a route never steps down mid-run"
        note = " (kept)"
    reason = (f"{signal}: {evidence}" if signal else
              ("no edit: " if tier == "inspect" else "no big signal: ") + (
                  (f"measured worktree from merge base with {diff[1]}, within ~8 files and ~300 lines") if diff else "from the trace"))
    if impact:
        reason += " · impact: " + signals.get("impact", "retained") + "; compare behavior and run independent review (steps/review.md)"
    line = f"Route: {tier} · {reason}"
    if diff:
        tree, base = diff
        status = subprocess.run(["git", "-C", str(tree), "merge-base", "--is-ancestor", base, "HEAD"]).returncode
        if status == 1:
            note += "\nREFRESH: target moved; integrate before final verification or waiting on CI (steps/publish.md)."
        elif status:
            raise SystemExit("route: cannot verify base ancestry")
    _write_route(run, line)
    with open(run / "run.md", "a") as log:
        log.write(f"\n- route {time.strftime('%Y-%m-%dT%H:%M:%S')}: {line}"
                  f"{'' if before in (None, tier) else f' (was {before})'}{note}\n")
    read, part, _ = ROUTE_TIERS[tier]
    move = "ESCALATE: " if before in ("inspect", "bounded") and tier == "full" else ""
    return f"{move}{line}{note}\nnext: {read} → {part}"


_RULE_CITED = re.compile(r"\brules?\b|rules\.md|\bpolic(y|ies)\b", re.I)
_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"})


def _quoted_instruction(run, evidence, *, scope=False):
    """True when a quoted span of the evidence (3+ words) is in now.md's verbatim instructions."""
    said = " ".join(_instructions(run).translate(_QUOTES).lower().split())
    for quote in re.findall(r'"([^"]+)"', evidence.translate(_QUOTES)):
        quote = " ".join(quote.lower().split())
        if len(quote.split()) >= 3 and quote in said:
            if scope and _launch_text(quote, routing=True):
                history = _said(os.environ.get("HERMES_SESSION_ID", ""), run)
                if history is None or quote not in history.translate(_QUOTES).lower():
                    continue
            if re.search(r"(?<!\S)(?:/cpipe\b|(?:--|[—–])\w)", quote):
                raise SystemExit("route: a mode is not scope evidence; quote only the explicit specialist, "
                                 "independent review or full delivery request, otherwise omit user-asked")
            if scope and not re.search(r"(?<!\S)@\w+|\b(?:specialists?|independent(?:ly)? (?:review|verify|check)|reviewers?|full (?:delivery|workflow|pipeline))\b", quote):
                raise SystemExit("route: quote the requested specialist, independent review or full delivery; "
                                 "a generic task request is not a scope signal")
            return True
    return False


def note(run_dir, step=None, nxt=None, wake=None, log=None):
    """Update now.md's Step/Next/Wake lines and append one run.md line, so bookkeeping rides along with real work."""
    run = Path(run_dir)
    now = run / "now.md"
    lines = now.read_text().splitlines() if now.exists() else ["# Current checkpoint"]
    if not lines or not lines[0].startswith("# Current checkpoint"):
        lines.insert(0, "# Current checkpoint")
    changed = []
    for key, value in (("Step", step), ("Next", nxt), ("Wake", wake)):
        if value is None:
            continue
        at = next((i for i, l in enumerate(lines) if l.startswith(key + ": ")), None)
        if at is not None and not value.strip():
            del lines[at]
        elif at is not None:
            lines[at] = f"{key}: {value.strip()}"
        elif value.strip():  # new lines go right after the checkpoint's existing Step/Next/Wake block
            end = 1
            while end < len(lines) and re.match(r"(Step|Next|Wake): ", lines[end]):
                end += 1
            lines.insert(end, f"{key}: {value.strip()}")
        changed.append(key)
    now.write_text("\n".join(lines).rstrip("\n") + "\n")
    if log:
        with open(run / "run.md", "a") as f:
            f.write(f"\n- {time.strftime('%Y-%m-%dT%H:%M:%S')} {log.strip()}\n")
        changed.append("run.md")
    return "note: " + (", ".join(changed) or "nothing changed")


def _write_route(run, line):
    now = run / "now.md"
    text = now.read_text() if now.exists() else ""
    section = re.search(r"(?ms)^## Execution mode\s*\n(.*?)(?=^## |\Z)", text)
    if not section:
        text = text.rstrip("\n") + ("\n\n" if text.strip() else "") + "## Execution mode\n" + line + "\n"
    else:
        body = [l for l in section[1].splitlines() if not l.startswith("Route: ")]
        body = "\n".join([line, *body]).rstrip("\n") + "\n"
        text = text[:section.start(1)] + body + ("\n" if section.end(1) < len(text) else "") + text[section.end(1):]
    now.write_text(text)


# ── Shared code map: the run explores once, every role reads the map (SKILL.md, Route) ─────────────────────────
CONTEXT_FILES = 15
_MAP_SKIP = re.compile(r"\.(md|txt|snap|lock|json|ya?ml|svg|png|jpe?g|gif|css|scss)$|(^|/)\.", re.I)


def _git_out(worktree, *args):
    out = subprocess.run(["git", "-C", str(worktree), *args], capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ""


def _codegraph(worktree, *args):
    try:
        out = subprocess.run(["codegraph", *args, "-p", str(worktree)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def context(run_dir, worktree, base=None, targets=()):
    """Write <run dir>/context.md: the code index's symbol map (names and line numbers, no source) of the files
    the trace named and, with <base>, the files the change touched, plus callers of named symbols. One build,
    about 1K characters a file, replaces each role's own `codegraph explore` (ClimateRX #6086: six sessions
    explored the same two route files, about 200K characters)."""
    run, wt = Path(run_dir), Path(worktree)
    sha = _git_out(wt, "rev-parse", "--short", "HEAD") or "unknown"
    files, symbols = [], []
    for t in targets:
        (files if (wt / t).is_file() else symbols).append(t)
    if base:
        changed = _git_out(wt, "diff", "--name-only", f"{base}...HEAD").splitlines()
        changed += _git_out(wt, "diff", "--name-only", "HEAD").splitlines()  # uncommitted edits too
        files += [f for f in changed if f and not _MAP_SKIP.search(f) and (wt / f).is_file()]
    files = list(dict.fromkeys(files))
    if not files and not symbols:
        raise SystemExit("context: name the trace's files or symbols, or pass --base <ref> once the change exists")
    rest, files = files[CONTEXT_FILES:], files[:CONTEXT_FILES]
    indexed = bool(shutil.which("codegraph"))
    out = [f"# Code map · {sha} · {wt}",
           "Built once for every role from the code index: symbols and line numbers, no source. Read only the",
           f"lines you need (`codegraph node -f <file> --offset <line> --limit <n> -p {wt}`, or read_file with",
           "offset/limit); explore only what this map lacks, with `--max-files 3`. A file changed after this",
           f"build shows in `git diff {sha}`.", ""]
    for f in files:
        body = _codegraph(wt, "node", "-f", f, "--symbols-only") if indexed else ""
        body = "\n".join(l for l in body.splitlines() if not l.startswith("> Drop ")).strip()
        if not body:
            n = sum(1 for _ in open(wt / f, errors="ignore"))
            body = f"**{f}** — {n} lines (not in the code index; read the lines the trace names)"
        out += [body, ""]
    for s in symbols:
        body = _codegraph(wt, "callers", s, "-l", "10") if indexed else ""
        out += [f"## Callers of `{s}`", body or "(none found in the code index)", ""]
    if rest:
        out += [f"Not mapped (over {CONTEXT_FILES} files): " + ", ".join(rest), ""]
    path = run / "context.md"
    path.write_text("\n".join(out).rstrip() + "\n")
    return f"context: {path} · {len(files)} files, {len(symbols)} symbols · {sha}" + ("" if indexed else
                                                                                       " · no code index")


def _context_line(run_dir, worktree):
    path = Path(run_dir) / "context.md"
    if not path.is_file():
        return ""
    built = re.match(r"# Code map · (\S+)", path.read_text())
    sha, now = built and built[1], _git_out(worktree, "rev-parse", "--short", "HEAD")
    moved = f"; the tree moved since ({sha} → {now}): `git diff {sha}` shows what changed" if sha and now and \
        not now.startswith(sha) and not sha.startswith(now) else ""
    return (f"Code map: {path} is the run's shared map of the code (symbols, line numbers, callers). Read it before "
            f"any search and read only the lines you need; never re-explore a file it maps{moved}.")


def _full_without_signal(run_dir):
    """The full route's line when it names none of BIG_SIGNALS (ClimateRX #6086: "security-sensitive logging"
    sent a 3-file fix through five specialist sessions), else ""."""
    lines = re.findall(r'^Route: full · (.*)$', _execution_mode(run_dir), re.M)
    if len(lines) != 1:
        return ""  # none or several: _route already decides, and the plan check reports it
    first = re.match(r'\s*([a-z-]+)\s*:', lines[0])
    return "" if first and first[1] in (*BIG_SIGNALS, "kept") else f"`Route: full · {lines[0].strip()}`"


GRANT_ROLES = ("plan", "build", "review", "security", "qa")
NOT_GRANTED = ("{cmd}: {said!r} is not in now.md's Instructions. It records the user's own words: append them "
               "there word for word first (`- [ ] \"<their words>\"`), then record it. The run never grants "
               "itself anything (spec.md, Permission).")


def grant(run_dir, role, rounds, words):
    """Record what the user granted in their own words: <rounds> more <role> launches past its caps (spec.md,
    Permission), or `ci` (no rounds) when they waived hosted CI. You judge what their words mean; this checks only
    that the words are theirs (now.md, Instructions), so the run acts on the yes instead of asking again."""
    if role == "ci":
        rounds = 0
    elif role not in GRANT_ROLES:
        raise SystemExit(f"grant: role is one of {', '.join(GRANT_ROLES)}, or ci")
    elif not str(rounds).isdigit() or not 1 <= int(rounds) <= 10:
        raise SystemExit("grant: rounds is a number from 1 to 10")
    said = _fold(words).strip('"')
    if not _theirs(run_dir, said):
        raise SystemExit(NOT_GRANTED.format(cmd="grant", said=said))
    path = Path(run_dir) / "grants.json"
    items = _load(path) or []
    items.append({"role": role, "rounds": int(rounds), "words": said})
    path.write_text(json.dumps(items, indent=1) + "\n")
    if role == "ci":
        return f'hosted CI waived by the user: "{said[:160]}"'
    return f"granted {rounds} more {role} launch{'es' * (int(rounds) != 1)}: {_granted(run_dir)[role]} in all"


def _theirs(run_dir, said):
    """True when <said> is the user's own words in now.md's Instructions: a whole line, a span quoted in one (a
    coordinator writes `User answer, verbatim: "Ok go". …`), or 3+ words of one. A lone "ok" or "yes" picked out of
    some other instruction is not a yes to this."""
    said = " ".join(_fold(said).lower().split())
    for line in _told(run_dir):
        line = " ".join(_fold(line).translate(_QUOTES).lower().split())
        quoted = {" ".join(q.split()) for q in re.findall(r'"([^"]+)"', line)}
        if said and (said == line.strip('"') or said in quoted or (len(said.split()) >= 3 and said in line)):
            return True
    return False


def _granted(run_dir):
    """Extra launches per role the user granted past the caps (`grant`)."""
    out = dict.fromkeys(GRANT_ROLES, 0)
    try:
        for g in _load(Path(run_dir) / "grants.json") or []:
            if g.get("role") in out:
                out[g["role"]] += int(g.get("rounds") or 0)
    except (OSError, ValueError, TypeError):
        pass
    return out


def cap(run_dir, role, tree=None, gap=""):
    """Why step.sh must refuse a new <role> launch, or "" to allow it. The caps hold over the whole run, so a
    round of review per fix (28 delta reviews for 4 builds) cannot happen: past them the fix is made and proved
    in this chat. A first QA, review or security round is never refused (a required gate)."""
    runs = _launches(run_dir)
    count = {r: sum(role_ == r for *_, role_ in runs) for r in ("plan", "build", "review", "security", "qa")}
    unsized = _full_without_signal(run_dir)
    if unsized and not runs:  # the first specialist launch; a run already under way keeps its route
        return NOT_BIG.format(unsized)
    if not runs and re.search(r"^Route: full · ", _execution_mode(run_dir), re.M) and \
            not (Path(run_dir) / "context.md").is_file():  # decided full (`route`), not a run from before it
        return ("CONTEXT: build the run's shared code map before the first specialist starts, so no role explores "
                "the code again: `context <run dir> <worktree> <the trace's files and symbols>`.")
    extra = _granted(run_dir)  # the user's yes to a permission question lifts the caps it named

    # Required deltas are not retries of a full review, regardless of round count.
    if gap and (role not in ("review", "security") or not gap.strip() or not gap.isprintable() or len(gap) > 240):
        return "CAP: specify a short single-line coverage gap only for review or security."
    if role in ("review", "security"):
        tree = tree or _run_worktree(run_dir)
        head = tree and _git_out(tree, "rev-parse", "HEAD")
        if gap and not head:
            return "CAP: coverage gaps require a verifiable HEAD."
        receipts = list(_review_receipts(run_dir, tree, role))
        if any(status == "refused" for _, _, status in receipts):
            return "CAP: prior refusal; do not retry or reroute the refused work."
        if head:
            scope = _fold(gap).casefold()
            attempts = [status for revision, label, status in receipts
                        if (not revision or head.startswith(revision)) and label == scope]
            if attempts == ["unconfirmed"] and os.environ.get("CPIPE_REVIEW_DELTA"):
                return ""  # one explicit coverage correction, never a silent full-round fallback
            if attempts in (["timeout"], ["resume-preflight"]):
                return ""  # one recovery of this role, revision and scope, even at the cap
            if attempts and (gap or attempts[-1] != "done" or count[role] < ROUND_CAPS[role] + extra[role]):
                return "CAP: coverage already attempted here; reconcile the existing result, do not repeat."
            if gap or (not attempts and unreviewed(run_dir, tree, role)):
                return ""
    if role in ("review", "security") and count[role] >= ROUND_CAPS[role] + extra[role]:
        return (f"CAP: {role} has run {count[role]} times, its cap for the whole run is {ROUND_CAPS[role]}"
                f"{f' plus {extra[role]} the user granted' if extra[role] else ''}. "
                "No further full " + role + " session. Fix the findings left in this chat and prove each with its "
                "focused check; a code edit then gets a delta review of exactly its diff, which step.sh allows "
                "(steps/review.md, Every change is reviewed). Do not relaunch it under another round number or profile. For uncovered checks on this HEAD, "
                "set CPIPE_REVIEW_GAP to the specific missing coverage and launch automatically. Never ask for "
                "another review round.")
    if role == "plan" and count["plan"] > REPLANS + extra["plan"]:
        return (f"CAP: {count['plan']} plans already. A further re-plan keeps the loop going: change the strategy "
                "and carry it out in this chat (recovery.md, Looping).")
    first = role in ("qa", "review", "security") and count[role] == 0
    if len(runs) >= SPEED_LAUNCHES * 2 + sum(extra.values()) and not first and role in ("plan", "build", "qa"):
        return (f"CAP: {len(runs)} role launches, twice the speed budget of {SPEED_LAUNCHES}. No further {role} "
                "session: finish the smallest change the user's words need in this chat, run its checks, and "
                "report (recovery.md, Speed budget). A goal that needs more than that is a permission question "
                "with your advice (spec.md, Permission), never a silent stop.")
    return ""


PLAN_SECTIONS = ("Goal", "Kind", "Base", "Scope", "Non-goals", "Flow map", "Behavior change", "Approach",
                 "Runtime needs", "Writers", "Enforcement", "Known gaps", "Acceptance", "Must not change", "Risks",
                 "Tests", "Checks", "Steps", "Assumptions", "Deliverable")  # steps/plan.md, 5. Plan
PLAN_MAX = 14_000
COORDINATION = re.compile(r"\b(transactions?|withTransaction|startSession|locks?|mutex|lease|queue)\b", re.I)


def _plan_sections(text):
    """{section name: its text} for each steps/plan.md section, written as a heading or a bold lead."""
    names = "|".join(re.escape(n) for n in PLAN_SECTIONS)
    starts = [(m.start(), m.end(), m[1].lower()) for m in re.finditer(
        rf"^(?:#{{1,4}}[ \t]*|[ \t]*[-*]?[ \t]*\*\*)({names})\b:?(?:\*\*)?:?", text, re.M | re.I)]
    found = {}
    for i, (_, end, name) in enumerate(starts):
        stop = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        found.setdefault(name, text[end:stop].strip())
    return found


def _ids(text, letter):
    ids = set()
    for a, b in re.findall(rf"\b{letter}(\d+)\s*[–-]\s*{letter}?(\d+)\b", text):
        ids.update(range(int(a), int(b) + 1))
    ids.update(int(n) for n in re.findall(rf"\b{letter}(\d+)\b", text))
    return ids


def plan_check(run_dir, worktree=None):
    """The plan's structure against steps/plan.md: missing sections, coordination with no confirmed runtime need,
    steps without Verify, acceptance rules no step covers, Scope paths that do not exist, size. Facts, not the
    plan's quality: the plan gate and the plan review judge that."""
    path = Path(run_dir) / "plan.md"
    if not path.is_file():
        return f"FIX: no plan.md in {run_dir}"
    text = path.read_text(errors="replace")
    sections = _plan_sections(text)
    fixes = []
    missing = [n for n in PLAN_SECTIONS if not sections.get(n.lower())]
    if missing:
        fixes.append("missing or empty: " + ", ".join(missing) + " (write `none` when it does not apply)")
    enforce, needs = sections.get("enforcement", ""), sections.get("runtime needs", "")
    if (used := COORDINATION.search(enforce)) and (not needs or re.match(r"none\b", needs, re.I)):
        fixes.append(f"Enforcement relies on {used[0]} but Runtime needs confirms nothing: cite where the "
                     "project's setups provide it, or enforce on a single record instead")
    steps = sections.get("steps", "")
    for name, block in re.findall(r"^[ \t]*(S\d+)\b(.*?)(?=^[ \t]*S\d+\b|\Z)", steps, re.M | re.S):
        if "Verify:" not in block:
            fixes.append(f"{name} has no Verify")
    covered = set()
    for line in re.findall(r"Covers:(.*)", steps):
        covered |= _ids(line, "A")
    rules = {int(n) for n in re.findall(r"^[ \t>*-]*`?A(\d+)\b", sections.get("acceptance", ""), re.M)}
    fixes += [f"A{n} is in no step's Covers" for n in sorted(rules - covered)]
    if worktree:
        scope = sections.get("scope", "")
        for m in re.finditer(r"[\w@.-]+(?:/[\w@.-]+)+\.\w+", scope):
            if not re.match(r"\s*\(new\)", scope[m.end():]) and not (Path(worktree) / m[0]).exists():
                fixes.append(f"Scope path not found and not marked (new): {m[0]}")
    if len(text) > PLAN_MAX:
        fixes.append(f"plan.md is {len(text):,} characters, over {PLAN_MAX:,}")
    return "FIX: " + "; ".join(fixes) if fixes else "PASS: plan structure"


QUICK = 300  # a lane that ended this soon after it started is resumed only this long after its end
STARTING = 900  # a lane started this recently that has registered no session yet is still starting
STALL_AT = 1  # runs a stopped lane gets with no new evidence or input before it goes to the user
STALE = 1800  # a lane session silent this long is gone: Hermes stopped without ending it


_OPEN_STORES: 'ContextVar[Callable[[], Iterator[sqlite3.Connection]] | None]' = ContextVar('cpipe_session_stores', default=None)


@contextmanager
def _session_stores():
    """Open stores on demand, reusing handles but never owner state within a scheduling pass."""
    active = _OPEN_STORES.get()
    if active is not None:
        yield active()
        return
    root = hermes_root()
    paths = [root / 'state.db', *sorted(root.glob('profiles/*/state.db'))]
    opened = {}
    with ExitStack() as stack:
        def stores():
            for path in paths:
                if path not in opened:
                    if not path.is_file():
                        continue
                    try:
                        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
                    except sqlite3.Error:
                        continue
                    stack.callback(db.close)
                    opened[path] = db
                yield opened[path]

        token = _OPEN_STORES.set(stores)
        try:
            yield stores()
        finally:
            _OPEN_STORES.reset(token)


def _session(sid):
    """A session as Hermes recorded it, followed through its compactions, from whichever profile's store has it:
    {id, started, ended, running, chat} (chat: the user's own chat, not a sub-agent), or None."""
    if not sid:
        return None
    cols = "id, started_at, ended_at, end_reason, last_activity_at, model_config"
    with _session_stores() as stores:
        for db in stores:
            try:
                row, seen = db.execute(f"SELECT {cols} FROM sessions WHERE id = ?", (sid,)).fetchone(), set()
                while row and row[2] and row[3] == "compression" and row[0] not in seen:
                    seen.add(row[0])
                    row = db.execute(f"SELECT {cols} FROM sessions WHERE parent_session_id = ? "
                                     "ORDER BY started_at DESC LIMIT 1", (row[0],)).fetchone() or row
            except sqlite3.Error:
                continue
            if not row:
                continue
            try:
                sub = bool(json.loads(row[5] or "{}").get("_delegate_from"))
            except (ValueError, AttributeError):
                sub = False
            heard = row[4] or row[1] or 0
            return {"id": row[0], "started": row[1] or 0, "ended": row[2], "chat": not sub,
                    "running": row[2] is None and time.time() - heard < STALE}
    return None


def _read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _policy_id():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _inactive_run(run):
    if (run / 'hold.json').exists() or run.is_symlink():
        return False
    for path in (hermes_root() / 'cpipe' / 'active').glob('*.json'):
        record = _load(path)
        if not isinstance(record, dict) or (record.get('run_dir') and Path(record['run_dir']).resolve() == run.resolve()):
            return False
    return True


def _retirement_path(run):
    key = hashlib.sha256(os.fsencode(run.resolve())).hexdigest()
    return hermes_root() / 'cpipe' / 'retired' / (key + '.json')


def _retirement_stamp(run):
    spec = (run / 'spec.md').stat()
    digest = _run_digest(run)
    if not digest:
        return None
    return {'run': str(run.resolve()), 'spec': [spec.st_dev, spec.st_ino, spec.st_ctime_ns], 'digest': digest}


def retire(run):
    """Release this exact classic snapshot without moving the run or changing dispatch evidence."""
    if not sys.stdin.isatty() or any(os.environ.get(k) for k in ('HERMES_SESSION_ID', 'CPIPE_STEP', 'CPIPE_RUN')):
        raise SystemExit('retire requires the user in an interactive terminal outside the agent')
    if run.is_symlink() or run.name != 'cpipe' or not (run / 'spec.md').is_file():
        raise SystemExit('expected the classic cpipe directory containing spec.md')
    run = run.resolve()
    if not _inactive_run(run):
        raise SystemExit('active or held run: finish or resolve its registration before retirement')
    stamp = _retirement_stamp(run)
    if not stamp:
        raise SystemExit('cannot verify run evidence')
    if input(f'Release the ship guard for {run} without deleting evidence? Type the full run path: ') != str(run):
        raise SystemExit('retirement cancelled')
    if not _inactive_run(run) or stamp != _retirement_stamp(run):
        raise SystemExit('run changed during confirmation; retirement cancelled')
    receipt = _retirement_path(run)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(receipt, {'stamp': stamp, 'at': time.time()})
    return f'Retired {run}; evidence preserved, receipt: {receipt}'


def ship_released(run, ids):
    """Only a verified close releases a different chat. Never infer completion from age."""
    try:
        if not _inactive_run(run):
            return False
        retired = _load(_retirement_path(run))
        if isinstance(retired, dict) and retired.get('stamp') and retired['stamp'] == _retirement_stamp(run):
            return True
        owners = set((run / 'chats').read_text().split())
        if not ids or not owners or ids & owners:
            return False
        saved = _load(run / 'closed-report.json')
        if not isinstance(saved, dict) or not re.fullmatch('[a-f0-9]{64}', saved.get('policy', '')):
            return False
        stamp = saved['stamp']
        return bool(re.fullmatch('[a-f0-9]{40,64}', stamp['head']) and stamp['digest']
                    and (run / 'report.md').read_text().startswith('✅ Done')
                    and stamp['digest'] == _run_digest(run))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def _delivery_stamp(run):
    """Receipt for dispatch only. Bind the final report, checklist and evidence to the commit."""
    tree = _run_worktree(run)
    head = tree and _git_out(tree, 'rev-parse', 'HEAD')
    if not head or subprocess.run(['git', '-C', str(tree), 'diff', '--quiet', 'HEAD', '--']).returncode:
        return None
    digest = _run_digest(run)
    return {'head': head, 'digest': digest} if digest else None


def _run_digest(run):
    # Bind the run's evidence independently of later commits in its worktree.
    digest = hashlib.sha256()
    for path in sorted(run.rglob('*')):
        if path.is_symlink():
            return None
        if path == run / 'closed-report.json' or not path.is_file():
            continue
        digest.update(str(path.relative_to(run)).encode() + b'\0')
        with path.open('rb') as stream:
            content = hashlib.sha256()
            for block in iter(lambda: stream.read(65536), b''):
                content.update(block)
            digest.update(content.digest())
    return digest.hexdigest()


def _closed_delivery(lane, run, text):
    """Historical dispatch only. Never confer ready/merge permission from a past close."""
    if not text.startswith('✅ Done') or not run.is_absolute():
        return False
    tree = _run_worktree(run)
    head = tree and _git_out(tree, 'rev-parse', 'HEAD')
    if not head or head not in text or not (run / 'track.json').is_file() or subprocess.run(
            ['git', '-C', str(tree), 'diff', '--quiet', 'HEAD', '--']).returncode:
        return False
    # Older workers recorded the absolute close receipt in Hermes, not in the run.
    expected = f'PASS: post {run / "report.md"} word for word as the final reply; the run is closed for this chat'
    db = hermes_root() / 'state.db'
    if not db.is_file():
        return False
    paths = [run / 'report.md', run / 'track.json', lane / 'brief.md', lane / 'inbox.md']
    paths += [p for p in run.rglob('*') if p.is_file()]
    if any(p.is_symlink() for p in paths):
        return False
    latest = max(p.stat().st_mtime for p in paths if p.exists())
    conn = sqlite3.connect(f'{db.as_uri()}?mode=ro', uri=True, timeout=1)
    try:
        for worker in _read(run / 'chats').split():
            rows = conn.execute("SELECT content FROM messages WHERE session_id=? AND role='tool' "
                                "AND tool_name='terminal' AND timestamp>=? AND instr(content,?)>0",
                                (worker, latest, expected))
            for (raw,) in rows:
                result = json.loads(raw)
                if isinstance(result, dict) and result.get('exit_code') == 0 and result.get('output') == expected:
                    return True
    finally:
        conn.close()
    return False


def _lane_report(lane, sid):
    """A report is final only if it covers the current instructions and passes the lane's own gate."""
    if not (run := _read(lane / "run")):
        return ""
    path, inbox = Path(run) / "report.md", lane / "inbox.md"
    try:
        text = _read(path)
        if not text or (_read(inbox) and inbox.stat().st_mtime_ns > path.stat().st_mtime_ns):
            return ""
        verdict = check_report(run, sid=sid, close=False)
        if verdict.startswith("PASS:"):
            return text
        receipt = path.parent / 'closed-report.json'
        if receipt.exists() and verdict.startswith('FIX: not ready to report, the loop has work: FIX:'):
            saved = _load(receipt)
            if not isinstance(saved, dict) or not saved.get('policy') or saved['policy'] == _policy_id():
                return ''
            stamp = _delivery_stamp(path.parent)
            return text if stamp and stamp == saved.get('stamp') else ''
        if verdict.startswith('FIX: not ready to report, the loop has work: FIX: parity:') and ' | ' not in verdict.splitlines()[0]:
            return text if _closed_delivery(lane, Path(run), text) else ''
        return ''
    except (OSError, SystemExit, KeyError, ValueError, sqlite3.Error):
        return ""


def _now_step(lane):
    """The first line of the `## Step` section of the lane's now.md (the run dir is in <lane>/run)."""
    try:
        text = (Path((lane / "run").read_text().strip()) / "now.md").read_text()
    except OSError:
        return "setting up"
    found = re.search(r"(?m)^## Step\w*\n+(.+)", text)
    if not found:
        found = re.search(r"(?m)^Step: (.+)", text)
    return found.group(1).strip() if found else "running"


def _lane_rounds(lane):
    """` · plans <n>, builds <n>`, with the LOOPING line when the lane's run is looping (rounds), or nothing."""
    try:
        line = rounds((lane / "run").read_text().strip())
    except OSError:
        return ""
    found = re.search(r" Plans (\d+), builds (\d+) in all\.", line)
    loop = " · ⚠️ looping: change the strategy (recovery.md, Looping)" if "LOOPING" in line else ""
    if "OVER BUDGET" in line:
        loop += " · ⚠️ over budget: finish in the lane chat (recovery.md, Speed budget)"
    return f" · plans {found[1]}, builds {found[2]}{loop}" if found else ""


def _changed_since(path, since):
    try:
        return path.stat().st_mtime > since
    except OSError:
        return False


def _lane_evidence(lane):
    """Evidence of work: a commit, an edited file, a checklist
    change, a check result, a role step's log, a plan, spec or report. A checkpoint (now.md) alone is not progress."""
    files = [lane / name for name in ("report.md", "spec.md", "waits-on")]
    run = Path(_read(lane / "run")) if _read(lane / "run") else None
    if run:
        files += [run / name for name in ("track.json", "report.md", "plan.md", "spec.md")]
        for folder in ("results", "logs"):
            files += list((run / folder).glob("*")) if (run / folder).is_dir() else []
        gitdir = run.parent
        files += [gitdir / "logs" / "HEAD"]
        tree = Path(_read(gitdir / "gitdir")).parent if _read(gitdir / "gitdir") else None
        if tree and tree.is_dir():
            try:
                out = subprocess.run(["git", "--no-optional-locks", "-C", str(tree), "status", "--porcelain", "-z"],
                                     capture_output=True, text=True, timeout=5, check=True).stdout
            except (OSError, subprocess.SubprocessError):
                return None  # cannot tell: never stall a lane on a guess
            files += [tree / entry[3:] for entry in out.split("\0") if len(entry) > 3]
    return files


def _recovery_key(lane, blocker):
    """A new attempt or touched log isn't a changed decision. Keep only the digest."""
    target = _read(lane / 'run')
    if not target:
        return ''
    run = Path(target)
    tree = _run_worktree(run)
    data = [target, blocker, *(_read(lane / f) for f in ('inbox.md', 'brief.md', 'waits-on', 'writes'))]
    if tree:
        try:
            data.append(_head(tree))
            status = subprocess.check_output(['git', '-C', str(tree), 'status', '--porcelain', '-z',
                                              '--no-renames'], timeout=5, text=True)
            data.append(status)
            for entry in status.split('\0'):
                if entry and (path := tree / entry[3:]).is_file():
                    data.append(path.stat().st_mtime_ns)
        except (OSError, subprocess.SubprocessError):
            return ''
    try:
        items = json.loads(_read(run / 'track.json') or '[]')
        data.append([{k: v for k, v in item.items() if k != 'evidence_at'} for item in items])
        data.extend(_read(run / f) for f in ('plan.md', 'spec.md', 'route-base', 'parity.json', 'report.md'))
        for path in sorted((run / 'results').glob('*.json')):
            result = _load(path)
            if isinstance(result, dict) and result.get('kind') in ('static', 'tests'):
                result = {k: result.get(k) for k in ('passed', 'failed', 'errors', 'skipped', 'exit_code', 'incomplete')}
            data.append((path.name, result))
        for role in ('review', 'security'):
            data.append(sorted(set(_review_receipts(run, tree, role)), key=repr))
    except (OSError, ValueError, AttributeError, TypeError):
        return ''
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _progressed(lane, since):
    files = _lane_evidence(lane)
    return files is None or any(_changed_since(f, since) for f in files)


BLOCKER = re.compile(r"❓|\bmay i\b|\bblocked\b|\bwaiting\b|\bpaused\b|\bdecision\b|\bneeds?\b|\bremains? "
                     r"(?:open|incomplete|unverified)\b", re.I)


def _last_reply(sid):
    """The first line of a lane session's last reply that names what it stopped on, else its first line."""
    root = hermes_root()
    for path in [root / "state.db", *sorted(root.glob("profiles/*/state.db"))]:
        if not (sid and path.is_file()):
            continue
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
            try:
                row = db.execute("SELECT content FROM messages WHERE session_id = ? AND role = 'assistant' AND "
                                 "coalesce(content, '') != '' ORDER BY timestamp DESC, id DESC LIMIT 1",
                                 (sid,)).fetchone()
            finally:
                db.close()
        except sqlite3.Error:
            continue
        if row:
            lines = [re.sub(r"[*_`]|^[-•\s]+", "", line).strip() for line in row[0].splitlines()]
            lines = [line for line in lines if line]
            pick = next((line for line in lines if BLOCKER.search(line)), lines[0] if lines else "")
            return pick[:240]
    return ""


def _lane_session(lane, since, live_only=False):
    """Prefer the newest running delegate matching the lane goal since `since`. Without a registered owner,
    fall back to the newest ended delegate unless live_only is set."""
    # A dispatcher may name the lane directory instead of its brief. Match whole paths only.
    goal = re.compile(r"(?:^|[\s/`'\"])" + re.escape(lane) +
                      r"(?:/brief\.md|/)?(?=[\s`'\",;:)]|\.(?:\s|$)|$)")
    matches = []
    with _session_stores() as stores:
        for db in stores:
            try:
                db.create_function("lane_goal", 1, lambda text: int(bool(goal.search(str(text)))))
                matches.extend(db.execute(
                    "SELECT s.id, s.started_at FROM sessions s WHERE s.started_at >= ? AND EXISTS (SELECT 1 FROM "
                    "messages m WHERE m.session_id = s.id AND m.role = 'user' AND instr(m.content, ?) "
                    "AND lane_goal(m.content))", (since, lane)))
            except sqlite3.Error:
                continue
    ended = None
    for sid, _ in sorted(matches, key=lambda row: row[1], reverse=True):
        owner = _session(sid)
        if not owner or owner["chat"]:
            continue
        if owner["running"]:
            return owner
        if not live_only and ended is None and owner["ended"] is not None:
            ended = owner
    return ended


def _lane_verdict(lane, sid):
    """Reuse the gate for both user decisions and material blocker changes."""
    try:
        verdict = gate((lane / "run").read_text().strip(), sid)
    except (OSError, SystemExit, KeyError, ValueError):
        return ""
    return verdict


def _delegation_key(name):
    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    indent = None
    for line in _read(home / "config.yaml").splitlines():
        text = line.split("#", 1)[0].rstrip()
        if not text:
            continue
        if indent is None:
            if text == "delegation:":
                indent = 0
            continue
        depth = len(text) - len(text.lstrip())
        if not depth:
            break
        indent = indent or depth
        key, _, value = text.strip().partition(":")
        if depth == indent and key == name:
            return value.strip().strip("'\"")
    return ""


def delegation_note():
    """A warning for the dispatcher when its lanes would not run on its own model: Hermes' default delegation with
    `delegation.model` set runs every sub-agent on that model (parallel.md, Start)."""
    key = _delegation_key
    if key("backend") not in ("", "default") or not key("model"):
        return ""
    return (f"⚠️ Lanes run on the sub-agent model {key('model')} (delegation.model in config.yaml), not on this "
            "chat's model: for this chat's model, switch to Advanced Delegation's profile routes "
            "(`hermes delegation config`).")


class ScopeError(ValueError):
    pass


def _selected(batch, titles):
    path = batch / 'selected-lanes.json'
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError
        names = json.loads(path.read_text())
        if (isinstance(names, list) and names and
                all(isinstance(n, str) and n.isdecimal() and batch / n in titles and
                    not (batch / n).is_symlink() for n in names) and len(set(names)) == len(names)):
            return set(names)
    except (ValueError, OSError):
        pass
    raise ScopeError('invalid selected-lanes.json; reconcile the approved lane IDs before dispatch')


def _batch_gate(batch):
    """gate() of a --parallel batch (parallel.md): lanes to start are FIX, running lanes WAIT, all reported PASS."""
    try:
        out = lanes(batch, record=False).splitlines()
    except ScopeError as error:
        return f'ASK: {error}'
    act = [line for line in out if re.match(r"(START|RESUME) \d+$", line)]
    asks = []
    for line in out:
        if line.startswith('ASK lane '):
            label, sep, rest = line[4:].partition(': ')
            asks.extend(label + sep + item for item in rest.split(' | '))
    if act:  # Put work before long questions so the watcher's bounded notice keeps it visible.
        blockers = " · ASK: " + " | ".join(asks) if asks else ""
        return "FIX: " + ", ".join(act) + " (parallel.md, A lane's result)" + blockers
    if asks and any(re.match(r'^\d+ .* · (running|starting)\b', line) for line in out):
        return 'WAIT: lanes active; preserve blockers: ' + ' | '.join(asks)
    if asks:
        return "ASK: " + " | ".join(asks) + " (parallel.md, Stalled)"
    if out[-1] == "DONE":
        return "PASS"
    live = [line for line in out if re.match(r"\d+ ", line) and " · reported" not in line]
    if len(live) > 3:
        return f"WAIT: lanes {len(live)} outstanding, {sum(line.endswith(' · queued') for line in live)} queued"
    return "WAIT: lanes " + ", ".join(live)


def _ended_continuation(lane, started):
    # Continuing a delegate updates ended_at in place, without a new start or goal.
    try:
        sid, end, reservation = _read(lane / "resume-from").split()
        if float(reservation) != started or not float(end) < started or sid != _read(lane / "last-session"):
            return None
    except ValueError:
        return None
    owner = _session(sid)
    if owner and not owner["chat"] and (owner["running"] or (
            owner["id"] == sid and (owner["ended"] or 0) > started)):
        return owner
    return None


def _record_markers(changes, registrations, selective):
    """Journal selective writes, including failures raised after replacement."""
    import stat
    undo = {}
    try:
        for path, value in changes.items():
            if path.name == "session" and _read(path) != registrations[path.parent]:
                raise OSError(f"registration changed during dispatch: {path}")
            if selective:
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    undo[path] = None
                else:
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise OSError(f"expected a private regular marker: {path}")
                    undo[path] = (info, path.read_bytes())
            if value is None:
                path.unlink(missing_ok=True)
            else:
                _write_atomic(path, value.encode())
    except OSError as error:
        failures = []
        for path, saved in reversed(undo.items()):
            try:
                if saved is None:
                    path.unlink(missing_ok=True)
                else:
                    info, data = saved
                    _write_atomic(path, data)
                    path.chmod(stat.S_IMODE(info.st_mode))
                    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
            except OSError as failure:
                failures.append(f"{path}: {failure}")
        if failures:
            raise OSError(f"{error}; rollback failed: {'; '.join(failures)}") from error
        raise


def progress_file(path, run):
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        return False
    if run and path.parent == run / 'logs':
        return False
    try:
        if run and path == run / 'track.json':
            items = _items(run)
            return isinstance(items, list) and any(
                isinstance(i, dict) and i.get('status') in ('implemented', 'done') and i.get('evidence')
                for i in items)
        if run and path.parent == run / 'results':
            if path.suffix != '.json':
                return False
            result = _load(path)
            if path.name == 'ci.json':
                checks = result['checks']
                return bool(checks) and all(_ci_bucket(check) not in (*CI_RUNNING, '')
                                            for check in checks)
            return isinstance(result, dict) and bool(result)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return True


def _taken_evidence(lane, run, now):
    """Only dated work receipts, never heartbeat, checkpoint, draft report or arbitrary files."""
    empty = (0, '', '')
    for root in (lane.parent, lane, run):
        if root and (root.is_symlink() or (root / 'hold.json').exists() or (root / 'hold.json').is_symlink()):
            return None  # held: no review wake
    if not run:
        return empty
    results, logs = run / 'results', run / 'logs'
    files = [run / 'track.json']
    if not results.is_symlink():
        files.extend(p for p in results.glob('*.json') if re.fullmatch(r'[\w.-]+', p.name))
    if logs.is_symlink():
        return None
    try:
        launches = _launch_files(run)
        for role in ('review', 'security'):
            rounds = [n for _, _, kind, n in launches if kind == role]
            if not rounds:
                continue
            for n, (_, _, status) in zip(rounds, _review_receipts(run, None, role), strict=True):
                if status == 'refused':
                    return None
                if status == 'done':
                    files.append(logs / f'{role}-{n}.txt')
    except (OSError, ValueError):
        return None  # launch list changed or unreadable; recheck next preview
    latest = empty
    for path in files:
        try:
            if path.is_symlink() or not path.is_file():
                continue
            if path.parent == logs:
                stamp = path.stat().st_mtime
                data = path.read_text()
            elif path == _track_path(run):
                # A checklist rewrite says nothing about the age of individual receipts.
                data = [(i['evidence_at'], i.get('id'), i['evidence']) for i in _items(run)
                        if isinstance(i, dict) and i.get('status') in ('implemented', 'done')
                        and isinstance(i.get('evidence'), str) and i['evidence'].strip()
                        and type(i.get('evidence_at')) in (int, float) and 0 < i['evidence_at'] <= now]
                if not data:
                    continue
                stamp = max(row[0] for row in data)
            elif path.name == 'ci.json':
                stamp = path.stat().st_mtime
                data = _load(path)
                terminal = ('success', 'pass', 'skipped', 'skipping', 'neutral', 'failure', 'fail',
                            'cancelled', 'cancel', 'timed_out', 'action_required', 'error')
                if not data['checks'] or not all(_ci_bucket(c) in terminal for c in data['checks']):
                    continue
            else:
                data = _result_record(path)
                # A copied result is no newer than its recorded runner attempt.
                stamp = data['attempt'] / 1e9
            if 0 < stamp <= now:
                digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
                latest = max(latest, (stamp, str(path.relative_to(run)), digest))
        except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError):
            continue
    return latest


def batch_history(completed):
    """Local hints from checked reports; never turn missing counters into zeros."""
    from datetime import datetime
    from statistics import median
    samples, seen = {}, set()
    for lane in completed:
        route = _read(lane / 'route')
        run = _read(lane / 'run')
        if route not in ('full', 'lightweight') or not run or run in seen:
            continue
        seen.add(run)
        text = _report_usage(run) or ''
        window = re.match(r'Usage since capture: (\S+) to (\S+) ', text)
        totals = re.search(r'(?m)^\| \*\*Total\*\* \| \| \| \| (\d+) \| \d+ \| \d+ \| (\d+) \| (\d+) \|$', text)
        if not window or not totals or '\nCoverage: measured deltas' not in text:
            continue
        try:
            start, end = (datetime.strptime(t, '%Y-%m-%dT%H:%M:%SZ') for t in window.groups())
            fresh, output, calls = map(int, totals.groups())
        except ValueError:
            continue
        if end > start:
            samples.setdefault(route, []).append(((end-start).total_seconds()/60, fresh+output, calls))
    lines = []
    for route, rows in samples.items():
        if len(rows) >= 3:
            mins, tokens, calls = map(median, zip(*rows))
            lines.append(f'HISTORY route={route} n={len(rows)} median={mins:g}m uncached+output={tokens} calls={calls}')
    return lines


def spread_writes(batch, todo, active, rows):
    """Keep the first ranked writer; offer independent alternatives before overlapping work."""
    owners, independent, shared = {}, [], []
    for name in active + [action.split()[1] for action in todo]:
        repo = _read(batch / name / 'repo-key')
        for line in _read(batch / name / 'writes').splitlines():
            path = Path(line.strip())
            if path.parts and not path.is_absolute() and '..' not in path.parts:
                owners.setdefault((repo, path), set()).add(name)
    conflicts = {}
    for group in owners.values():
        if len(group) > 1:
            key = tuple(sorted(group))
            conflicts[key] = conflicts.get(key, 0) + 1
    if not conflicts:
        return todo
    for group, count in conflicts.items():
        rows.append(f'OVERLAP lanes={",".join(group)} files={count}')
    selected = set(active)
    for action in todo:
        name = action.split()[1]
        if any(name in group and selected.intersection(group) for group in conflicts):
            shared.append(action)
        else:
            independent.append(action)
            selected.add(name)
    # A cooling retry must never displace ready work.
    return sorted(independent + shared, key=lambda action: ' after ' in action)


def delivery_rank(lane):
    """A scheduling hint only. Only the report gate establishes delivery."""
    run = _read(lane / 'run')
    if not run:
        return 2
    run = Path(run)
    try:
        results = run / 'results'
        if (progress_file(run / 'track.json', run) or progress_file(results / 'ci.json', run)
                or any(progress_file(p, run) for p in results.glob('*.head.json'))):
            return 0
    except OSError:
        pass
    return 1


def lanes(batch, at_once=None, report_of=None, record=True, compact=False, render_context=None, dispatch=None, taken=None):
    """Each lane of a --parallel batch with its state, then what to do: START, RESUME, WAIT or DONE. A START or
    RESUME it prints is recorded as started: the dispatcher runs it in the same reply (parallel.md, Start).
    record=False only reads (the batch's gate). dispatch acknowledges only the named lanes."""
    batch = Path(batch)
    args = (batch, at_once, report_of, record, compact, render_context, dispatch, taken)
    if not record:
        return _lanes(*args)
    pin = _load(batch / "inherit.json")
    if pin and _delegation_key("backend") in ("", "default"):
        for key in ("model", "provider"):
            override = _delegation_key(key)
            if override not in ("", "null", "~", "auto", pin[key]):
                raise SystemExit(f"delegation.{key} conflicts with inherited orchestrator; no lanes dispatched")
    with _batch_lock(batch):
        return _lanes(*args)


@contextmanager
def _batch_lock(batch):
    # Serialize registration with the eligibility scan and marker transaction.
    import fcntl
    fd = os.open(batch, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _memory_pressure():
    """Sample at admission, not at setup. Never evict a worker or persist the temporary cap."""
    try:
        if sys.platform == 'darwin':
            level = subprocess.check_output(['/usr/sbin/sysctl', '-n', 'kern.memorystatus_vm_pressure_level'],
                                            text=True, timeout=1, stderr=subprocess.DEVNULL)
            return int(level) >= 2
        available = re.search(r'^MemAvailable:\s+(\d+) kB', _read(Path('/proc/meminfo')), re.M)
        floor = os.environ.get('CPIPE_HEAVY_MIN_AVAILABLE_MB', '3584')
        if available and int(available[1]) < 1024 * (int(floor) if floor.isdecimal() else 3584):
            return True
        pressure = re.search(r'^some avg10=([\d.]+)', _read(Path('/proc/pressure/memory')))
        return bool(pressure and float(pressure[1]) >= 5)
    except (ValueError, OSError, subprocess.SubprocessError):
        return False  # unknown: retain the configured limit and the heavy-check admission rules


def _lane_question(lane, blocker='', since=None, *, step=None):
    question = blocker[5:] if blocker.startswith('ASK: ') else ''
    if not question and re.fullmatch(r'blocked on .+ decision', current := step or _now_step(lane), re.I):
        if step:  # Live owner: only surface an explicit checkpoint, never a half-written checklist.
            target = _read(lane / 'run')
            if not target or (lane.parent / 'hold.json').exists() or (Path(target) / 'hold.json').exists():
                return ''
            try:
                since = (Path(target) / 'now.md').stat().st_mtime
            except OSError:
                return ''
        question = current
    if not question:
        return ''
    inbox = lane / 'inbox.md'
    text = _read(inbox)
    if text and inbox.stat().st_mtime > since:
        previous = _read(lane / 'inbox-digest')
        if previous != hashlib.sha256(text.encode()).hexdigest():
            return ''  # new input permits reconciliation, not approval
    return question


@_session_stores()
def _lanes(batch, at_once, report_of, record, compact, render_context, dispatch, taken):
    rows, todo, running, queued, now, needed, stalled = [], [], 0, [], time.time(), set(), []
    capacity = batch / "at-once"
    requested_limit = at_once
    if at_once is None:
        try:
            saved = _read(capacity)
            at_once = int(saved) if saved.isdecimal() else 0
        except ValueError:
            at_once = 0
        at_once = at_once or 8
    elif at_once < 1:
        raise ValueError("expected positive concurrency")
    limit = _delegation_key("max_concurrent_children")
    at_once = min(at_once, max(1, int(limit)) if limit.isdecimal() else 10)
    pending_stalls, previous_sessions, counts, workers = {}, {}, {}, {}
    issues = {}  # issue number -> lane, from each brief's first line ("# 74 Feat: ...")
    titles, labels = {}, {}
    for lane in sorted(batch.iterdir(), key=lambda p: (len(p.name), p.name)):
        if not (lane / "brief.md").is_file():
            continue
        with (lane / "brief.md").open() as brief:
            titles[lane] = brief.readline().lstrip("# ").strip()
        if m := re.match(r"(?:(?:issue|pr)\s+)?(?:https?://github\.com/[^/\s]+/[^/\s]+/issues/|#?)"
                         r"(\d+)\b", titles[lane], re.I):
            issues.setdefault(m[1], lane.name)
            labels[lane] = m[1]
    selected = _selected(batch, titles)
    requested_report = ""
    registrations, recovered = {}, {}
    active, completed = [], []
    for lane, issue in titles.items():
        parked = selected is not None and lane.name not in selected
        label = labels.get(lane, issue.split(" ", 1)[0])
        sid = registrations[lane] = _read(lane / "session")
        started = float(_read(lane / "started") or 0) or None
        if started is None:  # started by hand, outside `lanes`: its session or run file says when
            marks = [f.stat().st_mtime for f in (lane / "session", lane / "run") if f.exists()]
            started = min(marks) if marks else None
        s = _session(sid) if sid else None
        # A continued child keeps its original start time. Recover its registered owner
        # before searching newer goals; never resurrect a finished session from history.
        # An unreadable registration could be a user chat. History or a goal
        # match cannot authorize a handback or overwrite that marker.
        unknown_owner = bool(sid and not s and (target := _read(lane / 'run'))
                             and sid in _read(Path(target) / 'chats').split())
        if not unknown_owner and not (s and (s["running"] or s["chat"])):
            run = _read(lane / "run")
            for previous in reversed(_read(Path(run) / "chats").split() if run else []):
                owner = _session(previous)
                if owner and owner["running"] and not owner["chat"]:
                    sid, s = owner["id"], owner
                    break
            else:
                # A worker can precede its marker, but an unmarked lane may reuse
                # a previous brief's path. Never look back before the current brief in that case.
                since = started - 60 if started is not None else (lane / "brief.md").stat().st_mtime
                candidate = _lane_session(f"{batch.name}/{lane.name}", max(since, s["started"]) if s else since,
                                          live_only=bool(sid) or started is None)
                # The goal lookback can recover live owners, but its ended fallback must
                # belong to this attempt. Keep subsecond precision for fast retries.
                if candidate and not candidate["running"]:
                    last = _read(lane / "last-session")
                    if candidate["id"] == last or candidate["started"] < started:
                        candidate = None
                if not candidate and not sid and started:
                    candidate = _ended_continuation(lane, started)
                if candidate:
                    sid, s = candidate["id"], candidate
            if not parked and sid and record and dispatch is None and sid != registrations[lane]:
                if lane.is_symlink():
                    raise OSError(f"cannot register through a lane symlink: {lane}")
                recovered[lane / "session"] = sid + "\n"
        if s:
            sid = s["id"]
        if sid:
            previous_sessions[lane.name] = (sid, s["ended"] if s else None)
        ended = s["ended"] if s else None
        waits = [n for n in re.findall(r"\d+", _read(lane / "waits-on") or "") if n in issues and issues[n] != lane.name]
        if parked:
            # Existing owners and reservations still consume capacity and exclude writes.
            if unknown_owner or (s and (s['chat'] or s['running'])) or (
                    not s and started is not None and now - started < STARTING):
                running += 1
                active.append(lane.name)
            continue
        if text := _lane_report(lane, sid):
            completed.append(lane)
            state = "reported · " + text.splitlines()[0]
            # A valid report satisfies dependencies, but the child may still be exiting.
            if s and s["running"] and not s["chat"]:
                running += 1
            if lane.name == report_of:
                requested_report = text
        elif unknown_owner or (s and s["chat"]):
            active.append(lane.name)
            ownership = 'unverified owner' if unknown_owner else 'taken over in its chat'
            state = f'{ownership} · {_now_step(lane)}'
            target = _read(lane / 'run')
            run = Path(target) if target else None
            evidence = _taken_evidence(lane, run, now)
            stamp, source, digest = evidence or (0, '', '')
            status = 'unknown' if not s else 'ended' if ended is not None else 'active' if s['running'] else 'silent'
            idle = now - max(started or 0, s['started'] if s else 0, stamp)
            if evidence is None:
                state += f' · owner={sid} ({status}) · held'
            elif idle >= 600:
                why = f'stale evidence {source}' if source else 'missing evidence'
                state += f' · owner={sid} ({status}) · {why} · idle={int(idle // 60)}m'
                # Keep age and heartbeat out of both the lean --seen and supervisor receipts.
                key = (str(lane), registrations[lane], target, digest)
                receipt = hashlib.sha256(repr(key).encode()).hexdigest()[:20]
                stalled.append(f'lane {lane.name} (#{label}): verify progress in its chat '
                               f'or request explicit handback; do not replace [{receipt}]')
                if taken is not None:
                    taken[lane.name] = receipt
            elif source and now - stamp < 600:
                state += f' · owner={sid} ({status}) · recent evidence {source}'
            running += 1
        elif s and s["running"]:  # with its time and rounds, so a progress answer has the figures (parallel.md)
            active.append(lane.name)
            workers[lane.name] = sid
            step = _now_step(lane)
            if ask := _lane_question(lane, step=step):
                stalled.append(f'lane {lane.name} (#{label}): {ask}')
            elapsed = max(0, int(now - s["started"]) // 60)
            state = "running" if compact and lane.name != report_of else (
                f"running · {step} · {elapsed} min" + _lane_rounds(lane))
            running += 1
        elif ((batch / 'hold.json').exists() or
                ((target := _read(lane / 'run')) and (Path(target) / 'hold.json').exists())):
            state = 'held · preserve the recorded hold'
            stalled.append(f'lane {lane.name} (#{label}): held; no dispatch')
        elif waits and any(not _lane_report(batch / issues[n], _read(batch / issues[n] / "session")) for n in waits):
            state = "waiting on " + ", ".join(f"#{n} (lane {issues[n]})" for n in waits)  # parallel.md, Depends on
            needed.update(issues[n] for n in waits)
            if selected is not None and any(issues[n] not in selected and not _lane_report(
                    batch / issues[n], _read(batch / issues[n] / 'session')) for n in waits):
                stalled.append(f'lane {lane.name} (#{label}): prerequisite outside selection; {state}')
        elif started is None:
            state = "queued"
            queued.append(lane.name)
        elif not s and now - started < STARTING:
            active.append(lane.name)
            state = "starting"
            running += 1
        elif _read(lane / "board-request.md"):
            state = "legacy handoff · reconcile any existing receipt, no new card"
            todo.append(f"RESUME {lane.name}")
        elif ask := _lane_question(lane, blocker := _lane_verdict(lane, sid), ended or started):
            state = "❓ waiting on your answer, here · " + ask
            stalled.append(f"lane {lane.name} (#{label}): {ask}")
        else:
            if ' · ASK: ' in blocker:
                stalled.append(f"lane {lane.name} (#{label}): " + blocker.partition(' · ASK: ')[2])
            ran = ended - s["started"] if s and ended else None
            how = f"ended after {int(ran) // 60} min" if ran is not None else "its session is gone"
            state = f"stopped · {how}" if s else "stopped · never registered a session"
            # A lane is resumed for what changed: its last run left evidence, or it has new input. One run
            # without either gets one more try (a crash, a limit); the next is a stall that goes to the user.
            inbox = lane / "inbox.md"
            fresh = _progressed(lane, started or 0) or (
                inbox.exists() and inbox.stat().st_mtime > (ended or started or 0))
            stalls = 0 if fresh else int(_read(lane / "stalls") or 0)
            key = _recovery_key(lane, blocker)
            previous_key = _read(lane / 'recovery-key')
            if key and previous_key:
                stalls = STALL_AT if key == previous_key else 0
                fresh = key != previous_key
            if stalls >= STALL_AT:
                # History can explain a stall, never establish ownership or validate a report.
                why = _last_reply(sid or _read(lane / "last-session")) or "no reply"
                state = f"⛔ stalled · {stalls + 1} runs, no new evidence · {why}"
                stalled.append(f"lane {lane.name} (#{label}): {why}")
            else:
                pending_stalls[lane.name] = (0 if fresh else stalls + 1, key)
                wait = int(ended + 2 * QUICK - now) if ended and ran is not None and ran < QUICK else 0
                todo.append(f"RESUME {lane.name}" + (f" after {wait}" if wait > 0 else ""))
        kind = state.split()[0]
        kind = {"⛔": "stalled", "❓": "asking"}.get(kind, kind)
        counts[kind] = counts.get(kind, 0) + 1
        if not compact or lane.name == report_of:
            rows.append(f"{lane.name} {issue} · {state}")
        elif kind in ("waiting", "taken", "unverified"):
            rows.append(f"{lane.name} · {state}")

    if compact:
        rows.insert(0, " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if selected is not None:
        rows.insert(0, 'SCOPE ' + ' '.join(sorted(selected)) + f' · parked={len(titles) - len(selected)}')
    # Prerequisites first; never charge a retry or reserve a slot for deferred work.
    todo.extend(f"START {name}" for name in queued)
    def priority(action):
        name = action.split()[1]
        return (" after " in action, name not in needed, delivery_rank(batch / name))

    todo.sort(key=priority)
    if compact:
        todo = spread_writes(batch, todo, active, rows)
        rows.extend(batch_history(completed))
    if at_once > 1 and todo and _memory_pressure():
        at_once = 1
    slots = max(0, at_once - running)
    deferred = len(todo) > slots
    if dispatch is not None:
        if not record or not dispatch or isinstance(dispatch, str) or len(set(dispatch)) != len(dispatch):
            raise ValueError("dispatch requires recording and distinct lane names")
        # Ranking may have changed since preview. Check eligibility before truncating.
        eligible = {action.partition(" ")[2]: action for action in todo if " after " not in action}
        for name in dispatch:
            if name not in eligible or name.split() != [name]:
                raise ValueError(f"lane {name!r} is not eligible for dispatch")
        if len(dispatch) > slots:
            raise ValueError(f"only {slots} dispatch slots available")
        todo = [eligible[name] for name in dispatch]
    else:
        if not record and compact and slots and deferred:
            # Held candidates may occupy the whole preview. Offer substitutes, not extra starts.
            alternatives = [action.split()[1] for action in todo[slots:] if " after " not in action]
            if alternatives:
                rows.append("ALTERNATIVES " + " ".join(alternatives))
        todo = todo[:slots]
    if record:
        changes: dict[Path, str | None] = {capacity: f"{requested_limit}\n"} if requested_limit is not None else {}
        for verdict in todo:
            if " after " in verdict:
                continue
            name = verdict.split()[1]
            lane = batch / name
            if lane.is_symlink():
                raise OSError(f"cannot dispatch through a lane symlink: {lane}")
            if name in pending_stalls:
                stalls, key = pending_stalls[name]
                if key:
                    changes[lane / 'recovery-key'] = key + '\n'
                changes[lane / "stalls"] = f"{stalls}\n" if stalls else None
            changes[lane / 'inbox-digest'] = hashlib.sha256(_read(lane / 'inbox.md').encode()).hexdigest() + '\n'
            changes[lane / "started"] = f"{now}\n"
            if name in previous_sessions:
                previous, end = previous_sessions[name]
                changes[lane / "last-session"] = previous + "\n"
                if end is not None and end < now:
                    changes[lane / "resume-from"] = f"{previous} {end} {now}\n"
            changes[lane / "session"] = None
        for lane, registered in registrations.items():
            if _read(lane / "session") != registered:
                raise ValueError(f"lane {lane.name} registration changed during dispatch")
        _record_markers(recovered | changes, registrations, selective=dispatch is not None)
    note = delegation_note() if any(" after " not in t for t in todo) else ""
    if not todo:
        todo = ["DONE"] if counts.get("reported", 0) == len(selected or titles) else ["WAIT"]
    # Each lane that needs the user is asked now, in this reply, not when the other lanes finish (parallel.md).
    asks = render_context(stalled, workers) if render_context else [f"ASK {q}" for q in stalled]
    out = ([note] if note else []) + rows + asks + todo
    if requested_report:
        out += ["", f"Report of {report_of}:", requested_report]
    return "\n".join(out)


def _added(diff):
    """The added lines of a unified diff by file, whitespace folded."""
    out, f = {}, None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            f = line[6:] if line.startswith("+++ b/") else None
        elif f and line.startswith("+"):
            out.setdefault(f, []).append(" ".join(line[1:].split()))
    return out


def port(source, base, repo=None, root="."):
    """Source lines the port does not carry: each added line of the source change that no added line of this tree
    (its diff from the base, untracked files too) contains, the code's files before the tests'. Blank and
    punctuation-only lines are left out."""
    git = lambda d, *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, check=True).stdout
    rng = source.split("..") if ".." in source else [source + "^1", source]
    src = _added(git(repo or root, "diff", *rng))
    here = " ".join(sum(_added(git(root, "diff", base)).values(), []))
    for f in git(root, "ls-files", "--others", "--exclude-standard").splitlines():
        here += " " + " ".join(Path(root, f).read_text(errors="replace").split())
    lines, missing = [], 0
    test = lambda f: bool(re.search(r"(^|/)(tests?|__tests__|spec)/|[._-](test|spec)\.", f))
    for f, added in sorted(src.items(), key=lambda i: (test(i[0]), i[0])):
        gone = [a for a in added if len(re.sub(r"\W", "", a)) >= 4 and a not in here]
        if gone:
            missing += len(gone)
            lines += [f"{f}: {len(gone)} source lines not in this change"] + [f"  + {a}" for a in gone]
    lines.append(f"FIX: {missing} source lines not in this change: port each, or give it its reason in the "
                 "inventory (ported in another form: where; not applicable: why)" if missing else "PASS")
    return "\n".join(lines)


ROLE_LOG = re.compile(r'(?:build|plan|qa|review|security|explore|design)-\d+\.txt')
PANE = re.compile(r'^\s*[\u2500-\u257f\u2504\u250a]|^\s*\u26a0\ufe0f?\s*Config issues detected in config\.yaml:|^\s*Run .hermes doctor.|^\u21bb Resumed session ')


def reply(path):
    """A role log without the session's tool panes (diffs, file reads) and start-up notices: the reply the
    role wrote and the launcher's footer. The whole log stays on disk as the evidence."""
    return _reply_text(Path(path).read_text(errors='replace'))


def _reply_text(text):
    text = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', text.replace('\r\n', '\n'))
    lines = [line for line in text.splitlines(keepends=True) if not PANE.match(line)]
    return re.sub(r'\n{3,}', '\n\n', ''.join(lines)).lstrip('\n')


def compacted(profile, log):
    """A line naming the role session in <log> when its profile's history shows it compacted: a session that long
    rereads what it dropped, so the next round for the role starts in a new session (roles.md)."""
    found = re.findall(r'(?m)^session_id: ([\w.-]{1,128})\s*$', _read(Path(log)))
    if not found or not re.fullmatch(r'[\w.-]+', profile or ''):
        return ''
    home = Path(os.environ.get('HERMES_HOME') or Path.home() / '.hermes')
    root = home.parent.parent if home.parent.name == 'profiles' else home
    db_path = root / 'state.db' if profile == 'default' else root / 'profiles' / profile / 'state.db'
    if not db_path.is_file():
        return ''
    try:
        db = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
        try:
            count = db.execute("SELECT count(*) FROM messages WHERE session_id = ? AND role = 'user' AND "
                               "content LIKE '[CONTEXT COMPACTION%'", (found[-1],)).fetchone()[0]
        finally:
            db.close()
    except sqlite3.Error:
        return ''
    if not count:
        return ''
    return (f'Session {found[-1]} compacted {count} times: give its next round to a new session from a handoff '
            "(the role part, the reply's done and left, the files changed), not --resume (roles.md, One session).")


def preview(path):
    """Bound a notification, not the evidence. Preserve both the diagnostic and the runner footer. A role log
    previews its reply (`reply`), without the tool panes."""
    limit = 4096
    if ROLE_LOG.fullmatch(Path(path).name):
        data = reply(path).encode()
        if len(data) <= limit:
            return data
        notice = f'\n… full log: {path}\n'.encode()
        session = re.findall(rb'(?m)^session_id: [\w.-]{1,128}$', data)
        if session and session[-1] not in data[-(limit // 2):]:
            notice += session[-1] + b'\n'
        room = limit - len(notice)
        return (data[:room // 3] + notice + data[-(room - room // 3):]).decode('utf-8', 'ignore').encode()
    with Path(path).open('rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        stream.seek(max(0, size - limit))
        tail = stream.read().splitlines(keepends=True)
        data = b''.join(tail[-30:])
        if len(data) < limit or (size == limit and len(tail) <= 30):
            return data
        notice = f'\n… full log: {path}\n'.encode()
        if re.fullmatch(r'(?:build|plan|qa|review|security|explore|design)-\d+\.txt', Path(path).name):
            import mmap
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as contents:
                at = contents.rfind(b'session_id: ')
                if at >= 0:
                    session = re.match(rb'session_id: [\w.-]{1,128}(?=\s|$)', contents[at:at + 142])
                    if session:
                        notice += session[0] + b'\n'

        room = limit - len(notice)
        stream.seek(0)
        start = stream.read(max(0, room // 3))
        return (start + notice + data[-max(1, room - room // 3):]).decode('utf-8', 'ignore').encode()


# Each command's shape: (fewest, most positional arguments (None: any), its flags (True: takes a value; None: free
# text, not checked), usage). Checked before the command runs, so a wrong call prints its usage and exits 2 without
# writing anything: an unknown flag is never ignored, so a mistyped read-only flag cannot record a launch.
ARGS = {
    "preview": (1, 1, {}, "preview <log>"),
    "results": (1, None, {"--begin": False, "--baseline-key": True, "--reuse-from": True, "--log": True, "--root": True, "--shard": True},
                "results <out.json> <junit|jest|tsc|eslint|lines> <file>... --log <check.sh log> [--root <dir>] [--shard I/N]"
                " | results <out.json> --begin [--shard I/N]"),
    "reparse-jest": (4, None, {}, "reparse-jest <result.json> <root> <raw.json> <check.log> [<raw.json> <check.log> ...]"),
    "verify-tree": (1, None, None, "verify-tree <run dir> [confirmed-unrelated-path ...]"),
    "parity": (3, 3, {}, "parity <run dir> <clean base tree> <executable probe>"),
    "compare": (2, 2, {}, "compare <run dir> <check>"),
    "supersede": (3, 3, {}, "supersede <run dir> <red check> <corrected check>"),
    "track": (2, None, None, "track <run dir> add|bind|miss|set|open ..."),
    "gate": (1, 1, {"--before-ready": False, "--before-merge": False},
             "gate <run dir> [--before-ready | --before-merge]"),
    "pr-proof": (4, 5, {"--require-screenshots": False},
                 "pr-proof <run dir> <PR> <final body file> <public QA summary file> [upload-result.json]"
                 " [--require-screenshots]"),
    "hosted": (2, 2, {}, "hosted <run dir> <pr>"),
    "ci": (2, 2, {"--wait": False, "--every": True}, "ci <run dir> <pull request> [--wait [--every <seconds>]]"),
    "report": (1, 1, {"--draft": False, "--check": False}, "report <run dir> [--draft] [--check]"),
    "retire": (1, 1, {}, "retire <classic run dir>"),
    "active": (1, 1, {"--inherit": False, "--done": False, "--hold": True, "--resume": True},
               "active <run dir> [--inherit | --done | --hold \"<the user's words>\" | --resume \"<the user's words>\"]"),
    "chat": (0, 1, {}, "chat [<profile>]"),
    "inherit": (3, 3, {}, "inherit <run dir> <profile> <session id | new>"),
    "brief": (4, 4, {"--resume": False, "--bare": False, "--card": False},
              "brief <run dir> <worktree> <role> <round> [--resume] [--bare]"),
    "rounds": (1, 1, {}, "rounds <run dir>"),
    "cap": (2, 3, {}, "cap <run dir> <role> [<worktree>]"),
    "grant": (3, None, {}, "grant <run dir> <role> <rounds> \"<the user's words>\" | grant <run dir> ci \"<the user's words>\""),
    "session": (4, 4, {}, "session <run dir> <role> <profile> <session id | last>"),
    "context": (2, None, {"--base": True}, "context <run dir> <worktree> [--base <ref>] [<file or symbol>]..."),
    "route": (0, None, None, "route <run dir> [--inspect] [--signal <name>=<evidence>]... [--diff <worktree> <base> [--promote <incoming>]]"),
    "note": (0, None, None, "note <run dir> [--step <text>] [--next <text>] [--wake <ids>|\"\"] [--log <line>]"),
    "reply": (1, 1, {"--match": True}, "reply <role log> [--match TEXT]"),
    "compacted": (2, 2, {}, "compacted <profile> <role log>"),
    "plan-check": (1, 2, {}, "plan-check <run dir> [<worktree>]"),
    "cost": (2, 2, {"--start": False, "--reopen": False, "--final": False},
             "cost <run dir> <worktree> [--start [--reopen] | --final]"),
    "port": (2, 2, {"--repo": True}, "port <source commit or from..to> <base> [--repo <source repository>]"),
    "lanes": (1, 1, {"--at-once": True, "--report": True, "--dispatch": True, "--read-only": False, "--compact": False},
              "lanes <batch dir> [--at-once <n>] [--report <lane>] [--read-only | --dispatch <lane> ...] [--compact]"),
}
# Commands whose first argument is a run or batch directory that must already exist.
NEEDS_DIR = {"retire", "verify-tree", "parity", "supersede", "compare", "track", "gate", "pr-proof", "hosted", "ci", "report", "brief", "rounds", "cap", "session", "context",
             "route", "note", "plan-check", "cost", "lanes"}


def _usage_error(cmd, args):
    """Why this call is malformed (printed with its usage), or None."""
    least, most, flags, usage = ARGS[cmd]
    positional, rest = [], list(args)
    while rest:
        item = rest.pop(0)
        if flags is not None and item.startswith("--"):
            if item not in flags:
                return f"unknown option {item}"
            if flags[item]:
                if not rest or rest[0].startswith("--"):
                    return f"{item} needs a value"
                value = rest.pop(0)
                if cmd == "lanes" and item == "--at-once" and (not value.isdecimal() or int(value) < 1):
                    return f"--at-once is a whole number above 0, got {value}"
        else:
            positional.append(item)
    if len(positional) < least:
        return f"needs at least {least} argument{'s' * (least != 1)}, got {len(positional)}"
    if most is not None and len(positional) > most:
        return f"takes at most {most} argument{'s' * (most != 1)}, got {len(positional)}: {' '.join(positional[most:])}"
    if cmd == 'reply' and len(args) > 1 and (len(args) != 3 or args[1] != '--match' or not args[2].strip()):
        return 'expected one nonempty --match TEXT after the log'
    if cmd == 'reparse-jest' and len(positional) % 2:
        return 'supply raw reporter and runner log pairs'
    if cmd == "results" and "--begin" not in args and len(positional) < 2:
        return "needs a format after <out.json>, or --begin"
    if cmd == 'results' and ('--baseline-key' in args or '--reuse-from' in args):
        if (args[1:3] != ['--begin', '--baseline-key'] or not (len(args) == 4 or
                (len(args) == 6 and args[4] == '--reuse-from'))):
            return 'use <check>.base.json --begin --baseline-key KEY [--reuse-from FILE]'
    if cmd == 'results' and '--shard' in args:
        i = args.index('--shard')
        match = re.fullmatch(r'([1-9][0-9]{0,8})/([1-9][0-9]{0,8})', args[i+1])
        if not match or int(match[1]) > int(match[2]) or args.count('--shard') != 1:
            return '--shard needs I/N with 1 <= I <= N'
        if '--begin' in args:
            if args[:i] + args[i+2:] != [positional[0], '--begin']:
                return 'begin a shard with <out.json> --begin --shard I/N'
        elif len(positional) < 3 or '--log' not in args:
            return 'shard needs a reporter and --log'
    if cmd in NEEDS_DIR and positional and not Path(positional[0]).is_dir():
        return f"not a directory: {positional[0]}"
    if cmd in ("reply", "compacted", "preview") and not Path(positional[-1]).is_file():
        return f"no such log: {positional[-1]}"
    return None


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        raise SystemExit(__doc__)
    cmd, args = argv[1], argv[2:]
    if cmd not in ARGS:
        print(f"cpipe.py: unknown command {cmd}", file=sys.stderr)
        raise SystemExit(__doc__)
    if args[:1] in (["-h"], ["--help"]) and cmd not in ("route", "note"):
        print(ARGS[cmd][3])
        return 0
    if (cmd not in ("route", "note") or (args and args[0] not in ("-h", "--help"))) and (
            why := _usage_error(cmd, args)):
        print(f"cpipe.py {cmd}: {why}\nusage: cpipe.py {ARGS[cmd][3]}", file=sys.stderr)
        return 2
    if cmd == 'preview':
        sys.stdout.buffer.write(preview(args[0]))
        return
    if cmd == "results":
        shard = None
        if '--shard' in args:
            i = args.index('--shard')
            shard = tuple(map(int, args[i+1].split('/')))
            args = args[:i] + args[i+2:]
        if (len(args) == 2 or '--baseline-key' in args) and args[1] == '--begin':
            prior = begin_results(args[0], before_run=True, shard=shard,
                                  baseline_key=args[3] if len(args) >= 4 else None,
                                  reuse_from=args[5] if len(args) == 6 else None)
            if prior and '--reuse-from' in args:
                print(f'{args[0]}: reused baseline from {args[5]}, exit {prior["exit_code"]}; compare, do not rerun')
                return
            print(f'{args[0]}: awaiting this attempt')
            return
        root = os.getcwd()
        if "--root" in args:
            i = args.index("--root")
            root, args = args[i + 1], args[:i] + args[i + 2:]
        log = None
        if '--log' in args:
            i = args.index('--log')
            log, args = args[i+1], args[:i] + args[i+2:]
        r = results(args[0], args[1], args[2:], root, log, shard=shard)
        if r.get('incomplete'):
            print(f"{args[0]}: {len(r['parts'])}/{r['total']} shards collected; incomplete")
            return
        print(f"{args[0]}: {len(r['passed'])} passed, {len(r['failed'])} failed, {len(r['skipped'])} skipped, "
              f"{len(r['errors'])} errors")
    elif cmd == 'reparse-jest':
        r = reparse_jest_shards(args[0], list(zip(args[2::2], args[3::2])), args[1])
        print(f"{args[0]}: reparsed {len(r['shards'])} shards; original outcomes and attempts retained")
    elif cmd == 'supersede':
        try:
            _supersession(*args)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        print(f'{args[1]}: superseded by {args[2]}')
    elif cmd == "verify-tree":
        print(verify_tree(*args))
    elif cmd == "parity":
        print(parity(*args))
    elif cmd == "compare":
        try:
            comparison = compare(args[0], args[1])
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        if comparison['baseline']:
            head = _result_record(Path(args[0]) / 'results' / f'{args[1]}.head.json')
            for name in sorted(set(head.get('timeouts', [])) & set(comparison['baseline'])):
                print(f'Matched baseline timeout: {name}; retain failure, do not repeat unchanged inputs')
        for k, v in comparison.items():
            print(f"{k}: {', '.join(v) or '-'}")
    elif cmd == "track":
        print(track(args[0], args[1], args[2:]))
    elif cmd == "gate":
        if args[1:] not in ([], ['--before-ready'], ['--before-merge']):
            raise SystemExit('gate <run dir> [--before-ready | --before-merge]')
        line = gate(args[0], before_ready='--before-ready' in args, before_merge='--before-merge' in args)
        print(line)
        if '--before-merge' in args and line.startswith('READY') and (pr := _run_pr(args[0])):
            print(_hosted_line(args[0], pr))
    elif cmd == "pr-proof":
        required = "--require-screenshots" in args
        if required:
            args.remove("--require-screenshots")
        if len(args) not in (4, 5):
            raise SystemExit('pr-proof <run dir> <PR> <final body file> <public QA summary file> [upload-result.json] [--require-screenshots]')
        try:
            print(pr_proof(*args, require_screenshots=required))
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            raise SystemExit(f'FIX: {exc}') from None
    elif cmd == "hosted":
        code, line = hosted(args[0], args[1])
        print(line)
        return code
    elif cmd == "ci":
        wait = '--wait' in args[2:] or '--every' in args[2:]  # preserve explicit polling for older callers
        if '--wait' in args[2:]:
            args.remove('--wait')
        code, line = ci(args[0], args[1], int(dict(zip(args[2::2], args[3::2])).get("--every", 30)), once=not wait)
        print(line)
        try:
            checks = json.loads((Path(args[0]) / 'results' / 'ci.json').read_text())['checks'] if code == 0 else []
        except (OSError, ValueError, KeyError):
            checks = []
        if checks and (_ci_waived(args[0]) or not any(_ci_bucket(c) in CI_RUNNING for c in checks)) and any(
                _ci_bucket(c) not in ('pass', 'success', 'skipping', 'skipped', 'neutral') for c in checks):
            print(_hosted_line(args[0], args[1]))
        raise SystemExit(code)
    elif cmd == "report":
        print(check_report(args[0], draft="--draft" in args) if "--check" in args else report(args[0], draft="--draft" in args))
    elif cmd == "retire":
        print(retire(Path(args[0])))
    elif cmd == "active":
        word = lambda flag: args[args.index(flag) + 1] if flag in args else None
        print(active(args[0], "--done" in args, hold=word("--hold"), resume=word("--resume"),
                     inherit="--inherit" in args))
    elif cmd == "inherit":
        print(inherited(*args))
    elif cmd == "chat":
        print(chat(args[0] if args else None))
    elif cmd == "brief":
        if "--card" in args[4:]:
            raise SystemExit("Role cards are no longer supported; use a direct specialist session under the tracking card.")
        print(brief(*args[:4], resume="--resume" in args[4:], bare="--bare" in args[4:]), end="")
    elif cmd == "rounds":
        print(rounds(args[0]))
    elif cmd == "grant":
        if args[1] == "ci":
            print(grant(args[0], "ci", 0, " ".join(args[2:])))
        elif len(args) < 4:
            raise SystemExit("grant <run dir> <role> <rounds> \"<the user's words>\"")
        else:
            print(grant(args[0], args[1], args[2], " ".join(args[3:])))
    elif cmd == "cap":
        if why := cap(*args, gap=os.environ.get("CPIPE_REVIEW_GAP", "")):
            print(why)
            return 3
    elif cmd == "session":
        print(session(*args[:4]))
    elif cmd == "context":
        if len(args) < 2:
            raise SystemExit("context <run dir> <worktree> [--base <ref>] [<file or symbol>]...")
        rest, base, targets = args[2:], None, []
        while rest:
            item = rest.pop(0)
            if item == "--base" and rest:
                base = rest.pop(0)
            else:
                targets.append(item)
        print(context(args[0], args[1], base, targets))
    elif cmd == "route":
        if not args or args[0] in ("-h", "--help"):
            print("route <run dir> [--inspect] [--signal <name>=<evidence>]... [--diff <worktree> <base> [--promote <incoming>]]\n"
                  + "\n".join(f"  {n:<17} {how:<16} {what}" for n, (how, what) in ROUTE_SIGNALS.items()))
            return
        given, diff, promote, rest = [], None, None, args[1:]
        while rest:
            flag = rest.pop(0)
            if flag == "--signal" and rest:
                given.append(rest.pop(0))
            elif flag == '--promote' and rest:
                promote = rest.pop(0)
            elif flag == "--diff" and len(rest) >= 2:
                diff = (rest.pop(0), rest.pop(0))
            elif flag != "--inspect":
                raise SystemExit(f"route: unknown argument {flag}")
        print(route(args[0], "--inspect" in args, given, diff, promote))
    elif cmd == "note":
        if not args or args[0] in ("-h", "--help"):
            print("note <run dir> [--step <text>] [--next <text>] [--wake <process ids>|\"\"] [--log <line>]\n"
                  "  rewrites now.md's Step/Next/Wake lines (\"\" removes one) and appends a run.md line;\n"
                  "  chain it onto the command whose result it records, or send it with the next action")
            return
        opts, rest = {}, args[1:]
        while rest:
            flag = rest.pop(0)
            if flag not in ("--step", "--next", "--wake", "--log") or not rest:
                raise SystemExit(f"note: unknown or empty argument {flag}")
            opts[flag[2:]] = rest.pop(0)
        print(note(args[0], opts.get("step"), opts.get("next"), opts.get("wake"), opts.get("log")))
    elif cmd == "reply":
        answer = reply(args[0])
        if len(args) == 1:
            print(answer, end="")
        else:
            lines = answer.splitlines()
            hits = {i for i, line in enumerate(lines) if args[2] in line}
            if not hits:
                print('No matching reply line', file=sys.stderr)
                return 1
            excerpt = ''.join(f'{i + 1}: {line}\n' for i, line in enumerate(lines)
                              if i in hits or i - 1 in hits or i + 1 in hits).encode()
            if len(excerpt) > 4096:
                notice = b'\n[truncated; narrow --match or read full reply]\n'
                excerpt = excerpt[:4096 - len(notice)].decode('utf-8', 'ignore').encode() + notice
            sys.stdout.buffer.write(excerpt)
    elif cmd == "compacted":
        if line := compacted(args[0], args[1]):
            print(line)
    elif cmd == "plan-check":
        line = plan_check(args[0], args[1] if len(args) > 1 else None)
        print(line)
        if line.startswith("FIX"):
            raise SystemExit(1)
    elif cmd == "cost":
        print(cost(args[0], args[1], "--start" in args, final="--final" in args, reopen="--reopen" in args))
    elif cmd == "port":
        opt = dict(zip(args[2::2], args[3::2]))
        print(port(args[0], args[1], opt.get("--repo")))
    elif cmd == "lanes":
        record = "--read-only" not in args
        compact = "--compact" in args
        args = [a for a in args if a not in ("--read-only", "--compact")]
        if args[0].startswith("--"):
            print("lanes: expected batch directory first", file=sys.stderr)
            return 2
        pairs = list(zip(args[1::2], args[2::2]))
        dispatch = [value for flag, value in pairs if flag == "--dispatch"]
        opt = dict(pairs)
        limit = int(opt["--at-once"]) if "--at-once" in opt else None
        try:
            print(lanes(args[0], limit, opt.get("--report"), record=record, compact=compact,
                        dispatch=dispatch or None))
        except (OSError, ValueError) as error:
            print(f"lanes: {error}", file=sys.stderr)
            return 2
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
