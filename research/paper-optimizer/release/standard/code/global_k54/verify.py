"""Independent saved-output consistency checks; no constructor or metric reruns."""
from pathlib import Path
from collections import Counter
import argparse
from .common import *
from .protocol import decode,bounds,template
from . import wire
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--results',type=Path,required=True);a=ap.parse_args();r=a.results
 bs=read(r/'BASELINES.json');kd=read(r/'K_DECISIONS.json');co=read(r/'CONSTRUCTION_RECEIPTS.json');mc=read(r/'METRIC_COMPARISONS.json');ex=read(r/'SOURCE_AND_EXECUTION.json')
 require(len(bs)==len(kd['runs'])==len(co)==len(mc)==12,'TWELVE_RESULTS')
 require(ex['all_output_seals']['completed_UTC']<=ex['evaluation_order']['historical_access_UTC']<=ex['evaluation_order']['evaluation_started_UTC'],'SEAL_EVALUATION_ORDER')
 namespaces=[]
 for key,b in bs.items():
  s=read(r/'source_features'/(key.rsplit('__',1)[0]+'.json'));e=read(r/b['assignment_reference']);run=kd['runs'][key];d=run['decision'];req=kd['requests'][run['request_sha256']];profile=kd['profiles'][run['profile_sha256']]
  require(digest(s)==b['source_features_sha256'] and e['type_order']==s['type_ids'],'SOURCE_BINDING')
  require(digest(req)==run['request_sha256']==run['intent']['request_sha256'] and digest(profile)==run['profile_sha256'],'REQUEST_PROFILE_HASH')
  decoded=wire.decode(req['prompt'].split(wire.LEGEND+'\n',1)[1]);require(decoded==profile and len(decoded['inventory']['types'])==s['N'],'LOSSLESS_COMPLETE_PROFILE')
  require(profile['allowed_K']==bounds(s['N'])['allowed_K'],'UNROUNDED_DOMAIN')
  require(req['options']==dict(num_ctx=32768,num_predict=128,temperature=0.0,seed=1730) and req['stream'] is req['truncate'] is req['shift'] is False,'REQUEST_OPTIONS')
  proof=decode(run['raw_return']['response'],bounds(s['N']));require(all(proof[k]==d[k] for k in ('valid','model_value','chosen_K','decision_source','reason','domain')),'MECHANICAL_DECISION')
  require(run['intent']['started_UTC']<=run['raw_return']['completed_UTC']<=d['sealed_UTC']<=b['completed_UTC']<=b['final_seal']['sealed_UTC'],'DECISION_SEAL_ORDER')
  namespaces.append(run['intent']['dispatch_namespace'])
  ass=e['assignment'];require(len(ass)==s['N'] and len({x['entity_id'] for x in ass})==s['N'] and [x['entity_id'] for x in ass]==s['type_ids'],'EXACTLY_ONCE_TYPE_OWNERSHIP')
  z=[int(x['service_id'][1:])-1 for x in ass];counts=Counter(z);groups=sorted(tuple(i for i,x in enumerate(z) if x==v) for v in counts);canonical_z=[next(j for j,g in enumerate(groups) if i in g) for i in range(s['N'])]
  require(z==canonical_z and len(counts)==b['chosen_K']==b['occupied_K']==d['chosen_K'] and sorted(counts.values())==b['sizes'] and max(counts.values())<=s['N']//2,'NONEMPTY_EXACT_K_CAP')
  require(digest(z)==b['canonical_partition_hash']==e['canonical_partition_hash'],'COMPLETE_MEMBERSHIP_HASH')
  rr=mc[key]['actual'];require(rr['K']==len(counts) and rr['sizes']==sorted(counts.values()) and abs(rr['IFN']-rr['R']/rr['K'])<=EPS and abs(rr['Static_ICP']-(rr['B']/rr['T'] if rr['T'] else 0))<=EPS,'OFFICIAL_OPERANDS')
  for label in ('vs_original_P0','vs_Task50'):
   c=mc[key][label]
   for m,v in c['fields'].items():require(abs((v['B']-v['A'])-v['signed_delta'])<=EPS,'COMPARISON_DELTA')
  require(co[key]['cut']['merge_count']==s['N']-d['chosen_K'] and co[key]['cut']['materialized_complete_vectors']==1 and co[key]['constructor_executions']==1,'ONE_DIRECT_CONSTRUCTION')
 require(len(set(namespaces))==12,'DISTINCT_FRESH_DISPATCHES')
 for name,h in ex['method_freeze']['new_code_sha256'].items():require(sha((r/'code/global_k54'/name).read_bytes())==h,'CODE_FROZEN_BEFORE_DISPATCH')
 v=read(r/'VERIFICATION.json');v['independent_saved_output_verification']=dict(status='PASS',run_count=12,profile_request_and_response_checks=12,full_assignment_hashes_and_K_checks=12,distinct_dispatches=12,zero_new_model_constructor_evaluator_calls=True);save(r/'VERIFICATION.json',v)
 print('TASK54_INDEPENDENT_VERIFICATION_PASS',flush=True)
if __name__=='__main__':main()
