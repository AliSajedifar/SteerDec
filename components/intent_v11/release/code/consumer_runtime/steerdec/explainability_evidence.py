"""Read-only, compact-evidence companion. Never import a search or evaluator.

Recorded assertions, recomputed endpoints and missing selection proof are distinct.
The source archive is data; no archived instructions are executed.
"""
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
import zipfile

from .pilot_contracts import PilotConfig
from .pilot_journal import state_from_dict
from .pilot_v2_protocol import operation_from_dict, materialize, operation_record
from .weighted_representation import measure_weighted, verify_weighted_endpoint, require

VERSION = 'steerdec-explainability-companion-v1'
PROJECTS = ('Plants', 'FlowChat', 'AcmeAir')
ARM = 'WEIGHTED_LLM_seed1730'
ORIGINAL_SHA256 = '14a5e4c8d144ae78519074495a729ff8e807277a0eabcf8566fd9f7b14ae82c8'
ORIGINAL_MANIFEST_SHA256 = '8e9f53a5b9ed95709de43a12b43684b979c25b38338e0edb512f715e666fc8cc'
BASE_MEMBERS = ('SUMMARY.json', 'ASSIGNMENT_HISTORY.json', 'WEIGHTED_GRAPHS.json',
                'PROTOCOL_SETTINGS.json', 'REVIEW_SCOPE.json', 'FULL_AUDIT_REFERENCE.json')
MEMBERS = BASE_MEMBERS + tuple(f'seed-1730/provider/slot-{i}/{n}'
    for i in range(1, 10) for n in ('request.json', 'receipt.json', 'raw_response.bin'))


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(value):
    return sha(encoded(value))


def decode(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, 'duplicate_json_key')
            result[k] = v
        return result
    def bad(value):
        raise ValueError('nonfinite_json_number')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)


def read_zip(path, *, max_archive_bytes=32_000_000):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), 'duplicate_archive_member')
        require(all(not PurePosixPath(n).is_absolute() and '..' not in PurePosixPath(n).parts
                    and '\\' not in n and ':' not in n for n in names), 'unsafe_archive_member')
        require(sum(e.file_size for e in z.infolist()) <= max_archive_bytes, 'archive_too_large')
        return {n: z.read(n) for n in names}


def safe_output(output, sources):
    target = Path(output).resolve()
    for source in sources:
        source = Path(source).resolve()
        protected = source if source.is_dir() else source.parent
        require(not target.is_relative_to(protected), 'output_inside_source_evidence')
    require(not target.exists(), 'fresh_output_directory_required')
    return target


@dataclass
class Evidence:
    raw: dict
    archive_sha256: str
    source_paths: tuple = ()

    def __post_init__(self):
        require(all(n in self.raw for n in MEMBERS), 'required_evidence_missing')
        self.summary = decode(self.raw['SUMMARY.json'])
        self.histories = decode(self.raw['ASSIGNMENT_HISTORY.json'])
        self.graphs = decode(self.raw['WEIGHTED_GRAPHS.json'])
        self.rounds = [(i, r) for i, r in enumerate(self.summary['rounds'])
                       if r.get('arm') == ARM and r.get('seed') == 1730]
        self.rounds.sort(key=lambda item: (PROJECTS.index(item[1]['project']), item[1]['attempt']))
        require([(r['project'], r['attempt']) for _, r in self.rounds] ==
                [(p, i) for p in PROJECTS for i in range(1, 4)], 'nine_selected_attempts_required')
        self.slots = {}
        for slot in range(1, 10):
            prefix = f'seed-1730/provider/slot-{slot}/'
            receipt = decode(self.raw[prefix+'receipt.json'])
            key = (receipt['project'], receipt['project_attempt'])
            require(key not in self.slots, 'duplicate_receipt_mapping')
            self.slots[key] = (prefix, receipt, decode(self.raw[prefix+'request.json']))
        for _, r in self.rounds:
            _, receipt, _ = self.slots[(r['project'], r['attempt'])]
            require(receipt['parent_state_id'] == r['parent_state_id'] and
                    receipt['decoded_focus'] == r['focus'] and receipt['outcome'] == r['outcome'],
                    'receipt_round_binding_mismatch')

    def ref(self, member, pointer=''):
        require(member in self.raw, 'unknown_source_member')
        return {'archive_sha256': self.archive_sha256, 'member': member,
                'member_sha256': sha(self.raw[member]), 'json_pointer': pointer}

    @classmethod
    def open(cls, path):
        raw_bytes = Path(path).read_bytes()
        require(sha(raw_bytes) == ORIGINAL_SHA256, 'explicit_original_archive_binding_required')
        raw = read_zip(path)
        require(sha(raw['MANIFEST.json']) == ORIGINAL_MANIFEST_SHA256, 'original_manifest_binding')
        manifest = decode(raw['MANIFEST.json'])['files']
        for name in MEMBERS:
            require(sha(raw[name]) == manifest[name]['sha256'] and
                    len(raw[name]) == manifest[name]['bytes'], 'historical_member_hash_mismatch')
        return cls({n: raw[n] for n in MEMBERS}, sha(raw_bytes), (str(Path(path).resolve()),))


