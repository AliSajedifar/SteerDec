"""Assemble one semantic baseline; only declared mechanical corrections."""
from pathlib import Path
import time
import numpy as np
from global_k54.affinity import representations,canonical,validate
from global_k54.construct import cut_at_k
from global_k54.affinity import repair
from .common import *

def capacity_correct(owners,anchors,a):
 z=list(owners);n=len(z);k=len(anchors);cap=n//2;fixed=set(anchors);moves=[]
 while max(z.count(s) for s in range(k))>cap:
  groups=[[i for i,v in enumerate(z) if v==s] for s in range(k)];eligible=[]
  for s,group in enumerate(groups):
   if len(group)<=cap:continue
   for i in group:
    if i in fixed:continue
    loss=float(np.mean(a[i,[j for j in group if j!=i]]))
    for t,target in enumerate(groups):
     if len(target)>=cap:continue
     gain=float(np.mean(a[i,target]))-loss;eligible.append((-gain,i,anchors[t],s,t))
  require(eligible,'CAPACITY_MOVE_EXISTS');neg,i,anchor,s,t=min(eligible)
  moves.append(dict(type_index=i,source_service_index=s+1,destination_service_index=t+1,gain=-neg,source_size_before=len(groups[s]),destination_size_before=len(groups[t])))
  z[i]=t
 require(all(z[a]==s for s,a in enumerate(anchors)),'ANCHORS_IMMOVABLE')
 return z,moves

def build(source,decision,page_results,directory,config_hash):
 directory=Path(directory);require(read(directory/'CATALOG_DECISION.json')==decision,'CATALOG_MUST_BE_DURABLE')
 require(not (directory/'CONSTRUCTION_INTENT.json').exists(),'INTERRUPTED_CONSTRUCTION_INSPECTION_REQUIRED')
 save(directory/'CONSTRUCTION_INTENT.json',dict(started_UTC=now(),chosen_K=decision['chosen_K'],catalog_decision_sha256=digest(decision),config_sha256=config_hash))
 tick=time.perf_counter();n=source['N'];k=decision['chosen_K'];handles=[r['handle'] for r in source['semantic']];index={h:i for i,h in enumerate(handles)};matrix=None;affinity=None;fallback_trace=None
 def get_a():
  nonlocal matrix,affinity
  if matrix is None:
   st,se,meta=representations(source);matrix=.5*st+.5*se;affinity=dict(metadata=meta,sha256=sha(matrix.tobytes()),structural_sha256=sha(st.tobytes()),semantic_sha256=sha(se.tobytes()),weights=[.5,.5])
  return matrix
 host=[];moves=[];valid_slots=0;page_failures=0
 if decision['valid']:
  services=decision['services'];anchors=[index[s['anchor']] for s in services];z=[None]*n
  for s,i in enumerate(anchors):z[i]=s
  for page in page_results:
   v=page['validation'];valid_slots+=v['valid_slots'];page_failures+=v['page_failure']
   for h,owner in zip(page['targets'],v['owners']):
    i=index[h];require(z[i] is None,'DUPLICATE_TARGET_OWNERSHIP')
    if owner is None:
     a=get_a();s=min(range(k),key=lambda s:(-float(a[i,anchors[s]]),anchors[s]));host.append(dict(TYPE=h,type_index=i,service_index=s+1,anchor=services[s]['anchor'],source_affinity=float(a[i,anchors[s]]),reason=v['reason']))
    else:s=owner-1
    z[i]=s
  require(all(type(x) is int for x in z),'EXACT_COMPLETE_OWNERSHIP');raw_owners=list(z)
  if max(z.count(s) for s in range(k))>n//2:z,moves=capacity_correct(z,anchors,get_a())
 else:
  require(not page_results,'NO_OWNERSHIP_AFTER_CATALOG_FAILURE');a=get_a();before,cut=cut_at_k(a,k);z,tr=repair(before,a);raw_owners=None;anchors=[]
  services=[dict(name=f'Service {s+1:02d}',scope='Mechanical source-only catalog failure branch; no inferred responsibility',anchor=None) for s in range(k)]
  fallback_trace=dict(cut=cut,repair=tr,pre_repair_hash=digest(before),constructor_executions=1,repair_executions=1)
 canonical_z=canonical(z);sizes=validate(canonical_z,n);require(len(sizes)==k,'CHOSEN_K_EXACTLY_OCCUPIED')
 mapping={f'S{s+1:02d}':canonical_z[z.index(s)] for s in range(k)};actual_services=[]
 for s,row in enumerate(services):actual_services.append(dict(id=f'S{s+1:02d}',**row,TYPE_count=z.count(s)))
 c=dict(catalog_valid=decision['valid'],fixed_anchor_count=len(anchors),Qwen_owned_TYPE_count=valid_slots,host_completed_TYPE_count=len(host),host_completions=host,page_failures=page_failures,invalid_owner_slots=len(host),capacity_moves=moves,capacity_move_count=len(moves),raw_internal_owners=raw_owners,affinity=affinity,fallback=fallback_trace,ordinary_refinement_executions=0 if decision['valid'] else 1,constructor_executions=1,final_baselines=1,alternative_candidates=0,official_metric_evaluations=0,total_seconds=time.perf_counter()-tick,completed_UTC=now())
 baseline=dict(version=VERSION,N=n,type_order=source['type_ids'],semantic_assignment=z,canonical_assignment=canonical_z,canonical_partition_hash=digest(canonical_z),semantic_to_canonical=mapping,services=actual_services,chosen_K=k,occupied_K=len(sizes),sizes=sorted(sizes),sizes_in_semantic_order=[z.count(s) for s in range(k)],source_features_sha256=digest(source),source_binding=source['source_binding'],type_order_sha256=digest(source['type_ids']),descriptor_sha256=source['descriptor_sha256'],D_sha256=source['D_sha256'],method_config_sha256=config_hash,decision_source=decision['origin'],catalog_decision_sha256=digest(decision),construction_receipt_sha256=digest(c),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN',completed_UTC=now())
 export=dict(version=VERSION,type_order=source['type_ids'],assignment=[dict(entity_id=t,service_id=f'S{z[i]+1:02d}') for i,t in enumerate(source['type_ids'])],services=actual_services,canonical_assignment=canonical_z,semantic_to_canonical=mapping,chosen_K=k,occupied_K=k,canonical_partition_hash=digest(canonical_z),source_binding=source['source_binding'],source_features_sha256=digest(source),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN')
 save(directory/'CONSTRUCTION_RECEIPT.json',c);save(directory/'BASELINE.json',baseline);save(directory/'BASELINE_EXPORT.json',export)
 seal=dict(status='SEALED_BEFORE_EVALUATION',sealed_UTC=now(),baseline_sha256=digest(baseline),export_sha256=digest(export),construction_sha256=digest(c),decision_sha256=digest(decision),source_features_sha256=digest(source),canonical_partition_hash=digest(canonical_z),official_metrics_computed=False)
 save(directory/'FINAL_SEAL.json',seal);return baseline,seal
