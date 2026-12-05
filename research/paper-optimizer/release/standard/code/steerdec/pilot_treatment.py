"""Canonical request-construction receipts, not evidence of model attention."""
import hashlib
import json

from .pilot_runtime import canonical_json, fingerprint

HISTORICAL_PROMPT_VERSION = 'pilot-prompt-v3-bounded-architect-view'
PREVIOUS_PROMPT_VERSION = 'pilot-prompt-v4-p0-compliance-structural-salience'
# Same identifier length as V4 preserves patch evidence allocation exactly.
ENTITY_MAP_PROMPT_VERSION = 'pilot-prompt-v5-p0-entity-map-structural-salience'
PROMPT_VERSION = 'pilot-prompt-v6-p0-service-coverage-entity-map-v1'
READABLE_PROMPT_VERSIONS = (PROMPT_VERSION, ENTITY_MAP_PROMPT_VERSION, PREVIOUS_PROMPT_VERSION, HISTORICAL_PROMPT_VERSION)
MODEL_INPUT_BYTE_CAP = 48000
GUIDANCE_RESERVE_BYTES = 8000
RECEIPT_VERSION = 1
SECTION_ORDER = ('TASK AND ROLE', 'PROJECT AND POLICY',
    'SERVICES, ENTITIES, AND HARD CONSTRAINTS', 'INTERNAL EDGE SET',
    'COMPACT ENTITY EVIDENCE', 'CURRENT PARENT', 'ACTIVE GUIDANCE',
    'FINAL VALIDATION CHECKLIST', 'OUTPUT CONTRACT')
LEGACY_P0_SECTION_ORDER = ('TASK AND ROLE', 'PROJECT AND POLICY',
    'SERVICES, ENTITIES, AND HARD CONSTRAINTS', 'COMPACT ENTITY EVIDENCE',
    'INTERNAL EDGE SET', 'STRUCTURAL DECOMPOSITION GUIDANCE',
    'CONCRETE HARD-CONSTRAINT CHECKS', 'FIXED-K INTERPRETATION',
    'FINAL VALIDATION CHECKLIST', 'OUTPUT CONTRACT')
P0_SECTION_ORDER = (*LEGACY_P0_SECTION_ORDER[:-2], 'CONCRETE SERVICE-COVERAGE CHECKS', *LEGACY_P0_SECTION_ORDER[-2:])


class ArchitectViewError(ValueError):
    def __init__(self, reason, details=None):
        self.reason = reason
        self.details = {'reason': reason, **(details or {})}
        super().__init__(reason)


class TreatmentIntegrityError(ArchitectViewError):
    pass


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def byte_count(text):
    return len(text.encode('utf-8'))


def section_text(name, value):
    return name + '\n' + canonical_json(value) + '\n'


def read_sections(prompt):
    # Values are one canonical JSON line, so hostile excerpts cannot forge headings.
    lines = prompt.split('\n')
    if lines[-1] == '':
        lines.pop()
    if len(lines) % 2:
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'section_framing'})
    names = lines[::2]
    result = {}
    for name, value in zip(names, lines[1::2]):
        decoded = json.loads(value)
        if canonical_json(decoded) != value:
            raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'noncanonical_section'})
        result[name] = decoded
    policy = result.get('PROJECT AND POLICY', {})
    order = SECTION_ORDER
    if policy.get('phase') == 'baseline':
        if policy.get('prompt_contract_version') == PROMPT_VERSION:
            order = P0_SECTION_ORDER
        elif policy.get('prompt_contract_version') in (ENTITY_MAP_PROMPT_VERSION, PREVIOUS_PROMPT_VERSION):
            order = LEGACY_P0_SECTION_ORDER
    if names != [name for name in order if name in names]:
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'section_order'})
    if order == P0_SECTION_ORDER and 'CONCRETE SERVICE-COVERAGE CHECKS' not in result:
        raise TreatmentIntegrityError('failed_coverage_section', {'service_coverage_exposure_status': 'failed_coverage_section'})
    if order in (P0_SECTION_ORDER, LEGACY_P0_SECTION_ORDER) and 'CONCRETE HARD-CONSTRAINT CHECKS' not in result:
        raise TreatmentIntegrityError('failed_missing_constraint_check')
    required = set(order) - {'CURRENT PARENT'}
    if not required <= result.keys():
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'missing_section'})
    return result