def support(kind, refs, *, check=None, missing=None):
    return {'status': kind, 'sources': refs, 'check': check, 'missing_basis': missing}


def fact(namespace, key, value, statement, claim_type, basis):
    return {'id': namespace+':'+key, 'value': value, 'statement': statement,
            'claim_type': claim_type, 'support': basis}


def owners(state):
    return {a.entity_id: a.service_id for a in state.assignments}


def endpoint_pair(graph, parent, retained):
    """Recalculate only the two recorded assignments, using the science's pure helper."""
    before, after = measure_weighted(graph, parent), measure_weighted(graph, retained)
    require(before['q'] == verify_weighted_endpoint(graph, parent) and
            after['q'] == verify_weighted_endpoint(graph, retained), 'endpoint_check_failed')
    services = []
    for service, row in before['services'].items():
        end = after['services'][service]
        services.append({'service_id': service,
            'before': {k: str(v) if isinstance(v, Fraction) else v for k, v in row.items()},
            'after': {k: str(v) if isinstance(v, Fraction) else v for k, v in end.items()},
            'Delta_CF': str(end['CF']-row['CF']), 'size_change': end['entities']-row['entities']})
    gain = after['q']-before['q']
    require(sum((Fraction(r['Delta_CF']) for r in services), Fraction()) == gain,
            'service_deltas_must_sum_to_exact_gain')
    return {'Q_parent': str(before['q']), 'Q_retained': str(after['q']),
            'exact_gain': str(gain), 'services': services}


def affected_relations(edges, before, after):
    rows, seen = [], set()
    for i, (a, b, weight) in enumerate(edges):
        require(a < b and (a, b) not in seen and type(weight) is int and weight > 0,
                'canonical_unique_positive_weighted_pair_required')
        seen.add((a, b))
        old, new = [before[a], before[b]], [after[a], after[b]]
        if old == new:
            continue
        kind = ('internalized' if old[0] != old[1] and new[0] == new[1] else
                'externalized' if old[0] == old[1] and new[0] != new[1] else
                'crossing_reassigned' if old[0] != old[1] else 'internal_reassigned')
        rows.append({'entity_ids': [a, b], 'weight': weight, 'before_services': old,
                     'after_services': new, 'classification': kind, 'edge_index': i,
                     'meaning': 'static structural change; not an additive causal score contribution'})
    return rows


def operation_details(wire, parent, child, config):
    if wire is None:
        require(parent.state_id == child.state_id, 'changed_state_requires_atomic_operation')
        return None
    op = operation_from_dict(wire, config, parent, 'G1')
    result = materialize(op, parent, config)
    require(result.valid and result.candidate.state_id == child.state_id, 'recorded_operation_delta_mismatch')
    row = operation_record(op, parent, config)
    row['display_name'] = {'transfer': 'Move', 'exchange': 'Exchange', 'group_move': 'GroupMove'}.get(wire['type'], wire['type'])
    row['atomic'] = True
    row['component_members'] = {c.component_id: list(c.entity_ids) for c in config.components
                                if c.component_id in row['component_ids']}
    a, b = owners(parent), owners(child)
    row['assignment_delta'] = [{'entity_id': e, 'before': a[e], 'after': b[e]}
                               for e in sorted(a) if a[e] != b[e]]
    return row


