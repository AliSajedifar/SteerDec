"""Post-run Mo2oM replication diagnostics. No controller/prompt dependencies.

Independent disjoint compatibility implementation of the pinned behavioral
specification; external source is not distributed. See docs/replication-diagnostics.md.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import math
from pathlib import Path

from .pilot_contracts import validate_pilot_candidate
from .pilot_runtime import canonical_json, fingerprint

VERSION = 'mo2om-display-diagnostics-v1'
FORMULA_PROFILE = 'mo2om-pinned-disjoint-v1'
ADAPTER_PROFILE = 'steerdec-resolved-method-calls-v1'
REPOSITORY = 'Morteza-24/Monolith-to-Microservice'
COMMIT = 'a1c870ce19b4755b0bf343e2d9145bd5a0920185'
SOURCE_HASHES = {
    'EvaluationMeasures.py': '7a24079bc6eed41c21d3ad913efb97a2714d6624591338e0e73d9ca483d142de',
    'ground_truth_evaluator.py': 'c31fa29ad403dd25577917ffbfc956885a0993b934cd21cb80b1858419b50ec0'}
TITLE = 'Mo2oM replication diagnostics — display only'
NOTICE = 'Display-only diagnostics; not used by SteerDec acceptance or ranking.'
DIRECTIONS = {'SM': 'higher_better', 'ICP': 'lower_better', 'IFN': 'lower_better', 'NED': 'lower_better'}
MISSING_CALLS = 'unavailable_missing_directional_call_observations'
NO_RESOLVED_CALLS = 'unavailable_no_resolved_call_evidence'
COVERAGE_NOTICE = 'Unqualified calls are not observed; the adapter is not official-parser-equivalent.'


def disjoint_formulas(membership, calls):
    """Numeric indices in frozen order; calls are directed (source, destination).

    Complete, nonempty, disjoint services only. Repeated pairs are call-site
    multiplicity. Self calls contribute to ICP's denominator, but not SM.
    """
    if not membership or any(type(s) is not int or s < 0 for s in membership):
        raise ValueError('complete_disjoint_membership_required')
    sizes = Counter(membership)
    k = len(sizes)
    if set(sizes) != set(range(k)):
        raise ValueError('contiguous_nonempty_services_required')
    pairs = Counter(calls)
    if any(type(i) is not int or type(j) is not int or not 0 <= i < len(membership) or
           not 0 <= j < len(membership) for i, j in pairs):
        raise ValueError('resolved_internal_call_indices_required')
    inside, between, interfaces = Counter(), Counter(), set()
    cross_weight = total_weight = 0.0
    for (i, j), count in sorted(pairs.items()):
        source, destination = membership[i], membership[j]
        weight = 1.0 + math.log(count)
        total_weight += weight
        if source != destination:
            cross_weight += weight
            between[source, destination] += count
            interfaces.add((destination, j))
        elif i != j:
            inside[source] += count
    cohesion = sum(inside[s] / sizes[s] ** 2 for s in range(k)) / k
    # The pinned ordered double loop counts each unordered pair twice.
    coupling = sum((between[a, b] + between[b, a]) / (sizes[a] * sizes[b])
                   for a in range(k) for b in range(a + 1, k))
    sm = cohesion - (coupling / (k * (k - 1) / 2) if k > 1 else 0.0)
    return {'SM': sm, 'ICP': cross_weight / total_weight if cross_weight else 0.0,
        'IFN': len(interfaces) / k,
        'NED': 1 - sum(n for n in sizes.values() if 5 <= n <= 20) / len(membership)}


def resolved_calls(preparation_id, config, data):
    """Use full frozen source-card-v1 observations, never selected prompt edges.

    Qualified invocation records retain ownership, target, kind and one record
    per call site. Constructors are excluded. Unqualified calls are not observed
    by this parser; unresolved/external observations are counted and ignored.
    """
    provenance = {'source_preparation_id': preparation_id, 'preparation_id': preparation_id,
        'entity_order_sha256': fingerprint(list(config.entity_ids)),
        'service_order_sha256': fingerprint(list(config.service_ids)),
        'adapter_version': ADAPTER_PROFILE, 'input_semantics': 'steerdec_adapted_resolved_qualified_invocations',
        'source': 'frozen EvidenceView full source-card-v1 relations (preparation.text.cards)',
        'official_parser_equivalent': False, 'direction_available': False, 'multiplicity_available': False,
        'unqualified_calls': 'not observed by existing parser; count unknown',
        'call_observation_count': None, 'resolved_call_count': None,
        'ignored_constructor_count': None, 'ignored_unresolved_count': None,
        'ignored_external_count': None, 'ignored_ambiguous_count': None}
    observations = []
    try:
        cards = {c['entity_id']: c for c in data['cards']}
        if set(cards) != set(config.entity_ids) or len(cards) != len(data['cards']):
            raise ValueError('card_universe')
        seen = set()
        for entity in config.entity_ids:
            card = cards[entity]
            if card.get('policy_version') != 'source-card-v1':
                raise ValueError('full_frozen_observation_profile_not_recorded')
            for r in card['relations']:
                if (r['kind'] not in ('qualified_invocation', 'constructor') or
                    r['status'] not in ('resolved', 'unresolved', 'external', 'ambiguous') or
                    not isinstance(r['observation_id'], str) or r['observation_id'] in seen):
                    raise ValueError('invalid_observation')
                seen.add(r['observation_id'])
                if r['status'] == 'resolved' and r['target_id'] not in cards:
                    raise ValueError('resolved_target_outside_universe')
                observations.append({'source_id': entity, **{key: r.get(key) for key in
                    ('observation_id', 'kind', 'status', 'target_id', 'reason', 'evidence_id')}})
    except (KeyError, TypeError, ValueError) as exc:
        provenance.update(status=MISSING_CALLS, reason=MISSING_CALLS,
            detail=str(exc), adapter_input_sha256=fingerprint({'preparation_id': preparation_id,
                'entity_order': list(config.entity_ids), 'unavailable': MISSING_CALLS}))
        return None, provenance
    observations.sort(key=lambda r: (config.entity_ids.index(r['source_id']), r['observation_id']))
    qualified = [r for r in observations if r['kind'] == 'qualified_invocation']
    indices = {e: i for i, e in enumerate(config.entity_ids)}
    calls = [(indices[r['source_id']], indices[r['target_id']]) for r in qualified if r['status'] == 'resolved']
    provenance.update(status='available', reason='resolved_qualified_call_sites_only',
        direction_available=True, multiplicity_available=True, observation_count=len(observations),
        call_observation_count=len(qualified), resolved_call_count=len(calls),
        ignored_constructor_count=len(observations) - len(qualified),
        **{'ignored_' + s + '_count': sum(r['status'] == s for r in qualified) for s in ('unresolved', 'external', 'ambiguous')},
        adapter_input_sha256=fingerprint({'preparation_id': preparation_id, 'entity_order': list(config.entity_ids),
            'observations': observations}))
    return calls, provenance


def source_record():
    implementation_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return {'repository': REPOSITORY, 'commit': COMMIT, 'source_file_hashes': SOURCE_HASHES.copy(),
        'formula_profile': FORMULA_PROFILE, 'formula_implementation_version': FORMULA_PROFILE, 'formula_implementation_sha256': implementation_hash,
        'input_adapter_profile': ADAPTER_PROFILE, 'input_adapter_implementation_sha256': implementation_hash,
        'formula_parity_tested': True, 'official_equivalence_status': 'disjoint_formula_parity_tested',
        'input_equivalence_status': 'steerdec_adapted_not_official_parser_equivalent'}


def evaluate_state(state, config, preparation_id, data=None, *, validity_reasons=(), **labels):
    """Detached post-state record. Unavailable and invalid values are always null."""
    calls, provenance = resolved_calls(preparation_id, config, data)
    record = {'version': VERSION, 'policy': 'display_only', 'source': source_record(),
        'state_id': None if state is None else state.get('state_id'),
        'membership_profile': 'disjoint', 'official_overlap_path_used': False,
        'input_provenance': provenance, **labels}
    reasons = list(validity_reasons)
    assignments = [] if state is None else state.get('assignments', [])
    try:
        validation = validate_pilot_candidate(assignments, config)
        reasons.extend(d.code + ': ' + d.message for d in validation.diagnostics)
        if state is None or state.get('preparation_id') != preparation_id:
            reasons.append('missing_or_mismatched_state')
    except (TypeError, ValueError, KeyError):
        reasons.append('incomplete_or_overlapping_materialization')
    record.update(validity_status='invalid' if reasons else 'valid', validity_reasons=reasons)
    values, status = {}, {}
    if not reasons:
        mapping = {a['entity_id']: a['service_id'] for a in assignments}
        membership = [config.service_ids.index(mapping[e]) for e in config.entity_ids]
        provenance['membership_input_sha256'] = fingerprint({'entity_order': list(config.entity_ids),
            'service_order': list(config.service_ids), 'membership': membership})
        try:
            values = disjoint_formulas(membership, [] if calls is None else calls)
            if type(values) is not dict:
                raise ValueError('malformed_metric_values')
        except Exception as exc:
            status = {name: 'failed_metric_exception:' + type(exc).__name__ for name in DIRECTIONS}
    for name, direction in DIRECTIONS.items():
        reason = ('unavailable_invalid_state' if reasons else status.get(name) or
            (MISSING_CALLS if calls is None and name != 'NED' else
             NO_RESOLVED_CALLS if calls == [] and name != 'NED' else 'available'))
        value = values.get(name) if reason == 'available' else None
        if reason == 'available' and (type(value) not in (int, float) or not math.isfinite(value)):
            value, reason = None, 'failed_nonfinite_or_malformed_metric'
        record[name] = {'value': value, 'status': reason, 'direction': direction}
    return record


def diagnostics_for_run(events, config, preparation_id, *, data=None, condition=None,
                        confirmed_state=None, confirmed_revision=None, reconstruction=None):
    """Called only during final derived export, after journal close and reconstruction."""
    if reconstruction is not None:
        from .pilot_proposals import state_dict
        confirmed_state = state_dict(reconstruction.accepted_state)
        confirmed_revision = reconstruction.accepted_revision
    checked_count = len(events) if reconstruction is None else reconstruction.events_read
    rows = []
    for index, event in enumerate(events):
        checked = index < checked_count
        if event.get('event_type') == 'baseline_import':
            kind = 'accepted' if checked and type(confirmed_revision) is int and confirmed_revision >= 0 else 'raw_proposal'
            rows.append(evaluate_state(event['candidate'], config, preparation_id, data, state_kind=kind,
                phase='baseline_import', condition=condition, logical_slot=None, event_seq=index,
                recorded_decision='accepted', decision='accepted' if kind == 'accepted' else 'unconfirmed',
                accepted_revision=0 if kind == 'accepted' else None))
        if event.get('event_type') != 'outcome':
            continue
        reasons = [d['code'] + ': ' + d['message'] for key in ('parse_diagnostics', 'materialization_diagnostics')
                   for d in event.get(key, [])]
        confirmed = checked and (event['decision'] != 'accepted' or (type(confirmed_revision) is int and
            type(event['accepted_revision']) is int and event['accepted_revision'] <= confirmed_revision))
        row = evaluate_state(event.get('candidate'), config, preparation_id, data, validity_reasons=reasons,
            state_kind='raw_proposal', phase=event['kind'], condition=condition,
            logical_slot=event['attempt_index'], event_seq=index, recorded_decision=event['decision'],
            decision=event['decision'] if confirmed else 'unconfirmed',
            accepted_revision=event['accepted_revision'] if confirmed else confirmed_revision)
        rows.append(row)
        if event['decision'] == 'accepted' and confirmed:
            rows.append({**deepcopy(row), 'state_kind': 'accepted'})
    if confirmed_state is not None:
        rows.append(evaluate_state(confirmed_state, config, preparation_id, data, state_kind='final_retained',
            phase='final', condition=condition, logical_slot=None, decision='retained', accepted_revision=confirmed_revision))
    return {'version': VERSION, 'policy': 'display_only', 'title': TITLE, 'notice': NOTICE, 'rows': rows}


def safe_run_diagnostics(*args, **kwargs):
    """All diagnostic exceptions/malformed records end here, never in a decision."""
    try:
        value = diagnostics_for_run(*args, **kwargs)
        canonical_json(value)  # Reject nonfinite/unsupported values before export.
        return value
    except Exception as exc:
        return {'version': VERSION, 'policy': 'display_only', 'title': TITLE, 'notice': NOTICE,
            'status': 'failed_diagnostic_exception', 'reason': type(exc).__name__, 'rows': []}


def coverage_text(provenance):
    def count(key):
        value = provenance.get(key)
        return str(value) if type(value) is int else 'unknown'
    return (count('resolved_call_count') + ' / ' + count('call_observation_count') +
        ' resolved / qualified observations; unresolved ' + count('ignored_unresolved_count') +
        '; external ' + count('ignored_external_count'))


def bind_recorded_diagnostics(family, events, reconstruction):
    """Malformed display records remain local diagnostics, never export failures."""
    try:
        value = _bind_recorded_diagnostics(family, events, reconstruction)
        canonical_json(value)
        return value
    except Exception as exc:
        return {'version': VERSION, 'policy': 'display_only', 'title': TITLE, 'notice': NOTICE,
            'status': 'failed_diagnostic_exception', 'reason': type(exc).__name__, 'rows': []}


def _bind_recorded_diagnostics(family, events, reconstruction):
    """Rebind saved display labels to current replay; never fabricate metric values."""
    if not family:
        return family
    family = deepcopy(family)
    rev = reconstruction.accepted_revision
    state_id = None if reconstruction.accepted_state is None else reconstruction.accepted_state.state_id
    rows = []
    for row in family.get('rows', []):
        kind = row.get('state_kind')
        if kind == 'final_retained':
            if state_id is not None and row.get('state_id') == state_id and row.get('accepted_revision') == rev:
                rows.append(row)
            continue
        match = next(((i, e) for i, e in enumerate(events) if
            (row.get('event_seq') == i if 'event_seq' in row else
             e.get('event_type') == ('baseline_import' if row.get('phase') == 'baseline_import' else 'outcome') and
             e.get('attempt_index') == row.get('logical_slot')) and
            (e.get('candidate') or {}).get('state_id') == row.get('state_id')), None)
        index, event = match if match is not None else (None, None)
        checked = index is not None and index < reconstruction.events_read
        recorded = None if event is None else event.get('decision', 'accepted' if event['event_type'] == 'baseline_import' else None)
        event_rev = None if event is None else event.get('accepted_revision')
        confirmed = checked and (recorded != 'accepted' or (type(rev) is int and type(event_rev) is int and event_rev <= rev))
        if kind == 'accepted' and not confirmed:
            continue
        row.update(recorded_decision=recorded, decision=recorded if confirmed else 'unconfirmed',
            accepted_revision=event_rev if confirmed else rev)
        rows.append(row)
    # A formerly final accepted tail can leave an earlier accepted row as the
    # retained state. Reuse only its already recorded values and exact identity.
    if state_id is not None and not any(r.get('state_kind') == 'final_retained' for r in rows):
        prior = next((r for r in rows if r.get('state_kind') == 'accepted' and
            r.get('state_id') == state_id and r.get('accepted_revision') == rev), None)
        if prior is not None:
            rows.append(dict(deepcopy(prior), state_kind='final_retained', phase='final', logical_slot=None, decision='retained'))
    family['rows'] = rows
    return family


def markdown_diagnostics(runs):
    """Read recorded rows only; this presentation never evaluates a state."""
    def cell(value):
        import html
        return html.escape(str(value)).replace('|', '&#124;').replace('\n', ' ')
    lines = ['', '## ' + TITLE, '', NOTICE, '', COVERAGE_NOTICE, '']
    for condition, run in runs.items():
        family = run.get('replication_diagnostics') or {}
        rows = family.get('rows', [])
        lines.extend([cell(condition) + ' extraction coverage: ' + cell(coverage_text(
            rows[0].get('input_provenance', {}) if rows else {})), '',
            '| Condition | State kind | Slot | State ID | Validity | Decision | Revision | Mo2oM SM ↑ | ICP ↓ | IFN ↓ | NED ↓ | Diagnostic status |',
            '|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|'])
        if not rows:
            lines.append('| ' + cell(condition) + ' | — | — | — | — | — | — | — | — | — | — | ' +
                cell(family.get('status', 'diagnostics unavailable — not recorded/recomputable')) + ' |')
        for row in rows:
            metrics = [format(row[m]['value'], '.6f') if row[m]['value'] is not None else '—' for m in DIRECTIONS]
            reasons = sorted({row[m]['status'] for m in DIRECTIONS if row[m]['status'] != 'available'})
            lines.append('| ' + ' | '.join(map(cell, [condition, row['state_kind'],
                row.get('logical_slot', '—'), str(row.get('state_id') or '—')[:12], row['validity_status'],
                row.get('decision', 'not recorded'), row.get('accepted_revision', '—'),
                *metrics, '; '.join(reasons + row['validity_reasons']) or 'available'])) + ' |')
        if rows:
            lines.extend(['', '<details><summary>' + cell(condition) + ' diagnostic provenance and full values</summary>', '',
                '<pre>' + cell(canonical_json(family)) + '</pre>', '</details>', ''])
    return '\n'.join(lines) + '\n'
