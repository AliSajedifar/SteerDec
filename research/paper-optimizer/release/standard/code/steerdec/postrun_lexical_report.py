"""Offline adapter and site accounting for a CLOSED lexical view.

This module has no trajectory generation or acceptance authority. It reuses the
unchanged post-run evaluator and never selects an intermediate state.
"""
from collections import Counter
import json
import math

from .postrun_evaluation import EvaluationView, evaluate
from .postrun_lexical import VERSION, require
from .pilot_runtime import canonical_json


def attach(legacy, lexical):
    data = lexical.to_dict()
    require(data['version'] == VERSION and data['preparation_id'] == legacy.preparation_id,
            'closed_view_preparation_mismatch')
    require(data['entity_ids'] == list(legacy.config.entity_ids), 'closed_view_entity_mismatch')
    index = {e: i for i, e in enumerate(data['entity_ids'])}
    included = [r for r in data['records'] if r['status'] == 'included']
    def pair(r):
        return index[r['observation']['source_id']], index[r['target_id']]
    base = tuple(pair(r) for r in included if r['origin'] == 'legacy_resolved_receiver')
    require(base == legacy.calls, 'legacy_base_mismatch')
    calls = tuple(pair(r) for r in included)
    return EvaluationView(legacy.preparation_id, legacy.config_json, calls,
        canonical_json({'version': VERSION, 'lexical_view_id': lexical.identity,
                        'legacy_view_id': legacy.identity}),
        canonical_json({'status': 'available', 'call_sites': len(calls),
                        'unique_directed_pairs': len(set(calls)), 'resolution_fraction_is_recall': False}))


def site_accounting(view, state, added_calls=()):
    owners = {a['entity_id']: a['service_id'] for a in state['assignments']}
    membership = [owners[e] for e in view.config.entity_ids]
    def category(pair):
        a, b = pair
        return 'self' if a == b else ('within_nonself' if membership[a] == membership[b] else 'between')
    pairs = Counter(view.calls or ())
    weights = [(pair, 1 + math.log(count)) for pair, count in sorted(pairs.items())]
    return {'sites': sum(pairs.values()), 'unique_directed_pairs': len(pairs),
        'between_sites': sum(n for pair, n in pairs.items() if category(pair) == 'between'),
        'between_unique_directed_pairs': sum(category(pair) == 'between' for pair in pairs),
        'ICP_weighted_numerator': sum(w for pair, w in weights if category(pair) == 'between'),
        'ICP_weighted_denominator': sum(w for pair, w in weights),
        'added_sites': {c: sum(category(p) == c for p in added_calls) for c in ('self', 'within_nonself', 'between')},
        'multiplicity': 'distinct source sites, not runtime frequency'}


def compare_fixed(legacy, lexical, arms):
    """Each distinct state is evaluated once per view, arm row instances retained.

    Arms must already be reconstructed archival confirmed-state sequences. This
    function validates their states/last endpoints; it cannot generate a child.
    """
    enriched = attach(legacy, lexical)
    data = lexical.to_dict(); index = {e: i for i, e in enumerate(data['entity_ids'])}
    added = tuple((index[r['observation']['source_id']], index[r['target_id']])
        for r in data['records'] if r.get('origin') == 'new_direct_lexical_declaration')
    unique, identities = {}, {}
    for name, arm in arms.items():
        states = arm['states']
        require(arm['closed'] and states and [s['revision'] for s in states] == list(range(len(states))), 'confirmed_sequence_required')
        require(arm['last_confirmed_state_id'] == states[-1]['state']['state_id'], 'last_confirmed_required')
        for row in states:
            sid = row['state']['state_id']; identity = canonical_json({'state': row['state'], 'Q': row['Q']})
            require(sid not in identities or identities[sid] == identity, 'same_state_different_content_or_Q')
            identities[sid] = identity
            unique[sid] = row
    scored = {}
    for sid, row in unique.items():
        results = {name: evaluate(view, row['state']) for name, view in [('legacy', legacy), ('enriched', enriched)]}
        require(all(r['validity'] == 'valid' for r in results.values()), 'invalid_fixed_state')
        require(results['legacy']['NED'] == results['enriched']['NED'], 'NED_mismatch')
        scored[sid] = {'state': row['state'], 'Q': row['Q'], **results,
            'accounting': {name: site_accounting(view, row['state'], added if name == 'enriched' else ())
                for name, view in [('legacy', legacy), ('enriched', enriched)]}}
    return {'authority': 'display_only', 'claim': 'POSTHOC_DEVELOPMENT_RE_EVALUATION',
        'legacy_view_id': legacy.identity, 'lexical_view_id': lexical.identity,
        'enriched_evaluation_view_id': enriched.identity, 'unique_states_evaluated_per_view': len(scored),
        'states': scored, 'arms': {name: {'rows': [{'revision': row['revision'],
            'state_id': row['state']['state_id']} for row in arm['states']],
            'final_state_id': arm['last_confirmed_state_id']} for name, arm in arms.items()}}
