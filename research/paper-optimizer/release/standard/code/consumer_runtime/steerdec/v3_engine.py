"""Version A: exhaustive G1 verification from the current confirmed parent.

The deterministic engine is the baseline. No policy or LLM participates in a
commit. V2 supplies operation mechanics, never its acceptance conjunction.
"""
from pathlib import Path

from .v3_turbomq import canonical_json, fingerprint, measure_d, verify_endpoint, decimal
from .pilot_v2_opportunity import domain_counts, operations
from .pilot_v2_protocol import materialize, operation_record, operation_from_dict
from .v3_contract import require_contract

PROTOCOL = 'steerdec-v3-deterministic-progress-v1'
SELECTOR = 'maximum-Q_then-minimum-components_then-operation-id-v1'


def unavailable_row(row, error_name):
    """Retain only operation provenance when an assessment is unavailable."""
    result = {**row, 'child_state_id': None, 'q': None, 'gain': None,
            'hard_valid': None, 'guard': None, 'progress': None, 'no_cycle': None,
            'admissible': False, 'diagnostics': [], 'evaluation_error': error_name,
            'rejection_reasons': (['within_budget'] if row['within_budget'] is False else [])
                                 + ['evaluation_error']}
    if 'q_operands' in result:
        result.update(q_operands=None, q_decimal=None, gain_decimal=None)
    return result


def select_best(candidates):
    """One shared selector for Version A and future shadow evaluation."""
    return min((r for r in candidates if r['admissible']),
               key=lambda r: (-r['q'], r['moved_components'], r['operation_id']),
               default=None)


def evaluate_candidates(contract, parent, *, candidate_operations=None,
                        seen_state_ids=(), edits_used=0):
    """Evaluate a bounded canonical domain; an incomplete scan cannot select.

    The full grammar includes hard-invalid edits so their rejections remain
    measurable. Edit budget and cycle gates are separate from scientific guard
    and progress gates. Focus subsets use this exact evaluator and selector.
    """
    contract = require_contract(contract)
    if not contract.hard_valid(parent):
        raise ValueError('A hard-valid confirmed parent is required')
    if type(edits_used) is not int or not 0 <= edits_used <= contract.edit_budget:
        raise ValueError('Invalid cumulative component-edit accounting')
    parent_q = contract.progress_order(parent)
    seen = set(seen_state_ids) | {parent.state_id}
    if candidate_operations is None:
        domain_size = sum(domain_counts(contract.context.config, parent).values())
        iterator = iter(operations(contract.context.config, parent))
        scope = 'full_g1'
    else:
        subset = tuple(candidate_operations)
        domain_size = len(subset)
        iterator = iter(subset)
        scope = 'focus'
    rows = []
    error = False
    for position in range(min(domain_size, contract.scan_limit)):
        kind, operation = next(iterator)
        record = operation_record(operation, parent, contract.context.config)
        row = {**record, 'kind': kind, 'position': position,
               'child_state_id': None, 'parent_q': parent_q, 'q': None, 'gain': None,
               'hard_valid': False, 'guard': None, 'progress': None,
               'within_budget': edits_used + record['moved_components'] <= contract.edit_budget,
               'no_cycle': None, 'admissible': False, 'rejection_reasons': [],
               'evaluation_error': None, 'diagnostics': []}
        if contract.exact:
            row.update(q_operands=None, q_decimal=None, gain_decimal=None)
        try:
            result = materialize(operation, parent, contract.context.config)
            row['diagnostics'] = sorted(d.code for d in result.diagnostics)
            child = result.candidate
            row['child_state_id'] = child.state_id if child is not None else None
            row['hard_valid'] = result.valid and contract.hard_valid(child)
            if row['hard_valid']:
                row['no_cycle'] = child.state_id not in seen
                row['q'] = contract.progress_order(child)
                row['gain'] = row['q'] - parent_q
                row['progress'] = contract.improves(row['q'], parent_q)
                row['guard'] = contract.guard(child)
                if contract.exact:
                    row['q_operands'] = measure_d(contract.context, child)
                    if row['q_operands']['q'] != row['q']:
                        raise ValueError('Exact sufficient counts differ from progress score')
                    row['q_decimal'] = decimal(row['q'])
                    row['gain_decimal'] = decimal(row['gain'])
        except Exception as exc:
            # A failed assessment is never counted as a certified absence.
            row = unavailable_row(row, type(exc).__name__)
            error = True
        row['rejection_reasons'] = []
        for key in ('hard_valid', 'guard', 'progress', 'within_budget', 'no_cycle'):
            if row[key] is False:
                row['rejection_reasons'].append(key)
        if row['evaluation_error']:
            row['rejection_reasons'].append('evaluation_error')
        row['admissible'] = (not row['evaluation_error'] and
                            all(row[k] is True for k in
                                ('hard_valid', 'guard', 'progress', 'within_budget', 'no_cycle')))
        rows.append(row)
    exhausted = len(rows) == domain_size
    complete = exhausted and not error
    table = {'protocol': PROTOCOL, 'selector': SELECTOR, 'scope': scope,
             'contract_hash': contract.contract_hash, 'parent_state_id': parent.state_id,
             'parent_q': parent_q, 'edits_used': edits_used,
             'seen_state_ids': sorted(seen), 'domain_size': domain_size,
             'complete': complete, 'domain_exhausted': exhausted,
             'reason': 'evaluation_error' if error else 'domain_exhausted' if exhausted else 'scan_limit',
             'candidates': rows, 'selected': select_best(rows) if complete else None}
    table['candidate_table_hash'] = fingerprint(table)
    return table


