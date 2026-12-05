"""Versioned P0 wire construction and receipts; no repair or architectural choices."""
from .pilot_runtime import fingerprint
from .pilot_treatment import TreatmentIntegrityError

BASELINE_RESPONSE_VERSION = 'pilot-baseline-entity-map-json-v2'
HISTORICAL_BASELINE_RESPONSE_VERSION = 'pilot-t3-json-v1'
BASELINE_RESPONSE_SHAPE = 'entity_keyed_map'


class ResponseContractError(TreatmentIntegrityError):
    def __init__(self, reason, details=None):
        super().__init__(reason, {'baseline_response_contract_version': BASELINE_RESPONSE_VERSION,
            'baseline_response_contract_status': reason, **(details or {})})


def _identity(config):
    entities, services = list(config.entity_ids), list(config.service_ids)
    if len(entities) != len(set(entities)):
        raise ResponseContractError('failed_schema_entity_set', {'issue': 'duplicate_construction_entity'})
    if len(services) != len(set(services)):
        raise ResponseContractError('failed_service_enum', {'issue': 'duplicate_construction_service'})
    return dict(baseline_response_contract_version=BASELINE_RESPONSE_VERSION,
        baseline_response_shape=BASELINE_RESPONSE_SHAPE, expected_entity_count=len(entities),
        expected_entity_keys_sha256=fingerprint(sorted(entities)), registered_service_count=len(services),
        registered_services_sha256=fingerprint(sorted(services)))


def baseline_schema(config, preparation_id):
    _identity(config)  # Check the construction source before dict materialization.
    schema = {'type': 'object', 'additionalProperties': False,
        'required': ['preparation_id', 'assignments_by_entity'], 'properties': {
            'preparation_id': {'type': 'string', 'const': preparation_id},
            'assignments_by_entity': {'type': 'object', 'additionalProperties': False,
                'properties': {e: {'type': 'string', 'enum': list(config.service_ids)} for e in config.entity_ids},
                'required': list(config.entity_ids)}}}
    verify_baseline_schema(schema, config, preparation_id)
    return schema


def historical_baseline_schema(config, preparation_id):
    """Exact V1-V4 array schema for read-only, version-directed verification."""
    return {'type': 'object', 'additionalProperties': False,
        'required': ['preparation_id', 'assignments'], 'properties': {
            'preparation_id': {'type': 'string', 'const': preparation_id},
            'assignments': {'type': 'array', 'minItems': len(config.entity_ids), 'maxItems': len(config.entity_ids),
                'uniqueItems': True, 'items': {'type': 'object', 'additionalProperties': False,
                    'required': ['entity_id', 'service_id'], 'properties': {
                        'entity_id': {'type': 'string', 'enum': list(config.entity_ids)},
                        'service_id': {'type': 'string', 'enum': list(config.service_ids)}}}}}}


def verify_baseline_schema(schema, config, preparation_id):
    receipt = _identity(config)
    def require(ok, reason, **details):
        if not ok:
            raise ResponseContractError(reason, {**receipt, **details})
    fields = {'type', 'additionalProperties', 'properties', 'required'}
    require(type(schema) is dict and set(schema) == fields and schema.get('type') == 'object' and
        schema.get('additionalProperties') is False and
        schema.get('required') == ['preparation_id', 'assignments_by_entity'], 'failed_wire_shape', issue='outer_schema')
    props = schema['properties']
    require(type(props) is dict and set(props) == {'preparation_id', 'assignments_by_entity'},
        'failed_wire_shape', issue='outer_properties')
    require(props['preparation_id'] == {'type': 'string', 'const': preparation_id}, 'failed_preparation_const')
    node = props['assignments_by_entity']
    require(type(node) is dict and set(node) == fields and node.get('type') == 'object' and
        node.get('additionalProperties') is False, 'failed_wire_shape', issue='entity_object_schema')
    properties, required = node['properties'], node['required']
    require(type(properties) is dict, 'failed_schema_entity_set')
    receipt.update(schema_entity_property_count=len(properties),
        schema_entity_properties_sha256=fingerprint(sorted(properties)))
    require(set(properties) == set(config.entity_ids) and len(properties) == len(config.entity_ids),
        'failed_schema_entity_set', schema_entity_keys=sorted(properties))
    require(type(required) is list and all(type(e) is str for e in required), 'failed_schema_required_set')
    receipt.update(schema_required_entity_count=len(required), schema_required_entities_sha256=fingerprint(sorted(required)))
    require(len(required) == len(set(required)) == len(config.entity_ids) and set(required) == set(config.entity_ids),
        'failed_schema_required_set', schema_required_entity_keys=required)
    expected_enum = {'type': 'string', 'enum': list(config.service_ids)}
    for entity in config.entity_ids:
        require(properties[entity] == expected_enum, 'failed_service_enum', entity_id=entity)
    receipt.update(service_enum_sha256=fingerprint(list(config.service_ids)), preparation_id_const=preparation_id,
        wire_schema_sha256=fingerprint(schema), baseline_response_contract_status='verified')
    return receipt


