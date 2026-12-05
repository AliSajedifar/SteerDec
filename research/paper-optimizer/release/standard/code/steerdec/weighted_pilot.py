"""Opt-in bounded CPU pilot for ONE weighted representation; no model/evaluator.

No default live imports are changed. Only complete six-component G1 scans may
select. Commits are persisted before updating the current confirmed parent.
"""
import argparse
from collections import Counter
from .search_profile import require_contract, table_fields
import datetime
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import time
import uuid

from .pilot_journal import state_from_dict
from .pilot_proposals import state_dict
from .pilot_v2_protocol import materialize, operation_record, operation_from_dict
from .v3_contract import V3Contract, context_from_record
from .v3_engine import select_best, SELECTOR, unavailable_row
from .v3_focus import focused_operations
from .v3_journal import _decode, implementation_record
from .v3_shadow import FocusRequest, FocusProposal
from .v3_turbomq import canonical_json, fingerprint, decimal
from .weighted_representation import (VERSION, PROTOCOL_SHA256, WeightedContract, ClosedCallSites,
    build_graph, measure_weighted, verify_weighted_endpoint, require)

POLICY = 'six-component-crossing-seed-weighted-expansion-v1'


def weighted_focus(graph, parent):
    """Existing graph recipe with weight substitution, canonical disconnected filler."""
    request = FocusRequest.from_context(graph, parent, focus_count=6)
    owners = {a.entity_id: a.service_id for a in parent.assignments}
    component = graph.config.entity_to_component
    incidence = dict.fromkeys(request.component_ids, 0); edges = []
    for a, b, weight in graph.weighted_edges:
        x, y = component[a], component[b]
        if x != y: edges.append((x, y, weight))
        if owners[a] != owners[b]: incidence[x] += weight; incidence[y] += weight
    seed = min(incidence, key=lambda c: (-incidence[c], c))
    chosen = {seed}; steps = [{'chosen': seed, 'kind': 'crossing_weight_seed', 'scores': incidence}]
    while len(chosen) < 6:
        remaining = set(request.component_ids) - chosen
        links = {c: sum(w for a, b, w in edges if (a == c and b in chosen) or
                       (b == c and a in chosen)) for c in sorted(remaining)}
        selected = min(remaining, key=lambda c: (-links[c], c))
        chosen.add(selected)
        steps.append({'chosen': selected, 'kind': 'weight_into_selected_or_canonical_filler', 'scores': links})
    proof = {'policy': POLICY, 'parent_state_id': parent.state_id,
        'weighted_context_id': graph.context_id, 'steps': steps,
        'component_owners': {c.component_id: owners[c.entity_ids[0]] for c in graph.config.components}}
    return FocusProposal(tuple(sorted(chosen)), False).validate(request), proof


def expected_counts(config, parent, focus):
    owners = {a.entity_id: a.service_id for a in parent.assignments}
    by = {c.component_id: owners[c.entity_ids[0]] for c in config.components}
    from .search_profile import group_sizes
    k = len(config.service_ids)
    return {'move': len(focus) * (k - 1),
        'exchange': sum(by[a] != by[b] for a, b in combinations(focus, 2)),
        **{'group_move_' + str(n): sum(k - len({by[c] for c in group})
            for group in combinations(focus, n)) for n in group_sizes()}}


