"""Frozen post-cut consensus and fixed-bank minimax policies; no study inputs."""
import copy
import math
from va.common import raw, sha, require
from va_struct_core import core

EPS = 1e-12
DELTA = 0.01
PLACEMENT = 'AMBIGUOUS_SERVICE_CONSENSUS_POSTCUT_V1'
SELECTOR = 'NEAR_PEAK_FIXED_BANK_MINIMAX_V1'
PROFILES = ('A_CURRENT', 'B_CONSENSUS_ONLY', 'C_K_ONLY', 'D_COMBINED')
SELECT_TAG = 'B6_QKS06_SELECT_V1'
CHECK_TAG = 'B6_QKS06_CHECK_V1'
COUNTS = {'pure_modularity_evaluations': 0}


def score(groups, graph):
    COUNTS['pure_modularity_evaluations'] += 1
    return core.modularity(groups, graph)


def projection(data):
    return dict(nodes=sorted(data['nodes']), pairs=sorted(data['pairs']),
                typed=sorted(data['typed'], key=lambda r:r['id']), cap=data['e']['constraints']['max_mass'])


def canonical_input(graph_input):
    return dict(nodes=sorted(graph_input['nodes']),pairs=sorted(graph_input['pairs']),
                typed=sorted(graph_input['typed'],key=lambda r:r['id']),cap=graph_input['cap'])


def ranked_pairs(pairs, tag=SELECT_TAG, exclude=()):
    excluded = {tuple(p) for p in exclude}
    rows = [(u,v,c) for u,v,c in pairs if u != v and c > 0 and (u,v) not in excluded]
    return sorted(rows, key=lambda p:(sha(raw([tag,p[0],p[1]])),p[0],p[1]))[:6]


def decrement(pairs, pair):
    u,v,count = pair
    require(sum((a,b)==(u,v) and c==count for a,b,c in pairs)==1, 'DECREMENT_BOUND_PAIR')
    return sorted([a,b,c-1 if (a,b)==(u,v) else c] for a,b,c in pairs if (a,b)!=(u,v) or c>1)


def validate_bank(bank, graph_input):
    require('amendment_policy' not in bank and 'original_bank_sha256' not in bank, 'ORIGINAL_BANK_REQUIRED_NO_SECOND_PASS')
    cuts=sorted(bank['cuts'],key=lambda c:c['K'])
    require([c['K'] for c in cuts]==list(core.KS), 'COMPLETE_ORIGINAL_BANK_REQUIRED')
    graph=core.affinity(graph_input['nodes'],graph_input['pairs'])
    require(graph['W']>0, 'UNSUPPORTED_ZERO_CALL_AFFINITY')
    for cut in cuts:
        groups=core.canonical(cut['groups'])
        require(len(groups)==cut['K'] and sorted(u for g in groups for u in g)==sorted(graph_input['nodes']), 'BANK_EXACT_COVER')
        require(all(1<=len(g)<=graph_input['cap'] for g in groups), 'BANK_CAP')
        require(cut['assignments']==core.assignments(groups) and cut['partition_identity']==sha(raw(groups)), 'BANK_CANONICAL_IDENTITY')
        require(type(cut['modularity']) in (int,float) and math.isfinite(cut['modularity']), 'NONFINITE_OR_MISSING_SCORE')
        require(abs(cut['modularity']-score(groups,graph))<=EPS, 'ORIGINAL_SCORE_CHANGED')
    return cuts,graph


