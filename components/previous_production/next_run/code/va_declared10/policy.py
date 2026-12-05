"""Pure simultaneous placement from authenticated, immutable evidence."""
import math
from collections import Counter
from va.common import raw, sha, require
from . import METHOD

CHANNELS = frozenset(('DECLARED_FIELD','DECLARED_PARAMETER','DECLARED_RETURN',
    'GENERIC_FIELD_ARGUMENT','GENERIC_PARAMETER_ARGUMENT','GENERIC_RETURN_ARGUMENT'))

def groups(owners):
    return sorted(sorted(u for u in owners if owners[u] == s) for s in set(owners.values()))

def affinity(nodes, pairs):
    require(len(nodes)==len(set(nodes)), 'DUPLICATE_NODE')
    edges={}; seen=set()
    for a,b,n in pairs:
        require(a in nodes and b in nodes and type(n) is int and n>0 and (a,b) not in seen,'INVALID_CALL_PAIR')
        seen.add((a,b))
        if a!=b: edges.setdefault(tuple(sorted((a,b))),[]).append(1+math.log(n))
    edges={p:math.fsum(ws) for p,ws in edges.items()}
    degree={u:math.fsum(w for p,w in edges.items() if u in p) for u in nodes}
    return edges,degree

def invariants(nodes,pairs,owners):
    edges,degree=affinity(nodes,pairs); W=math.fsum(edges.values())
    modularity=math.fsum(math.fsum(w for (a,b),w in edges.items() if owners[a]==owners[b]==s)/W
        -(math.fsum(degree[u] for u in nodes if owners[u]==s)/(2*W))**2
        for s in sorted(set(owners.values()))) if W else 0.0
    boundary=math.fsum(1+math.log(n) for a,b,n in sorted(pairs) if a!=b and owners[a]!=owners[b])
    providers=sorted({b for a,b,n in pairs if a!=b and owners[a]!=owners[b]})
    return dict(M=modularity,boundary_weight=boundary,provider_entities=providers,K=len(set(owners.values())))

def cancel(owners,proposals,cap):
    """Cancel all offending arrivals, then all emptying departures; never restore."""
    services=set(owners.values()); original=Counter(owners.values()); pending=dict(proposals); canceled={}; history=[]
    def masses():
        m=dict(original)
        for u,s in pending.items(): m[owners[u]]-=1; m[s]+=1
        return m
    for iteration in range(len(proposals)+1):
        before=masses(); oversized={s for s in services if before[s]>cap}
        capacity=sorted(u for u,s in pending.items() if s in oversized)
        for u in capacity: canceled[u]='DESTINATION_CAPACITY_CONFLICT';del pending[u]
        after_capacity=masses(); empty={s for s in services if after_capacity[s]<1}
        source=sorted(u for u in pending if owners[u] in empty)
        for u in source:canceled[u]='SOURCE_NONEMPTY_CONFLICT';del pending[u]
        history.append(dict(iteration=iteration,tentative=before,capacity_canceled=capacity,
            after_capacity=after_capacity,source_canceled=source,after_source=masses()))
        if not capacity and not source: break
    else: raise ValueError('CANCELLATION_DID_NOT_TERMINATE')
    return pending,canceled,history