def scan_stop_reason(scan):
    if not scan['complete']:
        return 'evaluation_error' if scan['reason'] == 'evaluation_error' else 'incomplete_scan'
    if scan['selected'] is not None:
        return None
    budget_only = any(all(r[k] is True for k in ('hard_valid', 'guard', 'progress', 'no_cycle'))
                      and not r['within_budget'] for r in scan['candidates'])
    return 'edit_budget' if budget_only else 'local_optimum'


def stop_detail(scan):
    """Qualified description; never certify absence from a partial domain."""
    if not scan['complete']:
        return 'metric_integrity_failure' if scan['reason'] == 'evaluation_error' else 'scan_cap_incomplete'
    if scan['selected'] is not None:
        return 'improvement_available'
    useful = [r for r in scan['candidates'] if r['hard_valid'] and r['progress']]
    if not useful:
        return 'intrinsic_g1_local_optimum'
    otherwise = [r for r in useful if r['within_budget'] and r['no_cycle']]
    if otherwise and all(r['guard'] is False for r in otherwise):
        return 'guard_bound_stop'
    if scan_stop_reason(scan) == 'edit_budget':
        return 'edit_budget'
    return 'no_admissible_within_registered_constraints'


def commit_payload(contract, parent, scan, *, revision, edits_used):
    """Recheck the winner before forming the only permissible commit record."""
    row = scan['selected']
    if not scan['complete'] or scan['scope'] != 'full_g1' or row is None:
        raise ValueError('Only a complete full-domain scan can authorize a commit')
    if scan['parent_state_id'] != parent.state_id:
        raise ValueError('Commit parent differs from verified scan')
    contract = require_contract(contract)
    if (type(revision) is not int or not 1 <= revision <= contract.commit_limit
            or scan['edits_used'] != edits_used):
        raise ValueError('Commit revision or edit accounting mismatch')
    expected = evaluate_candidates(contract, parent, seen_state_ids=scan['seen_state_ids'],
                                   edits_used=edits_used)
    if canonical_json(scan) != canonical_json(expected):
        raise ValueError('Commit requires the unchanged complete verified candidate table')
    op = operation_from_dict(row['operation'], contract.context.config, parent, 'G1')
    materialized = materialize(op, parent, contract.context.config)
    child = materialized.candidate
    if (not materialized.valid or not contract.hard_valid(child) or not contract.guard(child)
            or not contract.improves(contract.progress_order(child), contract.progress_order(parent))
            or child.state_id != row['child_state_id']):
        raise ValueError('Selected operation did not reproduce the verified child')
    if contract.exact:
        if (verify_endpoint(contract.context, child) != row['q'] or
                verify_endpoint(contract.context, parent) != scan['parent_q']):
            raise ValueError('Independent complete-assignment endpoint verification failed')
    payload = {'parent_state_id': parent.state_id, 'child_state_id': child.state_id,
            'operation': row['operation'], 'operation_id': row['operation_id'],
            'contract_version': contract.version, 'contract_hash': contract.contract_hash,
            'candidate_table_hash': scan['candidate_table_hash'],
            'source': 'deterministic_full', 'llm_credit': 0,
            'revision': revision, 'parent_q': scan['parent_q'], 'child_q': row['q'],
            'moved_components': row['moved_components'],
            'edit_count': edits_used + row['moved_components']}
    if contract.exact:
        payload.update(objective_version=contract.progress_metric, gain=row['gain'],
                       child_q_operands=row['q_operands'], source='deterministic_full_g1',
                       llm_refinement_calls=0, llm_refinement_credit=0,
                       endpoint_verification='independent_full_assignment_exact')
    return payload, child


