"""Detached post-run diagnostics. No controller, provider, search or writer imports.

Inputs are archival states and one frozen observation view. Return values have
no acceptance authority; exceptions never modify their inputs or select a state.
"""
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
import re

from .pilot_contracts import PilotConfig, PilotState
from .pilot_runtime import canonical_json, fingerprint
from .pilot_replication import (resolved_calls, disjoint_formulas, DIRECTIONS,
    FORMULA_PROFILE, ADAPTER_PROFILE, MISSING_CALLS, NO_RESOLVED_CALLS, REPOSITORY)

VERSION = 'postrun-development-evaluation-v1'
CLAIM = 'POSTHOC_DEVELOPMENT_EVALUATION'
METRICS = tuple(DIRECTIONS)


@dataclass(frozen=True)
class EvaluationView:
    preparation_id: str
    config_json: str
    calls: tuple | None
    binding_json: str
    coverage_json: str

    @property
    def config(self):
        return PilotConfig.from_dict(json.loads(self.config_json))

    @property
    def identity(self):
        return fingerprint({'binding': json.loads(self.binding_json),
            'coverage': json.loads(self.coverage_json), 'calls': self.calls,
            'configuration': json.loads(self.config_json)})


def freeze_view(preparation_id, configuration, metadata, implementation):
    """Parse full frozen observations exactly once. Never derive calls from edges.

    The archival loader must authenticate the preparation before calling this.
    Missing evidence remains usable for NED, with typed call unavailability.
    All retained values are immutable or detached canonical JSON strings.
    """
    config = PilotConfig.from_dict(configuration)
    text = None if metadata is None else metadata.get('text')
    calls, coverage = resolved_calls(preparation_id, config, text)
    source = {} if metadata is None else metadata.get('project', {})
    files = source.get('files', [])
    binding = {'version': VERSION, 'preparation_id': preparation_id,
        'formula_profile': FORMULA_PROFILE, 'adapter_profile': ADAPTER_PROFILE,
        'implementation': implementation,
        'raw_observations_sha256': fingerprint(text),
        'source_snapshot': None if metadata is None else {
            'roots': metadata['settings'], 'inventory_fingerprint': metadata['inventory_fingerprint'],
            'files': [{'path': f['path'], 'sha256': f['sha256']} for f in files]},
        'entity_ids': list(config.entity_ids), 'service_ids': list(config.service_ids),
        'ownership_policy': source.get('policy_version', 'unavailable'),
        'parser_version': source.get('parser_version', 'unavailable'),
        'resolution_version': source.get('resolution_version', 'unavailable')}
    incidence = Counter(i for pair in calls or () for i in set(pair))
    qualified = coverage.get('call_observation_count')
    resolved = coverage.get('resolved_call_count')
    coverage.update(eligible_entities=len(config.entity_ids), inventoried_files=len(files) if metadata else None,
        parsed_files=sum(f['disposition'] == 'parsed' for f in files) if metadata else None,
        file_dispositions=dict(Counter(f['disposition'] for f in files)) if metadata else None,
        recorded_qualified_resolution_fraction=resolved / qualified if qualified else None,
        resolution_fraction_is_recall=False,
        incident_resolved_observations={e: incidence[i] for i, e in enumerate(config.entity_ids)} if calls is not None else None,
        resolved_call_isolates=[e for i, e in enumerate(config.entity_ids) if not incidence[i]] if calls is not None else None,
        unresolved_examples_selection='first five by canonical entity order then observation ID; independent of outcome')
    observations = source.get('observations', [])
    # Full extraction records add source spans/receiver examples, never new calls.
    examples = sorted((o for o in observations if o['kind'] == 'qualified_invocation' and
                       o['status'] == 'unresolved'), key=lambda o: (o['source_id'], o['observation_id']))[:5]
    coverage['unresolved_examples'] = [{k: o.get(k) for k in (
        'source_id', 'source_path', 'observation_id', 'raw_target', 'reason', 'excerpt', 'span')} for o in examples]
    return EvaluationView(preparation_id, canonical_json(configuration),
        None if calls is None else tuple(calls), canonical_json(binding), canonical_json(coverage))


def materialize(view, state):
    if state['preparation_id'] != view.preparation_id:
        raise ValueError('preparation_mismatch')
    checked = PilotState.from_candidate(view.preparation_id, state['assignments'], view.config)
    if checked.state_id != state['state_id']:
        raise ValueError('state_identity_mismatch')
    return checked


