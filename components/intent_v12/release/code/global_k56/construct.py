"""Exactly one baseline from fixed anchors and explicitly keyed ownership."""
from pathlib import Path
import time
import numpy as np
from global_k54.affinity import representations,canonical,validate,repair
from global_k54.construct import cut_at_k
from global_k55.construct import capacity_correct
from .common import *

def build(source,k_decision,catalog,page_results,directory,config_hash):
 directory=Path(directory);require(read(directory/'K_DECISION.json')==k_decision and read(directory/'CATALOG_DECISION.json')==catalog,'IMMUTABLE_DECISIONS_REQUIRED')
 k=k_decision['chosen_K'];require(k==catalog['chosen_K'],'FIXED_K')
 require(not (directory/'CONSTRUCTION_INTENT.json').exists(),'INTERRUPTED_CONSTRUCTION_REQUIRES_INSPECTION')
 save(directory/'CONSTRUCTION_INTENT.json',dict(started_UTC=now(),chosen_K=k,K_decision_sha256=digest(k_decision),catalog_decision_sha256=digest(catalog),config_sha256=config_hash))
 tick=time.perf_counter();n=source['N'];handles=[r['handle'] for r in source['semantic']];index={h:i for i,h in enumerate(handles)};matrix=None;affinity=None;matrix_seconds=0.0
 def get_a():
  nonlocal matrix,affinity,matrix_seconds
  if matrix is None:
   start=time.perf_counter();st,se,meta=representations(source);matrix=.5*st+.5*se;matrix_seconds=time.perf_counter()-start
   affinity=dict(metadata=meta,sha256=sha(matrix.tobytes()),structural_sha256=sha(st.tobytes()),semantic_sha256=sha(se.tobytes()),weights=[.5,.5])
  return matrix
 host=[];moves=[];valid_slots=0;page_failures=0;basis_issues=[];raw_by_type={};fallback=None;completion_seconds=0.0;capacity_seconds=0.0
 if catalog['valid']:
  services=catalog['services'];anchors=[index[s['anchor']] for s in services];service_index={f'S{s+1:02d}':s for s in range(k)};z=[None]*n
  for s,i in enumerate(anchors):z[i]=s
  for page in page_results:
   val=page['validation'];valid_slots+=val['valid_slots'];page_failures+=val['page_failure'];basis_issues.extend(val['basis_issues'])
   for h in page['targets']:
    slot=val['by_TYPE'][h];raw_by_type[h]=slot;owner=slot['service_id'];i=index[h];require(z[i] is None,'DUPLICATE_TARGET')
    if owner is None:
     start=time.perf_counter();a=get_a();s=min(range(k),key=lambda s:(-float(a[i,anchors[s]]),anchors[s]));completion_seconds+=time.perf_counter()-start
     host.append(dict(TYPE=h,type_index=i,service_id=f'S{s+1:02d}',anchor=services[s]['anchor'],source_affinity=float(a[i,anchors[s]]),reason=slot['reason']))
    else:s=service_index[owner]
    z[i]=s
  require(all(type(v) is int for v in z),'EXACT_COMPLETE_KEYED_OWNERSHIP');raw_owners=list(z)
  if max(z.count(s) for s in range(k))>n//2:
   start=time.perf_counter();z,moves=capacity_correct(z,anchors,get_a());capacity_seconds=time.perf_counter()-start
 else:
  require(not page_results,'NO_OWNERSHIP_AFTER_INVALID_CATALOG');start=time.perf_counter();before,cut=cut_at_k(get_a(),k);z,trace=repair(before,get_a());completion_seconds=time.perf_counter()-start
  raw_owners=None;anchors=[];services=[dict(name=f'Service {s+1:02d}',scope='Mechanical source-only catalog failure at the already fixed K',anchor=None) for s in range(k)]
  fallback=dict(cut=cut,repair=trace,pre_repair_hash=digest(before),constructor_executions=1,repair_executions=1)
 canon=canonical(z);sizes=validate(canon,n);require(len(sizes)==k,'EXACT_OCCUPIED_FIXED_K');mapping={f'S{s+1:02d}':canon[z.index(s)] for s in range(k)}
 actual_services=[dict(id=f'S{i+1:02d}',**s,TYPE_count=z.count(i)) for i,s in enumerate(services)]
 receipt=dict(catalog_valid=catalog['valid'],fixed_anchor_count=len(anchors),Qwen_owned_TYPE_count=valid_slots,host_completed_TYPE_count=len(host),host_completions=host,page_failures=page_failures,invalid_owner_TYPEs=len(host),basis_issues=basis_issues,basis_issue_count=len(basis_issues),raw_by_TYPE=raw_by_type,raw_internal_owners=raw_owners,capacity_moves=moves,capacity_move_count=len(moves),affinity=affinity,fallback=fallback,ordinary_refinement_executions=0 if catalog['valid'] else 1,constructor_executions=1,final_baselines=1,alternative_candidates=0,official_metric_evaluations=0,affinity_seconds=matrix_seconds,mechanical_completion_seconds=completion_seconds,capacity_seconds=capacity_seconds,total_seconds=time.perf_counter()-tick,completed_UTC=now(),timing_note='Affinity time is a component of completion/capacity time where used; do not add overlapping timings.')
 baseline=dict(version=VERSION,N=n,type_order=source['type_ids'],semantic_assignment=z,canonical_assignment=canon,canonical_partition_hash=digest(canon),semantic_to_canonical=mapping,services=actual_services,chosen_K=k,occupied_K=k,sizes=sorted(sizes),sizes_in_semantic_order=[z.count(i) for i in range(k)],source_features_sha256=digest(source),source_binding=source['source_binding'],type_order_sha256=digest(source['type_ids']),descriptor_sha256=source['descriptor_sha256'],D_sha256=source['D_sha256'],method_config_sha256=config_hash,K_origin=k_decision['origin'],catalog_origin=catalog['origin'],K_decision_sha256=digest(k_decision),catalog_decision_sha256=digest(catalog),construction_receipt_sha256=digest(receipt),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN',completed_UTC=now())
 export=dict(version=VERSION,type_order=source['type_ids'],assignment=[dict(entity_id=t,service_id=f'S{z[i]+1:02d}') for i,t in enumerate(source['type_ids'])],services=actual_services,canonical_assignment=canon,semantic_to_canonical=mapping,chosen_K=k,occupied_K=k,canonical_partition_hash=digest(canon),source_binding=source['source_binding'],source_features_sha256=digest(source),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN')
 save(directory/'CONSTRUCTION_RECEIPT.json',receipt);save(directory/'BASELINE.json',baseline);save(directory/'BASELINE_EXPORT.json',export)
 seal=dict(status='SEALED_BEFORE_EVALUATION',sealed_UTC=now(),baseline_sha256=digest(baseline),export_sha256=digest(export),construction_sha256=digest(receipt),K_decision_sha256=digest(k_decision),catalog_decision_sha256=digest(catalog),source_features_sha256=digest(source),canonical_partition_hash=digest(canon),official_metrics_computed=False)
 save(directory/'FINAL_SEAL.json',seal);return baseline,seal
