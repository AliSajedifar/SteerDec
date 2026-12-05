"""Synthetic profile/ordering invariants; never benchmark candidate selection."""
import json
import numpy as np
from .profile import graph_summary,spectrum,render,structural_w
from .protocol import k_payload
from global_k54.protocol import bounds
from global_k57.common import sha

def main():
 a=np.zeros((8,8),dtype=np.float64);a[0,1]=a[1,0]=2;a[2,3]=a[3,2]=1;a[4,5]=a[5,4]=1e-20
 h=sha(a.tobytes());g=graph_summary(a)
 assert g['component_sizes_descending']==[2,2,2,1,1] and g['zero_strength_TYPE_indices']==[6,7] and g['undirected_positive_pairs']==3
 assert [r[0] for r in g['top_positive_strength_TYPEs']]==[0,1,2,3,4,5]
 sv,sr=spectrum(a,bounds(8));assert sr['active_indices']==list(range(6)) and sv['active_dimension']==6 and sha(a.tobytes())==h
 assert all(abs(x)<1e-12 for x in sv['raw_eigenvalue_prefix'][:3]) and abs(sv['gap_rows'][2]['gap']-2)<1e-12
 zero,zr=spectrum(np.zeros((8,8)),bounds(8));assert zero['status']=='NO_ACTIVE_A_VERTICES' and all(r['gap'] is None for r in zero['gap_rows'])
 one,orr=spectrum(np.array([[1.]],dtype=np.float64),bounds(8));assert len(one['raw_eigenvalue_prefix'])==1 and one['gap_rows'][0]['lambda_next'] is None
 profile=dict(header=dict(domain={k:v for k,v in bounds(8).items() if k!='fallback_k'},spectrum=dict(raw_eigenvalue_prefix=[1e-13,.2],gap_rows=[dict(lambda_j=1e-13,lambda_next=.2,gap=.2-1e-13)])),TYPE_rows=[[i,'Type'+str(i),[],1,0,[]] for i in range(8)])
 wire=render(profile);head=json.loads(wire.splitlines()[0]);assert head['spectrum']['raw_eigenvalue_prefix'][0]==0 and profile['header']['spectrum']['raw_eigenvalue_prefix'][0]==1e-13
 assert len(wire.splitlines())==10 and wire.endswith('\n') and json.loads(wire.splitlines()[-1])[0]==7
 req=k_payload(profile);assert req['format']['properties']['k']['enum']==bounds(8)['allowed_K'] and req['options']['num_predict']==128
 source=dict(N=3,type_ids=['a','b','c'],graph=dict(positive_pairs=[['a','b',1],['b','a',2],['c','c',9]]));w=structural_w(source);assert not np.diag(w).any() and w[0,1]==2+np.log(2)
 print(json.dumps(dict(status='PASS',checks=['strict_positive_edges_including_tiny','isolate_components','canonical_strength_ties','one_spectrum','raw_gap_indexing','zero_active','one_active_missing_dimension','display_only_rounding','all_TYPE_rows','new_scalar_schema','unchanged_log_structural_W','A_not_mutated'],benchmark_runs=0,model_calls=0)))
if __name__=='__main__':main()
