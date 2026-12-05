"""Bounded V2.0.1 view with explicit historical V2.0 request replay."""
import json
import math
import re

from .pilot_integrity import REQUEST_POLICY, assess_request
from .pilot_prompts import RenderedRequest, EvidenceView, _excerpt, _record_key, internal_edges
from .pilot_runtime import PilotRuntime, canonical_json, fingerprint
from .pilot_treatment import MODEL_INPUT_BYTE_CAP, GUIDANCE_RESERVE_BYTES, ArchitectViewError, byte_count, digest
from .pilot_v2_protocol import (PROTOCOL, LEGACY_PROTOCOL,
    PROMPT_VERSION, SCHEMA_VERSION, DIAGNOSIS_VERSION, interface_versions,
    FEEDBACK_VERSION, CONDITIONS, GATES, UNKNOWN, grammar, select_issue, response_schema, metrics_view)
from . import pilot_v2_legacy_prompts as legacy
from .pilot_v2_interface import SYSTEM, GRAMMAR, decision_section, interface_receipt

DIAGNOSIS = {'version': DIAGNOSIS_VERSION, 'claim': 'Concise issue/responsibility hypothesis, at most 400 characters',
    'supporting_evidence_ids': '1 to 8 distinct supplied IDs required; unknown/unsupplied IDs invalidate the response',
    'contrary_evidence_ids': 'Optional, at most 8 distinct supplied IDs',
    'predicted_directions': 'crossing_count, lexical_S, target_boundary: decrease/unchanged/increase/unknown',
    'uncertainty': 'Concise uncertainty or rejection condition, at most 240 characters',
    'authority': 'Provenance and hypothesis only; claim support remains unassessed'}


def _feedback_valid(value):
    if value is None:
        return True
    if type(value) is not dict or set(value) != {'data', 'sha256'} or fingerprint(value['data']) != value['sha256']:
        return False
    data = value['data']
    keys = {'feedback_version', 'attempted_operation_id', 'attempted_operation_type', 'validity',
        'permitted_operation', 'state_change', 'failed_predicates', 'unavailable_predicates',
        'parent', 'candidate', 'original_p0_S_floor', 'became_speculative', 'candidate_state_id',
        'attempted_operation', 'previous_working_state_id'}
    if type(data) is not dict or set(data) != keys or data['feedback_version'] != FEEDBACK_VERSION:
        return False
    def number(v):
        return v == UNKNOWN or (type(v) in (int, float) and math.isfinite(v))
    def identity(v):
        return v == UNKNOWN or (type(v) is str and re.fullmatch('[0-9a-f]{64}', v) is not None)
    op = data['attempted_operation']
    if op == UNKNOWN:
        if data['attempted_operation_type'] != UNKNOWN or data['attempted_operation_id'] != UNKNOWN:
            return False
    else:
        fields = {'transfer': {'type', 'component_id', 'to_service_id'},
                  'exchange': {'type', 'component_a', 'component_b'},
                  'group_move': {'type', 'component_ids', 'to_service_id'}}
        if type(op) is not dict or set(op) != fields.get(data['attempted_operation_type']) or op['type'] != data['attempted_operation_type']:
            return False
        if op['type'] == 'group_move':
            ids = op['component_ids']
            if type(ids) is not list or len(ids) not in (2, 3) or any(type(i) is not str for i in ids) or ids != sorted(set(ids)):
                return False
        if not all(type(v) is str and v.strip() for k, v in op.items() if k != 'component_ids'):
            return False
    return (all(type(data[k]) is dict and set(data[k]) == {'c', 'S', 'b'} and all(number(v) for v in data[k].values())
                for k in ('parent', 'candidate')) and number(data['original_p0_S_floor']) and
            all(type(data[k]) is list and len(data[k]) <= len(GATES) and all(type(v) is str and v in GATES for v in data[k])
                for k in ('failed_predicates', 'unavailable_predicates')) and
            all(type(data[k]) is bool or data[k] == UNKNOWN for k in ('validity', 'permitted_operation', 'state_change')) and
            type(data['became_speculative']) is bool and identity(data['attempted_operation_id']) and
            identity(data['candidate_state_id']) and identity(data['previous_working_state_id']) and
            data['previous_working_state_id'] != UNKNOWN and
            data['attempted_operation_type'] in ('transfer','exchange','group_move',UNKNOWN))