def response_receipt(config):
    return {**_identity(config), 'response_key_count': None, 'response_entity_keys_sha256': None,
        'normalized_assignment_count': None, 'normalized_assignments_sha256': None,
        'normalized_assignment_order_sha256': None, 'exact_entity_key_set_status': 'not_decoded',
        'duplicate_key_status': 'not_decoded', 'baseline_response_contract_status': 'not_decoded'}


def model_json_receipt(diagnostics):
    codes = {d.code for d in diagnostics}
    return {'duplicate_key_status': 'failed_duplicate_json_key' if 'duplicate_json_key' in codes else
        'not_decoded' if codes & {'malformed_json', 'nonfinite_json', 'wrong_response_type'} else 'verified',
        'duplicate_key_diagnostics': [d.message for d in diagnostics if d.code == 'duplicate_json_key']}


def normalize_entity_map(value, config, preparation_id, receipt):
    """Validate every native wire field before creating ordered internal records."""
    def fail(reason, **details):
        raise ResponseContractError(reason, details)
    mapping = value.get('assignments_by_entity')
    if type(mapping) is dict:
        receipt.update(response_key_count=len(mapping), response_entity_keys_sha256=fingerprint(sorted(mapping)))
    if set(value) != {'preparation_id', 'assignments_by_entity'}:
        fail('failed_wire_shape', issue='exact_outer_fields_required')
    if type(value['preparation_id']) is not str or value['preparation_id'] != preparation_id:
        fail('failed_preparation_const')
    if type(mapping) is not dict:
        fail('failed_wire_shape', issue='assignments_by_entity_must_be_object')
    missing, extra = sorted(set(config.entity_ids) - set(mapping)), sorted(set(mapping) - set(config.entity_ids))
    if missing or extra:
        receipt['exact_entity_key_set_status'] = 'failed'
        fail('failed_missing_entity_key' if missing else 'failed_extra_entity_key', missing=missing, extra=extra)
    receipt['exact_entity_key_set_status'] = 'verified'
    for entity in config.entity_ids:
        if type(mapping[entity]) is not str:
            fail('failed_wire_shape', issue='service_must_be_string', entity_id=entity)
        if mapping[entity] not in config.service_ids:
            fail('failed_unknown_service', entity_id=entity, service_id=mapping[entity])
    records = [{'entity_id': e, 'service_id': mapping[e]} for e in config.entity_ids]
    receipt.update(normalized_assignment_count=len(records), normalized_assignments_sha256=fingerprint(records),
        normalized_assignment_order_sha256=fingerprint(list(config.entity_ids)), baseline_response_contract_status='verified')
    return records


def service_coverage_receipt(raw, config):
    from .pilot_proposals import _decode
    from .pilot_baseline import SERVICE_COVERAGE_VERSION
    receipt = {'service_coverage_version': SERVICE_COVERAGE_VERSION,
        'expected_service_count': len(config.service_ids), 'expected_service_ids_sha256': fingerprint(list(config.service_ids)),
        'used_service_count': None, 'service_assignment_counts': None, 'missing_service_ids': None,
        'service_coverage_status': 'not_applicable'}
    value, diagnostics = _decode(raw)
    mapping = value.get('assignments_by_entity') if type(value) is dict else None
    if diagnostics or type(mapping) is not dict or any(type(v) is not str for v in mapping.values()):
        receipt['reason'] = 'response_not_decodable_as_entity_map'
        return receipt
    counts = {s: sum(v == s for v in mapping.values()) for s in config.service_ids}
    missing = [s for s in config.service_ids if counts[s] == 0]
    receipt.update(used_service_count=sum(n > 0 for n in counts.values()), service_assignment_counts=counts,
        missing_service_ids=missing, service_coverage_status='failed_missing_service' if missing else 'verified')
    return receipt


def response_contract_summary(events):
    """Additive audit projection; reconstruction independently verifies raw evidence."""
    requests, responses, failures = [], [], []
    for event in events:
        if event.get('event_type') == 'attempt_start' and event.get('kind') == 'baseline':
            saved = event.get('rendered_request', {}).get('preview', {}).get('treatment_receipt', {})
            if saved.get('baseline_response_contract_version') == BASELINE_RESPONSE_VERSION:
                requests.append({k: v for k, v in saved.items() if k.startswith(('baseline_response_', 'expected_entity_',
                    'schema_entity_', 'schema_required_', 'registered_service', 'service_enum_', 'wire_schema_', 'preparation_id_const'))})
        if event.get('event_type') == 'outcome' and event.get('kind') == 'baseline':
            saved = event.get('response_contract_receipt')
            if saved is not None:
                responses.append({'logical_request_id': event['attempt_id'], **saved})
        if event.get('event_type') == 'terminal':
            failure = (event.get('evaluation_context') or {}).get('architect_view_failure') or {}
            if failure.get('baseline_response_contract_version') == BASELINE_RESPONSE_VERSION:
                failures.append(failure)
    status = failures[0]['baseline_response_contract_status'] if failures else next(
        (r['baseline_response_contract_status'] for r in responses if r['baseline_response_contract_status'] != 'verified'),
        'verified' if responses else 'not_decoded' if requests else 'not_applicable')
    return dict(baseline_response_contract_version=BASELINE_RESPONSE_VERSION, baseline_response_contract_status=status,
        requests=requests, responses=responses, failures=failures,
        meaning='Schema and decoding evidence only; hard constraints and nonempty services remain validator checks.')
