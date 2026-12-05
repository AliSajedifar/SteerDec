"""One fixed-K trajectory: positive-J prefix, modularity continuation/refinement."""
import math
import numpy as np
from global_k54.affinity import canonical,validate
from global_k60.construct import mass,statistics,objective,merge_gain,reconcile,attach
from .common import *

def modularity(a,q,cores,M):
    if M==0:return None
    values=[statistics(a,q,c) for c in cores]
    return math.fsum(i/M-(v/M)**2 for i,v in values)

def sign_counts(values):
    values=list(values)
    return dict(positive=sum(x>0 for x in values),zero=sum(x==0 for x in values),negative=sum(x<0 for x in values))

def construct(a,k,l0,packages):
    n=len(a)
    require(a.dtype==np.float64 and a.shape==(n,n),'FLOAT64_SQUARE_A')
    require(3<=k<=n and n>=3,'VALID_K_DOMAIN')
    require(np.array_equal(a,a.T) and np.all(a>=0) and np.isfinite(a).all() and np.all(np.diag(a)==0),'EXACT_SYMMETRIC_NONNEGATIVE_A')
    require(l0.dtype==np.float64 and l0.shape==a.shape and np.isfinite(l0).all() and np.all(l0>=0) and len(packages)==n,'AUXILIARY_SOURCE_INPUT')
    a_hash=sha(a.tobytes());l0_hash=sha(l0.tobytes());package_hash=digest(packages)
    cap=n//2;q=a.sum(axis=1);M=mass(a);q_mass=mass(q)
    mass_residual=reconcile(q_mass,M,'FIXED_MASS_Q')
    active=[int(i) for i in np.flatnonzero(q>0)];zeros=[int(i) for i in np.flatnonzero(q==0)]
    cores={i:(i,) for i in active};merges=[];moves=[];sweeps=[];flags=[];seeds=[]
    phase='J_PREFIX';switch=dict(occurred=False);zero_stop=False;refine_cap_exclusions=0
    initial_j=objective(a,q,cores.values());initial_q=modularity(a,q,cores.values(),M)
    if len(active)>=k:
        require(M>0,'ACTIVE_MASS_POSITIVE')
        cross=a.copy();internal={i:0.0 for i in active};volume={i:float(q[i]) for i in active}
        while len(cores)>k:
            ids=sorted(cores,key=lambda c:cores[c]);ix=np.asarray(ids)
            size=np.asarray([len(cores[c]) for c in ids]);ii=np.asarray([internal[c] for c in ids]);vv=np.asarray([volume[c] for c in ids]);xx=cross[np.ix_(ix,ix)]
            upper=np.triu(np.ones(xx.shape,dtype=bool),1);fits=upper&((size[:,None]+size[None,:])<=cap);positive=upper&(xx>0);eligible=fits&positive
            forced=not np.any(eligible)
            if forced:eligible=fits
            require(np.any(eligible),'MERGE_CAPACITY_EXISTS')
            j_gains=(ii[:,None]+ii[None,:]+2*xx)/(vv[:,None]+vv[None,:])-ii[:,None]/vv[:,None]-ii[None,:]/vv[None,:]
            q_gains=2*xx/M-2*vv[:,None]*vv[None,:]/(M*M)
            require(np.isfinite(j_gains[eligible]).all() and np.isfinite(q_gains[eligible]).all(),'FINITE_MERGE_GAINS')
            if phase=='J_PREFIX':
                best_j=float(np.max(j_gains[eligible]));jr,jc=np.argwhere(eligible&(j_gains==best_j))[0]
                if best_j<=0:
                    require(not switch['occurred'],'ONE_WAY_SWITCH_ONCE')
                    phase='MODULARITY_CONTINUATION';best_q=float(np.max(q_gains[eligible]));qr,qc=np.argwhere(eligible&(q_gains==best_q))[0]
                    ordered=sorted(size.tolist(),reverse=True)
                    switch=dict(occurred=True,before_merge_index=len(merges),core_count=len(cores),largest_size=ordered[0],top_two_size=sum(ordered[:2]),best_eligible_dJ=best_j,best_J_pair=[list(cores[ids[int(jr)]]),list(cores[ids[int(jc)]])],selected_Q_pair=[list(cores[ids[int(qr)]]),list(cores[ids[int(qc)]])],selected_dQ=best_q,candidate_pool='ALL_CAPACITY_FEASIBLE_FORCED_ZERO_CROSS' if forced else 'POSITIVE_CROSS_CAPACITY_FEASIBLE')
            gains=j_gains if phase=='J_PREFIX' else q_gains
            best=float(np.max(gains[eligible]));row,col=np.argwhere(eligible&(gains==best))[0]
            c,d=ids[int(row)],ids[int(col)];left,right=cores[c],cores[d]
            if phase=='J_PREFIX':require(best>0,'STRICT_POSITIVE_J_PREFIX')
            before_j=objective(a,q,cores.values());before_q=modularity(a,q,cores.values(),M)
            direct_x=mass(a[np.ix_(list(left),list(right))]);cross_residual=reconcile(direct_x,float(cross[c,d]),'CROSS')
            dj=float(j_gains[row,col]);dq=float(q_gains[row,col]);ic,vc=internal[c],volume[c];id_,vd=internal[d],volume[d]
            joined=tuple(sorted(left+right))
            for e in ids:
                if e!=c and e!=d:cross[c,e]=cross[e,c]=math.fsum((float(cross[c,e]),float(cross[d,e])))
            cores[c]=joined;del cores[d];internal[c],volume[c]=statistics(a,q,joined);del internal[d],volume[d]
            after_j=objective(a,q,cores.values());after_q=modularity(a,q,cores.values(),M)
            merges.append(dict(index=len(merges),phase=phase,selecting_objective='J' if phase=='J_PREFIX' else 'Q_mod',selecting_gain=best,left_id=c,right_id=d,result_id=c,left_size=len(left),right_size=len(right),I_left=ic,V_left=vc,I_right=id_,V_right=vd,cross_mass=direct_x,cross_residual=cross_residual,dJ=dj,dQ_mod=dq,J_before=before_j,J_after=after_j,Q_mod_before=before_q,Q_mod_after=after_q,J_residual=reconcile(after_j-before_j,dj,'MERGE_J'),Q_mod_residual=reconcile(after_q-before_q,dq,'MERGE_Q'),core_count_after=len(cores),result_size=len(joined),status='FORCED_ZERO_CROSS_MERGE' if forced else 'POSITIVE_CROSS_MERGE',cap_ineligible_positive_pairs=int(np.count_nonzero(positive&~fits)),positive_cross_existed_but_cap_ineligible=bool(forced and np.any(positive))))
        merged_j=objective(a,q,cores.values());merged_q=modularity(a,q,cores.values(),M)
        for sweep in range(1,3):
            count=0
            for i in active:
                c=next(c for c in sorted(cores) if i in cores[c])
                if len(cores[c])<=1:continue
                ic,vc=statistics(a,q,cores[c]);sic=mass(a[i,list(cores[c])]);donor=tuple(j for j in cores[c] if j!=i)
                require(statistics(a,q,donor)[1]>0,'ACTIVE_DONOR_POSITIVE_VOLUME')
                candidates=[]
                for d in sorted(cores,key=lambda c:cores[c]):
                    if d!=c and len(cores[d])>=cap:refine_cap_exclusions+=1
                    if d==c or len(cores[d])>=cap:continue
                    sid=mass(a[i,list(cores[d])])
                    if sid<=0:continue
                    id_,vd=statistics(a,q,cores[d])
                    gain=2*(sid-sic)/M-2*q[i]*(vd-vc+q[i])/(M*M)
                    require(math.isfinite(gain),'FINITE_MOVE_GAIN')
                    candidates.append((float(gain),cores[d],d,sid,vd))
                if not candidates:continue
                gain,dest_tuple,d,sid,vd=min(candidates,key=lambda x:(-x[0],x[1]))
                if gain<=EPS:continue
                before_j=objective(a,q,cores.values());before_q=modularity(a,q,cores.values(),M);donor_size=len(cores[c])
                cores[c]=donor;cores[d]=tuple(sorted(cores[d]+(i,)))
                after_j=objective(a,q,cores.values());after_q=modularity(a,q,cores.values(),M)
                moves.append(dict(sweep=sweep,TYPE_index=i,donor_id=c,destination_id=d,donor_size_before=donor_size,destination_size_before=len(dest_tuple),q_i=float(q[i]),V_donor=vc,V_destination=vd,s_donor=sic,s_destination=sid,selecting_objective='Q_mod',dQ_mod=gain,Q_mod_before=before_q,Q_mod_after=after_q,Q_mod_residual=reconcile(after_q-before_q,gain,'MOVE_Q'),J_before=before_j,J_after=after_j,dJ_descriptive=after_j-before_j))
                count+=1
            sweeps.append(dict(sweep=sweep,moves=count,J=objective(a,q,cores.values()),Q_mod=modularity(a,q,cores.values(),M)))
            if count==0:zero_stop=True;break
    else:
        flags.append('INSUFFICIENT_ACTIVE_SUPPORT')
        if not active:flags.append('NO_HYBRID_AFFINITY_SUPPORT')
        seeds=zeros[:k-len(active)];cores.update({i:(i,) for i in seeds});zeros=zeros[len(seeds):]
        merged_j=initial_j;merged_q=initial_q
    refined_j=objective(a,q,cores.values());refined_q=modularity(a,q,cores.values(),M)
    core_ids_before_attachment={str(c):list(v) for c,v in cores.items()}
    groups,attachment=attach(cores.values(),zeros,l0,packages,cap)
    vector=[None]*n
    for c,group in enumerate(groups):
        for i in group:require(vector[i] is None,'UNIQUE_TYPE');vector[i]=c
    final=canonical(vector);sizes=validate(final,n)
    require(len(sizes)==k and max(sizes)<=cap and None not in vector,'EXACT_K_COVERAGE_CAP')
    final_groups=[tuple(i for i,c in enumerate(final) if c==g) for g in range(k)]
    final_j=objective(a,q,final_groups);final_q=modularity(a,q,final_groups,M)
    reconcile(final_j,refined_j,'ZERO_ATTACHMENT_J')
    if M>0:reconcile(final_q,refined_q,'ZERO_ATTACHMENT_Q')
    group_stats=[]
    for g,core in enumerate(final_groups):
        i,v=statistics(a,q,core);boundary=mass(a[np.ix_(list(core),[j for j in range(n) if j not in core])]);reconcile(v,i+boundary,'GROUP_VOLUME')
        group_stats.append(dict(service=g,n=len(core),I_A=i,V_A=v,boundary_A=boundary,J_contribution=i/v if v>0 else None,Q_mod_contribution=i/M-(v/M)**2 if M>0 else None))
    for row in attachment['attachments']:row['final_service']=final[row['TYPE_index']]
    require(sha(a.tobytes())==a_hash and sha(l0.tobytes())==l0_hash and digest(packages)==package_hash,'INPUTS_IMMUTABLE')
    phase_counts={p:dict(merges=sum(r['phase']==p for r in merges),dJ=sign_counts(r['dJ'] for r in merges if r['phase']==p),dQ_mod=sign_counts(r['dQ_mod'] for r in merges if r['phase']==p)) for p in ('J_PREFIX','MODULARITY_CONTINUATION')}
    q_path=[dict(core_count=len(active),Q_mod=initial_q)]+[dict(core_count=r['core_count_after'],Q_mod=r['Q_mod_after']) for r in merges]
    peak=max(q_path,key=lambda r:r['Q_mod']) if M>0 else None
    trace=dict(N=n,K=k,cap=cap,cap_formula='N//2',M=M,M_definition='math.fsum(A.flat), both orientations',q_mass=q_mass,q_mass_minus_M=mass_residual,fixed_q_sha256=sha(q.tobytes()),Q_mod_status='VALUE' if M>0 else 'NOT_DEFINED',active_TYPE_indices=active,zero_A_TYPE_indices=[int(i) for i in np.flatnonzero(q==0)],zero_only_seed_indices=seeds,flags=flags,initial_core_count=len(active),final_core_count=k,phase_switch=switch,phase_counts=phase_counts,merges=merges,merge_count=len(merges),refinement_moves=moves,refinement_sweeps=sweeps,refinement_budget=2,actual_zero_move_stop=zero_stop,two_sweep_budget_exhausted=bool(len(sweeps)==2 and sweeps[-1]['moves']>0),refinement_capacity_exclusions=refine_cap_exclusions,forced_zero_cross_merges=sum(r['status']=='FORCED_ZERO_CROSS_MERGE' for r in merges),nonpositive_Q_mod_continuation_merges=sum(r['phase']=='MODULARITY_CONTINUATION' and r['dQ_mod']<=0 for r in merges),J_initial=initial_j,J_merged=merged_j,J_refined=refined_j,J_final=final_j,Q_mod_initial=initial_q,Q_mod_merged=merged_q,Q_mod_refined=refined_q,Q_mod_final=final_q,J_merge_telescoping_residual=reconcile(merged_j-initial_j,math.fsum(r['dJ'] for r in merges),'J_MERGE_TELESCOPE'),Q_mod_merge_telescoping_residual=reconcile(merged_q-initial_q,math.fsum(r['dQ_mod'] for r in merges),'Q_MERGE_TELESCOPE') if M>0 else None,Q_mod_move_telescoping_residual=reconcile(refined_q-merged_q,math.fsum(r['dQ_mod'] for r in moves),'Q_MOVE_TELESCOPE') if M>0 else None,saved_merge_path_Q_mod_peak=peak,peak_is_diagnostic_not_count_selection=True,post_K_continuation=False,core_ids_before_attachment=core_ids_before_attachment,attachment=attachment,final_group_statistics=group_stats,zero_volume_groups=sum(r['V_A']==0 for r in group_stats),zero_internal_A_groups=sum(r['I_A']==0 for r in group_stats))
    require(not switch['occurred'] or all(r['phase']=='MODULARITY_CONTINUATION' for r in merges[switch['before_merge_index']:]),'NO_RETURN_TO_J')
    return final,trace