def build_v2_request(context, view, settings, *, anchor, working, p0, target, condition, slot,
                     feedback=None, protocol=PROTOCOL):
    if protocol == LEGACY_PROTOCOL:
        return legacy.build_v2_request(context, view, settings, anchor=anchor, working=working, p0=p0,
            target=target, condition=condition, slot=slot, feedback=feedback)
    interface_versions(protocol)
    g = grammar(condition)
    if (type(settings) is not PilotRuntime or type(view) is not EvidenceView or
            view.preparation_id != context.preparation_id or view.config.to_dict() != context.config.to_dict()):
        raise ValueError('V2 frozen preparation, evidence and runtime must match')
    if target != select_issue(context, anchor) or p0.preparation_id != context.preparation_id:
        raise ValueError('V2 target must be frozen from the original anchor')
    if slot not in (0, 1) or (slot == 0) != (feedback is None) or not _feedback_valid(feedback):
        raise ValueError('V2 feedback must match the bounded slot')
    if working != anchor and (condition != CONDITIONS[3] or slot != 1):
        raise ValueError('Only exploration call 2 may expose a speculative parent')
    from .pilot_metrics import measure
    for state in (anchor, working, p0):
        measure(context, state)
    edges = internal_edges(context, view)
    records = {r['evidence_id']: r for r in view.data['evidence']}
    if any(e.startswith('refpair:') for e in records):
        raise ValueError('V2 evidence cannot contain reference associations')
    common = {'preparation_id': context.preparation_id, 'metric_context_id': context.context_id,
        'configuration': context.config.to_dict(),
        'components': [[c.component_id, list(c.entity_ids)] for c in context.config.components],
        'internal_edges': edges, 'cards': []}
    body = {**interface_versions(), 'request_policy': REQUEST_POLICY,
        # Full selector diagnostics remain in the journal. The prompt needs only
        # the selected entity and its explicitly anchor-bound selection facts.
        'common': common, 'target': {k: target[k] for k in
            ('selector_version', 'target_id', 'boundary_count', 'parent_state_id')}, 'working': {
            'state_id': working.state_id, 'assignments': [[a.entity_id, a.service_id] for a in working.assignments],
            'metrics': metrics_view(context, working, target['target_id'])},
        'episode': {'anchor_state_id': anchor.state_id, 'p0_state_id': p0.state_id,
            'speculative_parent': working != anchor, 'anchor_metrics': metrics_view(context, anchor, target['target_id']),
            'p0_metrics': metrics_view(context, p0, target['target_id'])},
        'grammar': {'version': g}, 'diagnosis_contract': DIAGNOSIS, 'feedback': feedback}
    # canonical_json sorts keys: the contract follows the evidence near output.
    body['z_decision'] = decision_section(context.config, edges, body, condition, slot)
    neutral = {**body, 'grammar': {'version': 'G1'}, 'feedback': None,
        'working': {'state_id': anchor.state_id,
            'assignments': [[a.entity_id, a.service_id] for a in anchor.assignments],
            'metrics': body['episode']['anchor_metrics']},
        'episode': {**body['episode'], 'speculative_parent': False}}
    neutral['z_decision'] = decision_section(context.config, edges, neutral, CONDITIONS[3], 0)
    rank = {'declaration': 0, 'documentation': 1, 'method_signature': 2, 'nested_source': 3, 'method_excerpt': 4}
    caps = {'declaration': 96, 'documentation': 96, 'method_signature': 120, 'nested_source': 120, 'method_excerpt': 120}
    audit, queues = [], {}
    selected = {e[2] for e in edges}
    for entity in context.config.entity_ids:
        eligible = sorted((r for r in records.values() if r['entity_id'] == entity and r['kind'] in rank and
            r['excerpt'].strip() and not (r['kind'] == 'documentation' and 'copyright' in r['excerpt'].lower())),
            key=lambda r: (rank[r['kind']], _record_key(r)))
        mandatory = [next((r for r in eligible if r['kind'] == kind), None)
                     for kind in ('declaration', 'documentation', 'method_signature')]
        mandatory = [r for r in mandatory if r is not None]
        card = {'entity_id': entity, 'items': []}
        common['cards'].append(card)
        for r in mandatory:
            item = _excerpt(r, caps[r['kind']])
            card['items'].append([r['kind'], r['evidence_id'], item['excerpt']])
            audit.append(item); selected.add(r['evidence_id'])
        queues[entity] = [r for r in eligible if r not in mandatory]
    # Allocate against the identical G1 first-call shape and reserve feedback
    # capacity in EVERY arm. Feedback, arm or working state never displaces code
    # evidence; the same anchor allocation also covers ownership-size differences.
    def allocated_bytes():
        return byte_count(SYSTEM + canonical_json(neutral)) + GUIDANCE_RESERVE_BYTES
    if allocated_bytes() > MODEL_INPUT_BYTE_CAP:
        raise ArchitectViewError('v2_mandatory_view_over_budget')
    while any(queues.values()):
        for card in common['cards']:
            queue = queues[card['entity_id']]
            if not queue:
                continue
            r = queue.pop(0); item = _excerpt(r, caps[r['kind']])
            card['items'].append([r['kind'], r['evidence_id'], item['excerpt']])
            if allocated_bytes() <= MODEL_INPUT_BYTE_CAP:
                selected.add(r['evidence_id']); audit.append(item)
            else:
                card['items'].pop()
    if not selected or byte_count(SYSTEM + canonical_json(body)) > MODEL_INPUT_BYTE_CAP:
        raise ArchitectViewError('v2_evidence_unavailable_or_over_budget')
    payload = {'model': settings.model, 'system': SYSTEM, 'prompt': canonical_json(body), 'stream': False,
        'format': response_schema(context.config, working, target['target_id'], g, selected),
        'options': settings.options('patch', slot), 'truncate': False, 'shift': False}
    assessment = assess_request(payload).to_dict()
    projection = {'selected_evidence_ids': sorted(selected), 'omitted_evidence_ids': sorted(set(records)-selected),
        'evidence_sha256': fingerprint(view.data), 'evidence_audit': audit,
        'model_input_byte_cap': MODEL_INPUT_BYTE_CAP, 'feedback_reserve_bytes': GUIDANCE_RESERVE_BYTES}
    receipt = receipt_for_v2(payload, condition, settings.to_dict(), projection)
    preview = {**assessment, 'protocol': PROTOCOL, 'phase': 'patch', 'slot': slot,
        'prompt_version': PROMPT_VERSION, 'schema_version': SCHEMA_VERSION,
        'blocked': assessment['heuristic_precheck_status'] == 'blocked', 'settings': settings.to_dict(),
        'architect_projection': projection, 'treatment_receipt': receipt}
    return RenderedRequest(canonical_json(payload), canonical_json(preview), tuple(sorted(selected)))