def place(types,pairs,assignments,evidence,cap):
    """No source spelling, package, service-label or concern-specific behavior."""
    nodes=sorted(types);owners={r['entity_id']:r['service_id'] for r in assignments}
    require(len(owners)==len(assignments) and set(owners)==set(nodes),'EXACT_TYPE_COVER_REQUIRED')
    require(type(cap) is int and cap==len(nodes)//2,'ORIGINAL_CAP_REQUIRED')
    require(all(1<=n<=cap for n in Counter(owners.values()).values()),'INVALID_ORIGINAL_MASS')
    edges,degree=affinity(nodes,pairs)
    for u,t in types.items():
        require(all(type(t.get(k)) is bool for k in ('annotation','nested','owns_nested')),'TYPE_METADATA_REQUIRED')
    by_id={}
    for e in evidence:
        require(e['source_type_id'] in owners,'UNBOUND_SOURCE')
        u=e.get('target_type_id');require(u is None or u in owners,'UNBOUND_LOCAL_TARGET')
        if e['evidence_id'] in by_id: require(by_id[e['evidence_id']]==e,'CONFLICTING_EVIDENCE_ID')
        by_id[e['evidence_id']]=e
    evidence=sorted(by_id.values(),key=lambda e:e['evidence_id'])
    decisions=[];proposals={}
    for u in nodes:
        incoming=[e for e in evidence if e.get('target_type_id')==u]
        unknown=[e for e in evidence if
            (e.get('target_type_id')==u or e.get('bound_unknown_target')==u) and
            (e['category']=='UNKNOWN' or e.get('bound_unknown_target')==u)]
        supports=[e for e in incoming if e['source_type_id']!=u and degree[e['source_type_id']]>0
            and e['category'] in CHANNELS and e.get('certainty')=='OBSERVED_CONTEXT'
            and e.get('target_scope')=='LOCAL' and e.get('target_identity')==u
            and e.get('extraction_basis')=='PUBLISHED_DECLARATION_PLUS_BOUNDED_TYPE_GRAMMAR'
            and e.get('context',{}).get('type_region') and not e.get('unknown_reason')]
        users=sorted({e['source_type_id'] for e in supports}); destinations=sorted({owners[v] for v in users})
        exclusion=[]
        if degree[u]>0: exclusion.append('POSITIVE_CALL_DEGREE')
        for key,reason in [('annotation','ANNOTATION_TYPE'),('nested','LEXICALLY_NESTED'),('owns_nested','OWNS_LEXICAL_NESTED_TYPE')]:
            if types[u][key]:exclusion.append(reason)
        destination=destinations[0] if len(destinations)==1 else None
        conflicts=[e['evidence_id'] for e in unknown if destination is not None and owners[e['source_type_id']]!=destination]
        if exclusion:reason='INELIGIBLE'
        elif not users:reason='NO_CONCRETE_INCOMING_USE'
        elif len(destinations)>1:reason='CONFLICTING_DECLARED_USERS'
        elif conflicts:reason='UNKNOWN_INCOMING_CONFLICT'
        elif destination==owners[u]:reason='ALREADY_WITH_DECLARED_USERS'
        else:reason='SOLE_DECLARED_USER_DESTINATION';proposals[u]=destination
        decisions.append(dict(entity_id=u,degree=degree[u],eligible=not exclusion,excluded=exclusion,
            original_owner=owners[u],proposed_owner=destination,final_owner=owners[u],reason=reason,
            users=users,user_owners={v:owners[v] for v in users},support_ids=sorted(e['evidence_id'] for e in supports),
            unknown_ids=sorted(e['evidence_id'] for e in unknown),unknown_conflict_ids=sorted(conflicts),
            context_ids=sorted(e['evidence_id'] for e in evidence if e['source_type_id']==u or e.get('target_type_id')==u)))
    accepted,canceled,history=cancel(owners,proposals,cap); final=dict(owners);final.update(accepted)
    for d in decisions:
        u=d['entity_id'];d['final_owner']=final[u]
        if u in canceled:d['reason']=canceled[u]
        d['moved']=final[u]!=owners[u]
    require(set(final.values())==set(owners.values()),'SERVICE_SET_CHANGED')
    require(all(1<=m<=cap for m in Counter(final.values()).values()),'FINAL_MASS_INVALID')
    require(all(final[u]==owners[u] for u in nodes if degree[u]>0),'ACTIVE_OWNER_CHANGED')
    before=invariants(nodes,pairs,owners);after=invariants(nodes,pairs,final)
    require(before==after,'ZERO_DEGREE_METRIC_INVARIANT_FAILED')
    return dict(method=METHOD,K=len(set(owners.values())),cap=cap,assignments=[dict(entity_id=u,service_id=final[u]) for u in nodes],
        parent_membership_sha256=sha(raw(groups(owners))),membership_sha256=sha(raw(groups(final))),
        original_masses=dict(sorted(Counter(owners.values()).items())),final_masses=dict(sorted(Counter(final.values()).items())),
        cancellation=history,decisions=decisions,changed=bool(accepted),invariants=dict(before=before,after=after),
        unbound_records=sum(e.get('target_scope')=='UNRESOLVED' and not e.get('bound_unknown_target') for e in evidence))