def run(contract, p0, *, project_id, journal_path, resume=False, observer=None):
    """Run or recover one bounded trajectory; journals are authoritative.

    Resumption uses the identical contract and original P0. A completed bounded
    run stays completed: increasing budgets requires a new explicit contract.
    """
    from .v3_journal import JournalWriter, writer_lock, genesis_payload, reconstruct
    contract = require_contract(contract)  # no file creation without a contract
    if type(project_id) is not str or not project_id.strip():
        raise ValueError('An explicit project_id is required')
    if not contract.hard_valid(p0) or not contract.guard(p0):
        raise ValueError('P0 must satisfy the explicit hard validity and guard')
    contract.progress_order(p0)
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with writer_lock(path):
        if path.exists() and not resume:
            raise FileExistsError('Existing journal requires explicit resume=True')
        if resume and not path.exists():
            raise FileNotFoundError('Cannot resume a missing journal')
        if not path.exists():
            with JournalWriter(path) as writer:
                writer.append('genesis', genesis_payload(contract, p0, project_id))
        if resume and b'\n' not in path.read_bytes():
            # No complete genesis survived. Original explicit inputs are needed
            # here because the journal has not established any confirmed state.
            fragment = path.read_bytes()
            empty = {'events': [], 'torn_tail': fragment, 'valid_bytes': 0}
            with JournalWriter(path, recovered=empty) as writer:
                writer.append('genesis', genesis_payload(contract, p0, project_id))
        recovered = reconstruct(path)
        if (recovered['contract'].contract_hash != contract.contract_hash
                or recovered['p0'] != p0 or recovered['project_id'] != project_id):
            raise ValueError('Resume inputs differ from the journal contract, project or P0')
        # Reconstruct validates every confirmed prefix before reopening its writer.
        with JournalWriter(path, recovered=recovered) as writer:
            parent = recovered['state']
            states = list(recovered['states'])
            commits = list(recovered['commits'])
            scans = list(recovered['scans'])
            edits_used = recovered['edit_count']
            stop = recovered['stop_reason']
            pending = recovered['pending_scan']
            while stop is None:
                if len(commits) >= contract.commit_limit:
                    stop = 'commit_limit'
                elif edits_used >= contract.edit_budget:
                    stop = 'edit_budget'
                else:
                    if observer is not None:
                        observer('round_started', {'attempted_round': len(scans) + 1,
                                 'commit_index': len(commits), 'edits_used': edits_used}, parent)
                    scan = pending or evaluate_candidates(
                        contract, parent, seen_state_ids=[s.state_id for s in states], edits_used=edits_used)
                    if pending is None:
                        writer.append('scan', scan)
                        scans.append(scan)
                        if observer is not None:
                            observer('scan', scan, parent)
                    pending = None
                    stop = scan_stop_reason(scan)
                    if stop is None:
                        payload, child = commit_payload(contract, parent, scan,
                            revision=len(commits) + 1, edits_used=edits_used)
                        if child.state_id in {s.state_id for s in states}:
                            raise ValueError('Cycle prevented before commit')
                        writer.append('commit', payload)
                        # Parent changes only after the durable append returns.
                        parent = child
                        states.append(child)
                        commits.append(payload)
                        edits_used = payload['edit_count']
                        if observer is not None:
                            observer('commit', payload, parent)
                if stop is not None:
                    writer.append('stop', {'reason': stop, 'state_id': parent.state_id,
                                          'commits': len(commits), 'edit_count': edits_used})
                    if observer is not None:
                        observer('stop', {'reason': stop}, parent)
        final = reconstruct(path)
    return {'protocol': PROTOCOL, 'project_id': project_id, 'p0_id': p0.state_id,
            'contract_hash': contract.contract_hash, 'final_state_id': final['state'].state_id,
            'commits': len(final['commits']), 'edit_count': final['edit_count'],
            'stop_reason': final['stop_reason'], 'scans': final['scans'],
            'journal_hash': final['journal_hash']}