def diagnostics(evidence, project, parent_id, retained_id):
    data = evidence.summary['projects'][project]
    result = []
    for view, key in (('legacy', 'legacy_view_id'), ('enriched', 'enriched_evaluation_view_id')):
        expected = data['evaluator_ids'].get(key)
        values = [data['states'].get(s, {}).get(view, {}) for s in (parent_id, retained_id)]
        bound = bool(expected) and all(v.get('state_id') == s and v.get('view_id') == expected and
            v.get('version') == 'postrun-development-evaluation-v1'
            for v, s in zip(values, (parent_id, retained_id)))
        for metric in ('SM', 'ICP', 'IFN', 'NED'):
            direction = 'higher_better' if metric == 'SM' else 'lower_better'
            rows = [v.get(metric, {}) for v in values]
            available = bound and all(r.get('status') == 'available' and
                r.get('direction') == direction and type(r.get('value')) in (int, float) for r in rows)
            before, after = (r['value'] for r in rows) if available else (None, None)
            change = after-before if available else None
            result.append({'view': view, 'view_id': expected, 'metric': metric,
                'evaluator': 'postrun-development-evaluation-v1', 'project': project,
                'before_state_id': parent_id, 'after_state_id': retained_id,
                'before': before, 'after': after, 'change': change, 'direction': direction,
                'worsened': (change < 0 if direction == 'higher_better' else change > 0) if available else None,
                'availability': 'available' if available else 'unavailable_or_partial',
                'authority': 'Post-run diagnostics - not used for acceptance',
                'held_out': False, 'evidence_overlap': 'shared static development evidence',
                'sources': [evidence.ref('SUMMARY.json', f'/projects/{project}/states/{s}/{view}/{metric}')
                            for s in (parent_id, retained_id)] if available else [],
                'missing_basis': None if available else 'matching state/view/evaluator metric records'})
    return result


OUTCOMES = {
    'committed': 'The recorded atomic operation was committed; its confirmed child is retained.',
    'no_positive_in_focus': 'The summary records no positive admissible result in this focus. Completeness is recorded, not independently replayed; whole-project optimality is not established.',
    'repeated_focus_same_parent': 'The same focus on the same parent reused the earlier recorded no-positive assessment; the parent is retained.',
    'repeated_focus_changed_parent': 'The focus recurred on a changed parent; this is a distinct decision context.',
    'abstention': 'The proposer abstained; the last confirmed state is retained.',
    'malformed': 'The recorded response was malformed; the last confirmed state is retained. Evaluation coverage follows the recorded counts.',
    'provider_failure': 'The provider failed; the last confirmed state is retained. Evaluation coverage follows the recorded counts.',
    'input_integrity_failure': 'Input integrity failed; the last confirmed state is retained. Evaluation coverage follows the recorded counts.',
    'incomplete_focus': 'The recorded focus scan was incomplete; the last confirmed state is retained. No complete-domain claim is made.',
    'incomplete_scan': 'The recorded scan was incomplete; the last confirmed state is retained. No complete-domain claim is made.',
    'selected_but_unconfirmed': 'A candidate was selected but its persistence was not confirmed; the parent remains retained.',
    'persistence_failure': 'A persistence failure left the last confirmed state retained; any selected candidate is separate.',
}


def coverage(rows, available=True):
    return {'status': ('unavailable_or_partial' if not available else
                       'assessed_findings_present' if rows else 'assessed_none_found'),
            'count': len(rows), 'scope': 'supplied, checked evidence for this recorded parent/retained pair'}


