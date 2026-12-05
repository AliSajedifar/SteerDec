"""One frozen hybrid, one direct cut, one inherited two-sweep refinement."""
from pathlib import Path
import time
from global_k54.construct import cut_at_k
from global_k54.affinity import canonical,validate,repair
import numpy as np
from .common import *

def build(source,vocabulary,calibration,terms,k,directory,config_hash,a,features,feature_seconds):
 directory=Path(directory);require(read(directory/'K_DECISION.json')==k and read(directory/'TERM_DECISIONS.json')==terms,'PERSISTED_DECISIONS_REQUIRED');require(not (directory/'CONSTRUCTION_INTENT.json').exists(),'INTERRUPTED_CONSTRUCTION_INSPECTION_REQUIRED')
 save(directory/'CONSTRUCTION_INTENT.json',dict(started_UTC=now(),K_decision_sha256=digest(k),term_decisions_sha256=digest(terms),calibration_sha256=digest(calibration),config_sha256=config_hash))
 tick=time.perf_counter();prepared=read(directory/'PREPARED_A.json');require(sha(a.tobytes())==prepared['features']['A']['sha256']==features['A']['sha256'],'CONSTRUCT_EXACT_PRE_K_A');require(a.dtype==np.float64 and list(a.shape)==prepared['features']['A']['shape'],'EXACT_A_REPRESENTATION');before,cut=cut_at_k(a,k['chosen_K']);final,trace=repair(before,a);sizes=validate(final,source['N']);require(final==canonical(final) and len(sizes)==k['chosen_K'],'EXACT_FINAL_K')
 receipt=dict(features=features,feature_seconds=feature_seconds,prepared_A_sha256=digest(prepared),A_prepared_before_K=True,A_recomputed_after_K=False,cut=cut,repair=trace,pre_refinement_hash=digest(before),post_refinement_hash=digest(final),constructor_executions=1,refinement_executions=1,final_baselines=1,alternative_candidates=0,official_metric_evaluations=0,total_seconds=time.perf_counter()-tick,completed_UTC=now())
 services=[dict(id=f'S{i+1:02d}',name=f'Service {i+1:02d}',TYPE_count=n) for i,n in enumerate(sizes)]
 baseline=dict(version=VERSION,N=source['N'],type_order=source['type_ids'],canonical_assignment=final,canonical_partition_hash=digest(final),chosen_K=k['chosen_K'],occupied_K=len(sizes),sizes=sorted(sizes),sizes_in_service_order=sizes,source_features_sha256=digest(source),source_binding=source['source_binding'],descriptor_sha256=source['descriptor_sha256'],D_sha256=source['D_sha256'],type_order_sha256=digest(source['type_ids']),method_config_sha256=config_hash,K_origin=k['origin'],K_decision_sha256=digest(k),term_decisions_sha256=digest(terms),calibration_sha256=digest(calibration),vocabulary_sha256=digest(vocabulary),construction_receipt_sha256=digest(receipt),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN',completed_UTC=now())
 export=dict(version=VERSION,type_order=source['type_ids'],assignment=[dict(entity_id=t,service_id=f'S{final[i]+1:02d}') for i,t in enumerate(source['type_ids'])],services=services,chosen_K=k['chosen_K'],occupied_K=len(sizes),canonical_partition_hash=digest(final),source_binding=source['source_binding'],source_features_sha256=digest(source),export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN')
 save(directory/'CONSTRUCTION_RECEIPT.json',receipt);save(directory/'BASELINE.json',baseline);save(directory/'BASELINE_EXPORT.json',export)
 seal=dict(status='SEALED_BEFORE_EVALUATION',sealed_UTC=now(),baseline_sha256=digest(baseline),export_sha256=digest(export),construction_sha256=digest(receipt),K_decision_sha256=digest(k),term_decisions_sha256=digest(terms),calibration_sha256=digest(calibration),source_features_sha256=digest(source),canonical_partition_hash=digest(final),official_metrics_computed=False);save(directory/'FINAL_SEAL.json',seal);return baseline,seal
