"""Versioned eligibility/initialization extension of global_k62; original A and TYPEs."""
import math
from functools import lru_cache
import numpy as np
from global_k60.construct import mass,statistics,objective,reconcile
from global_k62.construct import modularity
from global_k54.common import sha,digest
from steerdec.user_intent import require,check_constraints
from pre_maker_spec import forced_units,service_catalog,domain,matching,fail,mass_support,unit_capacity

VERSION='GLOBAL_K62_CONSTRAINED_ELIGIBILITY_V2_3'
EPS=1e-12

def construct(a, k, l0, packages, axis, spec, policy):
    a=np.asarray(a);l0=np.asarray(l0);n=len(axis)
    minimum, cap = policy['mass_limits']['minimum'], policy['mass_limits']['maximum']
    require(n == policy['N'] and k in policy['allowed_K'] and 1 <= minimum <= cap <= n // 2
            and k * minimum <= n <= k * cap, 'BINDING_ERROR', 'Committed K or mass policy changed')
    require(a.dtype==np.float64 and a.shape==(n,n) and np.isfinite(a).all() and (a>=0).all()
            and np.array_equal(a,a.T) and not np.diag(a).any(),'UNSUPPORTED_REQUEST','Original symmetric float64 affinity required')
    require(l0.shape==a.shape and np.isfinite(l0).all() and (l0>=0).all() and len(packages)==n,
            'UNSUPPORTED_REQUEST','Original source L0/package dimensions')
    require(type(k) is int and 3<=k<=min(30,n),'UNSUPPORTED_REQUEST','Committed occupied K outside support')
    available = unit_capacity(n, k, policy['mass_limits'])
    before=(sha(a.tobytes()),sha(l0.tobytes()),digest(packages));ix={e:i for i,e in enumerate(axis)}
    units=sorted(tuple(sorted(ix[e] for e in u)) for u in forced_units(axis, spec, cap=available))
    require(len(units)>=k and len(spec['services'])<=k,'CONSTRAINT_CONFLICT','Occupied count necessary bounds')
    catalog=service_catalog(spec,k);services=[s['id'] for s in catalog];rules=spec['rules']
    separates=[(ix[u],ix[v]) for u,v in rules['separate']];q=a.sum(axis=1);M=mass(a)
    @lru_cache(maxsize=4096)
    def core_domain(core):return domain([axis[i] for i in core],services,rules)
    @lru_cache(maxsize=4096)
    def statistics_for(core):return statistics(a,q,core)
    @lru_cache(maxsize=4096)
    def local(core):
        return len(core)<=available and bool(core_domain(core)) and not any(u in core and v in core for u,v in separates)
    def feasible(cores,pending):
        """Sound necessary completion checks, plus exact final service matching."""
        blocks=sorted(cores)+list(pending)
        if len(cores)<k or not all(local(c) for c in blocks):return False
        ds=[core_domain(c) for c in blocks]
        core_ds=[core_domain(c) for c in sorted(cores)]
        if matching([[i for i,d in enumerate(core_ds) if s in d] for s in services]) is None:return False
        if not mass_support(blocks, ds, services, minimum, available):
            return False
        if len(cores) == k and minimum > 1:
            deficit = sum(max(0, minimum - len(c)) for c in cores)
            if deficit > sum(map(len, pending)):
                return False
        if len(cores)==k and not pending:return matching([core_domain(c) for c in sorted(cores)]) is not None
        return True
    def blocked(stage,cores,pending):
        fail('CONSTRUCTION_BLOCKED',dict(stage=stage,committed_K=k,cores=[list(c) for c in sorted(cores)],
            pending=[list(c) for c in pending],domains=[core_domain(c) for c in sorted(cores)],
            explanation='The fixed greedy trajectory has no eligible next transition; global infeasibility is not established.'))
    # Pure-zero forced named anchors are real occupied candidates, not discarded rows.
    cores=[];pending=[]
    for u in units:
        mandatory=any(axis[i] in rules['pins'] for i in u) or len(core_domain(u))==1
        (cores if any(q[i]>0 for i in u) or mandatory else pending).append(u)
    # Match services first against real active/mandatory cores, then pending units.
    # Augmenting paths prefer existing cores; promote only selected pending units.
    def cover(rows):return matching([[i for i,c in enumerate(rows) if s in core_domain(c)] for s in services])
    ordered=sorted(cores)
    coverage=cover(ordered)
    if coverage is None:ordered+=sorted(pending);coverage=cover(ordered)
    if coverage is None:blocked('ZERO_SUPPORT_RESERVATION',cores,pending)
    reserved={ordered[i] for i in coverage.values()} & set(pending)
    for u in sorted(reserved,reverse=True):
        if cover(sorted(cores)+sorted(reserved-{u})) is not None:reserved.remove(u)
    zero_seeds=[]
    for u in list(pending):
        if u in reserved:pending.remove(u);cores.append(u);zero_seeds.append(list(u))
    if not feasible(cores,pending):blocked('INITIALIZATION',cores,pending)
    initial=sorted(cores);initialJ=objective(a,q,cores);initialQ=modularity(a,q,cores,M)
    merges=[];phase='J_PREFIX';switched=False;switch=None
    ratio=lambda iv:iv[0]/iv[1] if iv[1]>0 else 0.
    while len(cores)>k:
        cores.sort();candidates=[]
        for ci,c in enumerate(cores):
            for di in range(ci+1,len(cores)):
                d=cores[di];joined=tuple(sorted(c+d));rest=[v for j,v in enumerate(cores) if j not in (ci,di)]+[joined]
                if not feasible(rest,pending):continue
                ic,vc=statistics_for(c);id_,vd=statistics_for(d);cross=mass(a[np.ix_(c,d)])
                ij,vj=statistics_for(joined)
                reconcile(ij,ic+id_+2*cross,'merged_internal')
                dj=ratio((ij,vj))-ratio((ic,vc))-ratio((id_,vd))
                dq=2*cross/M-2*vc*vd/(M*M) if M else None
                candidates.append(dict(c=c,d=d,joined=joined,rest=rest,cross=cross,dJ=dj,dQ=dq))
        if not candidates:blocked('MERGE',cores,pending)
        positive=[r for r in candidates if r['cross']>0];eligible=positive or candidates
        bestJ=max(r['dJ'] for r in eligible)
        if phase=='J_PREFIX' and bestJ<=0:
            phase='MODULARITY_CONTINUATION';switched=True;switch=dict(core_count=len(cores),best_eligible_dJ=bestJ)
        field='dJ' if phase=='J_PREFIX' else 'dQ'
        winner=min(eligible,key=lambda r:(-(r[field] if r[field] is not None else 0.),r['c'],r['d']))
        bj=objective(a,q,cores);bq=modularity(a,q,cores,M);cores=winner['rest']
        aj=objective(a,q,cores);aq=modularity(a,q,cores,M)
        reconcile(aj-bj,winner['dJ'],'merge_J')
        if M:reconcile(aq-bq,winner['dQ'],'merge_Q')
        merges.append(dict(phase=phase,left=list(winner['c']),right=list(winner['d']),
            merged=list(winner['joined']),cross=winner['cross'],dJ=winner['dJ'],dQ=winner['dQ'],
            J_before=bj,J_after=aj,Q_before=bq,Q_after=aq,forced_zero_cross=not bool(positive),remaining_cores=len(cores)))
    mergedJ=objective(a,q,cores);mergedQ=modularity(a,q,cores,M);moves=[];sweeps=[]
    immutable_members={i for u in units if len(u)>1 for i in u}
    # Original source-ordered, individual-TYPE, two-sweep refinement budget.
    for sweep in range(2) if M else []:
        count=0
        for i in range(n):
            if q[i]<=0 or i in immutable_members:continue
            donor=next((c for c in cores if i in c),None)
            if donor is None or len(donor)<=1:continue
            remaining=tuple(j for j in donor if j!=i)
            if statistics_for(remaining)[1]<=0:continue
            ic,vc=statistics_for(donor);sic=math.fsum(a[i,j] for j in remaining);eligible=[]
            for dest in sorted(cores):
                if dest==donor:continue
                sid=math.fsum(a[i,j] for j in dest)
                if sid<=0:continue
                vd=statistics_for(dest)[1];joined=tuple(sorted(dest+(i,)))
                after=[c for c in cores if c not in (donor,dest)]+[remaining,joined]
                if not feasible(after,pending):continue
                gain=2*(sid-sic)/M-2*q[i]*(vd-vc+q[i])/(M*M)
                eligible.append((gain,dest,after))
            if not eligible:continue
            gain,dest,after=min(eligible,key=lambda r:(-r[0],r[1]))
            if gain<=EPS:continue
            beforeQ=modularity(a,q,cores,M);cores=after;afterQ=modularity(a,q,cores,M)
            reconcile(afterQ-beforeQ,gain,'refinement_Q')
            moves.append(dict(sweep=sweep+1,TYPE_index=i,donor=list(donor),destination=list(dest),dQ=float(gain)))
            count+=1
        sweeps.append(count)
        if not count:break
    frozen=sorted(cores);attached=[tuple(c) for c in frozen];attachment=[]
    for pos,u in enumerate(pending):
        options=[]
        for j,ref in enumerate(frozen):
            joined=tuple(sorted(attached[j]+u));after=list(attached);after[j]=joined
            if not feasible(after,pending[pos+1:]):continue
            lexical=mass(l0[np.ix_(u,ref)])/(len(u)*len(ref))
            package=sum(packages[i] is not None and packages[i]==packages[v] for i in u for v in ref)/(len(u)*len(ref))
            options.append((lexical,package,len(attached[j]),ref,j))
        if not options:blocked('ZERO_ATTACHMENT',attached,pending[pos:])
        winner=min(options,key=lambda x:(-x[0],-x[1],x[2],x[3]));j=winner[-1]
        attachment.append(dict(unit=list(u),frozen_core=list(frozen[j]),lexical=winner[0],package=winner[1],
            current_size=winner[2],eligible_destinations=len(options)))
        attached[j]=tuple(sorted(attached[j]+u))
    cores=sorted(attached);assignment_map=matching([core_domain(c) for c in cores])
    if assignment_map is None:blocked('FINAL_SERVICE_MATCHING',cores,[])
    owners={axis[i]:assignment_map[j] for j,c in enumerate(cores) for i in c}
    require(len(cores)==k and set(owners)==set(axis) and len(owners)==sum(map(len,cores)) and
            set(owners.values())==set(services) and all(minimum <= len(c) <= cap for c in cores),
            'CONSTRUCTION_BLOCKED','Final occupied coverage/cap guard failed')
    require(not check_constraints(owners,rules),'CONSTRUCTION_BLOCKED',check_constraints(owners,rules))
    require(before==(sha(a.tobytes()),sha(l0.tobytes()),digest(packages)),'BINDING_ERROR','Constructor mutated scientific inputs')
    finalJ=objective(a,q,cores);finalQ=modularity(a,q,cores,M)
    trace=dict(version=VERSION,N=n,committed_K=k,minimum=minimum,capacity=cap,units=[list(u) for u in units],
        initial_cores=[list(c) for c in initial],initial_statistics=[list(statistics_for(c)) for c in initial],
        fixed_q_sha256=sha(q.tobytes()),M=M,initial_J=initialJ,initial_Q_mod=initialQ,
        merges=merges,switch=switch,one_way_switch=switched,merged_J=mergedJ,merged_Q_mod=mergedQ,
        refinement_moves=moves,refinement_sweep_counts=sweeps,max_refinement_sweeps=2,
        zero_support_seeds=zero_seeds,zero_attachment=attachment,frozen_attachment_cores=[list(c) for c in frozen],
        final_cores=[list(c) for c in cores],final_J=finalJ,final_Q_mod=finalQ,
        final_service_mapping={str(j):s for j,s in assignment_map.items()},rules_satisfied=True,
        A_unchanged=True,L0_unchanged=True,native_TYPE_components_unchanged=True,
        alternative_baselines=0,post_K_continuation=False)
    return owners,catalog,trace