def build_card(evidence, index, row, seen, cumulative_gain, companion_binding):
    project, attempt = row['project'], row['attempt']
    namespace = f'{project}:1730:{attempt}:action'
    raw_graph = evidence.graphs[project]
    config = PilotConfig.from_dict(raw_graph['configuration'])
    history = evidence.histories[project]
    prep = history['states'][history['P0']]['preparation_id']
    graph = SimpleNamespace(config=config, preparation_id=prep, weighted_edges=raw_graph['weighted_edges'])
    def state(s):
        return state_from_dict(history['states'][s], config, prep)
    parent = state(row['parent_state_id'])
    # A selected endpoint is never substituted for the last confirmed state.
    retained = state(row['confirmed_state_id'])
    committed = row['outcome'] == 'committed'
    require(committed or retained.state_id == parent.state_id, 'unconfirmed_retained_state_changed')
    arithmetic = endpoint_pair(graph, parent, retained)
    require(arithmetic['Q_parent'] == row['parent_Q_w'] and
            arithmetic['Q_retained'] == row['confirmed_Q_w'] and
            arithmetic['exact_gain'] == row['committed_exact_gain'], 'recorded_exact_arithmetic_mismatch')
    require(not committed or Fraction(arithmetic['exact_gain']) > 0, 'strict_positive_confirmed_gain_required')
    operation = operation_details(row['committed_operation'] if committed else None, parent, retained, config)
    selected = row.get('selected')
    candidate = None
    if selected:
        candidate_id = selected['child_state_id']
        candidate = {'state_id': candidate_id, 'confirmed': committed,
                     'recorded_Q': str(Fraction(selected['q']['numerator'], selected['q']['denominator'])),
                     'independently_computed_Q': None, 'operation': selected['operation']}
        if candidate_id in history['states']:
            candidate['independently_computed_Q'] = str(measure_weighted(graph, state(candidate_id))['q'])
            require(candidate['recorded_Q'] == candidate['independently_computed_Q'], 'candidate_Q_mismatch')
    prefix, receipt, request = evidence.slots[(project, attempt)]
    row_ref = evidence.ref('SUMMARY.json', f'/rounds/{index}')
    refs = [row_ref, evidence.ref('WEIGHTED_GRAPHS.json', '/'+project),
            evidence.ref('ASSIGNMENT_HISTORY.json', '/'+project+'/states/'+parent.state_id),
            evidence.ref('ASSIGNMENT_HISTORY.json', '/'+project+'/states/'+retained.state_id)]
    recorded = support('recorded_assertion', [row_ref])
    computed = support('independently_recomputed', refs, check='recorded_endpoint_fraction_arithmetic_and_assignment_validation')
    unknown = support('unavailable_or_insufficient', [row_ref],
                      missing='full candidate table and original durable journal bytes')
    registry = {}
    def add(key, value, statement, typ='computed', basis=None):
        f = fact(namespace, key, value, statement, typ, basis or computed)
        registry[f['id']] = f
        return f['id']
    outcome_id = add('outcome', row['outcome'], OUTCOMES.get(row['outcome'],
        'The source records an unclassified outcome; no success is inferred.'), 'observed', recorded)
    focus_id = add('focus', row['focus'], 'Locked focus: '+', '.join(row['focus'])+'.', 'observed', recorded)
    origin = {'proposer': receipt.get('completion', {}).get('proposal_origin', 'unknown/non-LLM'),
              'controller': 'deterministic weighted focused controller',
              'acceptance_contract': raw_graph['contract']['gain_rule'],
              'explanation_renderer': VERSION}
    origin_id = add('origin', origin, f"Recorded proposer: {origin['proposer']}; operation selector: {origin['controller']}; renderer: {VERSION}. These have separate roles.", 'observed',
        support('recorded_assertion', [evidence.ref(prefix+'receipt.json', '/completion/proposal_origin'), refs[1]]))
    score_id = add('score', arithmetic, f"Exact Q: {arithmetic['Q_parent']} -> {arithmetic['Q_retained']}; confirmed gain {arithmetic['exact_gain']}.")
    checks = {'retained_assignment_valid': True,
        'occupancy': {s['service_id']: s['after']['entities'] for s in arithmetic['services']},
        'occupancy_within_registered_bounds': all(raw_graph['contract']['old_contract']['guard_min_service_size'] <= s['after']['entities'] <=
            raw_graph['contract']['old_contract']['guard_max_service_size'] for s in arithmetic['services']),
        'confirmed_component_movement_use': len(operation['component_ids']) if operation else 0,
        'cumulative_movements_as_recorded': row.get('cumulative_component_movements'),
        'within_recorded_budget': row.get('cumulative_component_movements', 0) <= raw_graph['contract']['edit_budget'],
        'no_cycle_in_supplied_confirmed_prefix': retained.state_id not in seen if committed else None,
        'constraint_human_origin': 'unknown; configuration alone does not establish a human origin',
        'recorded_selected_checks': {k: selected.get(k) for k in ('hard_valid', 'guard', 'within_budget', 'no_cycle', 'independently_verified')} if selected else None}
    checks['support_by_check'] = {
        'retained_assignment_valid': computed,
        'occupancy_within_registered_bounds': computed,
        'confirmed_component_movement_use': computed,
        'cumulative_movements_as_recorded': recorded,
        'within_recorded_budget': support('independently_recomputed', refs, check='recorded_cumulative_count_against_registered_budget'),
        'no_cycle_in_supplied_confirmed_prefix': support('independently_recomputed', refs, check='membership_in_supplied_confirmed_state_prefix_only'),
        'recorded_selected_checks': recorded,
        'constraint_human_origin': support('unavailable_or_insufficient', [refs[1]], missing='constraint author/origin record')}
    check_id = add('checks', checks, 'Assignment validity, occupancy and endpoint arithmetic are independently checked; recorded selector flags retain their recorded status.')
    if operation:
        changes = '; '.join(c+' from '+operation['source_services'][c]+' to '+operation['destination_services'][c]
                            for c in operation['component_ids'])
        statement = (f"{operation['display_name']} (wire type {operation['operation']['type']}): {changes}. "
                     f"One atomic event moves {operation['moved_components']} component(s) and {operation['moved_entities']} entities; "
                     f"cumulative recorded component movement use {row['cumulative_component_movements']}/{raw_graph['contract']['edit_budget']}. "
                     'No independent per-member reasons or gains are inferred.')
    else:
        statement = 'No confirmed ownership-changing operation; the actual parent/unchanged state is retained.'
    operation_id = add('operation', operation, statement)
    relation_rows = affected_relations(graph.weighted_edges, owners(parent), owners(retained))
    relation_ids = []
    for i, relation in enumerate(relation_rows):
        relation_ids.append(add('relation-'+str(i), relation,
            f"Static relation {relation['entity_ids'][0]} / {relation['entity_ids'][1]}: {relation['classification']}, weight {relation['weight']}.",
            basis=support('independently_recomputed', refs+[evidence.ref('WEIGHTED_GRAPHS.json',
                f'/{project}/weighted_edges/{relation["edge_index"]}')], check='unordered_relation_ownership_comparison')))
    service_ids = [add('service-'+s['service_id'], s,
        f"{s['service_id']}: exact CF change {s['Delta_CF']}; entity count {s['before']['entities']} -> {s['after']['entities']}.")
        for s in arithmetic['services']]
    metric_rows = diagnostics(evidence, project, parent.state_id, retained.state_id)
    metric_ids = [add('metric-'+r['view']+'-'+r['metric'], r,
        f"Post-run {r['view']} {r['metric']}: {r['before']} -> {r['after']}; {r['availability']}. Not used for acceptance; not held out.",
        'observed' if r['availability'] == 'available' else 'unknown',
        support('recorded_assertion' if r['availability'] == 'available' else 'unavailable_or_insufficient',
                r['sources'], missing=r['missing_basis'])) for r in metric_rows]
    counts = {k: row.get(k) for k in ('generated', 'assessed', 'hard_valid', 'admissible', 'domain_size', 'complete', 'cached_assessment')}
    search_id = add('search', counts, 'Search coverage and selection are recorded assertions. The registered selector is maximum exact Q, then fewest moved components, then operation ID; no decisive tie-break or independent argmax proof is available.', 'observed', recorded)
    resources = {k: row.get(k) for k in ('generation_starts', 'generation_transport_seconds', 'scan_seconds', 'usage', 'provider_integrity')}
    resources.update(monetary_cost=None, token_counts_are_accuracy=False)
    resource_id = add('resources', resources, 'Historical provider/scan use is recorded where available; missing cost is null, and token counts do not measure accuracy.', 'observed', recorded)
    unknown_id = add('limits', ['independent best-in-focus proof', 'decisive tie-break proof', 'full journal replay',
        'complete source-site provenance', 'runtime/deployment/business quality', 'original model reasoning'],
        'Candidate tables, full journal bytes and complete source-site evidence are omitted. Runtime, deployment and business-boundary quality are unmeasured. Original model reasoning and interpretation usefulness are unknown.', 'unknown', unknown)
    external = [f for f in relation_ids if registry[f]['value']['classification'] == 'externalized']
    negative = [f for f in service_ids if Fraction(registry[f]['value']['Delta_CF']) < 0]
    worsened = [f for f in metric_ids if registry[f]['value']['worsened']]
    movement = [operation_id] if operation else []
    occupancy = [f for f in service_ids if registry[f]['value']['size_change']]
    categories = {'externalized_relations': coverage(external), 'negative_service_contributions': coverage(negative),
        'movement_use': coverage(movement), 'occupancy_changes': coverage(occupancy),
        'worsened_diagnostics': coverage(worsened, all(r['availability'] == 'available' for r in metric_rows)),
        'runtime_deployment_business_effects': coverage([], False), 'provider_resources': coverage([resource_id])}
    mandatory = list(dict.fromkeys(external+negative+movement+occupancy+worsened+[resource_id]))
    card = {'schema': VERSION, 'attempt_id': f'{project}:1730:{attempt}', 'namespace': namespace,
        'project': project, 'seed': 1730, 'attempt': attempt, 'parent_state_id': parent.state_id,
        'retained_state_id': retained.state_id, 'candidate': candidate, 'outcome': row['outcome'],
        'locked_focus': row['focus'], 'origins': origin, 'arithmetic': arithmetic,
        'operation': operation, 'relations': relation_rows, 'diagnostics': metric_rows,
        'checks': checks, 'coverage': categories, 'mandatory_fact_ids': mandatory, 'facts': registry,
        'sections': {'What happened?': [outcome_id, focus_id, origin_id, operation_id],
            'Why did the contract allow or retain this state?': [score_id, check_id, search_id],
            'What worsened, cost resources, or traded off?': mandatory,
            'What is unknown or needs review?': [unknown_id]},
        'closure': {'level': 'compact_summary_and_reference', 'recorded_status': evidence.summary['status'],
                    'journal_replayed': False},
        'binding': {'original_science_sha': evidence.summary['declaration']['original_source_sha'],
            'archive_producer_sha': evidence.summary['binding']['published_sha'],
            'companion': companion_binding, 'protocol': VERSION, 'evidence_archive_sha256': evidence.archive_sha256},
        'interpretation': {'status': 'NOT_REQUESTED', 'semantic_verification': False},
        'cumulative_confirmed_gain': str(cumulative_gain+Fraction(arithmetic['exact_gain']))}
    card['facts_sha256'] = identity(registry)
    return card