def scan_focus(contract, parent, proposal, *, seen_state_ids=(), edits_used=0):
    require(type(contract) is WeightedContract and contract.enabled, 'weighted_contract_required'); require_contract(contract)
    require(contract.hard_valid(parent) and contract.guard(parent), 'confirmed_valid_parent_required')
    require(type(edits_used) is int and 0 <= edits_used <= contract.edit_budget, 'invalid_edit_accounting')
    request = FocusRequest.from_context(contract.graph, parent, focus_count=6)
    proposal.validate(request)
    ops = tuple(focused_operations(request, proposal))
    actual_counts = Counter(kind for kind, _ in ops)
    expected = expected_counts(request.config, parent, proposal.focus_components)
    require(dict(actual_counts) == {k:v for k,v in expected.items() if v != 0}, 'focused_G1_domain_count_mismatch')
    ids = [operation_record(op, parent, request.config)['operation_id'] for _, op in ops]
    require(len(ids) == len(set(ids)), 'duplicate_focused_operation')
    parent_q = contract.progress_order(parent)
    require(parent_q == verify_weighted_endpoint(contract.graph, parent), 'independent_parent_score_mismatch')
    seen = set(seen_state_ids) | {parent.state_id}; rows = []; error = False
    for position, (kind, op) in enumerate(ops[:contract.scan_limit]):
        record = operation_record(op, parent, request.config)
        row = {**record, 'kind': kind, 'position': position, 'parent_q': parent_q,
            'child_state_id': None, 'q': None, 'gain': None, 'q_operands': None,
            'q_decimal': None, 'gain_decimal': None, 'hard_valid': False, 'guard': None,
            'progress': None, 'within_budget': edits_used + record['moved_components'] <= contract.edit_budget,
            'no_cycle': None, 'admissible': False, 'rejection_reasons': [], 'diagnostics': [],
            'evaluation_error': None, 'independently_verified': False}
        try:
            result = materialize(op, parent, request.config); child = result.candidate
            row['diagnostics'] = sorted(d.code for d in result.diagnostics)
            row['child_state_id'] = child.state_id if child is not None else None
            row['hard_valid'] = result.valid and contract.hard_valid(child)
            if row['hard_valid']:
                operands = measure_weighted(contract.graph, child)
                q = operands['q']
                require(q == verify_weighted_endpoint(contract.graph, child), 'independent_full_assignment_mismatch')
                row.update(q=q, gain=q-parent_q, q_operands=operands, q_decimal=decimal(q),
                    gain_decimal=decimal(q-parent_q), independently_verified=True,
                    guard=contract.guard(child), progress=contract.improves(q, parent_q),
                    no_cycle=child.state_id not in seen)
        except Exception as exc:
            row = unavailable_row(row, type(exc).__name__ + ': ' + str(exc)); error = True
        gates = ('hard_valid', 'guard', 'progress', 'within_budget', 'no_cycle')
        row['rejection_reasons'] = [k for k in gates if row[k] is False]
        if row['evaluation_error']: row['rejection_reasons'].append('evaluation_error')
        row['admissible'] = not row['evaluation_error'] and all(row[k] is True for k in gates)
        rows.append(row)
    exhausted = len(rows) == len(ops); complete = exhausted and not error
    table = {**table_fields(), 'protocol': VERSION, 'objective_version': VERSION, 'selector': SELECTOR,
        'scope': 'focus', 'focus': list(proposal.focus_components), 'contract_hash': contract.contract_hash,
        'weighted_context_id': contract.graph.context_id, 'parent_state_id': parent.state_id,
        'parent_q': parent_q, 'edits_used': edits_used, 'seen_state_ids': sorted(seen),
        'domain_size': len(ops), 'domain_counts': expected, 'domain_operation_ids': ids,
        'domain_exhausted': exhausted, 'complete': complete,
        'reason': 'evaluation_error' if error else 'domain_exhausted' if exhausted else 'scan_limit',
        'candidates': rows, 'selected': select_best(rows) if complete else None,
        'full_graph_effects': True, 'full_G1_scans': 0}
    table['candidate_table_hash'] = fingerprint(table)
    return table


