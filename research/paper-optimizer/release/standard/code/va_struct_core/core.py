"""Pure capped hierarchy. Canonical TYPE identities, never display names or references.

The call-connected skeleton is nested; deferred isolate insertion is per cut.
This module has no evaluator, historical-map, provider, solver or R2 dependency.
"""
import math
import time
from collections import defaultdict
from itertools import combinations
from va.common import raw, sha, require

EPS = 1e-12
KS = tuple(range(3, 13))
PRIORITY = {'NESTED_TYPE': 0, 'IMPLEMENTS': 1, 'EXTENDS': 1,
            'FIELD_TYPE': 2, 'PARAMETER_TYPE': 2, 'RETURN_TYPE': 2,
            'GENERAL_TYPE_REFERENCE': 3}


def canonical(groups):
    return tuple(sorted(tuple(sorted(g)) for g in groups))


def assignments(groups):
    return sorted((dict(entity_id=u, service_id=f'S{i:02d}')
                   for i, g in enumerate(canonical(groups), 1) for u in g), key=lambda r:r['entity_id'])


def affinity(nodes, pairs):
    """Input is already aggregated by the authoritative callsite contract."""
    nodes = tuple(sorted(nodes)); require(len(nodes) == len(set(nodes)), 'DUPLICATE_TYPE')
    counts = {}; directed = {}
    for u, v, c in pairs:
        require(u in nodes and v in nodes and type(c) is int and c > 0, 'INVALID_PAIR')
        require((u, v) not in counts, 'DUPLICATE_AGGREGATE_PAIR')
        counts[u, v] = c
        if u != v: directed[u, v] = 1 + math.log(c)
    edges = {}
    for u, v in sorted({tuple(sorted(p)) for p in directed}):
        edges[u, v] = math.fsum((directed.get((u, v), 0), directed.get((v, u), 0)))
    degree = {u: math.fsum(w for (a, b), w in sorted(edges.items()) if u in (a, b)) for u in nodes}
    return dict(nodes=nodes, edges=edges, degree=degree, W=math.fsum(edges.values()))


def attach(graph, typed, cap):
    active = {u for u, d in graph['degree'].items() if d > 0}
    clusters = {u: [u] for u in sorted(active)}; deferred = []; audit = []
    require(all(r['kind'] in PRIORITY and r['source'] in graph['nodes'] and r['target'] in graph['nodes'] for r in typed), 'INVALID_TYPED_VIEW')
    for u in sorted(set(graph['nodes']) - active):
        links = []
        for r in typed:
            if r['source'] == u and r['target'] in active:
                links.append(dict(r, direction='OUTGOING_FROM_ISOLATE', connected_target=r['target']))
            elif r['target'] == u and r['source'] in active:
                links.append(dict(r, direction='INCOMING_TO_ISOLATE', connected_target=r['source']))
        links.sort(key=lambda r:(PRIORITY[r['kind']], r['connected_target'], r['id']))
        best = min((PRIORITY[r['kind']] for r in links), default=None)
        targets = sorted({r['connected_target'] for r in links if PRIORITY[r['kind']] == best})
        reason = ('NO_EVIDENCE_PLACEMENT' if not targets else
                  'AMBIGUOUS_TYPED_PLACEMENT' if len(targets) != 1 else
                  'CAPACITY_DEFERRED' if len(clusters[targets[0]]) + 1 > cap else 'TYPED_ATTACH')
        row = dict(entity_id=u, reason=reason, best_priority=best, best_targets=targets,
                   supporting_relations=links, original_call_degree=0, transitive=False, must_link=False)
        if reason == 'TYPED_ATTACH':
            target = targets[0]; clusters[target].append(u); row['attached_to'] = target
        else: deferred.append(u)
        audit.append(row)
    return canonical(clusters.values()), deferred, audit


def modularity(groups, graph):
    W = graph['W']; require(W > 0, 'UNSUPPORTED_ZERO_CALL_AFFINITY')
    terms = []
    for g in canonical(groups):
        members = set(g)
        L = math.fsum(w for (u, v), w in sorted(graph['edges'].items()) if u in members and v in members)
        D = math.fsum(graph['degree'][u] for u in g)
        terms.append(L/W - (D/(2*W))**2)
    return math.fsum(terms)


def merge_choice(groups, graph, cap):
    groups = canonical(groups); W = graph['W']; require(W > 0, 'UNSUPPORTED_ZERO_CALL_AFFINITY')
    choices = []
    for A, B in combinations(groups, 2):
        if len(A) + len(B) > cap: continue
        E = math.fsum(graph['edges'].get(tuple(sorted((u, v))), 0) for u in A for v in B)
        DA = math.fsum(graph['degree'][u] for u in A); DB = math.fsum(graph['degree'][u] for u in B)
        choices.append(dict(A=A, B=B, E=E, gain=E/W - DA*DB/(2*W*W), mass=len(A)+len(B)))
    require(choices, 'NO_LEGAL_MERGE')
    positive = [r for r in choices if r['E'] > 0]; pool = positive or choices
    peak = max(r['gain'] for r in pool)
    tied = [r for r in pool if r['gain'] >= peak - EPS]
    result = min(tied, key=lambda r:(r['mass'], r['A'], r['B']))
    return dict(result, positive_edge_preferred=bool(positive), legal_pairs=len(choices),
                eligible_pairs=len(pool), tie_candidates=len(tied), maximum_gain=peak)


