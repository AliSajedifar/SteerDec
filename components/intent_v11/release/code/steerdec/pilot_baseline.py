"""P0 construction guidance derived only from typed configuration and frozen edges."""
from .pilot_contracts import PilotConfig, MustCoLocate, MustSeparate
from .pilot_runtime import canonical_json
from .pilot_treatment import TreatmentIntegrityError, byte_count, digest, section_text


FIXED_K_GUIDANCE = (
    'Use exactly K nonempty services: all registered services must be nonempty. '
    'Service IDs are opaque labels, not ordered categories. Service sizes need not be equal; '
    'unequal sizes are allowed and equal-sized services or balance are not an objective. '
    'Alphabetical entity order and input-list order are not architectural signals. '
    'Do not assign by cycling, modulo index, or round-robin. '
    'Do not collapse unrelated responsibilities into one catch-all merely to reduce crossings. '
    'Form coherent responsibility groups using code evidence and internal relationships.')
STRUCTURAL_GUIDANCE = (
    'The complete internal edge set is recorded coupling evidence. Prefer placing strongly '
    'related or connected entities together when consistent with coherent responsibilities '
    'and hard constraints. Crossing reduction is more relevant than equalizing service sizes. '
    'Use declarations, documentation, and signatures to separate distinct responsibilities. '
    'Do not infer architecture from alphabetical or input order. Degree does not dictate a service.')
FINAL_CHECKLIST = (
    'Before emitting JSON, check your proposed assignments: every required entity exactly once; '
    'only registered service IDs; exactly K nonempty services, with unequal sizes allowed. '
    'Verify each rendered check in CONCRETE HARD-CONSTRAINT CHECKS against the proposed '
    'assignments, including every separation and complete co-location component. '
    'Verify coherent responsibilities using code evidence and internal relationships; '
    'do not use balance, list order, cycling, modulo index, or round-robin as an objective. '
    'Return only the existing JSON object; no validation narrative, hidden reasoning, Markdown, or extra prose.')


def concrete_checks(config):
    """One inequality per registered separation; one equality per co-location component."""
    checks = []
    located = set()
    for constraint in config.constraints:
        if type(constraint) is MustSeparate:
            checks.append('service(' + canonical_json(constraint.entity_a) + ') != service(' +
                          canonical_json(constraint.entity_b) + ')')
        elif type(constraint) is MustCoLocate:
            located.add(config.entity_to_component[constraint.entity_ids[0]])
        else:
            raise TreatmentIntegrityError('failed_missing_constraint_check', {'issue': 'unsupported_constraint'})
    for component in config.components:
        if component.component_id in located:
            operands = ['service(' + canonical_json(e) + ')' for e in component.entity_ids]
            checks.append(' = '.join(operands if len(operands) > 1 else operands * 2))
    return {'notation': 'service(canonical entity ID) is its proposed service assignment.',
            'checks': sorted(checks)}


def structural_summary(config, edges):
    neighbors = {e: set() for e in config.entity_ids}
    pairs = [tuple(edge[:2]) for edge in edges]
    if pairs != sorted(set(pairs)) or any(len(e) != 3 or e[0] >= e[1] or
            e[0] not in neighbors or e[1] not in neighbors for e in edges):
        raise TreatmentIntegrityError('failed_structural_guidance', {'issue': 'noncanonical_internal_edges'})
    for a, b in pairs:
        neighbors[a].add(b)
        neighbors[b].add(a)
    unseen = set(neighbors)
    components = 0
    while unseen:
        pending = [min(unseen)]
        components += 1
        while pending:
            entity = pending.pop()
            if entity in unseen:
                unseen.remove(entity)
                pending.extend(neighbors[entity] & unseen)
    return {'entity_count': len(neighbors), 'internal_edge_count': len(edges),
            'connected_component_count': components,
            'isolated_entity_ids': sorted(e for e in neighbors if not neighbors[e]),
            'highest_degree_entities': [[e, len(neighbors[e])] for e in
                sorted(neighbors, key=lambda e: (-len(neighbors[e]), e))[:5]]}


SERVICE_COVERAGE_VERSION = 'pilot-service-coverage-v1'


def service_coverage_checks(config):
    return {'guidance': 'Before emitting JSON, internally count assignments for every registered service ID. '
            'Every count must be at least one. If a count is zero, revise the proposed mapping before emitting the single response. '
            'Do not add validation fields, prose or reasoning to the response. Unequal service sizes are allowed; balance is not an objective.',
            'checks': ['count(assignments_by_entity == ' + canonical_json(s) + ') >= 1' for s in config.service_ids]}


