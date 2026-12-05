"""Narrow synthetic protocol and invariant checks; no benchmark or model use."""
import json
from copy import deepcopy
import numpy as np
from global_k54.protocol import bounds
from .protocol import catalog_result,owners_result,payload
from .construct import capacity_correct
from .projection import encode,decode,neighbors
from .common import require

def main():
 tests=[]
 def check(x,name):require(x,name);tests.append(name)
 response=lambda x:dict(done=True,done_reason='stop',eval_count=5,response=json.dumps(x))
 b=bounds(23);ss=[dict(name='Name',scope='Scope',anchor=f'T{i:04d}') for i in range(1,6)];hs=[f'T{i:04d}' for i in range(1,24)]
 check(catalog_result(response(dict(services=ss)),b,hs)['valid'],'valid_catalog')
 bad=deepcopy(ss);bad[1]['anchor']=bad[0]['anchor'];v=catalog_result(response(dict(services=bad)),b,hs)
 check(not v['valid'] and v['chosen_K']==5 and v['origin']=='HOST_CATALOG_FAILURE_PRESERVED_COUNT','duplicate_anchor_count_preserved')
 check(catalog_result(response(dict(services=[])),b,hs)['chosen_K']==5,'empty_catalog_sqrt_fallback')
 check(not catalog_result(response(dict(services=ss))|dict(done_reason='length'),b,hs)['valid'],'truncation_invalid')
 v=owners_result(response(dict(owners=[1,True,3,4.0,6])),5,5)
 check(v['owners']==[1,None,3,None,None] and v['valid_slots']==2,'retain_valid_slots_only')
 check(owners_result(response(dict(owners=[1,2])),3,5)['owners']==[None]*3,'length_no_alignment_guess')
 check(owners_result(response({})|dict(response='{"owners":[1],"owners":[2]}'),1,3)['page_failure'],'duplicate_key_rejected')
 check(owners_result(response(dict(owners=[1,2,3]))|dict(done_reason='length'),3,3)['page_failure'],'truncated_ownership_all_slots')
 a=np.zeros((9,9));z=[0]*6+[1,2,2];out,moves=capacity_correct(z,[0,6,7],a)
 check(out==[0,1,1,0,0,0,1,2,2] and len(moves)==2,'capacity_exact_ties_stop_and_anchor')
 out,moves=capacity_correct([0,0,0,1,1,1,2,2,2],[0,3,6],a)
 check(not moves,'valid_capacity_no_refinement')
 profile=dict(domain={'N':3},inventory=dict(package_legend={'P01':'abc'},types=[['T0001','P01','A','CLASS/TOP'],['T0002','P01','B','CLASS/TOP'],['T0003','P01','C','CLASS/TOP']]),catalog_behavior=dict(rows=[[h,'ordinary',[],[],[]] for h in hs[:3]]),omissions=dict(per_TYPE=[[h,1,0,0,0,0,0] for h in hs[:3]]),lossy_directed_package_overview=dict(rows=[['P01','P01',2,1]]))
 check(decode(encode(profile))==profile,'projected_wire_roundtrip')
 reverse=lambda x:{k:reverse(v) for k,v in reversed(list(x.items()))} if isinstance(x,dict) else [reverse(v) for v in x] if isinstance(x,list) else x
 check(encode(profile)==encode(reverse(profile)),'recursive_canonical_keys')
 source=dict(type_ids=['a','b','c'],graph=dict(positive_pairs=[['a','a',999],['a','b',2],['c','a',3]]))
 ns=neighbors(source,profile,[dict(anchor='T0002')],['T0001'])['T0001']
 check(ns['total_nonself_neighbors']==2 and all(r['TYPE']!='T0001' for r in ns['neighbors']),'nonself_neighbor_omissions')
 check(ns['neighbors'][0]['TYPE']=='T0003' and 'fixed_anchor_service' not in ns['neighbors'][0] and ns['neighbors'][1]['fixed_anchor_service']==1,'neighbor_rank_and_anchor_only_owner')
 print(json.dumps(dict(status='PASS',synthetic_checks=tests,count=len(tests),real_model_calls=0,real_baselines=0)))
if __name__=='__main__':main()
