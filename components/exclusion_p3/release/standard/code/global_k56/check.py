"""Focused synthetic checks only; no real input reconstruction or model generation."""
from copy import deepcopy
import json
import numpy as np
from global_k54.protocol import bounds
from global_k55.construct import capacity_correct
from .common import require
from .protocol import k_result,catalog_result,owners_result,payload,capacity,page_plan
from .projection import local_view,catalog_profile,encode,decode

def main():
 checks=[]
 def check(ok,name):require(ok,name);checks.append(name)
 response=lambda x:dict(done=True,done_reason='stop',eval_count=6,response=json.dumps(x))
 b=bounds(23);hs=[f'T{i:04d}' for i in range(1,24)]
 check(k_result(response({'k':4}),b)['chosen_K']==4,'scalar_K_valid')
 check(k_result(response({'k':True}),b)['origin']=='HOST_K_FALLBACK','boolean_K_is_invalid')
 check(k_result(response({'k':4})|dict(done_reason='length'),b)['chosen_K']==5,'completed_truncated_K_mechanical_default')
 ss=[dict(name='Third',scope='Third scope',anchor=hs[2]),dict(name='First',scope='First scope',anchor=hs[0]),dict(name='Second',scope='Second scope',anchor=hs[1])]
 c=catalog_result(response({'services':ss}),3,hs)
 check(c['valid'] and c['services']==[ss[1],ss[2],ss[0]] and c['raw_to_canonical'][0]['canonical_service_id']=='S03','canonical_whole_entries_and_raw_mapping')
 check(not catalog_result(response({'services':ss}),4,hs)['valid'] and catalog_result(response({'services':ss}),4,hs)['chosen_K']==4,'invalid_catalog_cannot_change_fixed_K')
 duplicate=deepcopy(ss);duplicate[1]['anchor']=duplicate[0]['anchor'];check(not catalog_result(response({'services':duplicate}),3,hs)['valid'],'distinct_anchors_required')
 target=hs[:3];ids=['S01','S02','S03'];owners={target[2]:dict(basis='A cue',service_id='S02'),target[0]:dict(service_id='S03'),target[1]:dict(basis='',service_id='S01'),'UNKNOWN':dict(service_id='S01')}
 v=owners_result(response(owners),target,ids)
 check([v['by_TYPE'][h]['service_id'] for h in target]==['S03','S01','S02'],'explicit_TYPE_lookup_independent_of_key_order')
 check(v['valid_slots']==3 and len(v['basis_issues'])==2 and v['extra_TYPE_keys']==['UNKNOWN'],'weak_or_missing_basis_and_extra_key_do_not_reject_valid_owners')
 text='{"T0001":{"service_id":"S01"},"T0001":{"service_id":"S02"},"T0002":{"service_id":"S03","basis":"one","basis":"two"},"T0003":{"service_id":"S01","service_id":"S02"}}'
 v=owners_result(response({})|dict(response=text),target,ids)
 check(v['by_TYPE']['T0001']['service_id'] is None and v['by_TYPE']['T0002']['service_id']=='S03' and v['by_TYPE']['T0003']['service_id'] is None,'duplicate_keys_affect_only_ambiguous_owner_mapping')
 check(owners_result(response(owners)|dict(done_reason='length'),target,ids)['valid_slots']==0,'truncated_response_completes_all_targets')
 a=np.zeros((9,9));z,moves=capacity_correct([0]*6+[1,2,2],[0,6,7],a)
 check(z==[0,1,1,0,0,0,1,2,2] and len(moves)==2,'inherited_capacity_anchor_tie_and_stop')
 six=hs[:6];profile=dict(domain={k:v for k,v in bounds(6).items() if k!='fallback_k'},inventory=dict(package_legend={'P01':'example'},type_default_kind='CLASS/TOP',types=[[h,'P01',chr(65+i)] for i,h in enumerate(six)]),catalog_behavior=dict(rows=[[h,'ordinary',[[f'm{i}',[],'void','PUBLIC']],[['field','C',six[2]]] if i==3 else [],[]] for i,h in enumerate(six)]),omissions=dict(per_TYPE=[[h,1,1,1 if i==3 else 0,1 if i==3 else 0,0,0] for i,h in enumerate(six)]),lossy_directed_package_overview=dict(rows=[['P01','P01',4,2]]))
 source=dict(N=6,type_ids=list('abcdef'),graph=dict(positive_pairs=[['d','d',999],['d','e',2],['a','d',3]]))
 services=c['services'];view=local_view(source,profile,services,[six[3]])
 check(set(r['TYPE'] for r in view['local_source_reference_identities'])==set(six[:3]+[six[4]]) and 'inventory' not in view,'local_only_referenced_identities_and_anchors')
 block=view['target_TYPE_source_blocks'][0]
 check(block['exact_name']=='example.D' and block['fields'][0]['target_TYPE']==six[2] and block['source_omissions']['methods']['selected']==1,'adjacent_identity_and_exact_selected_facts')
 neighbors=block['declared_neighbors']['neighbors'];check(all(n['TYPE']!=six[3] for n in neighbors) and neighbors[0]['fixed_service_id']=='S01' and 'fixed_service_id' not in neighbors[1],'nonself_neighbors_and_anchor_only_ownership')
 req=payload(view,'ownership',3,[six[3]])
 check(req['format']['required']==[six[3]] and list(req['format']['properties'][six[3]]['properties'])==['basis','service_id'],'dynamic_TYPE_schema_basis_before_service_id')
 check('COMPLETE_INVENTORY' not in req['prompt'] and 'GRAPH_ROWS' not in req['prompt'] and 'PROJECTED_SOURCE' not in req['prompt'] and '"owners"' not in req['prompt'] and '[1,3,2' not in req['prompt'],'actual_local_payload_excludes_global_codec_and_numeric_assignment_example')
 cp=catalog_profile(profile,3);check(cp['domain']=={'N':6,'chosen_K':3} and decode(encode(cp))==cp,'catalog_domain_fixed_count_only_and_exact_codec')
 class Accounting:
  verified=True
  class Tokenizer:
   def encode(self,text):return [0]*8193
  tokenizer=Tokenizer()
 check(not capacity(req,Accounting(),'ownership')['fits'],'local_8192_input_budget_enforced')
 print(json.dumps(dict(status='PASS',count=len(checks),synthetic_checks=checks,real_model_calls=0,real_baselines=0)))
if __name__=='__main__':main()
