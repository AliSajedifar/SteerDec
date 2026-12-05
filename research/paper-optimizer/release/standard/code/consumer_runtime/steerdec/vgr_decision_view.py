"""Fixed refinement display projection; host certificates remain untouched."""
from copy import deepcopy
from .v3_turbomq import fingerprint
from .weighted_representation import require

POLICY = 'steerdec-vgr-decision-view-v1'
NOTE = ('Assessment labels A1, A2 name the complete pools below. Excluded labels refer to whole focus sets, not excluded components. '
        'Repeated decision fields are stated once in CURRENT_DECISION. Return original component IDs, never assessment labels.')
SHARED = ('incumbent', 'best_gain', 'remaining_movements', 'target')


def restore(decision, block, audit):
    d, b = deepcopy(decision), deepcopy(block)
    require(audit['policy'] == POLICY and fingerprint([d, b]) == audit['display_sha256'], 'decision_view_display_binding')
    m = b['mandatory']; lookup = {p['assessment_ref']: p for p in m['assessed_pools']}
    require(d.pop('excluded_current_round_assessments') == audit['displayed_exclusions'], 'decision_view_exclusion_binding')
    d['excluded_current_round_sets'] = deepcopy(audit['complete_exclusion_uses'])
    require(m.pop('shared_decision_fields') == dict(section='CURRENT_DECISION', fields=list(SHARED)), 'decision_view_shared_binding')
    for k in SHARED: m[k] = deepcopy(d[k])
    refs = m.pop('no_positive_assessment_refs')
    m['no_positive_scope'] = None if refs is None else [deepcopy(lookup[r]['focus']) for r in refs]
    for p in m['assessed_pools']: del p['assessment_ref']
    require(fingerprint(d) == audit['source_decision_sha256'] and fingerprint(b) == audit['source_block_sha256'], 'decision_view_reverse_binding')
    return d, b


def project(decision, block):
    d, b = deepcopy(decision), deepcopy(block); m = b['mandatory']
    require(m['stage'] in ('refinement_1', 'refinement_2'), 'decision_view_refinement_only')
    require(not {'shared_decision_fields', 'no_positive_assessment_refs'} & m.keys() and
            'excluded_current_round_assessments' not in d, 'decision_view_reserved_field')
    scopes = {}; summaries = {}
    for p in m['assessed_pools']:
        require('assessment_ref' not in p and p['complete'] is True and p['domain_exhausted'] is True and p['errors'] == 0,
                'decision_view_complete_pool')
        h = p['table_hash']
        scientific = {k:v for k,v in p.items() if k not in ('stage', 'source')}
        require(h not in summaries or summaries[h] == scientific, 'decision_view_conflicting_table')
        summaries[h] = scientific
        scopes.setdefault(h, 'A'+str(len(scopes)+1)); p['assessment_ref'] = scopes[h]
    require(1 <= len(scopes) <= 2, 'decision_view_current_round_pools')
    certs = d.pop('excluded_current_round_sets'); refs = []
    for u in certs:
        require(u['use_id'] == fingerprint({k:v for k,v in u.items() if k != 'use_id'}), 'decision_view_use_identity')
        matches = [p for p in m['assessed_pools'] if p['table_hash'] == u['full_table_hash']]
        require(u['evaluation_context_id'] == m['context_id'] and u['round_id'] == m['round_id'] and
                matches and all(sorted(p['focus']) == sorted(u['focus']) for p in matches) and
                any(p['stage'] == u['stage'] for p in matches), 'decision_view_use_resolution')
        refs.append(scopes[u['full_table_hash']])
    d['excluded_current_round_assessments'] = refs
    for k in SHARED:
        require(d[k] == m[k], 'decision_view_unequal_shared_fact:'+k); del m[k]
    m['shared_decision_fields'] = dict(section='CURRENT_DECISION', fields=list(SHARED))
    old = m.pop('no_positive_scope')
    m['no_positive_assessment_refs'] = None if old is None else []
    if old is not None:
        require(d['incumbent'] is None and d['best_gain'] == 0, 'decision_view_no_positive_semantics')
        for focus in old:
            matches = [p for p in m['assessed_pools'] if p['focus'] == focus]
            require(len({p['table_hash'] for p in matches}) == 1 and
                    all(p['positive_admissible'] == 0 for p in matches), 'decision_view_ambiguous_negative_scope')
            m['no_positive_assessment_refs'].append(matches[0]['assessment_ref'])
    audit = dict(policy=POLICY, complete_exclusion_uses=deepcopy(certs), displayed_exclusions=refs,
                 assessment_tables={v:k for k,v in scopes.items()}, omitted_groups=deepcopy(d['omitted_groups']),
                 source_decision_sha256=fingerprint(decision), source_block_sha256=fingerprint(block),
                 display_sha256=fingerprint([d,b]))
    require(restore(d,b,audit) == (decision,block), 'decision_view_lossless_reconstruction')
    return d, b, audit