def receipt_for(payload, *, condition, selected_ids, omitted_count, runtime_sha256, allow_historical=False):
    sections = read_sections(payload['prompt'])
    policy = sections['PROJECT AND POLICY']
    version = policy['prompt_contract_version']
    if version not in (READABLE_PROMPT_VERSIONS if allow_historical else (PROMPT_VERSION,)) or policy['model_input_byte_cap'] != MODEL_INPUT_BYTE_CAP:
        raise TreatmentIntegrityError('failed_prompt_contract')
    guidance = sections.get('ACTIVE GUIDANCE', {'message': 'P0 construction guidance'})
    critique = canonical_json(guidance['critique']) if 'critique' in guidance else ''
    reference = canonical_json(guidance['advisory_reference']) if 'advisory_reference' in guidance else ''
    phase = policy['phase']
    if (condition not in ('C2', 'C3', 'C4') or
            bool(critique) != (phase == 'patch' and condition in ('C3', 'C4')) or
            bool(reference) != (phase == 'patch' and condition == 'C4')):
        raise TreatmentIntegrityError('failed_reference_delta', {'condition': condition, 'phase': phase})
    if set(guidance) != ({'critique', 'advisory_reference'} if reference else {'critique'} if critique else {'message'}):
        raise TreatmentIntegrityError('failed_reference_delta', {'issue': 'unexpected_guidance'})
    common = payload['system'] + ''.join(section_text(n, v) for n, v in sections.items()
        if n not in ('ACTIVE GUIDANCE', 'OUTPUT CONTRACT'))
    output = section_text('OUTPUT CONTRACT', sections['OUTPUT CONTRACT'])
    full = payload['system'] + payload['prompt']
    if byte_count(full) > MODEL_INPUT_BYTE_CAP:
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'byte_cap'})
    from .pilot_baseline import baseline_receipt
    baseline = baseline_receipt(sections) if version in (PROMPT_VERSION, ENTITY_MAP_PROMPT_VERSION, PREVIOUS_PROMPT_VERSION) else {}
    if version in (PROMPT_VERSION, ENTITY_MAP_PROMPT_VERSION):
        if phase == 'baseline':
            from .pilot_contracts import PilotConfig
            from .pilot_response_contract import verify_baseline_schema
            config = PilotConfig.from_dict(sections['SERVICES, ENTITIES, AND HARD CONSTRAINTS']['configuration'])
            baseline.update(verify_baseline_schema(payload['format'], config, policy['preparation_id']))
        else:
            baseline['baseline_response_contract_status'] = 'not_applicable'
    return dict(receipt_version=RECEIPT_VERSION, prompt_contract_version=version,
        common_context_sha256=digest(common), common_context_bytes=byte_count(common),
        critique_sha256=digest(critique) if critique else None, critique_bytes=byte_count(critique),
        reference_guidance_sha256=digest(reference) if reference else None, reference_guidance_bytes=byte_count(reference),
        output_contract_sha256=digest(output), output_contract_bytes=byte_count(output),
        selected_evidence_ids_sha256=digest(canonical_json(sorted(set(selected_ids)))),
        selected_evidence_count=len(set(selected_ids)), omitted_evidence_count=omitted_count,
        full_prompt_sha256=digest(full), full_model_visible_bytes=byte_count(full),
        request_payload_sha256=fingerprint(payload), schema_sha256=fingerprint(payload['format']),
        preparation_id=policy['preparation_id'], phase=phase, condition=condition,
        parent_id=sections.get('CURRENT PARENT', {}).get('state_id'),
        target_id=guidance.get('critique', {}).get('target'), runtime_sha256=runtime_sha256,
        target_selection_policy='frozen-controller-target', status='verified', **baseline)


def verify_rendered(rendered, *, allow_historical=False):
    try:
        # Separate V2 identity; historical V1 verification and bytes stay intact.
        obj = rendered.to_dict() if hasattr(rendered, 'to_dict') else rendered
        if isinstance(obj, dict) and isinstance(obj.get('preview'), dict) and obj['preview'].get('protocol') in (
                'steerdec-v2.0-teacher-free-linear-2', 'steerdec-v2.0.1-teacher-free-linear-2'):
            from .pilot_v2_prompts import verify_v2_rendered
            return verify_v2_rendered(rendered)
        return _verify_rendered(rendered, allow_historical=allow_historical)
    except TreatmentIntegrityError:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise TreatmentIntegrityError('failed_prompt_contract',
            {'issue': 'malformed_receipt_or_sections', 'error_type': type(exc).__name__}) from exc


