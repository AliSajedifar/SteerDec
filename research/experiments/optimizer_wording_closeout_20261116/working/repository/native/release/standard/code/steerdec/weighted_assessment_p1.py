"""P1 exact candidate assessment; no inference, persistence or commit authority.

The unchanged weighted_pilot module is the reference and accepted-endpoint
implementation. Its contract/source hashes continue to identify those reference
semantics, not this accelerated implementation. This module and its dispatch are
authenticated separately by performance_p1_freeze.json and the outer run freeze.
"""
from collections import Counter
from .search_profile import require_contract, table_fields
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from types import MappingProxyType
import hashlib
import json
import time

from .pilot_proposals import TransferOperation, ExchangeOperation
from .pilot_v2_protocol import GroupMove, GROUP_VERSION, group_version, materialize
from .v3_engine import select_best, SELECTOR, unavailable_row
from .v3_focus import focused_operations
from .v3_shadow import FocusRequest
from .v3_turbomq import fingerprint, decimal
from .weighted_representation import (VERSION, WeightedContract, measure_weighted,
    verify_weighted_endpoint, require)
from .weighted_pilot import expected_counts

IMPLEMENTATION = 'STEERDEC_PERFORMANCE_P1_EXACT_HOST_V1'


def implementation_identity():
    """Fail closed on changed P1 arithmetic or dispatch; no stale source cache."""
    directory = Path(__file__).parent
    raw = (directory / 'performance_p1_freeze.json').read_bytes()
    manifest = json.loads(raw)
    require(manifest['implementation'] == IMPLEMENTATION, 'P1_implementation_identity')
    require(set(manifest['files']) == {
        'weighted_assessment_p1.py', 'weighted_episode_protocol.py',
        'pilot_v2_protocol.py', 'search_profile.py', 'v3_focus.py', 'weighted_pilot.py', 'weighted_representation.py'}, 'P1_dispatch_closure')
    for name, expected in manifest['files'].items():
        require(hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected,
                'P1_implementation_changed:' + name)
    return hashlib.sha256(raw).hexdigest()


class Subphases:
    """Optional owned cumulative counters, never part of a scientific payload."""
    def __init__(self):
        self.values = {}

    @contextmanager
    def phase(self, name):
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            yield
        finally:
            row = self.values.setdefault(name, {'calls': 0, 'wall_seconds': 0., 'cpu_seconds': 0.})
            row['calls'] += 1
            row['wall_seconds'] += time.perf_counter() - wall
            row['cpu_seconds'] += time.process_time() - cpu


@dataclass(frozen=True)
class ParentMaps:
    """An owned snapshot, local to one assessment; never retained across parents."""
    implementation_sha256: str
    contract_hash: str
    graph_id: str
    parent_id: str
    preparation_id: str
    entity_ids: tuple
    service_ids: tuple
    edges: tuple
    degrees: object
    components: object
    owners: object

    @classmethod
    def prepare(cls, contract, parent):
        graph = contract.graph
        degrees = dict.fromkeys(graph.config.entity_ids, 0)
        # WeightedGraph admits unique canonical undirected nonself positive
        # Python-int edges. Each endpoint receives one incident weight.
        for a, b, weight in graph.weighted_edges:
            degrees[a] += weight
            degrees[b] += weight
        return cls(implementation_identity(), contract.contract_hash, graph.context_id,
            parent.state_id, graph.preparation_id, tuple(graph.config.entity_ids),
            tuple(graph.config.service_ids), tuple(graph.weighted_edges),
            MappingProxyType(degrees),
            MappingProxyType({c.component_id: tuple(c.entity_ids) for c in graph.config.components}),
            MappingProxyType({a.entity_id: a.service_id for a in parent.assignments}))

    def record(self, operation):
        """Exact operation_record fields/order using immutable parent maps."""
        ids = (operation.component_ids if type(operation) is GroupMove else
               (operation.component_id,) if type(operation) is TransferOperation else
               (operation.component_a, operation.component_b))
        sources = {c: self.owners[self.components[c][0]] for c in ids}
        destinations = ({c: operation.to_service_id for c in ids} if type(operation) is not ExchangeOperation else
                        {ids[0]: sources[ids[1]], ids[1]: sources[ids[0]]})
        entities = sorted(e for c in ids for e in self.components[c])
        core = {'operation': operation.to_dict(), 'parent_state_id': self.parent_id,
                'grammar_version': group_version(operation) if type(operation) is GroupMove else 'pilot-t3-json-v1'}
        return {**core, 'operation_id': fingerprint(core), 'component_ids': sorted(ids),
                'affected_entity_ids': entities, 'source_services': sources, 'destination_services': destinations,
                'moved_components': len(ids), 'moved_entities': len(entities)}

    def recount(self, state):
        """Independent V/retained recount, not the primary L/B accumulation.

        Candidates are already fully validated by the unchanged scanner gates.
        Python integers have no fixed-width overflow; no float aggregation occurs.
        Zero-volume and positive-volume/zero-internal services both contribute 0.
        """
        require(state.preparation_id == self.preparation_id, 'weighted_state_preparation_mismatch')
        owners = {a.entity_id: a.service_id for a in state.assignments}
        volume = dict.fromkeys(self.service_ids, 0)
        retained = dict.fromkeys(self.service_ids, 0)
        entities = dict.fromkeys(self.service_ids, 0)
        for entity in self.entity_ids:
            service = owners[entity]
            volume[service] += self.degrees[entity]
            entities[service] += 1
        for a, b, weight in self.edges:
            if owners[a] == owners[b]:
                retained[owners[a]] += 2 * weight
        services = {s: {'L': retained[s] // 2, 'B': volume[s] - retained[s],
            'entities': entities[s], 'volume': volume[s],
            'CF': Fraction(retained[s], volume[s]) if volume[s] else Fraction(0)}
            for s in self.service_ids}
        return {'objective_version': VERSION, 'K': len(services),
            'total_edge_weight': sum(self.degrees.values()) // 2,
            'crossing_weight': sum(row['B'] for row in services.values()) // 2,
            'services': services,
            'q': sum((row['CF'] for row in services.values()), Fraction(0))}

    def verify(self, state):
        return self.recount(state)['q']


def scan_focus(contract, parent, proposal, *, seen_state_ids=(), edits_used=0, timings=None):
    """Same complete scientific table as the reference, with P1 verification."""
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
        prepared = ParentMaps.prepare(contract, parent)
        records = tuple(prepared.record(op) for _, op in ops)
        ids = [record['operation_id'] for record in records]
        require(len(ids) == len(set(ids)), 'duplicate_focused_operation')
        parent_q = contract.progress_order(parent)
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
                result = materialize(op, parent, request.config); child = result.candidate
                row['diagnostics'] = sorted(d.code for d in result.diagnostics)
                row['child_state_id'] = child.state_id if child is not None else None
                row['hard_valid'] = result.valid and contract.hard_valid(child)
            if row['hard_valid']:
                with timer.phase('primary_scoring'):
                    operands = measure_weighted(contract.graph, child)
                    q = operands['q']
                with timer.phase('independent_verification'):
                    require(q == prepared.verify(child), 'independent_full_assignment_mismatch')
                with timer.phase('candidate_gates_and_display'):
                    row.update(q=q, gain=q-parent_q, q_operands=operands, q_decimal=decimal(q),
                        gain_decimal=decimal(q-parent_q), independently_verified=True,
                        guard=contract.guard(child), progress=contract.improves(q, parent_q),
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
