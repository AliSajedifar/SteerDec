"""V3 one-writer, hash-linked, self-contained journal and verified recovery.

Complete newline-terminated records are replayed and semantically reverified.
An incomplete final line is uncommitted: recovery preserves its exact bytes in
a hash-named sidecar before truncating only that tail. A corrupt complete record
fails closed. OS locks release on process death. fsync is a local durability
request, not a claim about hardware persistence or independent attestation.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path

from .pilot_journal import state_from_dict
from .pilot_proposals import state_dict
from .v3_turbomq import canonical_json, fingerprint, rational_object
from .v3_contract import V3Contract, context_record, context_from_record, require_contract, legacy_fingerprints

SCHEMA = 'steerdec-v3-journal-v1'
ZERO_HASH = '0' * 64


def implementation_record(contract=None):
    """Bind replay to the actual verifier, enumerator and journal source bytes."""
    names = ('v3_engine.py', 'v3_journal.py', 'v3_contract.py',
             'pilot_contracts.py', 'pilot_proposals.py', 'pilot_metrics.py',
             'pilot_v2_protocol.py', 'pilot_v2_opportunity.py', 'pilot_runtime.py', 'pilot_journal.py', 'user_intent.py')
    root = Path(__file__).parent
    if contract is not None and contract._legacy_replay and not contract.exact:
        return legacy_fingerprints()
    if contract is not None and contract.exact:
        names += ('v3_turbomq.py', 'v3_legacy_fingerprints.json')
    return {name: hashlib.sha256((root / name).read_text(encoding='utf-8').encode('utf-8')).hexdigest()
            for name in names}


def genesis_payload(contract, p0, project_id):
    require_contract(contract)
    return {'schema': 'steerdec-v3-journal-turbomq-v1' if contract.exact else SCHEMA,
            'project_id': project_id, 'context': context_record(contract.context),
            'contract': contract.to_dict(), 'contract_hash': contract.contract_hash,
            'p0': state_dict(p0), 'implementation': implementation_record(contract)}


def _decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate journal JSON key')
            result[key] = value
        return rational_object(result)
    def invalid(value):
        raise ValueError('Nonfinite journal number: ' + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def _envelope(event, payload, seq, previous_hash):
    core = {'seq': seq, 'previous_hash': previous_hash, 'event': event, 'payload': payload}
    return {**core, 'event_hash': fingerprint(core)}


@contextmanager
def writer_lock(path):
    """Nonblocking process lock; the persistent lock file has no run semantics."""
    lock_path = Path(str(path) + '.lock')
    with lock_path.open('a+b') as handle:
        if lock_path.stat().st_size == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        locked = False
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
            yield
        finally:
            if locked:
                handle.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class JournalWriter:
    """Append acknowledges after write, flush and fsync; failure poisons writer."""
    def __init__(self, path, *, recovered=None):
        self.path = Path(path)
        self.failed = False
        self.seq = len(recovered['events']) if recovered else 0
        self.previous_hash = recovered['events'][-1]['event_hash'] if self.seq else ZERO_HASH
        self.file = self.path.open('r+b' if recovered is not None else 'xb')
        try:
            if recovered is not None:
                tail = recovered['torn_tail']
                if tail:
                    sidecar = Path(str(self.path) + '.torn-' + hashlib.sha256(tail).hexdigest())
                    if sidecar.exists():
                        if sidecar.read_bytes() != tail:
                            raise ValueError('Torn-tail evidence sidecar conflict')
                    else:
                        with sidecar.open('xb') as output:
                            output.write(tail)
                            output.flush()
                            os.fsync(output.fileno())
                    self.file.truncate(recovered['valid_bytes'])
                    self.file.flush()
                    os.fsync(self.file.fileno())
                self.file.seek(0, os.SEEK_END)
        except BaseException:
            self.file.close()
            raise

    def _write(self, raw):
        written = self.file.write(raw)
        if written != len(raw):
            raise OSError('Short journal write')

    def _sync(self):
        self.file.flush()
        os.fsync(self.file.fileno())

    def append(self, event, payload):
        if self.failed:
            raise OSError('Journal writer stopped after an earlier failure')
        try:
            record = _envelope(event, payload, self.seq, self.previous_hash)
            raw = (canonical_json(record) + '\n').encode('utf-8')
            self._write(raw)
            self._sync()
        except BaseException:
            self.failed = True
            raise
        self.seq += 1
        self.previous_hash = record['event_hash']

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.file.close()


def reconstruct(journal_path):
    """Reconstruct and verify from this journal alone, using pinned local code.

    Every scan is regenerated to check coverage, assessments, selection and hash.
    Commit records contain operations, not arbitrary child assignments. Rejected
    candidates are never used as parents. A readable fully written commit after
    a crash is accepted on recovery only after this deterministic reverification.
    """
    from .v3_engine import evaluate_candidates, commit_payload, scan_stop_reason, unavailable_row
    raw = Path(journal_path).read_bytes()
    boundary = raw.rfind(b'\n') + 1
    prefix, tail = raw[:boundary], raw[boundary:]
    events = []
    previous = ZERO_HASH
    for line in prefix.splitlines(keepends=True):
        record = _decode(line)
        if type(record) is not dict or set(record) != {'seq', 'previous_hash', 'event', 'payload', 'event_hash'}:
            raise ValueError('Invalid V3 journal envelope')
        expected = _envelope(record['event'], record['payload'], len(events), previous)
        if canonical_json(record) != canonical_json(expected) or line != (canonical_json(expected) + '\n').encode('utf-8'):
            raise ValueError('Journal sequence, chain hash or canonical encoding mismatch')
        events.append(record)
        previous = record['event_hash']
    if not events or events[0]['event'] != 'genesis':
        raise ValueError('Journal has no complete V3 genesis record')
    header = events[0]['payload']
    context = context_from_record(header['context'])
    contract = V3Contract.from_dict(context, header['contract'])
    p0 = state_from_dict(header['p0'], context.config, context.preparation_id)
    if canonical_json(header) != canonical_json(genesis_payload(contract, p0, header['project_id'])):
        raise ValueError('Journal genesis or implementation binding mismatch')
    if (type(header['project_id']) is not str or not header['project_id'].strip()
            or not contract.hard_valid(p0) or not contract.guard(p0)):
        raise ValueError('Journal P0 or project is invalid under the contract')
    contract.progress_order(p0)
    parent = p0
    states, scans, commits = [p0], [], []
    edits_used = 0
    pending = None
    stop = None
    for record in events[1:]:
        if stop is not None:
            raise ValueError('Unexpected event after terminal stop')
        event, payload = record['event'], record['payload']
        if event == 'scan':
            if pending is not None or len(commits) >= contract.commit_limit or edits_used >= contract.edit_budget:
                raise ValueError('Scan is not legal at this confirmed journal prefix')
            expected = evaluate_candidates(contract, parent,
                seen_state_ids=[s.state_id for s in states], edits_used=edits_used)
            # Unavailable rows are recorded operational observations, never
            # verified numerical labels. Transient failures may disappear on
            # replay; preserve only their validated operation provenance. All
            # successfully assessed rows must still reproduce exactly.
            failed = False
            if len(payload.get('candidates', [])) != len(expected['candidates']):
                raise ValueError('Candidate table length does not reproduce')
            for i, row in enumerate(payload['candidates']):
                if row.get('evaluation_error') is not None:
                    error_name = row['evaluation_error']
                    if type(error_name) is not str or not error_name.isidentifier():
                        raise ValueError('Invalid evaluation failure observation')
                    observed = unavailable_row(expected['candidates'][i], error_name)
                    if canonical_json(row) != canonical_json(observed):
                        raise ValueError('Unavailable candidate observation has invalid provenance')
                    expected['candidates'][i] = observed
                    failed = True
            if failed:
                expected.update(complete=False, reason='evaluation_error', selected=None)
                expected['candidate_table_hash'] = fingerprint({k: v for k, v in expected.items()
                                                               if k != 'candidate_table_hash'})
            if canonical_json(payload) != canonical_json(expected):
                raise ValueError('Candidate scan does not deterministically reproduce')
            scans.append(payload)
            pending = payload
        elif event == 'commit':
            if pending is None:
                raise ValueError('Commit has no preceding verified scan')
            expected, child = commit_payload(contract, parent, pending,
                revision=len(commits) + 1, edits_used=edits_used)
            if canonical_json(payload) != canonical_json(expected) or child.state_id in {s.state_id for s in states}:
                raise ValueError('Commit provenance, budget, progress or cycle violation')
            if expected['edit_count'] > contract.edit_budget:
                raise ValueError('Commit exceeds the declared edit budget')
            parent = child
            states.append(child)
            commits.append(payload)
            edits_used = payload['edit_count']
            pending = None
        elif event == 'stop':
            reason = ('commit_limit' if len(commits) >= contract.commit_limit else
                      'edit_budget' if edits_used >= contract.edit_budget else
                      scan_stop_reason(pending) if pending is not None else None)
            expected = {'reason': reason, 'state_id': parent.state_id,
                        'commits': len(commits), 'edit_count': edits_used}
            if reason is None or canonical_json(payload) != canonical_json(expected):
                raise ValueError('Stop reason lacks verified evidence')
            stop = reason
        else:
            raise ValueError('Unsupported V3 journal event')
    return {'contract': contract, 'project_id': header['project_id'], 'p0': p0,
            'state': parent, 'states': tuple(states), 'scans': scans, 'commits': commits,
            'edit_count': edits_used, 'stop_reason': stop, 'pending_scan': pending,
            'events': events, 'valid_bytes': boundary, 'torn_tail': tail,
            'journal_hash': hashlib.sha256(prefix).hexdigest()}


def replay(journal_path):
    """Explicit deterministic replay entrypoint, with no writes or external calls."""
    return reconstruct(journal_path)