def finish_cut(groups, deferred, audit, cap, graph, merge_count):
    groups = [list(g) for g in canonical(groups)]; placements = []
    reasons = {r['entity_id']: r for r in audit}
    for u in sorted(deferred):
        allowed = [g for g in groups if len(g) < cap]; require(allowed, 'NO_ISOLATE_CAPACITY')
        g = min(allowed, key=lambda x:(len(x), tuple(sorted(x))))
        placements.append(dict(entity_id=u, reason=reasons[u]['reason'], group_before=sorted(g), mass_before=len(g)))
        g.append(u)
    groups = canonical(groups); flat = [u for g in groups for u in g]
    require(len(flat) == len(set(flat)) and set(flat) == set(graph['nodes']), 'CUT_EXACT_COVER')
    require(all(1 <= len(g) <= cap for g in groups), 'CUT_MASS')
    return dict(K=len(groups), groups=groups, assignments=assignments(groups),
                partition_identity=sha(raw(groups)), modularity=modularity(groups, graph),
                sizes=[len(g) for g in groups], merge_count=merge_count, deferred_placements=placements)


def build(nodes, pairs, typed, cap, *, timeout_seconds=120):
    start = time.monotonic(); require(cap == len(nodes)//2 and len(nodes) >= 12, 'UNSUPPORTED_PROFILE')
    graph = affinity(nodes, pairs); require(graph['W'] > 0, 'UNSUPPORTED_ZERO_CALL_AFFINITY')
    groups, deferred, audit = attach(graph, typed, cap)
    require(len(groups) >= 12 and all(1 <= len(g) <= cap for g in groups), 'UNSUPPORTED_WORKING_CLUSTERS')
    initial = groups; merges = []; cuts = []
    while True:
        require(time.monotonic()-start <= timeout_seconds, 'CPU_BUILD_DEADLINE')
        if len(groups) in KS: cuts.append(finish_cut(groups, deferred, audit, cap, graph, len(merges)))
        if len(groups) == 3: break
        require(len(merges) < len(nodes)-3, 'MERGE_BUDGET')
        row = merge_choice(groups, graph, cap); merged = tuple(sorted(row['A']+row['B']))
        groups = canonical([g for g in groups if g not in (row['A'], row['B'])]+[merged])
        merges.append(dict(row, step=len(merges)+1, resulting_cluster=merged, remaining_clusters=len(groups)))
    cuts.sort(key=lambda r:r['K'])
    require([r['K'] for r in cuts] == list(KS), 'COMPLETE_K_BANK')
    return dict(initial_working_clusters=initial, isolates=audit, deferred=deferred,
                W=graph['W'], merges=merges, cuts=cuts, hierarchy_scope='CALL_CONNECTED_SKELETON_WITH_ATTACHED_ISOLATES; FULL_CUTS_MAY_BE_NON_NESTED')


def select(cuts):
    require([r['K'] for r in cuts] == list(KS), 'PRIMARY_COMPLETE_BANK')
    peak = max(r['modularity'] for r in cuts)
    tied = [r for r in cuts if r['modularity'] >= peak-EPS]
    chosen = min(tied, key=lambda r:(r['K'], r['partition_identity']))
    return dict(rule='MOD_PEAK_PRIMARY', K=chosen['K'], partition_identity=chosen['partition_identity'],
                maximum=peak, selected_modularity=chosen['modularity'],
                tied_K=[r['K'] for r in tied], plateau_K=[r['K'] for r in cuts if r['modularity'] >= peak-.01],
                boundary_K=chosen['K'] in (3, 12), curve=[dict(K=r['K'], modularity=r['modularity']) for r in cuts])


def disagreement(a, b):
    """Label-invariant pair co-membership disagreement, also meaningful cross-K."""
    aa={r['entity_id']:r['service_id'] for r in a}; bb={r['entity_id']:r['service_id'] for r in b}
    require(set(aa)==set(bb), 'DISAGREEMENT_AXIS'); pairs=list(combinations(sorted(aa),2))
    n=sum((aa[u]==aa[v]) != (bb[u]==bb[v]) for u,v in pairs)
    return dict(disagreeing_pairs=n, total_pairs=len(pairs), fraction=n/len(pairs), metric='PAIR_CO_MEMBERSHIP_DISAGREEMENT; NOT_ARCHITECTURAL_ACCURACY')