def evaluate(view, state, *, enabled=True):
    record = {'version': VERSION, 'claim': CLAIM, 'authority': 'display_only',
        'view_id': view.identity, 'state_id': state.get('state_id') if isinstance(state, dict) else None,
        'membership_profile': 'disjoint'}
    try:
        checked = materialize(view, state)
    except (TypeError, KeyError, ValueError) as exc:
        record.update(validity='invalid', detail=str(exc))
        values, statuses = {}, {m: 'unavailable_invalid_state' for m in METRICS}
    else:
        record['validity'] = 'valid'
        config = view.config
        owners = {a.entity_id: a.service_id for a in checked.assignments}
        membership = [config.service_ids.index(owners[e]) for e in config.entity_ids]
        record['service_sizes'] = [membership.count(s) for s in range(len(config.service_ids))]
        values, statuses = {}, {}
        if not enabled:
            statuses = {m: 'disabled' for m in METRICS}
        else:
            try:
                values = disjoint_formulas(membership, view.calls or ())
                if type(values) is not dict:
                    raise ValueError('malformed_metric_values')
            except Exception as exc:
                statuses = {m: 'failed_metric_exception:' + type(exc).__name__ for m in METRICS}
            for m in METRICS:
                if m != 'NED' and view.calls is None:
                    statuses[m] = MISSING_CALLS
                elif m != 'NED' and not view.calls:
                    statuses[m] = NO_RESOLVED_CALLS
    for m in METRICS:
        status = statuses.get(m, 'available')
        value = values.get(m) if status == 'available' else None
        if status == 'available' and (type(value) not in (float, int) or not math.isfinite(value)):
            value, status = None, 'failed_nonfinite_or_malformed_metric'
        record[m] = {'value': value, 'status': status, 'direction': DIRECTIONS[m]}
    return record


def raw_delta(initial, final):
    """Never divide by a zero or signed baseline; availability is per metric."""
    result = {}
    for m in METRICS:
        available = all(r[m]['status'] == 'available' for r in (initial, final))
        value = final[m]['value'] - initial[m]['value'] if available else None
        status = 'available' if available else 'unavailable_endpoint_metric'
        if value is not None and not math.isfinite(value):
            value, status = None, 'failed_nonfinite_delta'
        result[m] = {'value': value, 'status': status, 'direction': DIRECTIONS[m]}
    return result


def evaluate_project(view, project, *, enabled=True):
    """Use only a previously reconstructed closed episode; final is last, never best."""
    if not project.get('closed'):
        raise ValueError('closed_episode_required')
    states = project['states']
    if not states or [s['revision'] for s in states] != list(range(len(states))):
        raise ValueError('confirmed_revision_sequence')
    ids = [s['state']['state_id'] for s in states]
    if len(set(ids)) != len(ids) or project['last_confirmed_state_id'] != ids[-1]:
        raise ValueError('last_confirmed_identity')
    # Validate all links before any metric work; invalid lineage is never relabeled.
    revision = 0
    for number, attempt in enumerate(project['attempts'], 1):
        if attempt['attempt'] != number or attempt['parent_state_id'] != ids[revision]:
            raise ValueError('attempt_parent_linkage')
        if attempt['outcome'] == 'committed':
            revision += 1
            if revision >= len(ids):
                raise ValueError('missing_confirmed_child')
        if attempt['retained_revision'] != revision or attempt['retained_state_id'] != ids[revision]:
            raise ValueError('retained_state_linkage')
    if revision != len(states) - 1:
        raise ValueError('unbound_confirmed_state')
    rows = [{**evaluate(view, s['state'], enabled=enabled), 'revision': s['revision'],
        'label': 'P' + str(s['revision']), 'Q': s['Q'],
        'state': json.loads(canonical_json(s['state']))} for s in states]
    attempts = [{'attempt': 0, 'outcome': 'original_P0', 'revision': 0, 'state_id': ids[0],
                 'Q': rows[0]['Q'], **{m: rows[0][m] for m in METRICS}}]
    for a in project['attempts']:
        r = rows[a['retained_revision']]
        attempts.append({'attempt': a['attempt'], 'outcome': a['outcome'], 'revision': r['revision'],
            'state_id': r['state_id'], 'Q': r['Q'], **{m: r[m] for m in METRICS}})
    coverage = json.loads(view.coverage_json)
    original = {a['entity_id']: a['service_id'] for a in states[0]['state']['assignments']}
    incidence = coverage['incident_resolved_observations']
    coverage['affected_entities_by_revision'] = [{
        'revision': r['revision'], 'changed_since_P0': [{
            'entity_id': a['entity_id'], 'incident_resolved_observations': None if incidence is None else incidence[a['entity_id']]}
            for a in r['state']['assignments'] if original[a['entity_id']] != a['service_id']]}
        for r in states[1:]]
    return {'claim': CLAIM, 'view_id': view.identity, 'binding': json.loads(view.binding_json),
        'coverage': coverage, 'N': len(view.config.entity_ids), 'K': len(view.config.service_ids),
        'initializer': project['initializer'], 'journal_sha256': project['journal_sha256'],
        'rows': rows, 'final_revision': rows[-1]['revision'], 'final_state_id': ids[-1],
        'delta': raw_delta(rows[0], rows[-1]), 'attempts': attempts,
        'unique_states_evaluated': len(rows), 'call_adapter_parses': 1}


