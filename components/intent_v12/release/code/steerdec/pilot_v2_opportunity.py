"""Bounded post-lock G1 measurement primitives. No proposer or decision imports.

Only pilot_v2_diagnostics invokes this module in production, from reconstructed
closed evidence. Enumeration is audit work, never an executable repair policy.
"""
from itertools import combinations
from math import comb, isfinite
from time import monotonic

from .pilot_metrics import measure, progress_checks
from .pilot_proposals import TransferOperation, ExchangeOperation, state_dict
from .pilot_runtime import fingerprint
from .pilot_v2_protocol import GroupMove, materialize, operation_record, GROUP_VERSION

G1_VERSION = 'steerdec-v2.0.1-g1-opportunity-v1'
REACHABILITY_VERSION = 'steerdec-v2.0.1-speculative-reachability-v1'
DOMAIN_VERSION = 'steerdec-v2.0.1-canonical-g1-domain-v1'
MAX_OPERATIONS = 100_000
MAX_SECONDS = 30.0
TYPES = ('move', 'exchange', 'group_move_2', 'group_move_3')
COUNTS = ('generated', 'assessed', 'assessable', 'hard_valid', 'permitted_state_change',
          'global_progress_feasible', 'strict_target_feasible')
UNKNOWN = 'unknown'


def _domain(config, parent):
    parts = tuple(sorted(c.component_id for c in config.components))
    membership = {a.entity_id: a.service_id for a in parent.assignments}
    owners = {c.component_id: membership[c.entity_ids[0]] for c in config.components}
    return parts, tuple(sorted(config.service_ids)), owners


def domain_counts(config, parent):
    """Exact grammar size without enumerating or assessing alternative states."""
    parts, services, owners = _domain(config, parent)
    sizes = [sum(owners[c] == s for c in parts) for s in services]
    n = len(parts)
    return {'move': n * (len(services)-1),
            'exchange': comb(n, 2) - sum(comb(k, 2) for k in sizes),
            **{'group_move_'+str(k): sum(comb(n-size, k) for size in sizes) for k in (2, 3)}}


def operations(config, parent):
    """Enumeration sequence: type, ascending component tuple, ascending destination.

    Co-location components are disjoint atomic units. Independence means distinct
    components, not graph disconnection. Hard separation/nonempty constraints are
    checked by the unchanged materializer, without filtering the candidate domain.
    """
    parts, services, owners = _domain(config, parent)
    for component in parts:
        for destination in services:
            if destination != owners[component]:
                yield 'move', TransferOperation(component, destination)
    for a, b in combinations(parts, 2):
        if owners[a] != owners[b]:
            yield 'exchange', ExchangeOperation(a, b)
    for size in (2, 3):
        for selected in combinations(parts, size):
            for destination in services:
                if all(owners[c] != destination for c in selected):
                    yield 'group_move_'+str(size), GroupMove(selected, destination)


def _operands(metrics, target):
    return {'c': metrics.c, 'S': metrics.S, 'b': metrics.boundary(target)}


def _existence(count, complete):
    return True if count else False if complete else UNKNOWN


