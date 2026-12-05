"""P3 exact owned-parent assessment; reference semantics remain in P1.

Only generated legal whole-component moves enter the fast materializer. The
parent is fully checked by the reference gates first. Independent P1 recount
and the original accepted-endpoint confirmation remain separate algorithms.
"""
from collections import Counter
from .search_profile import require_contract, table_fields
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType
import hashlib
import json

from .pilot_contracts import PilotState, Assignment, MustSeparate
from .user_intent import UserAssignmentRules, check_constraints
from .pilot_proposals import TransferOperation, ExchangeOperation
from .pilot_v2_protocol import GroupMove
from .v3_engine import select_best, SELECTOR, unavailable_row
from .v3_focus import focused_operations
from .v3_shadow import FocusRequest
from .v3_turbomq import fingerprint, decimal
from .weighted_representation import (VERSION, WeightedContract, measure_weighted,
    verify_weighted_endpoint, require)
from .weighted_pilot import expected_counts
from .weighted_assessment_p1 import ParentMaps, Subphases

IMPLEMENTATION = 'STEERDEC_PERFORMANCE_P3_EXACT_HOST_V1'


def implementation_identity():
    directory = Path(__file__).parent
    raw = (directory/'performance_p3_freeze.json').read_bytes()
    manifest = json.loads(raw)
    require(manifest['implementation'] == IMPLEMENTATION, 'P3_implementation_identity')
    required = {'weighted_assessment_p3.py', 'weighted_assessment_p1.py',
                'weighted_episode_protocol.py', 'verifier_refinement.py',
                'exact_owned_cache.py', 'vgr_assessment.py', 'medium_capacity.py',
                'negative_focus.py', 'user_intent.py',
                'pilot_v2_protocol.py', 'search_profile.py', 'v3_focus.py', 'weighted_pilot.py', 'weighted_representation.py'}
    require(set(manifest['files']) == required, 'P3_dispatch_closure')
    for name, expected in manifest['files'].items():
        require(hashlib.sha256((directory/name).read_bytes()).hexdigest() == expected,
                'P3_implementation_changed:'+name)
    return hashlib.sha256(raw).hexdigest()


class PreparedAssessment:
    """One owned assessment, discarded on every parent/focus/budget transition."""
    @classmethod
    def prepare(cls, contract, parent):
        self = cls()
        self.contract = contract
        self.parent = parent
        self.config = contract.graph.config
        degrees = dict.fromkeys(self.config.entity_ids, 0)
        incident = {e: [] for e in self.config.entity_ids}
        edges = tuple(contract.graph.weighted_edges)
        for i, (a, b, weight) in enumerate(edges):
            degrees[a] += weight; degrees[b] += weight
            incident[a].append(i); incident[b].append(i)
        self.maps = ParentMaps(implementation_identity(), contract.contract_hash,
            contract.graph.context_id, parent.state_id, parent.preparation_id,
            tuple(self.config.entity_ids), tuple(self.config.service_ids), edges,
            MappingProxyType(degrees),
            MappingProxyType({c.component_id: tuple(c.entity_ids) for c in self.config.components}),
            MappingProxyType({a.entity_id: a.service_id for a in parent.assignments}))
        self.incident = MappingProxyType({e: tuple(ids) for e, ids in incident.items()})
        self.separated = tuple((c.entity_a, c.entity_b) for c in self.config.constraints if type(c) is MustSeparate)
        self.user_rules = tuple(c for c in self.config.constraints if type(c) is UserAssignmentRules)
        self.base = measure_weighted(contract.graph, parent)
        return self

    def record(self, operation):
        return self.maps.record(operation)

    def verify(self, state):
        # This unchanged full V/retained recount never reads delta operands.
        return self.maps.verify(state)

    def materialize_generated(self, record):
        # This private method only receives records from focused_operations.
        # Fully validated parent + whole components + known destination preserve
        # exact universe/uniqueness/co-location; constraints and occupancy can fail.
        destinations = {e: record['destination_services'][c]
                        for c in record['component_ids'] for e in self.maps.components[c]}
        require(destinations and all(self.maps.owners[e] != s for e, s in destinations.items()),
                'P3_generated_operation_precondition')
        owners = dict(self.maps.owners)
        owners.update(destinations)  # all sources read before any destination write
        child = PilotState(self.parent.preparation_id, tuple(
            Assignment(a.entity_id, destinations[a.entity_id]) if a.entity_id in destinations else a
            for a in self.parent.assignments))
        sizes = {s: self.base['services'][s]['entities'] for s in self.maps.service_ids}
        for e, target in destinations.items():
            sizes[self.maps.owners[e]] -= 1; sizes[target] += 1
        diagnostics = []
        if any(n == 0 for n in sizes.values()): diagnostics.append('empty_service')
        diagnostics.extend('must_separate' for a, b in self.separated if owners[a] == owners[b])
        for rules in self.user_rules:
            diagnostics.extend(v['code'] for v in check_constraints(owners, rules))
        return child, sorted(diagnostics), owners, sizes, tuple(destinations)

    def primary(self, owners, sizes, moved):
        rows = {s: {k: v for k, v in self.base['services'][s].items() if k in ('L','B')}
                for s in self.maps.service_ids}
        cut = self.base['crossing_weight']
        touched = {i for e in moved for i in self.incident[e]}
        for i in sorted(touched):
            a, b, w = self.maps.edges[i]
            old_a, old_b = self.maps.owners[a], self.maps.owners[b]
            new_a, new_b = owners[a], owners[b]
            if old_a == old_b: rows[old_a]['L'] -= w
            else:
                rows[old_a]['B'] -= w; rows[old_b]['B'] -= w; cut -= w
            if new_a == new_b: rows[new_a]['L'] += w
            else:
                rows[new_a]['B'] += w; rows[new_b]['B'] += w; cut += w
        for s, row in rows.items():
            row['entities'] = sizes[s]
            row['volume'] = 2*row['L']+row['B']
            row['CF'] = Fraction(2*row['L'], row['volume']) if row['L'] else Fraction(0)
        total = self.base['total_edge_weight']
        require(all(r['L'] >= 0 and r['B'] >= 0 for r in rows.values()) and
            sum(r['L'] for r in rows.values())+cut == total and
            sum(r['B'] for r in rows.values()) == 2*cut and
            sum(r['volume'] for r in rows.values()) == 2*total, 'weighted_bookkeeping_failure')
        return {'objective_version': VERSION, 'K': len(rows), 'total_edge_weight': total,
            'crossing_weight': cut, 'services': rows,
            'q': sum((r['CF'] for r in rows.values()), Fraction(0))}

    def guard_valid(self, sizes):
        base = self.contract.base
        require(base.guard_min_lexical_s is None, 'P3_exact_occupancy_guard_only')
        return all(base.guard_min_service_size <= n <= base.guard_max_service_size for n in sizes.values())


