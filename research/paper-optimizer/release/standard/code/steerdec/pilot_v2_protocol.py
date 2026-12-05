"""V2.0 teacher-free contracts. Exact proposals only; no candidate enumeration.

Diagnosis validates provenance, not claim entailment. Numerical terminal gates
use the unchanged V1 metrics and epsilon. Registered service labels retain their
V1 identity; normalization never renames services or repairs a proposal.
"""
from dataclasses import dataclass
import json

from .pilot_contracts import Assignment, PilotState, validate_pilot_candidate
from .pilot_metrics import EPSILON, METRIC_POLICY, measure, progress_checks
from .pilot_proposals import (PilotPatch, TransferOperation, ExchangeOperation,
    MaterializationResult, materialize_patch, parse_patch, _decode, _diagnostic,
    diagnostic_dict, state_dict)
from .pilot_runtime import canonical_json, fingerprint

LEGACY_PROTOCOL = 'steerdec-v2.0-teacher-free-linear-2'
LEGACY_PROMPT_VERSION = 'steerdec-v2.0-diagnosis-exact-proposal-v1'
LEGACY_SCHEMA_VERSION = 'steerdec-v2.0-native-response-v1'
LEGACY_FEEDBACK_VERSION = 'steerdec-v2.0-verified-rejection-v1'
PROTOCOL = 'steerdec-v2.0.1-teacher-free-linear-2'
PROMPT_VERSION = 'steerdec-v2.0.1-repair-working-state-v2'
SCHEMA_VERSION = 'steerdec-v2.0.1-native-response-v2'
READABLE_PROTOCOLS = (LEGACY_PROTOCOL, PROTOCOL)
DIAGNOSIS_VERSION = 'steerdec-v2.0-supplied-evidence-required-v1'
SELECTOR_VERSION = 'steerdec-v2.0-max-entity-boundary-canonical-id-v1'
FEEDBACK_VERSION = 'steerdec-v2.0.1-verified-rejection-v2'
GROUP_VERSION = 'steerdec-v2.0-group-move-2-or-3-v1'
LARGE_GROUP_VERSION = 'steerdec-group-move-4-or-5-v1'
SIZE6_GROUP_VERSION = 'steerdec-group-move-6-v1'

def group_version(operation):
    return (GROUP_VERSION if len(operation.component_ids) <= 3 else
            LARGE_GROUP_VERSION if len(operation.component_ids) <= 5 else SIZE6_GROUP_VERSION)
CALL_CAP = 2
CONDITIONS = ('V2-C1-P0', 'V2-C2-G0-STRICT', 'V2-C3-G1-STRICT', 'V2-C4-G1-EXPLORE')
UNKNOWN = 'unavailable'
GATES = ('validity', 'permitted_operation', 'state_change', 'global_decrease',
         'parent_semantic_floor', 'p0_semantic_floor', 'target_repair')
DIRECTIONS = ('decrease', 'unchanged', 'increase', 'unknown')


def interface_versions(protocol=PROTOCOL):
    if protocol not in READABLE_PROTOCOLS:
        raise ValueError('Unknown V2 protocol')
    legacy = protocol == LEGACY_PROTOCOL
    return {'protocol': protocol,
            'prompt_version': LEGACY_PROMPT_VERSION if legacy else PROMPT_VERSION,
            'schema_version': LEGACY_SCHEMA_VERSION if legacy else SCHEMA_VERSION}


def require_teacher_free(reference_mode='none', reference=None):
    if reference_mode != 'none' or reference is not None:
        raise ValueError('V2.0 requires REFERENCE_MODE=none; reference fit/import/advice is unavailable')


def grammar(condition):
    if condition not in CONDITIONS[1:]:
        raise ValueError('A full V2 proposal condition ID is required')
    return 'G0' if condition == CONDITIONS[1] else 'G1'


def select_issue(context, anchor):
    """All eligible entities, including zero-boundary/unrepairable ones; no scan."""
    values = measure(context, anchor)
    counts = dict(values.boundary_counts)
    if set(counts) != set(context.config.entity_ids) or not counts:
        raise ValueError('V2 boundary evidence unavailable')
    maximum = max(counts.values())
    ties = sorted(e for e, count in counts.items() if count == maximum)
    return {'selector_version': SELECTOR_VERSION, 'target_id': ties[0],
            'boundary_count': maximum, 'tied_ids': ties,
            'tie_break': 'ascending canonical entity ID', 'boundary_counts': counts,
            'parent_state_id': anchor.state_id}