def consensus_cut(cut, audit, graph, cap):
    """One pass, stable original service objects, frozen active-target owners."""
    original=core.canonical(cut['groups']);groups=[set(g) for g in original]
    owners={u:i for i,g in enumerate(original) for u in g}
    active={u for u,d in graph['degree'].items() if d>0};trace=[];eligible=set()
    for entry in sorted(audit,key=lambda r:r['entity_id']):
        u=entry['entity_id'];source=owners[u];targets=sorted(set(entry['best_targets']))
        row=dict(entity_id=u,original_reason=entry['reason'],targets=targets,priority=entry['best_priority'],
                 relations=entry['supporting_relations'],original_source=list(original[source]),
                 original_source_mass=len(original[source]),live_source_mass=len(groups[source]),decision='UNCHANGED')
        reason=None;destination=None
        if entry['reason']!='AMBIGUOUS_TYPED_PLACEMENT':reason='NON_AMBIGUOUS_EXCLUDED'
        elif graph['degree'][u]!=0:reason='NONZERO_DEGREE_EXCLUDED'
        elif not targets:reason='NO_EVIDENCE'
        elif not set(targets)<=active:reason='TARGET_NOT_ORIGINALLY_ACTIVE'
        elif len({owners[t] for t in targets})!=1:reason='SPLIT_TARGET_SERVICES'
        else:
            eligible.add(u);destination=owners[targets[0]]
            row.update(original_destination=list(original[destination]),original_destination_mass=len(original[destination]),live_destination_mass=len(groups[destination]))
            if source==destination:reason='ALREADY_CORRECT_OWNER'
            elif len(groups[source])<=1:reason='SOURCE_WOULD_BE_EMPTY'
            elif len(groups[destination])+1>cap:reason='DESTINATION_CAPACITY_CONFLICT'
            else:
                groups[source].remove(u);groups[destination].add(u);row['decision']='MOVED';reason='ALL_BEST_TARGETS_ONE_SERVICE'
        row['reason']=reason;trace.append(row)
    require(all(u in groups[owners[u]] for u in owners if u not in eligible), 'NONELIGIBLE_MEMBERSHIP_CHANGED')
    require(all(u in groups[owners[u]] for u in active), 'ACTIVE_TARGET_OWNER_CHANGED')
    amended=core.canonical(groups)
    require(len(amended)==cut['K'] and all(1<=len(g)<=cap for g in amended), 'CONSENSUS_K_OR_CAP')
    require(sorted(u for g in amended for u in g)==sorted(owners), 'CONSENSUS_EXACT_COVER')
    value=score(amended,graph)
    require(abs(value-cut['modularity'])<=EPS, 'ZERO_DEGREE_MODULARITY_INVARIANT')
    result=dict(K=cut['K'],groups=amended,assignments=core.assignments(amended),sizes=[len(g) for g in amended],
                partition_identity=sha(raw(amended)),modularity=value,original_partition_identity=cut['partition_identity'],
                placement_policy=PLACEMENT)
    return result,dict(K=cut['K'],original_groups=original,amended_groups=amended,trace=trace,
                       modularity_before=cut['modularity'],modularity_after=value,eligible=sorted(eligible))


def consensus(bank, graph_input):
    cuts,graph=validate_bank(bank,graph_input)
    _,_,expected=core.attach(graph,graph_input['typed'],graph_input['cap'])
    require(sorted(bank['isolates'],key=lambda r:r['entity_id'])==expected, 'ORIGINAL_ISOLATE_AUDIT_REQUIRED')
    rows=[consensus_cut(c,expected,graph,graph_input['cap']) for c in cuts]
    return dict(amendment_policy=PLACEMENT,original_bank_sha256=sha(raw(bank)),cuts=[r[0] for r in rows],
                transformations=[r[1] for r in rows],pass_count=1)


