"""One direct cut and one frozen repair; no bank, metric or historical inputs."""
from pathlib import Path
import heapq,time
import numpy as np
from .common import read,save,exact,require,digest,sha,now
from .affinity import representations,repair,canonical,validate

def cut_at_k(a,k):
 n=len(a);require(type(k) is int and 3<=k<=min(30,n),'CHOSEN_K_DOMAIN');cap=n//2
 members={i:(i,) for i in range(n)};active=set(members);sums=np.zeros((2*n,2*n));sums[:n,:n]=a;heap=[];tick=time.perf_counter()
 for i in range(n):
  for j in range(i+1,n):heapq.heappush(heap,(-float(a[i,j]),(i,),(j,),i,j))
 serial=n
 while len(active)>k:
  while heap:
   _,_,_,u,v=heapq.heappop(heap)
   if u in active and v in active and len(members[u])+len(members[v])<=cap:break
  else:raise ValueError('NO_CAP_ELIGIBLE_PAIR_BEFORE_CHOSEN_K')
  active.remove(u);active.remove(v);members[serial]=tuple(sorted(members[u]+members[v]))
  for q in sorted(active):
   sums[serial,q]=sums[q,serial]=sums[u,q]+sums[v,q]
   if len(members[serial])+len(members[q])<=cap:
    left,right=sorted((serial,q),key=lambda r:members[r]);score=float(sums[serial,q]/(len(members[serial])*len(members[q])))
    heapq.heappush(heap,(-score,members[left],members[right],left,right))
  active.add(serial);serial+=1
 labels=[None]*n
 for group,indices in enumerate(sorted(members[i] for i in active)):
  for i in indices:labels[i]=group
 validate(labels,n);require(len(set(labels))==k,'EXACT_OCCUPIED_K')
 return labels,dict(algorithm='Direct singleton average-affinity cut_at_k',merge_count=serial-n,materialized_complete_vectors=1,chosen_K=k,occupied_K=len(active),capacity=cap,seconds=time.perf_counter()-tick)

def build(source,decision,directory,config_hash):
 directory=Path(directory);require(read(directory/'K_DECISION.json')==decision,'K_MUST_BE_DURABLE_BEFORE_CONSTRUCTION')
 require(digest(source)==decision['source_features_sha256'],'K_SOURCE_BINDING')
 require(not (directory/'CONSTRUCTION_INTENT.json').exists(),'INSPECT_INTERRUPTED_CONSTRUCTION; no silent duplicate or discarded output')
 save(directory/'CONSTRUCTION_INTENT.json',dict(started_UTC=now(),chosen_K=decision['chosen_K'],decision_sha256=digest(decision),config_sha256=config_hash,constructor_execution=1))
 tick=time.perf_counter();struct,sem,meta=representations(source);a=.5*struct+.5*sem
 matrix=dict(shape=list(a.shape),dtype=str(a.dtype),sha256=sha(a.tobytes()),structural_sha256=sha(struct.tobytes()),semantic_sha256=sha(sem.tobytes()),structural_weight=.5,semantic_weight=.5)
 before,cut=cut_at_k(a,decision['chosen_K']);after,trace=repair(before,a);sizes=validate(after,source['N'])
 require(len(sizes)==decision['chosen_K'] and after==canonical(after),'POST_REPAIR_EXACT_K')
 receipt=dict(matrix=matrix,representation=meta,cut=cut,repair=trace,pre_repair_internal_hash=digest(before),post_repair_hash=digest(after),constructor_executions=1,repair_executions=1,final_baselines=1,alternative_candidates=0,official_metric_evaluations=0,total_seconds=time.perf_counter()-tick,completed_UTC=now())
 baseline=dict(version='TASK54_MONOLITH_ONLY_SINGLE_K_V1',N=source['N'],type_order=source['type_ids'],canonical_assignment=after,canonical_partition_hash=digest(after),chosen_K=decision['chosen_K'],occupied_K=len(sizes),sizes=sorted(sizes),sizes_in_service_order=sizes,source_features_sha256=digest(source),source_binding=source['source_binding'],type_order_sha256=digest(source['type_ids']),descriptor_sha256=source['descriptor_sha256'],D_sha256=source['D_sha256'],method_config_sha256=config_hash,decision_source=decision['decision_source'],K_decision_sha256=digest(decision),construction_receipt_sha256=digest(receipt),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN',completed_UTC=now())
 save(directory/'CONSTRUCTION_RECEIPT.json',receipt);save(directory/'BASELINE.json',baseline)
 services=[dict(id=f'S{i+1:02d}',name=f'Service {i+1:02d}',TYPE_count=n) for i,n in enumerate(sizes)]
 export=dict(version=baseline['version'],type_order=source['type_ids'],assignment=[dict(entity_id=t,service_id=f'S{after[i]+1:02d}') for i,t in enumerate(source['type_ids'])],services=services,chosen_K=decision['chosen_K'],occupied_K=len(sizes),canonical_partition_hash=digest(after),source_binding=source['source_binding'],source_features_sha256=digest(source),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN',naming='Deterministic canonical names; no inferred business responsibilities')
 save(directory/'BASELINE_EXPORT.json',export)
 seal=dict(status='SEALED_BEFORE_EVALUATION',sealed_UTC=now(),baseline_sha256=digest(baseline),export_sha256=digest(export),construction_sha256=digest(receipt),decision_sha256=digest(decision),source_features_sha256=digest(source),canonical_partition_hash=digest(after),official_metrics_computed=False)
 save(directory/'FINAL_SEAL.json',seal);return baseline,seal