@dataclass(frozen=True)
class GroupMove:
    component_ids: tuple
    to_service_id: str

    def __post_init__(self):
        from .search_profile import group_sizes
        ids = self.component_ids
        if (not isinstance(ids, (list, tuple)) or len(ids) not in group_sizes() or
                any(type(i) is not str or not i.strip() for i in ids) or len(set(ids)) != len(ids) or
                type(self.to_service_id) is not str or not self.to_service_id.strip()):
            raise ValueError('GroupMove requires a permitted number of distinct complete components and one destination')
        object.__setattr__(self, 'component_ids', tuple(sorted(ids)))

    def to_dict(self):
        return {'type': 'group_move', 'component_ids': list(self.component_ids),
                'to_service_id': self.to_service_id}


def operation_from_dict(value, config, parent, grammar_id):
    if grammar_id not in ('G0', 'G1') or type(value) is not dict:
        raise ValueError('Invalid grammar or operation object')
    if value.get('type') == 'group_move':
        if grammar_id != 'G1' or set(value) != {'type', 'component_ids', 'to_service_id'}:
            raise ValueError('GroupMove not permitted or has undeclared fields')
        op = GroupMove(value['component_ids'], value['to_service_id'])
        if set(op.component_ids) - {c.component_id for c in config.components}:
            raise ValueError('Unknown component')
        if op.to_service_id not in config.service_ids:
            raise ValueError('Unknown destination service')
        return op
    # Preserve the exact registered Move/Exchange wire and materializer semantics.
    parsed = parse_patch(canonical_json({'preparation_id': parent.preparation_id,
        'parent_id': parent.state_id, 'operation': value}), config, parent.preparation_id, parent)
    if not parsed.valid:
        raise ValueError('; '.join(d.code for d in parsed.diagnostics))
    op = parsed.patch.operation
    if type(op) is ExchangeOperation:
        return ExchangeOperation(*sorted((op.component_a, op.component_b)))
    return op


def materialize(operation, parent, config):
    if type(operation) in (TransferOperation, ExchangeOperation):
        return materialize_patch(PilotPatch(parent.preparation_id, parent.state_id, operation), parent, config)
    if type(operation) is not GroupMove:
        return MaterializationResult((_diagnostic('unsupported_operation', 'Unknown V2 operation'),))
    valid = validate_pilot_candidate(parent.assignments, config)
    if not valid.valid:
        return MaterializationResult(valid.diagnostics)
    parts = {c.component_id: c.entity_ids for c in config.components}
    if set(operation.component_ids) - parts.keys() or operation.to_service_id not in config.service_ids:
        return MaterializationResult((_diagnostic('unknown_identity', 'Unknown component or service'),))
    membership = {a.entity_id: a.service_id for a in parent.assignments}
    if any(membership[parts[c][0]] == operation.to_service_id for c in operation.component_ids):
        return MaterializationResult((_diagnostic('component_at_destination', 'Every component must be outside the destination'),))
    sizes = tuple((c, len(parts[c])) for c in operation.component_ids)
    moved = tuple(sorted(e for c in operation.component_ids for e in parts[c]))
    for entity in moved:
        membership[entity] = operation.to_service_id
    child = PilotState(parent.preparation_id, tuple(Assignment(e, membership[e]) for e in config.entity_ids))
    valid = validate_pilot_candidate(child.assignments, config)
    return MaterializationResult(valid.diagnostics, child, moved, sizes)


def operation_record(operation, parent, config):
    components = {c.component_id: c.entity_ids for c in config.components}
    ids = (operation.component_ids if type(operation) is GroupMove else
           (operation.component_id,) if type(operation) is TransferOperation else
           (operation.component_a, operation.component_b))
    members = {a.entity_id: a.service_id for a in parent.assignments}
    sources = {c: members[components[c][0]] for c in ids}
    destinations = ({c: operation.to_service_id for c in ids} if type(operation) is not ExchangeOperation else
                    {ids[0]: sources[ids[1]], ids[1]: sources[ids[0]]})
    entities = sorted(e for c in ids for e in components[c])
    core = {'operation': operation.to_dict(), 'parent_state_id': parent.state_id,
            'grammar_version': group_version(operation) if type(operation) is GroupMove else 'pilot-t3-json-v1'}
    return {**core, 'operation_id': fingerprint(core), 'component_ids': sorted(ids),
            'affected_entity_ids': entities, 'source_services': sources, 'destination_services': destinations,
            'moved_components': len(ids), 'moved_entities': len(entities)}


def _object(properties, required=None):
    return {'type': 'object', 'additionalProperties': False, 'properties': properties,
            'required': list(properties) if required is None else required}


