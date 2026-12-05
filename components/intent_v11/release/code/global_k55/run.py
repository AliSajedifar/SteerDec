"""Colab-only source reconstruction and twelve sealed one-plan baselines."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,time,sys,subprocess
import numpy as np,scipy,sklearn
from global_k54.source import prepare,source_root_adapter
from global_k54.provider import provider
from global_k54.protocol import bounds
from .common import *
from .projection import project
from .protocol import payload,capacity,dispatch,catalog_result,owners_result,page_plan
from .construct import build

def prepare_run(descriptor,directory,source_root=None):
 directory.mkdir(parents=True,exist_ok=True)
 if (directory/'SOURCE_RECEIPT.json').exists():
  source=read(directory/'SOURCE_FEATURES.json');model=read(directory/'SOURCE_PROJECTION.json');receipt=read(directory/'SOURCE_RECEIPT.json')
  require(digest(source)==receipt['source_features_sha256'] and digest(model)==receipt['projection_sha256'],'PERSISTED_SOURCE_IDENTITY');return source,model,receipt
 adapter=None
 if source_root:descriptor,adapter=source_root_adapter(source_root,descriptor)
 source,model,receipt=prepare(descriptor);view=project(source,model)
 receipt.update(projection_sha256=digest(view),projection_policy='Declared path/module-free source view; selected method/field/annotation values unchanged',source_root_adapter=adapter)
 save(directory/'SOURCE_FEATURES.json',source);save(directory/'SOURCE_PROJECTION.json',view);save(directory/'SOURCE_RECEIPT.json',receipt)
 print('TASK55_SOURCE_REBUILT',directory.name,source['N'],flush=True);return source,view,receipt

def execute_one(source,profile,resources,guard,accounting,directory,config):
 if (directory/'FINAL_SEAL.json').exists():
  require(digest(read(directory/'BASELINE.json'))==read(directory/'FINAL_SEAL.json')['baseline_sha256'],'SEALED_BASELINE_DRIFT');return
 req=payload(profile,'catalog');cap=capacity(req,accounting);returned=dispatch(req,cap,directory/'catalog',resources,guard,digest(source))
 decision=catalog_result(returned['response'],bounds(source['N']),[r[0] for r in profile['inventory']['types']])
 decision.update(source_features_sha256=digest(source),request_sha256=digest(req),raw_response_sha256=digest(returned['response']))
 if (directory/'CATALOG_DECISION.json').exists():
  old=read(directory/'CATALOG_DECISION.json');require(all(old[k]==v for k,v in decision.items()),'CATALOG_DRIFT');decision=old
 else:decision['sealed_UTC']=now();save(directory/'CATALOG_DECISION.json',decision)
 print('TASK55_CATALOG',directory.name,decision['chosen_K'],decision['origin'],flush=True)
 results=[]
 if decision['valid']:
  plan=page_plan(source,profile,decision['services'],accounting)
  if (directory/'PAGE_PLAN.json').exists():
   old=read(directory/'PAGE_PLAN.json');require(all(old[k]==v for k,v in plan.items() if k!='created_UTC'),'PAGE_PLAN_DRIFT');plan=old
  else:save(directory/'PAGE_PLAN.json',plan)
  print('TASK55_PAGE_PLAN_FITS',directory.name,len(plan['pages']),len(plan['capacity_splits']),flush=True)
  for i,p in enumerate(plan['pages']):
   call_dir=directory/'ownership'/f'page_{i+1:03d}';r=dispatch(p['request'],p['capacity'],call_dir,resources,guard,digest(source));v=owners_result(r['response'],len(p['targets']),decision['chosen_K'])
   result=dict(page=i+1,targets=p['targets'],request_sha256=p['request_sha256'],validation=v,response_sha256=digest(r['response']));exact(call_dir/'VALIDATION.json',result);results.append(result)
   print('TASK55_PAGE_COMPLETE',directory.name,i+1,'valid',v['valid_slots'],'of',len(p['targets']),flush=True)
 save(directory/'OWNERSHIP_RESULTS.json',results)
 baseline,seal=build(source,decision,results,directory,digest(config));print('TASK55_BASELINE_SEALED',directory.name,baseline['chosen_K'],baseline['canonical_partition_hash'],flush=True)

def execute(a):
 tick=time.perf_counter();out=Path(a.out);out.mkdir(parents=True,exist_ok=True);cfg=read(a.config)
 require(cfg['version']==VERSION,'FROZEN_VERSION');m=cfg['model'];require(m['num_ctx']==32768 and m['catalog_num_predict']==3072 and m['ownership_num_predict']==512 and m['seed']==1730 and m['temperature']==0,'FROZEN_OPTIONS')
 hardware=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True).strip();require('NVIDIA L4' in hardware,'L4_REQUIRED')
 require((np.__version__,scipy.__version__,sklearn.__version__)==('2.1.3','1.16.3','1.6.1'),'PINNED_NUMERICAL_ENVIRONMENT');os.environ['STEERDEC_PROVIDER_DATA']=str(a.provider_data.resolve())
 if a.harness:
  runs=read(a.harness)['runs'];require(len(runs)==12 and [r['pass'] for r in runs]==['primary']*10+['fresh_repeat']*2,'RUN_ORDER')
 else:runs=[dict(run_id='current_monolith',descriptor=str(a.descriptor),**{'pass':'primary'})]
 prepared={}
 for row in runs[:10]:
  descriptor=Path(row['descriptor'])
  if row.get('descriptor_sha256'):require(sha(descriptor.read_bytes())==row['descriptor_sha256'],'DESCRIPTOR_HASH')
  prepared[row['run_id']]=prepare_run(descriptor,out/row['run_id'],a.source_root)
 freeze=dict(version=VERSION,created_UTC=now(),config=cfg,config_sha256=digest(cfg),code_sha256={str(p.relative_to(Path(__file__).parent.parent)):sha(p.read_bytes()) for folder in ('global_k54','global_k55') for p in sorted((Path(__file__).parent.parent/folder).glob('*.py'))},gpu=hardware,python=sys.version,numerical_versions=[np.__version__,scipy.__version__,sklearn.__version__],primary_sources={k:dict(source_features_sha256=digest(s),projection_sha256=digest(p),source_binding=s['source_binding']) for k,(s,p,r) in prepared.items()},runs=[dict(run_id=r['run_id'],pass_name=r['pass']) for r in runs],historical_results_in_builder=False,official_metrics_before_all_sealed=False)
 if (out/'METHOD_FREEZE.json').exists():
  old=read(out/'METHOD_FREEZE.json');require(all(old[k]==v for k,v in freeze.items() if k!='created_UTC'),'FROZEN_CODE_DRIFT');freeze=old
 else:save(out/'METHOD_FREEZE.json',freeze)
 resources=None
 try:
  start=time.perf_counter();resources,guard,accounting,identity=provider(a.cache,out/'provider')
  save(out/'MODEL_IDENTITY.json',dict(identity=identity,tokenizer=accounting.identity,runtime=resources.runtime,load_seconds=time.perf_counter()-start))
  caps={}
  for key,(s,p,r) in prepared.items():
   request=payload(p,'catalog');cap=capacity(request,accounting);caps[key]=dict(**cap,request_sha256=digest(request),source_projection_sha256=digest(p))
  exact(out/'PREFLIGHT_CAPACITY.json',caps)
  failures={k:v for k,v in caps.items() if not v['fits']}
  require(not failures,'PRIMARY_CATALOG_CAPACITY_BLOCKER:'+__import__('json').dumps(failures))
  print('TASK55_ALL_PRIMARY_CATALOGS_FIT',[(k,c['input_tokens']) for k,c in caps.items()],flush=True)
  for i,row in enumerate(runs):
   if i>=10:
    require(all((out/r['run_id']/'FINAL_SEAL.json').exists() for r in runs[:10]),'PRIMARIES_SEALED_FIRST')
    s,p,r=prepare_run(Path(row['descriptor']),out/row['run_id'])
   else:s,p,r=prepared[row['run_id']]
   execute_one(s,p,resources,guard,accounting,out/row['run_id'],cfg)
  seals={r['run_id']:read(out/r['run_id']/'FINAL_SEAL.json') for r in runs}
  save(out/'ALL_OUTPUTS_SEALED.json',dict(status='COMPLETE',completed_UTC=now(),seals=seals,run_count=len(runs),actual_catalog_calls=len(list(out.glob('*/catalog/RESPONSE.json'))),actual_ownership_calls=len(list(out.glob('*/ownership/*/RESPONSE.json'))),final_baselines=len(seals),official_evaluations=0,historical_results_read=False,total_scientific_seconds=time.perf_counter()-tick))
  print('TASK55_ALL_OUTPUTS_SEALED',len(seals),flush=True)
 finally:
  if resources is not None:resources.close()

def main():
 p=argparse.ArgumentParser();p.add_argument('--harness',type=Path);p.add_argument('--descriptor',type=Path);p.add_argument('--source-root',type=Path)
 for n in ('config','out','provider-data','cache'):p.add_argument('--'+n,type=Path,required=True)
 execute(p.parse_args())
if __name__=='__main__':main()