def confirm(contract, parent, table, *, edits_used, revision):
    from .search_profile import require_binding
    require_contract(contract); require_binding(table.get('search_profile'))
    require(table['candidate_table_hash'] == fingerprint({k: v for k, v in table.items()
        if k != 'candidate_table_hash'}), 'candidate_table_hash_mismatch')
    require(table['complete'] and table['domain_exhausted'] and table['scope'] == 'focus'
        and table['contract_hash'] == contract.contract_hash
        and table['parent_state_id'] == parent.state_id and table['edits_used'] == edits_used
        and type(revision) is int and 1 <= revision <= contract.commit_limit,
        'complete_bound_focus_required')
    proposal = FocusProposal(tuple(table['focus']), False)
    request = FocusRequest.from_context(contract.graph, parent, focus_count=6)
    ids = [operation_record(op, parent, request.config)['operation_id']
           for _, op in focused_operations(request, proposal)]
    require(ids == table['domain_operation_ids'] == [r['operation_id'] for r in table['candidates']],
            'complete_focused_operations_required')
    row = table['selected']
    require(row is not None and row == select_best(table['candidates']), 'selected_maximum_required')
    op = operation_from_dict(row['operation'], request.config, parent, 'G1')
    actual = operation_record(op, parent, request.config)
    require(all(row[k] == v for k, v in actual.items()), 'operation_provenance_mismatch')
    result = materialize(op, parent, request.config); child = result.candidate
    require(result.valid and contract.hard_valid(child) and contract.guard(child)
        and child.state_id == row['child_state_id'] and child.state_id not in table['seen_state_ids']
        and edits_used + actual['moved_components'] <= contract.edit_budget, 'selected_child_constraints')
    before = verify_weighted_endpoint(contract.graph, parent)
    after = verify_weighted_endpoint(contract.graph, child)
    require(before == table['parent_q'] and after == row['q'] and after-before == row['gain']
        and contract.improves(after, before) and measure_weighted(contract.graph, child) == row['q_operands'],
        'selected_exact_endpoint_mismatch')
    return child, {'objective_version': VERSION, 'contract_hash': contract.contract_hash,
        'parent_state_id': parent.state_id, 'child_state_id': child.state_id, 'revision': revision,
        'parent_Q_w': before, 'Q_w': after, 'gain_Q_w': after-before,
        'operation': row['operation'], 'operation_id': row['operation_id'],
        'moved_components': actual['moved_components'], 'edit_count': edits_used + actual['moved_components'],
        'candidate_table_hash': table['candidate_table_hash'], 'independent_endpoint_verified': True,
        'LLM_credit': 0}


def run_project(name, contract, p0, *, enabled=False, persist=None, before_scan=None):
    require(enabled is True, 'experimental_weighted_opt_in_required')
    require(contract.hard_valid(p0) and contract.guard(p0), 'original_P0_validity_required')
    start = time.perf_counter(); cpu = time.process_time()
    current = p0; edits = 0; seen = {p0.state_id}
    states = [{'revision': 0, 'state': state_dict(p0), 'Q_w': contract.progress_order(p0)}]
    if persist: persist('P0', states[0])
    attempts = []
    for number in range(1, 4):
        if len(states)-1 >= contract.commit_limit or edits >= contract.edit_budget: break
        step = time.perf_counter()
        attempt = {'attempt': number, 'parent_state_id': current.state_id, 'edits_before': edits,
                   'outcome': 'failure_retained', 'focus_proof': None, 'table': None, 'commit': None}
        child = None; receipt = None
        try:
            proposal, proof = weighted_focus(contract.graph, current)
            attempt['focus_proof'] = proof
            if before_scan: before_scan(number, current.state_id)
            table = scan_focus(contract, current, proposal, seen_state_ids=seen, edits_used=edits)
            attempt['table'] = table
            if not table['complete']: attempt.update(outcome='incomplete_or_error_retained', error=table['reason'])
            elif table['selected'] is None: attempt['outcome'] = 'no_positive_admissible_gain_in_this_focus'
            else:
                child, receipt = confirm(contract, current, table, edits_used=edits, revision=len(states))
                attempt.update(outcome='committed', commit=receipt, child=state_dict(child))
        except Exception as exc:
            attempt.update(outcome='failure_retained', error=type(exc).__name__ + ': ' + str(exc))
            child = None
        attempt.update(seconds=time.perf_counter()-step,
            retained_state_id=child.state_id if child is not None else current.state_id,
            retained_revision=len(states) if child is not None else len(states)-1,
            edits_after=receipt['edit_count'] if child is not None else edits)
        # Persist the verified child record before advancing the in-memory parent.
        if persist:
            try: persist('attempt_' + str(number), attempt)
            except Exception as exc:
                attempt.update(outcome='persistence_failure_retained', error=type(exc).__name__ + ': ' + str(exc),
                    retained_state_id=current.state_id, retained_revision=len(states)-1, edits_after=edits,
                    commit=None, child=None)
                child = None
        attempts.append(attempt)
        if child is not None:
            current = child; edits = receipt['edit_count']; seen.add(child.state_id)
            states.append({'revision': len(states), 'state': state_dict(child), 'Q_w': receipt['Q_w']})
        if attempt['outcome'].endswith('retained'): break
    failure = any(a['outcome'].endswith('retained') for a in attempts)
    result = {'type': VERSION + '-trajectory', 'project': name, 'contract': contract.to_dict(),
        'weighted_context_id': contract.graph.context_id, 'states': states, 'attempts': attempts,
        'closed': 'failure_retained' if failure else 'bounded_schedule_complete',
        'last_confirmed_state_id': current.state_id, 'commits': len(states)-1,
        'component_movements': edits, 'decision_opportunities': len(attempts),
        'wall_seconds': time.perf_counter()-start, 'cpu_seconds': time.process_time()-cpu,
        'full_G1_scans': 0, 'live_model_calls': 0, 'LLM_credit': 0,
        'no_positive_focus_is_whole_project_optimum': False}
    if persist: persist('CLOSED', result)
    return result


