"""Colab L4 only: four primaries, then one independently fresh DayTrader repeat."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,time,sys,subprocess,traceback
import numpy as np,scipy,sklearn
from global_k54.source import prepare,source_root_adapter
from global_k54.provider import provider
from global_k54.protocol import bounds
from .common import *
from .projection import project
from .protocol import payload,capacity,dispatch,k_result,catalog_result,owners_result,page_plan
from .construct import build

def prepare_run(descriptor,directory,source_root=None):
 directory.mkdir(parents=True,exist_ok=True)
 if (directory/'SOURCE_RECEIPT.json').exists():
  source=read(directory/'SOURCE_FEATURES.json');profile=read(directory/'SOURCE_PROJECTION.json');receipt=read(directory/'SOURCE_RECEIPT.json')
  require(digest(source)==receipt['source_features_sha256'] and digest(profile)==receipt['projection_sha256'],'PERSISTED_SOURCE_BINDING');return source,profile,receipt
 adapter=None
 if source_root:descriptor,adapter=source_root_adapter(source_root,descriptor)
 source,model,receipt=prepare(descriptor);profile=project(source,model)
 receipt.update(projection_sha256=digest(profile),source_root_adapter=adapter,projection_policy='Exact unchanged Task55 bounded source projection, rebuilt from the current unassigned descriptor')
 save(directory/'SOURCE_FEATURES.json',source);save(directory/'SOURCE_PROJECTION.json',profile);save(directory/'SOURCE_RECEIPT.json',receipt)
 print('TASK56_SOURCE_REBUILT',directory.name,source['N'],flush=True);return source,profile,receipt

def persist_decision(path,result):
 if path.exists():
  old=read(path);require(all(old[k]==v for k,v in result.items()),'IMMUTABLE_DECISION_DRIFT');return old
 result['sealed_UTC']=now();save(path,result);return result

def execute_one(source,profile,resources,guard,accounting,directory,config):
 if (directory/'FINAL_SEAL.json').exists():
  require(digest(read(directory/'BASELINE.json'))==read(directory/'FINAL_SEAL.json')['baseline_sha256'],'SEALED_BASELINE_DRIFT');return
 start=time.perf_counter();start_utc=now();source_hash=digest(source);handles=[r[0] for r in profile['inventory']['types']]
 req=payload(profile,'K');cap=capacity(req,accounting,'K');returned=dispatch(req,cap,directory/'K',resources,guard,source_hash)
 k=k_result(returned['response'],bounds(source['N']));k.update(source_features_sha256=source_hash,request_sha256=digest(req),raw_response_sha256=digest(returned['response']))
 k=persist_decision(directory/'K_DECISION.json',k);print('TASK56_K',directory.name,k['chosen_K'],k['origin'],flush=True)
 req=payload(profile,'catalog',k['chosen_K']);cap=capacity(req,accounting,'catalog');returned=dispatch(req,cap,directory/'catalog',resources,guard,source_hash)
 catalog=catalog_result(returned['response'],k['chosen_K'],handles);catalog.update(K_decision_sha256=digest(k),source_features_sha256=source_hash,request_sha256=digest(req),raw_response_sha256=digest(returned['response']))
 catalog=persist_decision(directory/'CATALOG_DECISION.json',catalog);print('TASK56_CATALOG',directory.name,catalog['chosen_K'],catalog['origin'],flush=True)
 results=[]
 if catalog['valid']:
  plan=page_plan(source,profile,catalog['services'],accounting)
  if (directory/'PAGE_PLAN.json').exists():
   old=read(directory/'PAGE_PLAN.json');require(all(old[k]==v for k,v in plan.items() if k!='created_UTC'),'PAGE_PLAN_DRIFT');plan=old
  else:save(directory/'PAGE_PLAN.json',plan)
  print('TASK56_PAGE_PLAN_FITS',directory.name,len(plan['pages']),'splits',len(plan['capacity_splits']),'input_tokens',sum(p['capacity']['input_tokens'] for p in plan['pages']),flush=True)
  service_ids=[f'S{i+1:02d}' for i in range(k['chosen_K'])]
  for i,page in enumerate(plan['pages']):
   call_dir=directory/'ownership'/f'page_{i+1:03d}';ret=dispatch(page['request'],page['capacity'],call_dir,resources,guard,source_hash);validation=owners_result(ret['response'],page['targets'],service_ids)
   result=dict(page=i+1,targets=page['targets'],request_sha256=page['request_sha256'],response_sha256=digest(ret['response']),validation=validation);exact(call_dir/'VALIDATION.json',result);results.append(result)
   print('TASK56_PAGE_COMPLETE',directory.name,i+1,'valid',validation['valid_slots'],'of',len(page['targets']),'basis_issues',len(validation['basis_issues']),flush=True)
 save(directory/'OWNERSHIP_RESULTS.json',results);baseline,seal=build(source,k,catalog,results,directory,digest(config))
 save(directory/'RUN_TIMING.json',dict(K_to_seal_seconds=time.perf_counter()-start,started_UTC=start_utc,sealed_UTC=seal['sealed_UTC'],source_preparation_separate=True))
 print('TASK56_BASELINE_SEALED',directory.name,baseline['chosen_K'],baseline['canonical_partition_hash'],flush=True)

def execute(a):
 tick=time.perf_counter();started_utc=now();out=Path(a.out);out.mkdir(parents=True,exist_ok=True);cfg=read(a.config)
 require(cfg['version']==VERSION,'FROZEN_CONFIG_VERSION');m=cfg['model']
 require((m['num_ctx'],m['K_num_predict'],m['catalog_num_predict'],m['ownership_num_predict'],m['ownership_max_framed_input_tokens'],m['seed'],m['temperature'])==(32768,128,3072,2048,8192,1730,0),'FROZEN_MODEL_OPTIONS')
 hardware=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True).strip();require('NVIDIA L4' in hardware,'L4_REQUIRED')
 require((np.__version__,scipy.__version__,sklearn.__version__)==('2.1.3','1.16.3','1.6.1'),'PINNED_NUMERICAL_VERSIONS');os.environ['STEERDEC_PROVIDER_DATA']=str(a.provider_data.resolve())
 if a.harness:
  runs=read(a.harness)['runs'];require(len(runs)==5 and [r['pass'] for r in runs]==['primary']*4+['fresh_repeat'],'FIVE_RUN_ORDER')
 else:runs=[dict(run_id='current_monolith',descriptor=str(a.descriptor),**{'pass':'primary'})]
 primary=[r for r in runs if r['pass']=='primary'];prepared={}
 for row in primary:
  descriptor=Path(row['descriptor'])
  if row.get('descriptor_sha256'):require(sha(descriptor.read_bytes())==row['descriptor_sha256'],'DESCRIPTOR_HASH')
  prepared[row['run_id']]=prepare_run(descriptor,out/row['run_id'],a.source_root)
 code_root=Path(__file__).parent.parent
 freeze=dict(version=VERSION,created_UTC=now(),config=cfg,config_sha256=digest(cfg),code_sha256={str(p.relative_to(code_root)):sha(p.read_bytes()) for folder in ('global_k54','global_k55','global_k56') for p in sorted((code_root/folder).glob('*.py'))},gpu=hardware,python=sys.version,numerical_versions=[np.__version__,scipy.__version__,sklearn.__version__],primary_sources={key:dict(source_features_sha256=digest(s),projection_sha256=digest(p),source_binding=s['source_binding']) for key,(s,p,r) in prepared.items()},runs=[dict(run_id=r['run_id'],pass_name=r['pass']) for r in runs],historical_results_in_builder=False,official_metrics_before_all_sealed=False)
 if (out/'METHOD_FREEZE.json').exists():
  old=read(out/'METHOD_FREEZE.json');require(all(old[k]==v for k,v in freeze.items() if k!='created_UTC'),'FROZEN_CODE_DRIFT');freeze=old
 else:save(out/'METHOD_FREEZE.json',freeze)
 resources=None;blockers={}
 try:
  start=time.perf_counter();resources,guard,accounting,identity=provider(a.cache,out/'provider');save(out/'MODEL_IDENTITY.json',dict(identity=identity,tokenizer=accounting.identity,runtime=resources.runtime,load_seconds=time.perf_counter()-start))
  caps={}
  for key,(source,profile,receipt) in prepared.items():
   caps[key]=dict(K=capacity(payload(profile,'K'),accounting,'K'),catalog_by_K={str(k):capacity(payload(profile,'catalog',k),accounting,'catalog') for k in bounds(source['N'])['allowed_K']})
   if not caps[key]['K']['fits'] or not all(c['fits'] for c in caps[key]['catalog_by_K'].values()):blockers[key]='GLOBAL_PROFILE_CAPACITY'
  exact(out/'PREFLIGHT_CAPACITY.json',caps);print('TASK56_ALL_GLOBAL_PREFLIGHT',[(key,c['K']['input_tokens'],max(v['input_tokens'] for v in c['catalog_by_K'].values())) for key,c in caps.items()],flush=True)
  for row in runs:
   key=row['run_id']
   if key in blockers:continue
   if row['pass']=='fresh_repeat':
    require(all((out/r['run_id']/'FINAL_SEAL.json').exists() or r['run_id'] in blockers for r in primary),'PRIMARIES_FINISHED_FIRST');s,p,r=prepare_run(Path(row['descriptor']),out/key)
   else:s,p,r=prepared[key]
   try:execute_one(s,p,resources,guard,accounting,out/key,cfg)
   except ValueError as exc:
    if not any(code in str(exc) for code in ('OWNERSHIP_SINGLE_TYPE_CAPACITY_BLOCKER','CAPACITY_BLOCKED_NO_DISPATCH')):raise
    blockers[key]=str(exc);save(out/key/'CAPACITY_BLOCKER.json',dict(error=str(exc),no_scientific_retry=True));print('TASK56_CAPACITY_BLOCKER',key,str(exc),flush=True)
  if blockers:save(out/'INCOMPLETE_CAPACITY_REPORT.json',dict(blockers=blockers,completed=[r['run_id'] for r in runs if (out/r['run_id']/'FINAL_SEAL.json').exists()]));raise ValueError('UNSUPPORTED_CAPACITY; all unaffected runs completed, no official evaluation')
  seals={r['run_id']:read(out/r['run_id']/'FINAL_SEAL.json') for r in runs}
  save(out/'ALL_OUTPUTS_SEALED.json',dict(status='COMPLETE',started_UTC=started_utc,completed_UTC=now(),seals=seals,run_count=len(runs),actual_K_calls=len(list(out.glob('*/K/RESPONSE.json'))),actual_catalog_calls=len(list(out.glob('*/catalog/RESPONSE.json'))),actual_ownership_calls=len(list(out.glob('*/ownership/*/RESPONSE.json'))),final_baselines=len(seals),official_evaluations=0,historical_results_read=False,total_scientific_seconds=time.perf_counter()-tick))
  print('TASK56_ALL_OUTPUTS_SEALED',len(seals),flush=True)
 finally:
  if resources is not None:resources.close()

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--harness',type=Path);parser.add_argument('--descriptor',type=Path);parser.add_argument('--source-root',type=Path)
 for name in ('config','out','provider-data','cache'):parser.add_argument('--'+name,type=Path,required=True)
 execute(parser.parse_args())
if __name__=='__main__':main()