def lineage_for(project, initial, cards, *, history_complete=True, final_owners=None):
    current, events = dict(initial), {e: [] for e in initial}
    for card in cards:
        if card['outcome'] != 'committed' or not card['operation']:
            continue
        for delta in card['operation']['assignment_delta']:
            e = delta['entity_id']
            if current.get(e) != delta['before']:
                history_complete = False
            current[e] = delta['after']
            events[e].append(card['attempt_id'])
    components = {}
    for card in cards:
        if card['operation']:
            components.update(card['operation']['component_members'])
    if final_owners is not None:
        require(set(final_owners) == set(initial), 'lineage_owner_universe')
        if current != final_owners:
            history_complete = False
        current = dict(final_owners)
    return [{'project': project, 'entity_id': e, 'initial_P0_owner': initial[e], 'final_confirmed_owner': current[e],
        'confirmed_atomic_events': events[e], 'last_ownership_change': events[e][-1] if events[e] else None,
        'status': 'history_gap' if not history_complete else 'changed_by_confirmed_events' if events[e] else 'inherited_from_P0',
        'history_scope': 'supplied compact confirmed sequence; original journal not replayed',
        'component_id': next((c for c, members in components.items() if e in members), e)} for e in sorted(initial)]


def build_all(evidence, companion_binding):
    cards, lineage, developer = [], [], []
    for project in PROJECTS:
        h = evidence.histories[project]
        seen, gain, project_cards = [h['P0']], Fraction(), []
        history_complete = True
        cumulative_movements = 0
        for index, row in evidence.rounds:
            if row['project'] != project:
                continue
            if row['parent_state_id'] != seen[-1]:
                history_complete = False
            card = build_card(evidence, index, row, seen, gain, companion_binding)
            gain = Fraction(card['cumulative_confirmed_gain'])
            cumulative_movements += card['checks']['confirmed_component_movement_use']
            require(cumulative_movements == row['cumulative_component_movements'], 'movement_accounting_mismatch')
            prior = [c for c in project_cards if c['locked_focus'] == card['locked_focus']]
            repeat = ('same_parent' if prior[-1]['parent_state_id'] == card['parent_state_id'] else 'changed_parent') if prior else 'first_seen'
            card['focus_history_context'] = repeat
            developer.append({'attempt_id': card['attempt_id'], 'parent': card['parent_state_id'],
                'retained': card['retained_state_id'], 'outcome': card['outcome'],
                'exact_gain': card['arithmetic']['exact_gain'], 'cumulative_confirmed_gain': str(gain),
                'focus_context': repeat, 'movement_use': card['checks']['confirmed_component_movement_use'],
                'cumulative_movement_use': cumulative_movements,
                'search': card['facts'][card['namespace']+':search']['value'],
                'resources': card['facts'][card['namespace']+':resources']['value'],
                'metric_tradeoffs': [r for r in card['diagnostics'] if r['worsened']],
                'missing_evidence': card['facts'][card['namespace']+':limits']['value'],
                'evidence_fact_ids': [card['namespace']+':'+k for k in ('score', 'checks', 'search', 'resources', 'limits')],
                'inspection_question': 'What proposal-visible evidence supports this repeated focus?' if prior else None,
                'question_status': 'question_only_not_a_proven_cause'})
            project_cards.append(card)
            if card['outcome'] == 'committed':
                seen.append(card['retained_state_id'])
        require(seen[-1] == h['arms'][ARM]['final_state_id'], 'final_confirmed_binding_mismatch')
        initial = {a['entity_id']: a['service_id'] for a in h['states'][h['P0']]['assignments']}
        final = {a['entity_id']: a['service_id'] for a in h['states'][seen[-1]]['assignments']}
        history_complete = history_complete and seen == h['arms'][ARM]['state_ids']
        entries = lineage_for(project, initial, project_cards, history_complete=history_complete, final_owners=final)
        require(all(e['final_confirmed_owner'] == final[e['entity_id']] for e in entries), 'lineage_final_owner_mismatch')
        config = PilotConfig.from_dict(evidence.graphs[project]['configuration'])
        for entry in entries:
            entry['component_id'] = config.entity_to_component[entry['entity_id']]
            entry['sources'] = [evidence.ref('ASSIGNMENT_HISTORY.json', '/'+project),
                               *[evidence.ref('SUMMARY.json', f'/rounds/{i}') for i, r in evidence.rounds if r['project'] == project]]
        lineage.extend(entries)
        cards.extend(project_cards)
    return {'schema': VERSION, 'cards': cards, 'developer_diagnostics': developer, 'ownership': lineage,
            'usefulness': 'NOT_EVALUATED', 'causal_faithfulness_efficacy': 'NOT_EVALUATED'}