def write_new(path, value):
    require(not path.exists(), 'existing_output_will_not_be_overwritten')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    with temporary.open('x', encoding='utf-8', newline='\n') as handle:
        handle.write(canonical_json(value) + '\n'); handle.flush(); os.fsync(handle.fileno())
    require(not path.exists(), 'existing_output_will_not_be_overwritten')
    os.replace(temporary, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--enable-static-site-weighted-development', action='store_true')
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    require(args.enable_static_site_weighted_development, 'experimental_weighted_opt_in_required')
    require(not args.output.exists(), 'output_directory_must_be_new')
    bundle = _decode(args.bundle.read_bytes())
    require(bundle['schema'] == VERSION + '-bundle' and len(bundle['projects']) == 3 and
        {p['name'] for p in bundle['projects']} == {'Plants', 'FlowChat', 'AcmeAir'}, 'all_three_original_projects_required')
    prepared = []
    for item in bundle['projects']:
        values = {}
        for kind in ('input', 'lexical'):
            record = item[kind]; raw = (args.bundle.parent / record['path']).read_bytes()
            require(hashlib.sha256(raw).hexdigest() == record['sha256'], 'bundle_input_hash_mismatch')
            values[kind] = raw
        original = _decode(values['input'])
        base = V3Contract.from_dict(context_from_record(original['context']), original['contract'])
        p0 = state_from_dict(original['parent'], base.context.config, base.context.preparation_id)
        require(original['edits_used'] == 0 and set(original['seen_state_ids']) == {p0.state_id}
            and base.edit_budget == 15 and original['source_implementation'] == implementation_record(base),
            'original_frozen_P0_or_implementation_mismatch')
        graph = build_graph(base.context, ClosedCallSites(values['lexical'].decode('utf-8')))
        contract = WeightedContract(base, graph, enabled=True)
        prepared.append((item['name'], contract, p0))
    args.output.mkdir(parents=True)
    for name, contract, _ in prepared:
        write_new(args.output/name/'WEIGHTED_GRAPH.json', contract.graph.to_dict())
        write_new(args.output/name/'CONTRACT.json', contract.to_dict())
    write_new(args.output/'GRAPHS_FROZEN_BEFORE_SCANS.json', {'version': VERSION,
        'protocol_sha256': PROTOCOL_SHA256, 'frozen_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'project_scans_so_far': 0, 'graphs': {n: c.graph.context_id for n, c, _ in prepared}})
    closure = []
    for name, contract, p0 in prepared:
        result = run_project(name, contract, p0, enabled=True,
            persist=lambda label, value, name=name: write_new(args.output/name/(label+'.json'), value))
        closure.append({'project': name, 'closed': result['closed'], 'commits': result['commits'],
            'movements': result['component_movements'], 'last_confirmed_state_id': result['last_confirmed_state_id'],
            'trace_sha256': hashlib.sha256((args.output/name/'CLOSED.json').read_bytes()).hexdigest()})
        print(canonical_json(closure[-1]), flush=True)
    write_new(args.output/'ALL_TRAJECTORIES_CLOSED.json', {'version': VERSION, 'projects': closure,
        'postrun_diagnostics_evaluated': False, 'LLM_credit': 0, 'live_model_calls': 0})


if __name__ == '__main__': main()