def baseline_sections(config, edges, *, service_coverage=True):
    result = {'STRUCTURAL DECOMPOSITION GUIDANCE': {
                'guidance': STRUCTURAL_GUIDANCE, 'summary': structural_summary(config, edges)},
            'CONCRETE HARD-CONSTRAINT CHECKS': concrete_checks(config),
            'FIXED-K INTERPRETATION': FIXED_K_GUIDANCE,
            'FINAL VALIDATION CHECKLIST': FINAL_CHECKLIST}
    if service_coverage:
        result['CONCRETE SERVICE-COVERAGE CHECKS'] = service_coverage_checks(config)
    return result


def verify_baseline_sections(sections, *, config=None, edges=None):
    """Reconstruct required bytes; source callers additionally bind the frozen inputs."""
    public = sections['SERVICES, ENTITIES, AND HARD CONSTRAINTS']
    try:
        rendered_config = PilotConfig.from_dict(public['configuration'])
    except (ValueError, KeyError, TypeError) as exc:
        raise TreatmentIntegrityError('failed_constraint_receipt_mismatch', {'issue': 'typed_configuration'}) from exc
    config = rendered_config if config is None else config
    if public['configuration'] != config.to_dict() or public.get('components') != [
            {'component_id': c.component_id, 'entity_ids': list(c.entity_ids)}
            for c in config.components if len(c.entity_ids) > 1]:
        raise TreatmentIntegrityError('failed_constraint_receipt_mismatch', {'issue': 'frozen_configuration'})
    actual_edges = sections['INTERNAL EDGE SET']['edges']
    if edges is not None and actual_edges != edges:
        raise TreatmentIntegrityError('failed_structural_guidance', {'issue': 'frozen_internal_edges'})
    from .pilot_treatment import PROMPT_VERSION
    coverage = sections['PROJECT AND POLICY']['prompt_contract_version'] == PROMPT_VERSION
    expected = baseline_sections(config, actual_edges, service_coverage=coverage)
    for name, value in expected.items():
        if sections.get(name) != value:
            reason = ('failed_coverage_section' if name == 'CONCRETE SERVICE-COVERAGE CHECKS'
                      else 'failed_missing_constraint_check' if name == 'CONCRETE HARD-CONSTRAINT CHECKS'
                      else 'failed_structural_guidance' if name == 'STRUCTURAL DECOMPOSITION GUIDANCE'
                      else 'failed_baseline_guidance')
            raise TreatmentIntegrityError(reason, {'section': name, 'expected_sha256': digest(section_text(name, value)),
                'actual_sha256': None if name not in sections else digest(section_text(name, sections[name]))})
    return config


def baseline_receipt(sections):
    from .pilot_treatment import PROMPT_VERSION
    coverage = sections['PROJECT AND POLICY']['prompt_contract_version'] == PROMPT_VERSION
    if sections['PROJECT AND POLICY']['phase'] != 'baseline':
        return {'baseline_compliance_exposure': 'not_applicable', **({'service_coverage_version': SERVICE_COVERAGE_VERSION,
            'service_coverage_exposure_status': 'not_applicable'} if coverage else {})}
    config = verify_baseline_sections(sections)
    values = {'entity_universe': canonical_json(list(config.entity_ids)),
        'hard_constraints': canonical_json({'constraints': config.to_dict()['constraints'],
            'components': sections['SERVICES, ENTITIES, AND HARD CONSTRAINTS']['components']})}
    for key, name in (('internal_edge_set', 'INTERNAL EDGE SET'),
            ('baseline_structural_guidance', 'STRUCTURAL DECOMPOSITION GUIDANCE'),
            ('fixed_k_guidance', 'FIXED-K INTERPRETATION'),
            ('concrete_constraint_checks', 'CONCRETE HARD-CONSTRAINT CHECKS'),
            ('final_validation_checklist', 'FINAL VALIDATION CHECKLIST')):
        values[key] = section_text(name, sections[name])
    receipt = {'baseline_compliance_exposure': 'verified'}
    if coverage:
        values['service_coverage_checks'] = section_text('CONCRETE SERVICE-COVERAGE CHECKS', sections['CONCRETE SERVICE-COVERAGE CHECKS'])
        receipt.update(service_coverage_version=SERVICE_COVERAGE_VERSION, expected_service_count=len(config.service_ids),
            expected_service_ids_sha256=digest(canonical_json(list(config.service_ids))), service_coverage_exposure_status='verified')
    for key, value in values.items():
        receipt[key + '_sha256'] = digest(value)
        receipt[key + '_bytes'] = byte_count(value)
    return receipt