def render_card(card):
    lines = [f"# {card['attempt_id']}", '', f"Outcome: **{card['outcome']}**. Parent `{card['parent_state_id']}`; retained `{card['retained_state_id']}`.", '']
    for title, ids in card['sections'].items():
        lines += ['## '+title, '']
        if title.startswith('What worsened'):
            lines += [f"- {key}: {value['status']} ({value['count']}); scope: {value['scope']}." for key, value in card['coverage'].items()]
            lines += ['', 'Size and crossing changes are recorded changes, not automatically business-quality defects.', '']
        lines += [f"- {card['facts'][i]['statement']} [{card['facts'][i]['support']['status']}; `{i}`]" for i in ids]
        lines.append('')
    lines += ['## Complete facts and details', '', 'Each relation is listed once. Exchange/GroupMove events are atomic. Edges are not additive causal gains.', '',
              f"[Complete machine-readable card]({card['attempt_id'].replace(':', '-')}.json)", '',
              '<details><summary>Service arithmetic, relation rows, diagnostics and source locators</summary>', '',
              '```json', json.dumps(card['facts'], indent=2, ensure_ascii=False), '```', '', '</details>', '',
              '## Optional model interpretation', '', 'Status: '+card['interpretation']['status']+'.',
              'Any model text is not semantically verified and not the original model reasoning.', '']
    if card['interpretation'].get('status') == 'accepted_unverified':
        import html
        lines += ['Host-selected statements:', '']
        lines += ['- '+html.escape(s) for s in card['interpretation']['host_selected_statements']]
        lines.append('')
        for item in card['interpretation']['model_interpretations']:
            lines += [item['kind']+' (unverified):', '', '> '+html.escape(item['text']).replace('\n', '\n> '), '']
            for field, label in (('entity_ids', 'Entity IDs'), ('service_ids', 'Service IDs')):
                refs = ', '.join('<code>'+html.escape(ref)+'</code>' for ref in item[field])
                lines.append(label+': '+(refs or 'None supplied')+'.')
            refs = ', '.join('<code>'+html.escape('facts['+json.dumps(ref)+']')+'</code>'
                             for ref in item['fact_ids'])
            card_file = card['attempt_id'].replace(':', '-')+'.json'
            lines += [f'Fact references (lookup in [same card JSON]({card_file})): '+(refs or 'None supplied')+'.',
                      'References identify supplied evidence; they do not establish semantic entailment.', '']
    return '\n'.join(lines)


