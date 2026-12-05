"""Dedicated fixed-input development harness. No model or old-run imports."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,time,sys,traceback
import numpy as np,scipy,sklearn
from .common import *
from .construct import construct

def run(root,durable):
    root=Path(root);durable=Path(durable);tick=time.perf_counter();started=now();cfg=read(root/'metadata/METHOD_CONFIG.json');inputs=read(durable/'INPUT_BINDINGS.json');out=durable/'outputs'
    require(not out.exists(),'NEW_CONSTRUCTION_NAMESPACE');out.mkdir()
    require(cfg['version']==VERSION and cfg['mode']==MODE and cfg['constructor']['capacity']=='N//2','CONFIG_CONTRACT')
    require([np.__version__,scipy.__version__,sklearn.__version__]==['2.1.3','1.16.3','1.6.1'],'PINNED_NUMERIC_STACK')
    integrity=read(root/'metadata/CODE_IDENTITIES.json')
    for name,item in integrity.items():require(sha((root/'code'/name).read_bytes())==item['sha256'],'FROZEN_CODE:'+name)
    for subject,binding in inputs['inputs'].items():
        for name,item in binding['objects'].items():require(sha((durable/'inputs'/subject/item['file']).read_bytes())==item['file_sha256'],'FROZEN_INPUT_OBJECT')
        for name,item in binding['arrays'].items():require(sha((durable/'inputs'/subject/item['file']).read_bytes())==item['container_sha256'],'FROZEN_ARRAY_CONTAINER')
    freeze=dict(mode=MODE,version=VERSION,campaign_id=CAMPAIGN,created_UTC=now(),config=cfg,config_sha256=digest(cfg),code=integrity,input_bindings_sha256=digest(inputs),intended_order=cfg['scope']['order'],versions=dict(numpy=np.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__),thread_environment={n:os.environ[n] for n in cfg['runtime']['thread_environment_before_import']},historical_partitions_or_scores_in_builder=False,old_constructor_invoked=False,provider_loads=0,new_model_calls=0)
    save(durable/'METHOD_FREEZE.json',freeze);seals={};terminal=dict(inputs['blocked']);costs={}
    for subject in cfg['scope']['order']:
        if subject not in inputs['inputs']:continue
        b=inputs['inputs'][subject];directory=out/subject;directory.mkdir();input_dir=durable/'inputs'/subject
        save(directory/'CONSTRUCTION_INTENT.json',dict(started_UTC=now(),input_binding_sha256=digest(b),config_sha256=digest(cfg)))
        st=time.perf_counter()
        try:
            a=np.load(input_dir/'A.npy',allow_pickle=False);l0=np.load(input_dir/'L0.npy',allow_pickle=False);packages=read(input_dir/'PACKAGES.json');kd=read(input_dir/'K_DECISION.json');a.setflags(write=False);l0.setflags(write=False)
            require(sha(a.tobytes())==b['hashes']['A_sha256'] and sha(l0.tobytes())==b['hashes']['L0_sha256'] and digest(kd)==b['hashes']['K_decision_sha256'],'ACTUAL_USED_INPUTS')
            final,trace=construct(a,kd['chosen_K'],l0,packages);seconds=time.perf_counter()-st
            receipt=dict(version=VERSION,mode=MODE,input_binding_sha256=digest(b),config_sha256=digest(cfg),code_sha256=digest(integrity),constructor_executions=1,final_baselines=1,alternative_candidates=0,official_metric_evaluations=0,K_current_origin=K_ORIGIN,original_K_origin=kd['origin'],original_K_decision_sha256=digest(kd),construction=trace,seconds=seconds,completed_UTC=now())
            export=dict(version=VERSION,mode=MODE,family_status='EXPERIMENTAL',export_status='BASELINE_EXPORT_ONLY',consumer_validation_status='NOT_RUN',N=b['N'],chosen_K=kd['chosen_K'],occupied_K=len(set(final)),cap=b['N']//2,K_current_origin=K_ORIGIN,type_order=b['type_order'],assignment=[dict(entity_id=t,service_id=f'S{final[i]+1:02d}') for i,t in enumerate(b['type_order'])],services=[dict(id=f'S{g+1:02d}',name=f'Service {g+1:02d}',TYPE_count=final.count(g)) for g in range(kd['chosen_K'])],canonical_partition_hash=digest(final),input_binding_sha256=digest(b),construction_receipt_sha256=digest(receipt),config_sha256=digest(cfg),code_sha256=digest(integrity))
            save(directory/'CONSTRUCTION_RECEIPT.json',receipt);save(directory/'BASELINE_EXPORT.json',export)
            seal=dict(status='SEALED_BEFORE_EVALUATION',sealed_UTC=now(),N=b['N'],K=kd['chosen_K'],cap=b['N']//2,export_sha256=digest(export),construction_receipt_sha256=digest(receipt),canonical_partition_hash=digest(final),input_binding_sha256=digest(b),config_sha256=digest(cfg),code_sha256=digest(integrity),official_metrics_computed=False)
            save(directory/'FINAL_SEAL.json',seal);seals[subject]=seal;terminal[subject]=dict(status='SEALED',seal_sha256=digest(seal));costs[subject]=seconds
            print('TASK62_BASELINE_SEALED',subject,kd['chosen_K'],trace['phase_counts'],trace['nonpositive_Q_mod_continuation_merges'],flush=True)
        except Exception as exc:
            terminal[subject]=dict(status='BLOCKED_IMPLEMENTATION',cause=str(exc),traceback=traceback.format_exc());save(directory/'FAILURE.json',terminal[subject]);print('TASK62_IMPLEMENTATION_FAILURE',subject,str(exc),flush=True)
    require(set(terminal)==set(cfg['scope']['order']),'ALL_INTENDED_TERMINAL_STATES')
    require(not any(n.startswith(('global_k60.run','global_k61.run','b6_q25_rc1','ollama')) for n in sys.modules),'NO_PROVIDER_OR_OLD_RUN_IMPORT')
    barrier=dict(status='COMPLETE' if len(seals)==len(cfg['scope']['order']) else 'PARTIAL',mode=MODE,started_UTC=started,completed_UTC=now(),intended_count=len(cfg['scope']['order']),sealed_count=len(seals),seals=seals,terminal_statuses=terminal,freeze_sha256=digest(freeze),input_bindings_sha256=digest(inputs),construction_seconds=costs,total_seconds=time.perf_counter()-tick,model_calls=0,provider_loads=0,repeats=0,official_evaluations=0)
    save(durable/'ALL_OUTPUTS_SEALED.json',barrier);print('TASK62_ALL_TERMINAL_STATES_SEALED',barrier['status'],len(seals),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True,type=Path);p.add_argument('--durable',required=True,type=Path);a=p.parse_args();run(a.root,a.durable)