def scan(context, parent, anchor, p0, target, *, proposals=(),
         max_operations=MAX_OPERATIONS, max_seconds=MAX_SECONDS, clock=monotonic):
    """Measure one G1 step; all terminal operands use original anchor and P0.

    `assessed` includes hard-invalid outcomes; `assessable` requires all terminal
    metrics. A metric-unavailable exhausted domain is not a complete feasibility
    measurement. No diagnosis/citation requirements or repeat history are invented
    for hypothetical operations. The existing legal-operation and terminal gates
    alone define the diagnostic set. Resource limits never depend on findings.
    """
    start = clock()
    result = {'version': G1_VERSION, 'candidate_domain_version': DOMAIN_VERSION, 'candidate_domain_id': None,
        'grammar_version': GROUP_VERSION, 'decision_authority': False,
        'label': 'POST-HOC DIAGNOSTIC', 'status': 'running', 'complete': False,
        'domain_exhausted': False, 'reason': None, 'exception': None,
        'limits': {'max_operations': max_operations, 'max_seconds': max_seconds},
        'parent_state': state_dict(parent), 'anchor_state': state_dict(anchor),
        'p0_state_id': p0.state_id, 'target_id': target,
        'counts_by_type': {t: dict.fromkeys(COUNTS, 0) for t in TYPES},
        'totals': dict.fromkeys(COUNTS, 0), 'domain_counts': None,
        'first_unassessed_position': None, 'first_unassessed_operation': None,
        'witness_order': 'first: canonical position; best: (c, -S, b, canonical position)',
        'witnesses': {}, 'proposal_hits': {p['attempt_id']: {'operation': False, 'endpoint': False}
                                         for p in proposals}}
    best_keys = {}; unavailable = False; position = 0
    try:
        if (type(max_operations) is not int or max_operations < 0 or
                type(max_seconds) not in (int, float) or not isfinite(max_seconds) or max_seconds < 0):
            raise ValueError('Invalid diagnostic limits')
        result['domain_counts'] = domain_counts(context.config, parent)
        result['candidate_domain_id'] = fingerprint({'version': DOMAIN_VERSION,
            'config': context.config.to_dict(), 'parent_state_id': parent.state_id})
        total = sum(result['domain_counts'].values())
        a, initial, working = [measure(context, s) for s in (anchor, p0, parent)]
        result['anchor_operands'] = _operands(a, target)
        result['parent_operands'] = _operands(working, target)
        result['p0_operands'] = _operands(initial, target)
        if not a.available or not initial.available or not working.available:
            raise ValueError('Original or parent metric unavailable')
        iterator = iter(operations(context.config, parent))
        while position < total:
            result['first_unassessed_position'] = position  # zero-based canonical position
            result['first_unassessed_operation'] = None
            if result['totals']['generated'] >= max_operations:
                result['reason'] = 'operation_limit'; break
            if clock()-start >= max_seconds:
                result['reason'] = 'time_limit'; break
            kind, operation = next(iterator)
            counts = result['counts_by_type'][kind]
            def increment(key):
                counts[key] += 1
                result['totals'][key] += 1
            increment('generated')
            result['first_unassessed_operation'] = operation.to_dict()
            if clock()-start >= max_seconds:
                result['reason'] = 'time_limit'; break
            materialized = materialize(operation, parent, context.config)
            child = materialized.candidate
            metric = measure(context, child) if materialized.valid else None
            increment('assessed')
            if materialized.valid:
                increment('hard_valid')
                changing = child.state_id != parent.state_id and child.state_id != anchor.state_id
                if changing:
                    increment('permitted_state_change')
                if metric.available:
                    increment('assessable')
                    global_ok = changing and all(progress_checks(a, metric, initial).values())
                    if global_ok:
                        increment('global_progress_feasible')
                    if global_ok and metric.boundary(target) < a.boundary(target):
                        increment('strict_target_feasible')
                        record = operation_record(operation, parent, context.config)
                        witness = {**record, 'canonical_position': position,
                            'anchor_state_id': anchor.state_id, 'candidate_state_id': child.state_id,
                            'anchor': _operands(a, target), 'parent': _operands(working, target),
                            'candidate': _operands(metric, target), 'p0_S': initial.S,
                            'audit_only': True}
                        pair = result['witnesses'].setdefault(kind, {'first': witness, 'best': witness})
                        key = (metric.c, -metric.S, metric.boundary(target), position)
                        if kind not in best_keys or key < best_keys[kind]:
                            best_keys[kind] = key; pair['best'] = witness
                        for proposal in proposals:
                            hit = result['proposal_hits'][proposal['attempt_id']]
                            hit['operation'] |= proposal.get('operation_id') == record['operation_id']
                            hit['endpoint'] |= proposal.get('candidate_state_id') == child.state_id
                else:
                    unavailable = True
            position += 1
        result['domain_exhausted'] = position == total
        result['complete'] = result['domain_exhausted'] and not unavailable
        if result['domain_exhausted']:
            result['first_unassessed_position'] = None
            result['first_unassessed_operation'] = None
            result['reason'] = 'metric_unavailable' if unavailable else 'domain_exhausted'
        result['status'] = 'complete' if result['complete'] else 'incomplete'
    except Exception as exc:
        result.update(status='unavailable', reason='diagnostic_exception', exception=type(exc).__name__)
    result['elapsed_seconds'] = max(0.0, clock()-start)
    count = result['totals']['strict_target_feasible']
    result['any_strict_g1_opportunity'] = _existence(count, result['complete'])
    group_count = sum(result['counts_by_type'][t]['strict_target_feasible'] for t in TYPES[2:])
    result['strict_group_move_count'] = group_count
    result['any_strict_group_move_opportunity'] = _existence(group_count, result['complete'])
    result['interpretation'] = ('strict opportunities observed' if count else
        'no strict G1 opportunity in the complete domain' if result['complete'] else
        'none observed in the assessed prefix; absence unknown')
    for hit in result['proposal_hits'].values():
        for field in ('operation', 'endpoint'):
            hit[field] = _existence(hit[field], result['complete'])
    return result


def speculative_reachability(context, speculative, anchor, p0, target, **options):
    if speculative is None:
        return {'version': REACHABILITY_VERSION, 'applicability': 'not_applicable',
            'complete': False, 'reason': 'no_locked_speculative_parent', 'totals': None,
            'counts_by_type': None, 'one_step_anchor_terminal_reachable': 'not_applicable',
            'bounded_one_step_dead_end': 'not_applicable', 'decision_authority': False}
    result = scan(context, speculative, anchor, p0, target, **options)
    result.update(version=REACHABILITY_VERSION,
        applicability='unavailable' if result['status'] == 'unavailable' else 'applicable',
        depth=1, terminal_reference='original confirmed anchor, original P0 and fixed original target')
    count = result['totals']['strict_target_feasible']
    result['anchor_terminal_feasible_count'] = count
    result['hard_valid_continuation_count'] = result['totals']['hard_valid']
    result['one_step_anchor_terminal_reachable'] = _existence(count, result['complete'])
    result['bounded_one_step_dead_end'] = False if count else True if result['complete'] else UNKNOWN
    return result