def choose_matrix(cuts, matrix):
    """Pure score-table reduction, independently testable without a graph."""
    cuts=sorted(cuts,key=lambda r:r['K'])
    require([c['K'] for c in cuts]==list(core.KS), 'SELECTOR_COMPLETE_BANK')
    require(1<=len(matrix)<=7 and all(len(row)==10 for row in matrix), 'SELECTOR_MATRIX_SHAPE')
    require(all(type(x) in (float,int) and math.isfinite(x) for row in matrix for x in row), 'SELECTOR_NONFINITE')
    regret=[]
    for row in matrix:
        peak=max(row);values=[]
        for x in row:
            r=peak-x;require(r>=-EPS,'NEGATIVE_REGRET');values.append(max(0.0,r))
        regret.append(values)
    peak=max(matrix[0]);eligible=[i for i in range(10) if matrix[0][i]>=peak-DELTA-EPS]
    scores={i:dict(K=cuts[i]['K'],worst_regret=max(r[i] for r in regret),mean_regret=math.fsum(r[i] for r in regret)/len(regret),original_modularity=matrix[0][i],partition_identity=cuts[i]['partition_identity']) for i in eligible}
    filters=[];pool=list(eligible)
    for field,minimize in (('worst_regret',True),('mean_regret',True),('original_modularity',False)):
        best=(min if minimize else max)(scores[i][field] for i in pool)
        pool=[i for i in pool if (scores[i][field]<=best+EPS if minimize else scores[i][field]>=best-EPS)]
        filters.append(dict(field=field,best=best,surviving_K=[cuts[i]['K'] for i in pool]))
    pool.sort(key=lambda i:(cuts[i]['K'],cuts[i]['partition_identity']));chosen=pool[0]
    filters.append(dict(field='smaller_K_then_canonical_original_partition',surviving_K=[cuts[chosen]['K']]))
    ordered=sorted(eligible,key=lambda i:(scores[i]['worst_regret'],scores[i]['mean_regret'],-scores[i]['original_modularity'],cuts[i]['K'],cuts[i]['partition_identity']))
    other=next((i for i in ordered if i!=chosen),None)
    gap=None if other is None else dict(other_K=cuts[other]['K'],worst_regret=scores[other]['worst_regret']-scores[chosen]['worst_regret'],mean_regret=scores[other]['mean_regret']-scores[chosen]['mean_regret'],original_modularity=matrix[0][chosen]-matrix[0][other],note='Signed component gaps against best other by exact lexicographic values; EPS filters above are authoritative, not a calibrated confidence.')
    return dict(rule=SELECTOR,K=cuts[chosen]['K'],original_partition_identity=cuts[chosen]['partition_identity'],
                modularity_matrix=matrix,regret_matrix=regret,eligible_K=[cuts[i]['K'] for i in eligible],scores=list(scores.values()),
                filters=filters,selected_vs_next_gap=gap,modularity_loss=peak-matrix[0][chosen],boundary_K=cuts[chosen]['K'] in (3,12),delta=DELTA,EPS=EPS)


def minimax(bank, graph_input):
    graph_input=canonical_input(graph_input)
    cuts,graph=validate_bank(bank,graph_input)
    matrix=[[score(c['groups'],graph) for c in cuts]];probes=[dict(j=0,kind='ORIGINAL',W=graph['W'])]
    for j,pair in enumerate(ranked_pairs(graph_input['pairs']),1):
        changed=decrement(graph_input['pairs'],pair);g=core.affinity(graph_input['nodes'],changed)
        require(g['W']>0,'UNSUPPORTED_SCORING_GRAPH_ZERO_WEIGHT')
        matrix.append([score(c['groups'],g) for c in cuts])
        probes.append(dict(j=j,pair=list(pair[:2]),old_count=pair[2],new_count=pair[2]-1,W=g['W'],rank_hash=sha(raw([SELECT_TAG,*pair[:2]]))))
    result=choose_matrix(cuts,matrix);result.update(probes=probes,original_MOD_PEAK=core.select(cuts),
        original_bank_sha256=sha(raw(bank)),graph_input_sha256=sha(raw(graph_input)),ranking_byte_encoding='va.common.raw(["B6_QKS06_SELECT_V1",u,v]); canonical compact sorted-key UTF-8 JSON plus newline',hierarchy_builds_for_scoring=0)
    return result


def derive(bank, graph_input, profile):
    require(profile in PROFILES,'UNKNOWN_EXPERIMENT_PROFILE')
    cuts,_=validate_bank(bank,graph_input)
    selection=minimax(bank,graph_input) if profile in ('C_K_ONLY','D_COMBINED') else core.select(cuts)
    amended=consensus(bank,graph_input) if profile in ('B_CONSENSUS_ONLY','D_COMBINED') else None
    output=amended['cuts'] if amended else cuts
    chosen=next(c for c in output if c['K']==selection['K'])
    return dict(profile=profile,selection=selection,amendment=amended,cuts=output,selected=chosen,
                placement=PLACEMENT if amended else 'ORIGINAL',selection_policy=selection['rule'])