def validate_product(product, evidence):
    """Check host artifact structure, local namespaces and exact source locators."""
    require(product['schema'] == VERSION and len(product['cards']) == 9, 'product_schema')
    types = {'observed', 'computed', 'human_constraint', 'model_interpretation', 'unknown'}
    statuses = {'recorded_assertion', 'independently_recomputed', 'independently_replayed', 'unavailable_or_insufficient'}
    def locator(ref):
        if 'member' not in ref:
            return
        require(ref['archive_sha256'] == evidence.archive_sha256 and
                ref['member_sha256'] == sha(evidence.raw[ref['member']]), 'source_locator_hash')
        current = decode(evidence.raw[ref['member']])
        for part in ref['json_pointer'].split('/')[1:]:
            part = part.replace('~1', '/').replace('~0', '~')
            current = current[int(part)] if isinstance(current, list) else current[part]
    def walk(value):
        if isinstance(value, dict):
            if 'member' in value and 'json_pointer' in value:
                locator(value)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    for card in product['cards']:
        require(card['facts_sha256'] == identity(card['facts']), 'host_fact_hash')
        require(set(card['sections']) == {'What happened?', 'Why did the contract allow or retain this state?',
            'What worsened, cost resources, or traded off?', 'What is unknown or needs review?'}, 'card_section_schema')
        for key, f in card['facts'].items():
            require(key == f['id'] and key.startswith(card['namespace']+':') and f['claim_type'] in types
                    and f['support']['status'] in statuses and type(f['statement']) is str, 'fact_schema')
        for ids in card['sections'].values():
            require(type(ids) is list and len(ids) == len(set(ids)) and set(ids) <= set(card['facts']), 'section_fact_references')
        require(set(card['mandatory_fact_ids']) <= set(card['sections']['What worsened, cost resources, or traded off?']), 'mandatory_coverage_missing')
        for row in card['coverage'].values():
            require(row['status'] in ('assessed_none_found', 'assessed_findings_present', 'unavailable_or_partial')
                    and type(row['count']) is int and row['count'] >= 0, 'coverage_schema')
    walk(product)
    return {'cards': 9, 'fact_ids': sum(len(c['facts']) for c in product['cards']), 'all_source_locators_resolve': True}


