"""Narrow deterministic mathematical checks, run in Colab before dispatch."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[name] = '1'
import json
import numpy as np
from .construct import construct, objective, statistics, merge_gain, move_gain, attach, mass

def main():
    a=np.array([[0,4,1,0,0,0],[4,0,2,0,0,0],[1,2,0,1,0,0],[0,0,1,0,3,2],[0,0,0,3,0,4],[0,0,0,2,4,0]],dtype=np.float64)
    q=a.sum(1); c=(0,1);d=(2,);other=(3,4,5)
    ic,vc=statistics(a,q,c);id_,vd=statistics(a,q,d)
    gain=merge_gain(ic,vc,id_,vd,mass(a[np.ix_(c,d)]))
    assert abs(gain-(objective(a,q,[(0,1,2),other])-objective(a,q,[c,d,other])))<1e-12
    gain=move_gain(ic,vc,id_,vd,q[1],mass(a[1,list(c)]),mass(a[1,list(d)]))
    assert abs(gain-(objective(a,q,[(0,),(1,2),other])-objective(a,q,[c,d,other])))<1e-12
    v,t=construct(a,3,a/10,[None]*6)
    assert len(set(v))==3 and max(v.count(c) for c in set(v))<=3
    # Five disconnected supported pairs force a zero-cross merge at fixed K=3.
    b=np.zeros((10,10),dtype=np.float64)
    for i in range(0,10,2):b[i,i+1]=b[i+1,i]=1
    v,t2=construct(b,3,b,[None]*10)
    assert t2['forced_zero_cross_merges']>0
    z=np.zeros((6,6),dtype=np.float64)
    v,t3=construct(z,3,z,[None]*6)
    assert len(set(v))==3 and t3['zero_only_seed_indices']==[0,1,2] and t3['normalized_cut'] is None
    assert 'NO_HYBRID_AFFINITY_SUPPORT' in t3['flags']
    z[0,1]=z[1,0]=1
    v,t4=construct(z,3,z,[None]*6)
    assert t4['zero_only_seed_indices']==[2] and not t4['merges'] and not t4['refinement_sweeps']
    # An attached zero has very high similarity to the next zero, but must not
    # enter its reference. Lexical evidence dominates package and size cues.
    l=np.zeros((6,6),dtype=np.float64)
    l[3,0]=l[0,3]=.8;l[4,3]=l[3,4]=1;l[4,1]=l[1,4]=.1
    groups,at=attach([(0,),(1,),(2,)],[3,4,5],l,['a','b','c','a','a',None],3)
    assert at['attachments'][0]['destination_core']==0
    assert at['attachments'][1]['destination_core']==1
    assert at['attachments'][2]['support']=='NO_SOURCE_SUPPORT'
    assert at['frozen_reference_cores']==[[0],[1],[2]]
    print(json.dumps(dict(status='PASS',merge_and_move_direct_algebra=True,exact_K_coverage_cap=True,forced_zero_cross=True,
                          no_support_and_insufficient_active=True,fixed_core_no_chain=True,missing_package_no_evidence=True,
                          benchmark_partitions=0,official_metric_calls=0,synthetic_cases=5)))

if __name__=='__main__':main()