def _verify_rendered(rendered, *, allow_historical=False):
    obj = rendered.to_dict() if hasattr(rendered, 'to_dict') else rendered
    preview = obj['preview']
    saved = preview.get('treatment_receipt')
    if type(saved) is not dict:
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'missing_receipt'})
    versions = READABLE_PROMPT_VERSIONS if allow_historical else (PROMPT_VERSION,)
    if preview.get('prompt_version') not in versions:
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'preview_version'})
    if preview.get('prompt_version') in (PROMPT_VERSION, ENTITY_MAP_PROMPT_VERSION) and preview.get('phase') == 'baseline':
        from .pilot_response_contract import BASELINE_RESPONSE_VERSION, ResponseContractError
        if (preview.get('schema_version') != BASELINE_RESPONSE_VERSION or
                preview.get('schema_sha256') != fingerprint(obj['payload']['format'])):
            raise ResponseContractError('failed_wire_shape', {'issue': 'preview_schema_identity'})
    projection = preview['architect_projection']
    sections = read_sections(obj['payload']['prompt'])
    actual_ids = {item[1] for card in sections['COMPACT ENTITY EVIDENCE']['cards'] for item in card['items']}
    actual_ids.update(edge[2] for edge in sections['INTERNAL EDGE SET']['edges'])
    guidance = sections.get('ACTIVE GUIDANCE', {})
    actual_ids.update(item[0] for item in guidance.get('critique', {}).get('source_excerpts', []))
    actual_ids.update(item['evidence_id'] for item in guidance.get('advisory_reference', {}).get('related_entities', []))
    if sorted(actual_ids) != obj['supplied_evidence_ids'] or projection['selected_evidence_ids'] != sorted(actual_ids):
        raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'selected_evidence_inventory'})
    fresh = receipt_for(obj['payload'], condition=saved['condition'],
        selected_ids=obj['supplied_evidence_ids'], omitted_count=len(projection['omitted_evidence']),
        runtime_sha256=saved['runtime_sha256'], allow_historical=allow_historical)
    if saved != fresh or obj['payload_sha256'] != fresh['request_payload_sha256'] or preview['prompt_version'] != fresh['prompt_contract_version']:
        baseline_keys = [k for k in fresh if k.startswith(('entity_universe_', 'hard_constraints_',
            'internal_edge_set_', 'baseline_', 'fixed_k_', 'concrete_constraint_', 'final_validation_'))]
        coverage_keys = [k for k in fresh if k.startswith(('service_coverage_', 'expected_service_'))]
        reason = ('failed_receipt_mismatch' if any(saved.get(k) != fresh[k] for k in coverage_keys) else
            'failed_constraint_receipt_mismatch' if any(saved.get(k) != fresh[k] for k in baseline_keys) else 'failed_prompt_contract')
        raise TreatmentIntegrityError(reason, {'recorded': saved, 'recomputed': fresh})
    return fresh


def compare_receipts(a, b):
    # Later accepted parents are separate comparisons. Never demand branch equality.
    keys = ('preparation_id', 'phase', 'parent_id', 'runtime_sha256', 'prompt_contract_version', 'target_selection_policy')
    if any(a[k] != b[k] for k in keys) or a['phase'] != 'patch':
        return 'not_applicable'
    if a['common_context_sha256'] != b['common_context_sha256']:
        raise TreatmentIntegrityError('failed_common_context_mismatch', {'left': a, 'right': b})
    if a['output_contract_sha256'] != b['output_contract_sha256'] or a['schema_sha256'] != b['schema_sha256']:
        raise TreatmentIntegrityError('failed_prompt_contract', {'left': a, 'right': b})
    if a['condition'] in ('C3', 'C4') and b['condition'] in ('C3', 'C4'):
        if a['target_id'] != b['target_id'] or a['critique_sha256'] != b['critique_sha256']:
            raise TreatmentIntegrityError('failed_critique_mismatch', {'left': a, 'right': b})
    if a['condition'] != b['condition'] and a['full_prompt_sha256'] == b['full_prompt_sha256']:
        raise TreatmentIntegrityError('failed_reference_delta', {'left': a, 'right': b})
    return 'verified'