def import_external(view, manifest, output_raw, run_record_raw):
    """Strict matched disjoint FQN lane. Declared provenance is not authentication.

    Caller supplies original output and run record bytes; paper scores and local
    advice cannot substitute for either. No fitting, projections, K selection or
    silent repair occurs. Refusal returns no experimental metric row.
    """
    try:
        binding = json.loads(view.binding_json)
        def require(condition, reason):
            if not condition:
                raise ValueError(reason)
        require(manifest['schema'] == VERSION, 'unsupported_import_schema')
        require(manifest['membership_profile'] == 'disjoint', 'native_overlap_unsupported')
        require(manifest['source_snapshot'] == binding['source_snapshot'] and binding['source_snapshot'] is not None,
                'source_snapshot_mismatch')
        require(manifest['entity_ids'] == binding['entity_ids'], 'entity_universe_mismatch')
        require(manifest['entity_mapping'] == [{'external_id': e, 'entity_id': e} for e in binding['entity_ids']],
                'exact_fqn_identity_mapping_required')
        require(type(manifest['K']) is int and manifest['K'] == len(view.config.service_ids), 'K_mismatch')
        require(manifest['coverage'] == {'assigned': len(view.config.entity_ids), 'outliers': 0, 'replicated': 0}, 'coverage_mismatch')
        require(manifest['evaluator'] == {'version': VERSION, 'view_id': view.identity}, 'evaluator_mismatch')
        method = manifest['method']
        require(all(isinstance(method[k], str) and method[k].strip() for k in ('name', 'version', 'repository', 'variant')), 'method_provenance_missing')
        if method['name'].casefold() == 'mo2om':
            require(method['repository'] == 'https://github.com/' + REPOSITORY and
                re.fullmatch('[0-9a-f]{40}', method['version']) is not None,
                'official_mo2om_source_provenance_required')
            require(method['variant'] == 'predeclared-hard-membership-argmax', 'matched_disjoint_variant_required')
        require(isinstance(manifest['initializer'], str) and bool(manifest['initializer'].strip()), 'initializer_missing')
        require(type(manifest['seed']) is int or manifest['seed'] == 'not_applicable', 'seed_missing')
        require(isinstance(manifest['config'], dict) and bool(manifest['config']), 'configuration_missing')
        require(isinstance(manifest['cost'], dict) and manifest['cost'].get('status') in ('recorded', 'unavailable')
                and bool(manifest['cost'].get('provenance')), 'cost_provenance_missing')
        provenance = manifest['provenance']
        require(provenance['output_sha256'] == hashlib.sha256(output_raw).hexdigest(), 'output_hash_mismatch')
        require(provenance['run_record_sha256'] == hashlib.sha256(run_record_raw).hexdigest(), 'run_record_hash_mismatch')
        require(provenance['kind'] == 'original_method_run' and bool(provenance['origin_evidence']), 'original_run_provenance_required')
        def strict_json(raw):
            def pairs(items):
                result = {}
                for key, value in items:
                    require(key not in result, 'duplicate_json_key')
                    result[key] = value
                return result
            def nonfinite(value):
                raise ValueError('nonfinite_json')
            return json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
        run_record = strict_json(run_record_raw)
        expected = {k: manifest[k] for k in ('method', 'source_snapshot', 'entity_ids', 'K', 'membership_profile',
                    'initializer', 'seed', 'config', 'cost')}
        expected['output_sha256'] = provenance['output_sha256']
        require(run_record == expected, 'original_run_binding_mismatch')
        raw = strict_json(output_raw)
        require(set(raw) == {'services', 'assignments'}, 'assignment_only_output_required')
        services = raw['services']
        require(isinstance(services, list) and len(services) == manifest['K'] and
            all(isinstance(s, str) and s.strip() for s in services) and len(set(services)) == len(services), 'service_catalog_invalid')
        require(all(set(a) == {'entity_id', 'service_id'} for a in raw['assignments']), 'disjoint_assignment_required')
        translation = dict(zip(services, view.config.service_ids))
        candidate = [{'entity_id': a['entity_id'], 'service_id': translation[a['service_id']]} for a in raw['assignments']]
        state = PilotState.from_candidate(view.preparation_id, candidate, view.config)
        detached = {'preparation_id': state.preparation_id, 'state_id': state.state_id, 'assignments': candidate}
        return {'status': 'COMPATIBLE_RECOMPUTED', 'provenance_status': 'supplied original run record; origin independently reviewable, not cryptographically authenticated',
                'manifest': json.loads(canonical_json(manifest)), 'result': evaluate(view, detached)}
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        return {'status': 'INCOMPATIBLE', 'reason': str(exc), 'result': None}
