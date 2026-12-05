"""Frozen target-fan-in logarithmic affinity with the original capped hierarchy."""
import math
import time
from va.common import raw, sha, require
from va_struct_core import core
from . import PROFILE

PROFILES = (PROFILE,)
COUNTS = dict(pure_modularity_evaluations=0, constructor_entries=0, constructor_returns=0)
WEIGHTING = 'b(u,v)=(1+ln(c_uv)); s(u,v)=b(u,v)/distinct_positive_nonself_callers(v); A=s(u,v)+s(v,u)'


def projection(data):
    return dict(nodes=sorted(data['nodes']), pairs=sorted(data['pairs']),
                typed=sorted(data['typed'], key=lambda r:r['id']), cap=data['e']['constraints']['max_mass'])


def affinity(nodes, pairs):
    # The unchanged validator rejects invalid counts and duplicate aggregate pairs.
    original = core.affinity(nodes, pairs)
    fanin = {u:0 for u in original['nodes']}
    for u,v,c in pairs:
        if u != v:
            fanin[v] += 1
    directed = {(u,v):(1 + math.log(c))/fanin[v] for u,v,c in sorted(pairs) if u != v}
    edges = {(u,v):math.fsum((directed.get((u,v),0),directed.get((v,u),0))) for u,v in sorted(original['edges'])}
    degree = {u:math.fsum(w for (a,b),w in sorted(edges.items()) if u in (a,b)) for u in original['nodes']}
    graph = dict(nodes=original['nodes'], edges=edges, degree=degree, W=math.fsum(edges.values()))
    require(set(edges)==set(original['edges']), 'TARGET_TOPOLOGY_EQUIVALENCE')
    require({u for u,d in degree.items() if d>0}=={u for u,d in original['degree'].items() if d>0}, 'TARGET_ACTIVE_EQUIVALENCE')
    return graph, original, fanin, directed


def graph_receipt(nodes, pairs):
    graph, original, fanin, directed = affinity(nodes,pairs)
    def view(g):
        return dict(nodes=list(g['nodes']), edges=[[u,v,w] for (u,v),w in sorted(g['edges'].items())],
                    degree=g['degree'], W=g['W'])
    a,e=view(original),view(graph)
    return dict(weighting=WEIGHTING, directed_integer_counts=sorted(pairs), fanin=fanin,
                directed_specific_weights=[[u,v,w] for (u,v),w in sorted(directed.items())],
                original=a, candidate=e, original_graph_identity=sha(raw(a)), candidate_graph_identity=sha(raw(e)),
                score_scope='Candidate modularity belongs to A_specific, not an external quality score')


def build(nodes, pairs, typed, cap, *, timeout_seconds=120):
    COUNTS['constructor_entries'] += 1
    start=time.monotonic()
    require(cap==len(nodes)//2 and len(nodes)>=12,'UNSUPPORTED_PROFILE')
    graph,original,_,_=affinity(nodes,pairs)
    require(graph['W']>0,'UNSUPPORTED_ZERO_CALL_AFFINITY')
    groups,deferred,audit=core.attach(graph,typed,cap)
    require((groups,deferred,audit)==core.attach(original,typed,cap),'INITIAL_ATTACHMENT_EQUIVALENCE')
    require(len(groups)>=12 and all(1<=len(g)<=cap for g in groups),'UNSUPPORTED_WORKING_CLUSTERS')
    initial=groups;merges=[];cuts=[]
    while True:
        require(time.monotonic()-start<=timeout_seconds,'CPU_BUILD_DEADLINE')
        if len(groups) in core.KS:cuts.append(core.finish_cut(groups,deferred,audit,cap,graph,len(merges)))
        if len(groups)==3:break
        require(len(merges)<len(nodes)-3,'MERGE_BUDGET')
        row=core.merge_choice(groups,graph,cap);merged=tuple(sorted(row['A']+row['B']))
        groups=core.canonical([g for g in groups if g not in (row['A'],row['B'])]+[merged])
        merges.append(dict(row,step=len(merges)+1,resulting_cluster=merged,remaining_clusters=len(groups)))
    cuts.sort(key=lambda r:r['K'])
    require([c['K'] for c in cuts]==list(core.KS),'COMPLETE_K_BANK')
    COUNTS['constructor_returns'] += 1
    return dict(initial_working_clusters=initial,isolates=audit,deferred=deferred,W=graph['W'],merges=merges,cuts=cuts,
                weighting=WEIGHTING,initial_attachment_equivalence=True,
                hierarchy_scope='CALL_CONNECTED_SKELETON_WITH_ATTACHED_ISOLATES; FULL_CUTS_MAY_BE_NON_NESTED')


def validate_bank(bank, graph_input):
    require(bank['weighting']==WEIGHTING and bank['initial_attachment_equivalence'] is True,'TARGET_POLICY_IDENTITY')
    graph,original,_,_=affinity(graph_input['nodes'],graph_input['pairs'])
    cap=graph_input['cap'];require(cap==len(graph['nodes'])//2,'TARGET_CAP')
    groups,deferred,audit=core.attach(graph,graph_input['typed'],cap)
    require((groups,deferred,audit)==core.attach(original,graph_input['typed'],cap),'TARGET_ATTACH_CHECK')
    require(raw(groups)==raw(bank['initial_working_clusters']) and deferred==bank['deferred'] and audit==bank['isolates'],'TARGET_INITIAL_BANK')
    require(bank['W']==graph['W'] and graph['W']>0,'TARGET_BANK_W')
    cuts=bank['cuts'];require([c['K'] for c in cuts]==list(core.KS),'TARGET_COMPLETE_BANK')
    # Check each saved cut against the saved skeleton, without a new optimization.
    by_k={c['K']:c for c in cuts}
    def check_cut(groups, count):
        if len(groups) not in core.KS:return
        expected=core.finish_cut(groups,deferred,audit,cap,graph,count)
        COUNTS['pure_modularity_evaluations']+=1
        require(raw(by_k[len(groups)])==raw(expected),'TARGET_CUT_CURVE_IDENTITY')
    check_cut(groups,0)
    for i,row in enumerate(bank['merges'],1):
        A,B=tuple(row['A']),tuple(row['B'])
        require(A in groups and B in groups and A!=B and len(A)+len(B)<=cap,'TARGET_MERGE_MEMBERS')
        merged=tuple(sorted(A+B));groups=core.canonical([g for g in groups if g not in (A,B)]+[merged])
        require(row['step']==i and row['resulting_cluster']==list(merged) and row['remaining_clusters']==len(groups),'TARGET_MERGE_CHAIN')
        check_cut(groups,i)
    require(len(groups)==3 and len(bank['merges'])==len(bank['initial_working_clusters'])-3,'TARGET_COMPLETE_CHAIN')
    return cuts,graph


def derive(bank, graph_input, profile):
    require(profile==PROFILE,'TARGET_EXPLICIT_PROFILE')
    # Normalize tuple/list representations before saved-byte verification.
    import json
    normalized=json.loads(raw(bank))
    cuts,_=validate_bank(normalized,graph_input)
    selection=core.select(cuts)
    chosen=next(c for c in cuts if c['K']==selection['K'])
    return dict(profile=profile,selection=selection,amendment=None,cuts=cuts,selected=chosen,
                placement='ORIGINAL',selection_policy=selection['rule'])


def decrement(pairs, pair):
    u,v,count=pair
    require(sum((a,b)==(u,v) and c==count for a,b,c in pairs)==1,'DECREMENT_BOUND_PAIR')
    return sorted([a,b,c-1 if (a,b)==(u,v) else c] for a,b,c in pairs if (a,b)!=(u,v) or c>1)