def service_coverage_summary(events):
    requests, responses, failures = [], [], []
    for event in events:
        if event.get('event_type') == 'attempt_start':
            saved = event.get('rendered_request', {}).get('preview', {}).get('treatment_receipt', {})
            if saved.get('service_coverage_exposure_status') == 'verified':
                requests.append({k: v for k, v in saved.items() if k.startswith(('service_coverage_', 'expected_service_'))})
        if event.get('event_type') == 'outcome':
            saved = event.get('service_coverage_receipt')
            if saved is not None:
                responses.append(saved)
        failure = (event.get('evaluation_context') or {}).get('architect_view_failure') or {}
        if failure.get('reason') in ('failed_coverage_section', 'failed_receipt_mismatch'):
            failures.append(failure)
    return {'version': 'pilot-service-coverage-v1', 'requests': requests, 'responses': responses, 'failures': failures,
        'service_coverage_exposure_status': failures[0]['reason'] if failures else 'verified' if requests else 'not_applicable',
        'service_coverage_status': next((r['service_coverage_status'] for r in responses if r['service_coverage_status'] != 'verified'),
            'verified' if responses else 'not_applicable')}


def treatment_summary(events):
    records, failures, comparisons = [], [], 0
    for event in events:
        if event.get('event_type') == 'terminal':
            failure = (event.get('evaluation_context') or {}).get('architect_view_failure')
            if failure:
                failures.append(failure)
        if event.get('event_type') != 'attempt_start' or 'rendered_request' not in event:
            continue
        obj = event['rendered_request']
        if (obj.get('preview', {}).get('prompt_version') != PROMPT_VERSION and
                'treatment_receipt' not in obj.get('preview', {}) and
                not obj.get('payload', {}).get('prompt', '').startswith('TASK AND ROLE\n')):
            continue  # Historical V2 remains a historical record.
        try:
            current = verify_rendered(obj, allow_historical=True)
            transports = [e for e in events if e.get('event_type') == 'transport_start' and e.get('attempt_id') == event['attempt_id']]
            if any(e.get('payload_sha256') != current['request_payload_sha256'] or
                    fingerprint(e.get('payload')) != current['request_payload_sha256'] for e in transports):
                raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'dispatch_payload_mismatch'})
            current = {**current, 'logical_request_id': event['attempt_id'],
                'dispatch_status': 'verified' if transports else 'not_dispatched', 'physical_dispatches': len(transports)}
            for previous in records:
                comparisons += compare_receipts(previous, current) == 'verified'
            records.append(current)
        except (ValueError, KeyError, TypeError) as exc:
            failures.append({**getattr(exc, 'details', {'reason': 'failed_prompt_contract', 'error': str(exc)}),
                'phase': event.get('kind', obj.get('preview', {}).get('phase'))})
    baseline_records = [r for r in records if r['phase'] == 'baseline' and 'baseline_compliance_exposure' in r]
    baseline_failures = [f for f in failures if f.get('phase') == 'baseline' or
        f['reason'].startswith(('failed_constraint_', 'failed_missing_constraint_', 'failed_structural_', 'failed_baseline_'))]
    from .pilot_response_contract import response_contract_summary
    response_contract = response_contract_summary(events)
    versions = sorted({r['prompt_contract_version'] for r in records})
    return {'receipt_version': RECEIPT_VERSION, 'prompt_contract_version': versions[0] if len(versions) == 1 else PROMPT_VERSION,
        'baseline_compliance_exposure': baseline_failures[0]['reason'] if baseline_failures else
            'verified' if baseline_records and all(r['dispatch_status'] == 'verified' for r in baseline_records) else
            'not_dispatched' if baseline_records else 'not_applicable',
        'status': failures[0]['reason'] if failures else 'verified' if records else 'not_applicable',
        'records': records, 'same_parent_checks': comparisons, 'failures': failures,
        'baseline_response_contract': response_contract,
        'service_coverage': service_coverage_summary(events),
        'meaning': 'Verifies construction and dispatch evidence, not model attention or treatment effect.'}
