"""Verify saved artifacts and arithmetic; no generation, construction or evaluator."""
from pathlib import Path
import argparse,math
from .common import *

def verify(root):
 root=Path(root);b=read(root/'BASELINES.json');c=read(root/'METRIC_COMPARISONS.json');calls=read(root/'MODEL_CALLS.json');v=read(root/'VERIFICATION.json');ex=read(root/'SOURCE_AND_EXECUTION.json');dec=read(root/'SERVICE_PLANS.json')
 require(len(b)==5 and v['all_sealed_UTC']<v['historical_access_UTC']<=v['evaluation_started_UTC'],'ALL_SEALED_FIRST')
 count=0
 for key,x in b.items():
  e=read(root/'exports'/f'{key}.json');seal=ex['all_output_seals']['seals'][key];n=x['N'];k=x['chosen_K'];z=x['canonical_assignment'];sz=[z.count(i) for i in range(k)]
  require(digest(x)==seal['baseline_sha256'] and digest(e)==seal['export_sha256'] and digest(z)==x['canonical_partition_hash'],'SEALED_HASH')
  require(len(z)==n and set(z)==set(range(k)) and min(sz)>0 and max(sz)<=n//2 and sum(sz)==n,'EXACT_OCCUPIED_K_CAP')
  lo=max(3,math.ceil(.5*math.sqrt(n)));hi=min(30,n,math.floor(1.5*math.sqrt(n)));require(lo<=k<=hi,'HARD_K_DOMAIN')
  require(len(e['assignment'])==len(set(r['entity_id'] for r in e['assignment']))==n,'EXACT_TYPE_ONCE')
  require(e['type_order']==x['type_order'] and [r['entity_id'] for r in e['assignment']]==x['type_order'],'EXPORT_TYPE_ORDER')
  labels=[int(r['service_id'][1:])-1 for r in e['assignment']];require(labels==x['semantic_assignment'],'SEMANTIC_ASSIGNMENT')
  require(all(x['semantic_to_canonical'][f'S{s+1:02d}']==z[i] for i,s in enumerate(labels)),'SEMANTIC_CANONICAL_MAP')
  for call in calls[key]:
   req=read(root/call['request_file']);require(digest(req)==call['response']['request_sha256']==call['intent']['request_sha256'],'REQUEST_RECEIPT_BINDING');cap=call['capacity'];require(cap['input_tokens']+cap['output_reserve']<=32768 and cap['input_bytes']<=131072 and (call['kind']!='ownership' or cap['input_tokens']<=8192),'FITTED_REQUEST');count+=1
  for ref in ('vs_original_P0','vs_Task50','vs_Task54','vs_Task55'):
   cc=c[key][ref]
   for field,cell in cc['fields'].items():
    require(abs(cell['B']-cell['A']-cell['signed_delta'])<=1e-10,'SIGNED_DELTA')
    if cell['relative_change_percent'] is not None:require(cell['A']>0 and abs(100*cell['signed_delta']/cell['A']-cell['relative_change_percent'])<=1e-8,'RELATIVE_DELTA')
    if 'percentage_point_change' in cell:require(abs(100*cell['signed_delta']-cell['percentage_point_change'])<=1e-9,'PP_DELTA')
   r=cc['current_B'];require(abs(r['IFN']-r['R']/r['K'])<=EPS and abs(r['Static_ICP']-(r['B']/r['T'] if r['T'] else 0))<=EPS,'EXACT_OPERANDS')
 for family in ('global_k56',):
  for p in (root/'code'/family).glob('*.py'):require(sha(p.read_bytes())==ex['method_freeze']['code_sha256'][family+'/'+p.name],'FROZEN_CODE_IDENTITY')
 result=dict(status='PASS',saved_baselines=5,requests_verified=count,complete_assignments=True,exact_K=True,seals=True,signed_deltas=True,metric_operands=True,code_identity=True,new_scientific_calls=0)
 save(root/'INDEPENDENT_VERIFICATION.json',result);return result

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--results',type=Path,required=True);print(__import__('json').dumps(verify(p.parse_args().results)))
