"""Engineer delivery receipts. Local facts only: no execution or authority."""
import hashlib
import json
import secrets
import sqlite3
from contextlib import closing


TEXT = {'type': 'string'}
NAMES = {'type': 'array', 'items': TEXT}
SCHEMA = {
    'name': 'cpipe_delivery',
    'description': ('Owner-only delivery ledger. show to recover. plan: target, revision (base..candidate), '
                    'cases, outcomes (final deliverables), independent (boolean). All later mutations require '
                    'latest token. extend adds cases/outcomes; revise resets proof; record maps names to '
                    'verified evidence. pause requires reason; resume only when cleared. finish checks completeness.'),
    'parameters': {'type': 'object', 'required': ['action'], 'additionalProperties': False,
                   'properties': {'action': {'type': 'string', 'enum': ['plan', 'show', 'extend', 'revise',
                                  'record', 'invalidate', 'pause', 'resume', 'finish', 'inspect']}, 'target': TEXT, 'revision': TEXT,
                                  'token': TEXT, 'reason': TEXT, 'cases': NAMES, 'outcomes': NAMES,
                                  'independent': {'type': 'boolean'},
                                  'proof': {'type': 'object', 'additionalProperties': TEXT}}},
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 512 and len(value) <= 512,
            'Expected nonempty text up to 512 characters')
    return value.strip()


def change(state, args):
    action = args['action']
    fields = {'plan': {'target', 'revision', 'cases', 'outcomes', 'independent'},
              'extend': {'cases', 'outcomes', 'independent'}, 'record': {'proof'},
              'revise': {'revision'}, 'invalidate': {'reason'}, 'pause': {'reason'}}
    require(not set(args).difference({'action', 'token'}, fields.get(action, set())), 'Unexpected action fields')
    if action == 'plan':
        require(not state or state['status'] == 'complete', 'Recover the open delivery with show')
        require(type(args.get('independent')) is bool, 'Declare whether independent review is required')
        state = dict(target=text(args.get('target')), revision=text(args.get('revision')), status='active',
                     cases=[], outcomes=[], reviews=['owner-review'], proof={})
    else:
        require(state and state['status'] != 'complete' and args.get('token') == state['token'],
                'No current matching token; show and reconcile first')
        require(state['status'] == 'active' or action == 'resume', 'Delivery paused')
    if action in ('plan', 'extend'):
        cases, outcomes = args.get('cases', []), args.get('outcomes', [])
        require(isinstance(cases, list) and isinstance(outcomes, list), 'Expected lists')
        state['cases'].extend(map(text, cases))
        state['outcomes'].extend(map(text, outcomes))
        require(state['cases'] and state['outcomes'], 'Declare both acceptance cases and final outcomes')
        names = state['cases'] + state['outcomes']
        require(len(names) <= 256 and len(set(names)) == len(names)
                and not {'owner-review', 'independent-review'}.intersection(names), 'Use unique non-reserved names')
        if args.get('independent') is True and 'independent-review' not in state['reviews']:
            state['reviews'].append('independent-review')
        if cases or args.get('independent'):
            state['proof'] = {k: v for k, v in state['proof'].items() if k in state['cases']}
    elif action == 'invalidate':
        state.update(invalidated=text(args.get('reason')), proof={})
    elif action == 'revise':
        state.update(revision=text(args.get('revision')), proof={})
    elif action == 'record':
        proof = args.get('proof')
        require(isinstance(proof, dict) and proof and set(proof) <= set(state['missing']), 'Record missing names only')
        if set(state['outcomes']).intersection(proof):
            require(not set(state['cases'] + state['reviews']).intersection(state['missing']),
                    'Complete current QA and review first')
        state['proof'].update({k: text(v) for k, v in proof.items()})
    elif action == 'pause':
        state.update(status='paused', reason=text(args.get('reason')))
    elif action == 'resume':
        require(state['status'] == 'paused', 'Not paused')
        state.pop('reason')
        state['status'] = 'active'
    elif action == 'finish':
        require(not state['missing'], 'Evidence missing')
        state['status'] = 'complete'
    else:
        raise ValueError('Unknown action')
    state['missing'] = [k for k in state['cases'] + state['reviews'] + state['outcomes'] if k not in state['proof']]
    state['token'] = secrets.token_hex(16)
    return state


def apply(home, lineage, args):
    require(lineage, 'Missing chat identity')
    keys = [hashlib.sha256(s.encode()).hexdigest() for s in lineage]
    path = home / 'cpipe' / 'delivery.sqlite3'
    read = args.get('action') in ('show', 'inspect')
    if not path.exists():
        if read:
            return {'status': 'untracked' if args['action'] == 'inspect' else 'empty'}
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        if not read:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS deliveries (owner TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        for key in keys:
            row = db.execute('SELECT payload FROM deliveries WHERE owner=?', (key,)).fetchone()
            if row:
                break
        state = json.loads(row[0]) if row else None
        if args['action'] == 'inspect':
            require(not state or state['status'] == 'complete', 'Cannot dismiss an open delivery')
            return {'status': 'untracked'}
        if read:
            return state or {'status': 'empty'}
        result = change(state, args)
        db.execute('INSERT OR REPLACE INTO deliveries VALUES (?, ?)',
                   (key if row else keys[0], json.dumps(result)))
        return result
