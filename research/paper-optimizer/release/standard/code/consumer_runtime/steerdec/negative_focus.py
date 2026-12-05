"""Controller-owned complete negative supports; never operation/score prompt data.

The bounded positive language is separate from native enforcement. A caller must
establish native capability before reserving any request with changed format.
Historical contract hashes and empty-memory requests are never rewritten.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import inspect
from itertools import product
import json

from .pilot_proposals import state_dict
from .pilot_v2_protocol import materialize, operation_record
from .v3_focus import focused_operations
from .v3_shadow import FocusRequest, FocusProposal
from .v3_turbomq import canonical_json, fingerprint
from .v3_engine import select_best, SELECTOR
from .weighted_representation import WeightedContract, measure_weighted, verify_weighted_endpoint, require
from .weighted_pilot import expected_counts

VERSION = 'complete-negative-focus-positive-language-v1'
GATES = ('hard_valid', 'guard', 'progress', 'within_budget', 'no_cycle')


class CapabilityError(ValueError):
    pass


def evaluation_context(contract, parent, edits, seen):
    """Actual evaluation inputs, independent of campaign, attempt, clock and paths."""
    require(type(contract) is WeightedContract and contract.enabled, 'weighted_contract_required')
    require(type(edits) is int and 0 <= edits <= contract.edit_budget, 'invalid_edit_accounting')
    require(contract.hard_valid(parent) and contract.guard(parent), 'invalid_parent')
    # Function identities bind the numerical/grammar/gate path without binding
    # run_project's unused display callback or event/attempt identity.
    functions = (focused_operations, operation_record, materialize, select_best,
                 measure_weighted, verify_weighted_endpoint, WeightedContract.improves,
                 type(contract.base).hard_valid, type(contract.base).guard)
    return {'version': VERSION, 'preparation_id': parent.preparation_id,
        'parent_state_id': parent.state_id, 'assignment': state_dict(parent),
        'weighted_context_id': contract.graph.context_id,
        'weighted_edges': [list(e) for e in contract.graph.weighted_edges],
        'configuration': contract.graph.config.to_dict(),
        'objective_version': contract.to_dict()['objective_version'],
        'protocol_sha256': contract.to_dict()['protocol_sha256'],
        'semantics': {f.__module__+'.'+f.__qualname__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest()
                      for f in functions},
        'gate_dependency_sources': contract.base.to_dict()['source_fingerprints'],
        'occupancy': [contract.base.guard_min_service_size, contract.base.guard_max_service_size],
        'lexical_floor': contract.base.guard_min_lexical_s,
        'gain_rule': contract.to_dict()['gain_rule'], 'selector': SELECTOR,
        'scan_limit': contract.scan_limit,
        'remaining_movements': contract.edit_budget-edits,
        'seen_state_ids': sorted(set(seen) | {parent.state_id})}


def support(values, universe):
    require(type(values) in (list, tuple) and len(values) == 6 and
            all(type(v) is str for v in values) and len(set(values)) == 6 and
            set(values) <= set(universe), 'invalid_complete_six_component_support')
    return tuple(sorted(values))


def operation_coverage_key(context, row):
    """An operation is novel only relative to its complete evaluation context."""
    require(type(row.get('operation_id')) is str, 'operation_identity_required')
    return fingerprint(context), row['operation_id']


def validate_complete_table(table, contract, parent, edits, seen):
    """Validate controller table integrity and exhaustive G1 coverage; no scan.

    Rows originate in the unchanged exact engine. This authenticates all row
    identities, recorded gates and selector, without claiming to rescore them.
    """
    require(type(table) is dict and table.get('candidate_table_hash') ==
            fingerprint({k:v for k,v in table.items() if k != 'candidate_table_hash'}), 'corrupt_negative_table')
    request = FocusRequest.from_context(contract.graph, parent, focus_count=6)
    focus = support(table['focus'], request.component_ids)
    require(table['contract_hash'] == contract.contract_hash and
            table['parent_state_id'] == parent.state_id and
            table['weighted_context_id'] == contract.graph.context_id and
            table['objective_version'] == contract.to_dict()['objective_version'] and
            table['scope'] == 'focus' and table['selector'] == SELECTOR and
            table['edits_used'] == edits and table['seen_state_ids'] == sorted(set(seen)|{parent.state_id}) and
            table['full_graph_effects'] is True, 'negative_table_context_mismatch')
    if (table['complete'] is not True or table['domain_exhausted'] is not True or
            any(r.get('evaluation_error') for r in table['candidates'])):
        return False
    require(table['reason'] == 'domain_exhausted', 'negative_table_reason')
    ops = list(focused_operations(request, FocusProposal(focus, False)))
    records = [operation_record(op, parent, request.config) for _,op in ops]
    q0 = verify_weighted_endpoint(contract.graph, parent)
    require(table['parent_q'] == q0 and table['domain_size'] == len(records) == len(table['candidates']) and
            table['domain_operation_ids'] == [r['operation_id'] for r in records] and
            table['domain_counts'] == expected_counts(request.config, parent, focus), 'incomplete_negative_domain')
    for i, (record, row) in enumerate(zip(records, table['candidates'])):
        require(all(row[k] == v for k,v in record.items()) and row['position'] == i and
                row['kind'] == ops[i][0] and row['parent_q'] == q0 and
                row['within_budget'] == (edits+row['moved_components'] <= contract.edit_budget), 'negative_row_identity')
        if row['hard_valid']:
            require(row['independently_verified'] is True and row['q'] is not None and
                    row['q']-q0 == row['gain'] and row['progress'] == (row['gain'] > 0) and
                    row['no_cycle'] == (row['child_state_id'] not in set(seen)|{parent.state_id}), 'negative_row_gates')
        require(row['admissible'] == all(row[g] is True for g in GATES) and
                row['rejection_reasons'] == [g for g in GATES if row[g] is False], 'negative_row_admissibility')
    require(table['selected'] == select_best(table['candidates']), 'negative_selector_mismatch')
    return True


def validate_table(table, contract, parent, edits, seen):
    """Legacy negative certificate predicate; positive pools remain nonnegative."""
    return validate_complete_table(table, contract, parent, edits, seen) and table['selected'] is None


@dataclass(frozen=True)
class Certificate:
    episode: str
    attempt: int
    context_json: str
    table_json: str

    @property
    def context_id(self): return fingerprint(json.loads(self.context_json))

    @property
    def identity(self):
        return fingerprint({'episode':self.episode, 'attempt':self.attempt,
                            'context':self.context_json, 'table':self.table_json})

    @property
    def record(self):
        from .v3_journal import _decode
        table = _decode(self.table_json)
        return {'certificate_id':self.identity, 'episode':self.episode, 'source_attempt':self.attempt,
                'evaluation_context_id':self.context_id, 'full_table_hash':table['candidate_table_hash'],
                'focus':table['focus'], 'domain_size':table['domain_size']}


class NegativeMemory:
    """A fresh normal episode starts empty. Only its own earlier results qualify."""
    def __init__(self, episode):
        require(type(episode) is str and bool(episode), 'episode_identity_required')
        self.episode = episode
        self._records = []
        self._identities = {}

    def ingest(self, table, contract, parent, edits, seen, *, episode, attempt):
        require(episode == self.episode and type(attempt) is int and 1 <= attempt <= 2,
                'foreign_or_future_negative_memory')
        if not validate_table(table, contract, parent, edits, seen): return None
        cert = Certificate(episode, attempt, canonical_json(evaluation_context(contract,parent,edits,seen)), canonical_json(table))
        existing = [c for c in self._records if c.attempt == attempt]
        require(not existing or existing == [cert], 'conflicting_attempt_certificate')
        if not existing:
            self._records.append(cert)
            self._identities[attempt] = cert.identity
        return cert

    def applicable(self, contract, parent, edits, seen, *, next_attempt):
        from .v3_journal import _decode
        require(type(next_attempt) is int and 1 <= next_attempt <= 3, 'three_attempt_horizon_required')
        current = canonical_json(evaluation_context(contract,parent,edits,seen))
        result = []
        for cert in self._records:
            require(type(cert) is Certificate and cert.episode == self.episode and cert.attempt < next_attempt,
                    'corrupt_or_future_negative_memory')
            require(self._identities.get(cert.attempt) == cert.identity, 'corrupt_certificate_memory')
            table = _decode(cert.table_json)
            require(table.get('candidate_table_hash') == fingerprint({k:v for k,v in table.items() if k != 'candidate_table_hash'}),
                    'corrupt_negative_memory')
            # Validate internal binding even for stale certificates. Stale data
            # is inapplicable; malformed data must never be silently ignored.
            context = json.loads(cert.context_json)
            require(context['parent_state_id'] == table['parent_state_id'] and
                    context['weighted_context_id'] == table['weighted_context_id'] and
                    context['seen_state_ids'] == table['seen_state_ids'], 'corrupt_certificate_binding')
            if cert.context_json == current:
                require(validate_table(table,contract,parent,edits,seen), 'nonnegative_certificate')
                result.append(cert)
        if len({tuple(c.record['focus']) for c in result}) > 2:
            raise CapabilityError('current_three_attempt_scope_exceeded')
        return result


def build_schema(base_schema, universe, forbidden):
    """Positive first-outside-position disjunction, at most 36 tuple branches."""
    require(type(universe) in (list, tuple) and all(type(x) is str for x in universe) and
            len(set(universe)) == len(universe) >= 6, 'invalid_component_universe')
    U = set(universe)
    blocks = sorted({support(b, U) for b in forbidden})
    from .focus_output_contract import empty_focus, unmasked_schema
    if not blocks: return unmasked_schema(universe)
    if len(blocks) > 2:
        from .context_negative_memory import extended_schema
        return extended_schema(universe, blocks)
    definitions, names, branches = {}, {}, []
    def ref(values):
        key = tuple(sorted(values))
        if key not in names:
            name = 'c'+str(len(names)); names[key] = name
            definitions[name] = {'type':'string', 'enum':list(key)}
        return {'$ref':'#/definitions/'+names[key]}
    for positions in product(range(6), repeat=len(blocks)):
        allowed = []
        for position in range(6):
            values = set(U)
            for block, first in zip(blocks, positions):
                if position < first: values.intersection_update(block)
                elif position == first: values.difference_update(block)
            if not values: break
            allowed.append(ref(values))
        if len(allowed) == 6:
            branches.append({'type':'array', 'items':allowed, 'minItems':6,
                             'maxItems':6, 'additionalItems':False})
    abstain = {'type':'object', 'additionalProperties':False,
        'properties':{'abstain':{'const':True}, 'focus':empty_focus()},
        'required':['abstain','focus']}
    choices = [abstain]
    if branches:
        choices.append({'type':'object', 'additionalProperties':False,
            'properties':{'abstain':{'const':False}, 'focus':{'anyOf':branches}},
            'required':['abstain','focus']})
    return {'$schema':'http://json-schema.org/draft-07/schema#',
            'definitions':definitions, 'anyOf':choices}


def apply_format(payload, universe, certificates):
    """Only format changes. This does not assert native capability."""
    result = deepcopy(payload)
    result['format'] = build_schema(payload['format'], universe, [c.record['focus'] for c in certificates])
    return result, {'language_version':VERSION, 'old_format_sha256':fingerprint(payload['format']),
        'new_format_sha256':fingerprint(result['format']), 'certificates':[c.record for c in certificates],
        'changed_fields':[k for k in payload if payload[k] != result[k]],
        'format_bytes':len(canonical_json(result['format']).encode()),
        'body_bytes':len(canonical_json(result).encode())}


def reject_forbidden(proposal, certificates):
    """Defense in depth after the established strict host response parser."""
    if not proposal.abstain and any(set(proposal.focus_components) == set(c.record['focus']) for c in certificates):
        raise CapabilityError('NATIVE_ENFORCEMENT_DEFECT:forbidden_completed_support')


def require_native(receipt, format_value):
    from .focus_output_contract import REVISION
    if not receipt or receipt.get('status') != 'PASS' or receipt.get('format_sha256') != fingerprint(format_value) or receipt.get('output_contract_revision') != REVISION:
        raise CapabilityError('NATIVE_ENFORCEMENT_UNESTABLISHED:before_reservation')
