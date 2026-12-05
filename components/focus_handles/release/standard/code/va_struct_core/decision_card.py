"""Saved-bank arithmetic and algorithmic provenance; never constructs or scores."""
from collections import Counter
from itertools import combinations
from va.common import require, raw, sha
from . import core


def pair_counts(a, b):
    aa = {r['entity_id']: r['service_id'] for r in a}
    bb = {r['entity_id']: r['service_id'] for r in b}
    require(len(aa) == len(a) and len(bb) == len(b) and aa.keys() == bb.keys(), 'PAIR_AXIS')
    total = len(aa) * (len(aa) - 1) // 2
    changed = sum((aa[u] == aa[v]) != (bb[u] == bb[v]) for u, v in combinations(sorted(aa), 2))
    return dict(disagreeing_pairs=changed, total_pairs=total,
                fraction=changed / total if total else None,
                interpretation='PAIR_CO_MEMBERSHIP_DISAGREEMENT_NOT_ACCURACY')


def provenance(bank, witnesses):
    cuts = bank['cuts']; axis = sorted(r['entity_id'] for r in cuts[0]['assignments'])
    audit = {r['entity_id']: r for r in bank['isolates']}
    require(len(audit) == len(bank['isolates']) and set(audit) <= set(axis), 'PROVENANCE_AXIS')
    require(set(witnesses) == set(axis), 'WITNESS_AXIS')
    deferred = set(bank['deferred'])
    require(len(deferred) == len(bank['deferred']) and
            deferred == {u for u, r in audit.items() if r['reason'] != 'TYPED_ATTACH'}, 'DEFERRED_AXIS')
    result = []
    for u in axis:
        r = audit.get(u)
        if r is None:
            item = dict(entity_id=u, category='CALL_CLUSTERED', reason='POSITIVE_ORIGINAL_CALL_DEGREE')
        elif u in deferred:
            item = dict(entity_id=u, category='NEUTRAL_DEFERRED', reason=r['reason'],
                        best_targets=r['best_targets'], supporting_relations=r['supporting_relations'])
        else:
            links = [v for v in r['supporting_relations'] if v['connected_target'] == r['attached_to']
                     and core.PRIORITY[v['kind']] == r['best_priority']]
            require(links and r['best_targets'] == [r['attached_to']], 'TYPED_PROVENANCE')
            item = dict(entity_id=u, category='TYPED_ATTACHED', reason=r['reason'],
                        attached_to=r['attached_to'], supporting_relations=links)
        item['source_reference'] = witnesses[u]
        result.append(item)
    return result


def make(bank, witnesses, cap):
    selection = core.select(bank['cuts']); selected = selection['K']
    rows = provenance(bank, witnesses); counts = Counter(r['category'] for r in rows)
    selected_score = selection['selected_modularity']
    runner_up = max(c['modularity'] for c in bank['cuts'] if c['K'] != selected)
    near = selection['plateau_K']
    card = dict(automatic_K=selected, selector='MOD_PEAK_PRIMARY', epsilon=core.EPS,
                tie_rule='Within EPS of maximum, smaller K, then canonical partition identity',
                exact_maximum_K=[c['K'] for c in bank['cuts'] if c['modularity'] == selection['maximum']],
                epsilon_tied_K=selection['tied_K'], runner_up_gap=selected_score-runner_up,
                near_peak_K=near, near_peak_threshold=0.01,
                near_peak_interpretation='DESCRIPTIVE_HEURISTIC_NOT_CONFIDENCE_INTERVAL',
                winner_touches_boundary=selected in (3, 12),
                near_peak_touches_boundary=bool(set(near) & {3, 12}),
                curve=[{k: c[k] for k in ('K', 'modularity', 'partition_identity', 'sizes')} for c in bank['cuts']],
                neighbours=[dict(K_left=a['K'], K_right=b['K'], **pair_counts(a['assignments'], b['assignments']))
                            for a, b in zip(bank['cuts'], bank['cuts'][1:])],
                N=len(rows), cap=cap, call_zero=len(bank['isolates']), deferred=len(bank['deferred']),
                provenance_counts=dict(counts), selection_confidence='UNASSESSED', architecture_correctness='UNASSESSED',
                new_K_sensitivity='NOT_MEASURED', historical_sensitivity='UNAVAILABLE_NOT_IMPORTED',
                provenance_interpretation='Algorithmic evidence origin, not semantic certainty or correct ownership')
    return card, rows


def readable(card):
    lines = ['# Automatic K decision', '',
             f"Automatic K: {card['automatic_K']} (MOD_PEAK_PRIMARY, EPS=1e-12).",
             f"Near-peak set: {card['near_peak_K']} at 0.01; descriptive heuristic, not a confidence interval.",
             f"Runner-up gap: {card['runner_up_gap']:.12g}.",
             f"Winner touches boundary: {card['winner_touches_boundary']}; near-peak touches boundary: {card['near_peak_touches_boundary']}.",
             f"N={card['N']}; cap={card['cap']}; call-zero={card['call_zero']}; deferred={card['deferred']}.",
             '', 'Selection confidence and architecture correctness: UNASSESSED. New sensitivity: NOT_MEASURED.',
             'Ties within EPS use smaller K then canonical partition identity. No alternate selector is applied.', '',
             '| K | Stored modularity | Sizes |', '|---|---:|---|']
    lines += [f"| {c['K']} | {c['modularity']:.12g} | {c['sizes']} |" for c in card['curve']]
    return ('\n'.join(lines) + '\n').encode()


def instrument(bank, witnesses):
    """Method/score blinding only: complete groups necessarily disclose K."""
    ordered = sorted(bank['cuts'], key=lambda c: sha(('instrument-order|' + c['partition_identity']).encode()))
    alternatives = []; keys = []
    for ordinal, cut in enumerate(ordered, 1):
        label = f'Alternative-{ordinal:02d}'
        alternatives.append(dict(label=label, groups=cut['groups']))
        keys.append(dict(label=label, K=cut['K'], partition_identity=cut['partition_identity']))
    judge = dict(blinding='METHOD-BLINDED', limitations=[
        'Groupings reveal the number of groups; familiar projects may be recognizable.',
        'These are candidate partitions, not approved or deployed architectures.',
        'Evidence references support inspection, not automatic must-link or ownership rules.',
        'No assessor judgement or quality result has been supplied.'],
        types=witnesses, alternatives=alternatives,
        obligation_template=dict(source_evidence=[], claimed_responsibility_or_data_or_transaction_obligation='',
            required_or_plausible='UNKNOWN', permitted_boundary_treatments=[], shared_or_infrastructure_ambiguity='',
            severity='UNASSESSED', contrary_evidence=[], unknowns=[], no_preference_allowed=True))
    return judge, dict(mapping=keys, judge_sha256=sha(raw(judge)), selection=core.select(bank['cuts']),
                       candidate_status='Only the selected cut is original-consumer-bound; other cuts are host-validated only')