def response_schema(config, parent, target_id, grammar_id, evidence_ids):
    from .search_profile import max_transfer_arity
    component = {'type': 'string', 'enum': [c.component_id for c in config.components]}
    service = {'type': 'string', 'enum': list(config.service_ids)}
    ops = [_object({'type': {'const': 'transfer'}, 'component_id': component, 'to_service_id': service}),
           _object({'type': {'const': 'exchange'}, 'component_a': component, 'component_b': component})]
    if grammar_id == 'G1':
        ops.append(_object({'type': {'const': 'group_move'}, 'component_ids': {
            'type': 'array', 'minItems': 2, 'maxItems': max_transfer_arity(), 'uniqueItems': True, 'items': component}, 'to_service_id': service}))
    elif grammar_id != 'G0':
        raise ValueError('Unknown grammar')
    citations = {'type': 'array', 'minItems': 1, 'maxItems': 8, 'uniqueItems': True,
                 'items': {'type': 'string', 'enum': sorted(evidence_ids)}}
    diagnosis = _object({'claim': {'type': 'string', 'minLength': 1, 'maxLength': 400},
        'supporting_evidence_ids': citations,
        'contrary_evidence_ids': {**citations, 'minItems': 0},
        'predicted_directions': _object({k: {'type': 'string', 'enum': list(DIRECTIONS)}
            for k in ('crossing_count', 'lexical_S', 'target_boundary')}),
        'uncertainty': {'type': 'string', 'minLength': 1, 'maxLength': 240}},
        ['claim', 'supporting_evidence_ids', 'predicted_directions', 'uncertainty'])
    return _object({'preparation_id': {'const': parent.preparation_id, 'type': 'string'},
        'parent_state_id': {'const': parent.state_id, 'type': 'string'},
        'target_id': {'const': target_id, 'type': 'string'}, 'diagnosis': diagnosis, 'operation': {'oneOf': ops}})


def parse_response(raw, config, parent, target_id, grammar_id, supplied_evidence_ids):
    value, errors = _decode(raw)
    if errors:
        return None, [diagnostic_dict(e) for e in errors]
    try:
        if set(value) != {'preparation_id', 'parent_state_id', 'target_id', 'diagnosis', 'operation'}:
            raise ValueError('Missing or unknown response fields')
        if (value['preparation_id'] != parent.preparation_id or value['parent_state_id'] != parent.state_id or
                value['target_id'] != target_id or target_id not in config.entity_ids):
            raise ValueError('Preparation, parent or target mismatch')
        d = value['diagnosis']
        required = {'claim', 'supporting_evidence_ids', 'predicted_directions', 'uncertainty'}
        if type(d) is not dict or not required <= d.keys() or set(d) - required - {'contrary_evidence_ids'}:
            raise ValueError('Missing or unknown diagnosis fields; no hidden reasoning field')
        for name, cap in (('claim', 400), ('uncertainty', 240)):
            if type(d[name]) is not str or not d[name].strip() or len(d[name]) > cap:
                raise ValueError('Diagnosis text missing or exceeds bound: '+name)
        for name, minimum in (('supporting_evidence_ids', 1), ('contrary_evidence_ids', 0)):
            ids = d.get(name, [])
            if (type(ids) is not list or not minimum <= len(ids) <= 8 or
                    any(type(i) is not str for i in ids) or len(set(ids)) != len(ids)):
                raise ValueError('Invalid citation list: '+name)
            unknown = sorted(set(ids) - set(supplied_evidence_ids))
            if unknown:
                return None, [{'code': 'unsupported_evidence_ids', 'field': name, 'evidence_ids': unknown}]
            d[name] = sorted(ids)
        directions = d['predicted_directions']
        if (type(directions) is not dict or set(directions) != {'crossing_count', 'lexical_S', 'target_boundary'} or
                any(v not in DIRECTIONS for v in directions.values())):
            raise ValueError('Invalid predicted direction fields')
        operation = operation_from_dict(value['operation'], config, parent, grammar_id)
        value['operation'] = operation.to_dict()
        return value, []
    except (ValueError, TypeError, KeyError) as exc:
        return None, [{'code': 'invalid_v2_response', 'message': str(exc)}]


def metrics_view(context, state, target):
    if state is None:
        return {k: UNKNOWN for k in ('c', 'B', 'S', 'b')}
    m = measure(context, state)
    return {'c': m.c, 'B': m.B, 'S': m.S if m.S is not None else UNKNOWN, 'b': m.boundary(target)}