def write_json(path, value):
    with Path(path).open('xb') as f:
        f.write(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False).encode()+b'\n')


def write_product(product, output, sources=()):
    root = safe_output(output, sources)
    root.mkdir(parents=True)
    (root/'cards').mkdir()
    for card in product['cards']:
        name = card['attempt_id'].replace(':', '-')
        write_json(root/'cards'/(name+'.json'), card)
        (root/'cards'/(name+'.md')).write_text(render_card(card), encoding='utf-8')
    write_json(root/'FACTS.json', product)
    write_json(root/'DEVELOPER_DIAGNOSTICS.json', product['developer_diagnostics'])
    write_json(root/'OWNERSHIP.json', product['ownership'])
    rows = ['# Developer diagnostics', '', '| Attempt | Outcome | Exact gain | Cumulative gain | Focus context | Movement |',
            '|---|---|---|---|---|---|']
    rows += [f"| [{r['attempt_id']}](cards/{r['attempt_id'].replace(':', '-')}.md) | {r['outcome']} | {r['exact_gain']} | {r['cumulative_confirmed_gain']} | {r['focus_context']} | {r['movement_use']} |" for r in product['developer_diagnostics']]
    rows += ['', 'Complete search counts, null costs, provider use, trade-offs and evidence links: [JSON](DEVELOPER_DIAGNOSTICS.json).',
             'Inspection questions are hypotheses only. These artifacts never enter scientific prompts or history.']
    (root/'DEVELOPER_DIAGNOSTICS.md').write_text('\n'.join(rows)+'\n', encoding='utf-8')
    rows = ['# Final ownership', '', 'Compact confirmed history only; no original journal replay.', '',
            '| Project / Entity | Component | P0 owner | Final owner | Events | Status |', '|---|---|---|---|---|---|']
    for r in product['ownership']:
        links = ', '.join(f"[{e}](cards/{e.replace(':', '-')}.md)" for e in r['confirmed_atomic_events']) or 'None'
        rows.append(f"| {r['project']} / {r['entity_id']} | {r['component_id']} | {r['initial_P0_owner']} | {r['final_confirmed_owner']} | {links} | {r['status']} |")
    (root/'OWNERSHIP.md').write_text('\n'.join(rows)+'\n', encoding='utf-8')
    return root