def scan_focus(contract, parent, proposal, *, seen_state_ids=(), edits_used=0, timings=None):
    """Same complete scientific table; delta primary plus independent P1 recount."""
    timer = timings if timings is not None else Subphases()
    with timer.phase('parent_preparation'):
        require(type(contract) is WeightedContract and contract.enabled, 'weighted_contract_required'); require_contract(contract)
        require(contract.hard_valid(parent) and contract.guard(parent), 'confirmed_valid_parent_required')
        require(type(edits_used) is int and 0 <= edits_used <= contract.edit_budget, 'invalid_edit_accounting')
        request = FocusRequest.from_context(contract.graph, parent, focus_count=6)
        proposal.validate(request)
        ops = tuple(focused_operations(request, proposal))
        actual_counts = Counter(kind for kind, _ in ops)
        expected = expected_counts(request.config, parent, proposal.focus_components)
        require(dict(actual_counts) == {k:v for k,v in expected.items() if v != 0}, 'focused_G1_domain_count_mismatch')
        prepared = PreparedAssessment.prepare(contract, parent)
        records = tuple(prepared.record(op) for _, op in ops)
        ids = [record['operation_id'] for record in records]
        require(len(ids) == len(set(ids)), 'duplicate_focused_operation')
        parent_q = prepared.base['q']
        # The reference parent check is inexpensive once per assessment and is
        # intentionally retained, as is the complete accepted-endpoint confirm.
        require(parent_q == verify_weighted_endpoint(contract.graph, parent), 'independent_parent_score_mismatch')
        seen = set(seen_state_ids) | {parent.state_id}; rows = []; error = False
    for position, (kind, op) in enumerate(ops[:contract.scan_limit]):
        with timer.phase('candidate_construction'):
            record = records[position]
            row = {**record, 'kind': kind, 'position': position, 'parent_q': parent_q,
                'child_state_id': None, 'q': None, 'gain': None, 'q_operands': None,
                'q_decimal': None, 'gain_decimal': None, 'hard_valid': False, 'guard': None,
                'progress': None, 'within_budget': edits_used + record['moved_components'] <= contract.edit_budget,
                'no_cycle': None, 'admissible': False, 'rejection_reasons': [], 'diagnostics': [],
                'evaluation_error': None, 'independently_verified': False}
        try:
            with timer.phase('candidate_construction'):
                child, diagnostics, owners, sizes, moved = prepared.materialize_generated(record)
                row['diagnostics'] = diagnostics
                row['child_state_id'] = child.state_id
                row['hard_valid'] = not diagnostics
            if row['hard_valid']:
                with timer.phase('primary_scoring'):
                    operands = prepared.primary(owners, sizes, moved)
                    q = operands['q']
                with timer.phase('independent_verification'):
                    require(q == prepared.verify(child), 'independent_full_assignment_mismatch')
                with timer.phase('candidate_gates_and_display'):
                    row.update(q=q, gain=q-parent_q, q_operands=operands, q_decimal=decimal(q),
                        gain_decimal=decimal(q-parent_q), independently_verified=True,
                        guard=prepared.guard_valid(sizes), progress=contract.improves(q, parent_q),
                        no_cycle=child.state_id not in seen)
        except Exception as exc:
            row = unavailable_row(row, type(exc).__name__ + ': ' + str(exc)); error = True
        with timer.phase('table_assembly'):
            gates = ('hard_valid', 'guard', 'progress', 'within_budget', 'no_cycle')
            row['rejection_reasons'] = [k for k in gates if row[k] is False]
            if row['evaluation_error']: row['rejection_reasons'].append('evaluation_error')
            row['admissible'] = not row['evaluation_error'] and all(row[k] is True for k in gates)
            rows.append(row)
    with timer.phase('table_assembly'):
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


def evaluate(contract, parent, proposal, seen, edits):
    # The table's domain comes from the unchanged iterator and exact record
    # implementation. Avoid constructing an identical domain a second time.
    from .weighted_episode_protocol import VERSION as EPISODE_VERSION
    table = scan_focus(contract, parent, proposal, seen_state_ids=seen, edits_used=edits)
    from .search_profile import table_fields
    lock = {**table_fields(), 'protocol': EPISODE_VERSION, 'parent_state_id': parent.state_id,
            'contract_hash': table['contract_hash'], 'focus': list(proposal.focus_components),
            'operation_ids': list(table['domain_operation_ids'])}
    return {**lock, 'domain_hash': fingerprint(lock)}, table