def receipt_for_v2(payload, condition, settings, projection):
    b = json.loads(payload['prompt'])
    return {**interface_versions(), **interface_receipt(payload),
        'prompt_contract_version': PROMPT_VERSION, 'condition': condition,
        'common_context_sha256': fingerprint(b['common']), 'target_sha256': fingerprint(b['target']),
        'target_id': b['target']['target_id'], 'selector_version': b['target']['selector_version'],
        'grammar_version': grammar(condition), 'grammar_sha256': fingerprint(b['grammar']),
        'diagnosis_contract': DIAGNOSIS_VERSION, 'diagnosis_sha256': fingerprint(b['diagnosis_contract']),
        'feedback_sha256': fingerprint(b['feedback']), 'working_state_id': b['working']['state_id'],
        **b['episode'], 'selected_evidence_sha256': fingerprint(projection['selected_evidence_ids']),
        'projection_sha256': fingerprint(projection), 'runtime_sha256': fingerprint(settings),
        'full_prompt_sha256': digest(payload['system'] + payload['prompt']),
        'full_model_visible_bytes': byte_count(payload['system'] + payload['prompt']),
        'schema_sha256': fingerprint(payload['format']), 'request_payload_sha256': fingerprint(payload), 'status': 'verified'}


def verify_v2_rendered(rendered):
    from .pilot_contracts import PilotConfig, PilotState
    from .pilot_treatment import TreatmentIntegrityError
    def check(value):
        if not value:
            raise ValueError('V2 receipt does not match the exact request')
    try:
        obj = rendered.to_dict() if hasattr(rendered, 'to_dict') else rendered
        p, v = obj['payload'], obj['preview']
        if v.get('protocol') == LEGACY_PROTOCOL:
            return legacy.verify_v2_rendered(rendered)
        b = json.loads(p['prompt'])
        check(set(b) == {'protocol', 'prompt_version', 'request_policy', 'common', 'target', 'working',
                          'episode', 'grammar', 'diagnosis_contract', 'feedback', 'schema_version', 'z_decision'})
        check(canonical_json(b) == p['prompt'] and p['system'] == SYSTEM)
        check(b['protocol'] == v['protocol'] == PROTOCOL and b['prompt_version'] == v['prompt_version'] == PROMPT_VERSION)
        check(b['request_policy'] == REQUEST_POLICY and b['diagnosis_contract'] == DIAGNOSIS)
        saved = v['treatment_receipt']; g = grammar(saved['condition'])
        check(b['grammar'] == {'version': g} and b['schema_version'] == SCHEMA_VERSION)
        check(_feedback_valid(b['feedback']) and (v['slot'] == 0) == (b['feedback'] is None))
        check(v['slot'] in (0, 1) and v['schema_version'] == SCHEMA_VERSION)
        common = b['common']
        check(set(common) == {'preparation_id', 'metric_context_id', 'configuration', 'components', 'internal_edges', 'cards'})
        check(set(b['working']) == {'state_id', 'assignments', 'metrics'})
        check(set(b['episode']) == {'anchor_state_id', 'p0_state_id', 'speculative_parent', 'anchor_metrics', 'p0_metrics'})
        check(set(b['target']) == {'selector_version', 'target_id', 'boundary_count', 'parent_state_id'})
        config = PilotConfig.from_dict(common['configuration'])
        working = PilotState.from_candidate(common['preparation_id'], dict(b['working']['assignments']), config)
        check(len(b['working']['assignments']) == len(config.entity_ids) and working.state_id == b['working']['state_id'])
        check(common['components'] == [[c.component_id, list(c.entity_ids)] for c in config.components])
        edges = common['internal_edges']
        check(edges == sorted(edges) and len({tuple(e[:2]) for e in edges}) == len(edges))
        check(all(len(e) == 3 and e[0] < e[1] and set(e[:2]) <= set(config.entity_ids) for e in edges))
        check(b['episode']['speculative_parent'] is (working.state_id != b['episode']['anchor_state_id']))
        check(not b['episode']['speculative_parent'] or (saved['condition'] == CONDITIONS[3] and v['slot'] == 1))
        membership = dict(b['working']['assignments'])
        check(b['working']['metrics']['b'] == sum(membership[e[0]] != membership[e[1]]
              for e in edges if b['target']['target_id'] in e[:2]))
        check(b['z_decision'] == decision_section(config, edges, b, saved['condition'], v['slot']))
        ids = sorted({e[2] for e in common['internal_edges']} |
                     {i[1] for c in common['cards'] for i in c['items']})
        check(ids == obj['supplied_evidence_ids'] == v['architect_projection']['selected_evidence_ids'])
        check(p['format'] == response_schema(config, working, b['target']['target_id'], g, ids))
        runtime = PilotRuntime(**v['settings'])
        check(p['options'] == runtime.options('patch', v['slot']))
        check(set(p) == {'model', 'system', 'prompt', 'stream', 'format', 'options', 'truncate', 'shift'})
        check(p['model'] == runtime.model and p['stream'] is False and p['truncate'] is False and p['shift'] is False)
        check(saved == receipt_for_v2(p, saved['condition'], v['settings'], v['architect_projection']))
        check(saved['request_payload_sha256'] == obj['payload_sha256'])
        check(saved['full_model_visible_bytes'] <= MODEL_INPUT_BYTE_CAP)
        check(v['blocked'] == (assess_request(p).heuristic_precheck_status == 'blocked'))
        return saved
    except (AssertionError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise TreatmentIntegrityError('failed_v2_prompt_contract', {'error_type': type(exc).__name__}) from exc