def verify_proposal(context, anchor, working, p0, target, raw, grammar_id, evidence_ids, *, history=(), seen=()):
    """Evaluate all assessable predicates, with history rematerialized exactly."""
    if len(history) > 1:
        raise ValueError('V2.0 permits at most one speculative predecessor')
    parsed, errors = parse_response(raw, context.config, working, target, grammar_id, evidence_ids)
    gates = dict.fromkeys(GATES, UNKNOWN)
    record = {'parsed': parsed, 'parse_diagnostics': errors, 'materialization_diagnostics': [],
        'diagnosis_contract': DIAGNOSIS_VERSION, 'claim_support': 'unassessed',
        'proposal_sha256': fingerprint(parsed) if parsed else None, 'operation': None, 'candidate': None,
        'gates': gates, 'duplicate_state': False, 'accepted': False, 'hard_valid': False,
        'anchor': metrics_view(context, anchor, target), 'working': metrics_view(context, working, target),
        'p0': metrics_view(context, p0, target), 'candidate_metrics': metrics_view(context, None, target),
        'anchor_state_id': anchor.state_id, 'working_state_id': working.state_id,
        'target_id': target, 'metric_policy': METRIC_POLICY, 'epsilon': EPSILON}
    if parsed is not None:
        op = operation_from_dict(parsed['operation'], context.config, working, grammar_id)
        record['operation'] = operation_record(op, working, context.config)
        materialized = materialize(op, working, context.config)
        record['candidate'] = state_dict(materialized.candidate)
        record['materialization_diagnostics'] = [diagnostic_dict(d) for d in materialized.diagnostics]
        gates['validity'] = materialized.valid
        lineage = anchor
        history_valid = True
        for previous in history:
            result = materialize(operation_from_dict(previous, context.config, lineage, grammar_id), lineage, context.config)
            if not result.valid:
                history_valid = False
                break
            lineage = result.candidate
        gates['permitted_operation'] = history_valid and lineage == working and materialized.valid
        child = materialized.candidate
        if child is not None:
            gates['state_change'] = child.state_id != anchor.state_id and child.state_id != working.state_id
            record['duplicate_state'] = child.state_id in seen
        if materialized.valid:
            record['candidate_metrics'] = metrics_view(context, child, target)
            a, c, initial = [measure(context, s) for s in (anchor, child, p0)]
            gates['global_decrease'] = c.c < a.c
            gates['target_repair'] = c.boundary(target) < a.boundary(target)
            if a.available and c.available:
                gates['parent_semantic_floor'] = c.S >= a.S - EPSILON
            if initial.available and c.available:
                gates['p0_semantic_floor'] = c.S >= initial.S - EPSILON
            if all(m.available for m in (a, c, initial)):
                gates.update(progress_checks(a, c, initial))
        record['hard_valid'] = (all(gates[k] is True for k in GATES[:3]) and not record['duplicate_state'])
    record['failed_predicates'] = [k for k, v in gates.items() if v is False]
    record['unavailable_predicates'] = [k for k, v in gates.items() if v == UNKNOWN]
    record['accepted'] = all(v is True for v in gates.values()) and not record['duplicate_state']
    return record


def rejection_feedback(outcome, *, speculative, protocol=PROTOCOL):
    """Allowlist only; never copy diagnosis prose, diagnostics, or search results."""
    op = outcome['operation']
    interface_versions(protocol)
    data = {'feedback_version': LEGACY_FEEDBACK_VERSION if protocol == LEGACY_PROTOCOL else FEEDBACK_VERSION,
        'attempted_operation_id': op['operation_id'] if op else UNKNOWN,
        'attempted_operation_type': op['operation']['type'] if op else UNKNOWN,
        'validity': outcome['gates']['validity'], 'permitted_operation': outcome['gates']['permitted_operation'],
        'state_change': outcome['gates']['state_change'],
        'failed_predicates': outcome['failed_predicates'], 'unavailable_predicates': outcome['unavailable_predicates'],
        'parent': {k: outcome['working'][k] for k in ('c', 'S', 'b')},
        'candidate': {k: outcome['candidate_metrics'][k] for k in ('c', 'S', 'b')},
        'original_p0_S_floor': outcome['p0']['S'] - EPSILON if outcome['p0']['S'] != UNKNOWN else UNKNOWN,
        'became_speculative': bool(speculative),
        'candidate_state_id': outcome['candidate']['state_id'] if outcome['gates']['validity'] is True else UNKNOWN}
    if protocol == PROTOCOL:
        # Identity of the already attempted operation only, never an alternative.
        data.update(attempted_operation=op['operation'] if op else UNKNOWN,
                    previous_working_state_id=outcome['working_state_id'])
    return {'data': data, 'sha256': fingerprint(data)}
