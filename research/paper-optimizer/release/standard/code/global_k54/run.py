"""Colab L4 execution: current source, one K, one baseline; no report inputs."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,sys,time,subprocess
import numpy as np,scipy,sklearn
from .common import *
from .source import prepare,source_root_adapter
from .protocol import request,capacity,decide,SYSTEM,PROMPT,OPTIONS
from .construct import build

def gpu():
 value=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True).strip()
 require('NVIDIA L4' in value,'COLAB_L4_REQUIRED');require((np.__version__,scipy.__version__,sklearn.__version__)==('2.1.3','1.16.3','1.6.1'),'PINNED_NUMERICAL_ENVIRONMENT');return value
def config(path):
 c=read(path);require(c['version']==VERSION and c['structural_weight']==c['semantic_weight']==.5,'FROZEN_RECIPE')
 require(c['model']['num_predict']==128 and c['model']['num_ctx']==32768 and c['model']['seed']==1730 and c['model']['temperature']==0.0,'FROZEN_MODEL_OPTIONS')
 return c
def prepare_run(descriptor,directory,root=None):
 directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
 if (directory/'SOURCE_FEATURES.json').exists():
  require(not root,'SOURCE_ROOT_RESTART_INSPECTION_REQUIRED');return read(directory/'SOURCE_FEATURES.json'),read(directory/'MODEL_SOURCE.json'),read(directory/'SOURCE_RECEIPT.json')
 adapter=None
 if root:descriptor,adapter=source_root_adapter(root,descriptor)
 source,model,receipt=prepare(descriptor)
 if adapter:receipt['source_root_adapter']=adapter
 save(directory/'SOURCE_FEATURES.json',source);save(directory/'MODEL_SOURCE.json',model);save(directory/'SOURCE_RECEIPT.json',receipt)
 print('TASK54_SOURCE_REBUILT',directory.name,source['N'],round(receipt['source_seconds'],3),flush=True)
 return source,model,receipt
def finish_run(source,model,resources,guard,accounting,directory,cfg):
 if (directory/'FINAL_SEAL.json').exists():
  seal=read(directory/'FINAL_SEAL.json');require(digest(read(directory/'BASELINE.json'))==seal['baseline_sha256'],'SEALED_BASELINE_DRIFT');return
 decision=decide(source,model,resources,guard,accounting,directory)
 print('TASK54_K_DECIDED',directory.name,decision['chosen_K'],decision['decision_source'],flush=True)
 baseline,seal=build(source,decision,directory,digest(cfg))
 print('TASK54_BASELINE_SEALED',directory.name,baseline['occupied_K'],baseline['canonical_partition_hash'],flush=True)
def execute(a):
 started=time.perf_counter();out=Path(a.out);out.mkdir(parents=True,exist_ok=True);cfg=config(a.config);hardware=gpu()
 os.environ['STEERDEC_PROVIDER_DATA']=str(Path(a.provider_data).resolve())
 if a.harness:
  harness=read(a.harness);runs=harness['runs'];require(len(runs)==12 and [r['pass'] for r in runs]==['primary']*10+['fresh_repeat']*2,'DECLARED_RUN_ORDER')
 else:
  require(a.descriptor or a.source_root,'SOURCE_INPUT_REQUIRED');runs=[dict(run_id='current_monolith',descriptor=a.descriptor,pass_name='primary')]
 prepared={}
 for row in runs[:10] if a.harness else runs:
  descriptor=Path(row['descriptor']) if row.get('descriptor') else None
  if row.get('descriptor_sha256'):require(sha(descriptor.read_bytes())==row['descriptor_sha256'],'SOURCE_DESCRIPTOR_IDENTITY')
  prepared[row['run_id']]=prepare_run(descriptor,out/row['run_id'],a.source_root)
 code=Path(__file__).parent
 freeze=dict(version=VERSION,created_UTC=now(),config=cfg,config_sha256=digest(cfg),system=SYSTEM,prompt=PROMPT,options=OPTIONS,renderer='Task40B readable wire plus lossless omission-count factoring for every run',
  new_code_sha256={p.name:sha(p.read_bytes()) for p in sorted(code.glob('*.py'))},gpu=hardware,python=sys.version,numpy=np.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__,numerical_threads=1,
  primary_sources={k:dict(source_features_sha256=digest(s),model_source_sha256=digest(m),source_binding=s['source_binding']) for k,(s,m,r) in prepared.items()},
  runs=[dict(run_id=r['run_id'],pass_name=r.get('pass',r.get('pass_name'))) for r in runs],historical_results_in_builder_closure=False,metrics_before_all_sealed=False)
 if (out/'METHOD_FREEZE.json').exists():
  old=read(out/'METHOD_FREEZE.json');require(all(old[k]==freeze[k] for k in freeze if k!='created_UTC'),'METHOD_FREEZE_DRIFT');freeze=old
 else:save(out/'METHOD_FREEZE.json',freeze)
 from .provider import provider
 resources=None
 try:
  tick=time.perf_counter();resources,guard,accounting,identity=provider(Path(a.cache),out/'provider')
  setup=dict(identity=identity,tokenizer=accounting.identity,runtime=resources.runtime,seconds=time.perf_counter()-tick,load_only_not_evidence=True)
  attempts=read(out/'MODEL_LOAD_ATTEMPTS.json') if (out/'MODEL_LOAD_ATTEMPTS.json').exists() else []
  attempts.append(dict(completed_UTC=now(),seconds=setup['seconds'],runtime_invocation=resources.runtime['invocation']))
  save(out/'MODEL_LOAD_ATTEMPTS.json',attempts);setup['all_load_attempts']=attempts
  save(out/'MODEL_IDENTITY.json',setup)
  capacities={}
  for key,(source,model,receipt) in prepared.items():
   profile,payload,domain=request(source,model);cap=capacity(payload,accounting)
   capacities[key]=dict(**cap,domain=domain,profile_sha256=digest(profile),request_sha256=digest(payload))
  exact(out/'PREFLIGHT_CAPACITY.json',capacities);print('TASK54_ALL_PRIMARY_REQUESTS_FIT',[(k,v['input_tokens']) for k,v in capacities.items()],flush=True)
  for idx,row in enumerate(runs):
   directory=out/row['run_id']
   if idx>=10:
    require(all((out/r['run_id']/'FINAL_SEAL.json').exists() for r in runs[:10]),'PRIMARIES_SEALED_BEFORE_REPEAT')
    # This new namespace reconstructs features and independently invokes both constructor and repair.
    source,model,receipt=prepare_run(row['descriptor'],directory)
   else:source,model,receipt=prepared[row['run_id']]
   finish_run(source,model,resources,guard,accounting,directory,cfg)
  seals={r['run_id']:read(out/r['run_id']/'FINAL_SEAL.json') for r in runs}
  require(all(s['status']=='SEALED_BEFORE_EVALUATION' for s in seals.values()),'ALL_OUTPUTS_SEALED')
  save(out/'ALL_OUTPUTS_SEALED.json',dict(status='COMPLETE',completed_UTC=now(),seals=seals,run_count=len(runs),actual_K_calls=sum((out/r['run_id']/'K_RESPONSE.json').exists() for r in runs),actual_constructor_executions=sum((out/r['run_id']/'CONSTRUCTION_INTENT.json').exists() for r in runs),actual_repairs=len(seals),official_evaluations=0,historical_results_read=False,total_scientific_seconds=time.perf_counter()-started))
  print('TASK54_ALL_OUTPUTS_SEALED',len(seals),flush=True)
 finally:
  if resources is not None:resources.close()

def main():
 ap=argparse.ArgumentParser();g=ap.add_mutually_exclusive_group();g.add_argument('--harness',type=Path);g.add_argument('--source-root',type=Path)
 ap.add_argument('--descriptor',type=Path)
 for n in ('config','out','provider-data','cache'):ap.add_argument('--'+n,type=Path,required=True)
 execute(ap.parse_args())
if __name__=='__main__':main()
