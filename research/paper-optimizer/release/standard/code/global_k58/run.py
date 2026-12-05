"""Colab L4 source-only five-run campaign; official evaluation is a separate process."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,time,sys,subprocess
import numpy as np,scipy,sklearn
from global_k54.source import prepare,source_root_adapter
from global_k54.provider import provider
from global_k54.protocol import bounds
from global_k56.projection import project
from .common import *
from global_k57.identifiers import inventory,prepare_capsules
from global_k57.features import calibrate,combine
from .profile import make_profile
from .protocol import k_payload,capacity,dispatch,k_result,terms_result,page_plan
from .construct import build

def prepare_run(descriptor,directory,source_root=None):
 directory.mkdir(parents=True,exist_ok=True)
 names=('SOURCE_FEATURES','SOURCE_PROJECTION','IDENTIFIER_POOL','VOCABULARY','CAPSULES','SOURCE_CALIBRATION')
 if (directory/'SOURCE_RECEIPT.json').exists():
  receipt=read(directory/'SOURCE_RECEIPT.json');items=[read(directory/(n+'.json')) for n in names]
  require(all(digest(x)==receipt['objects'][n] for n,x in zip(names,items)),'PERSISTED_SOURCE_BINDING');return items
 adapter=None
 if source_root:descriptor,adapter=source_root_adapter(source_root,descriptor)
 source_tick=time.perf_counter();source,model,receipt=prepare(descriptor);profile=project(source,model);pool,timing=inventory(descriptor,source,profile)
 vocabulary,capsules=prepare_capsules(source,pool,read(Path(__file__).parent.parent/'global_k57/stop_tokens.json')['tokens']);_,_,calibration=calibrate(source,vocabulary)
 items=[source,profile,pool,vocabulary,capsules,calibration]
 for n,x in zip(names,items):save(directory/(n+'.json'),x)
 receipt.update(objects={n:digest(x) for n,x in zip(names,items)},source_root_adapter=adapter,identifier_extraction=timing,total_source_preparation_seconds=time.perf_counter()-source_tick,projection_policy='Exact unchanged Task56 K projection, independently rebuilt')
 save(directory/'SOURCE_RECEIPT.json',receipt)
 print('TASK58_SOURCE_REBUILT',directory.name,source['N'],len(vocabulary['vocabulary']),json.dumps(pool['local_relation_audit']),flush=True);return items

def persisted(path,result):
 if path.exists():
  old=read(path);require(all(old[k]==v for k,v in result.items()),'IMMUTABLE_DECISION_DRIFT');return old
 result['sealed_UTC']=now();save(path,result);return result

def prepare_plan(items,accounting,directory):
 source,profile,pool,vocabulary,capsules,calibration=items
 plan=page_plan(capsules,accounting)
 if (directory/'PAGE_PLAN.json').exists():
  old=read(directory/'PAGE_PLAN.json');require(all(old[k]==v for k,v in plan.items() if k!='created_UTC'),'PAGE_PLAN_DRIFT');plan=old
 else:save(directory/'PAGE_PLAN.json',plan)
 return dict(K_preflight='AFTER_FRESH_CONCERNS_AND_A',concern_pages=len(plan['pages']),splits=len(plan['capacity_splits']),concern_input_tokens=sum(p['capacity']['input_tokens'] for p in plan['pages']),maximum_concern_input=max([p['capacity']['input_tokens'] for p in plan['pages']] or [0]))

def execute_one(items,resources,guard,accounting,directory,config):
 if (directory/'FINAL_SEAL.json').exists():
  require(digest(read(directory/'BASELINE.json'))==read(directory/'FINAL_SEAL.json')['baseline_sha256'],'SEALED_BASELINE_DRIFT');return
 source,profile,pool,vocabulary,capsules,calibration=items;start=time.perf_counter();start_utc=now();source_hash=digest(source)
 plan=read(directory/'PAGE_PLAN.json');blocks={b['TYPE']:b for b in capsules['blocks']};terms={h:dict(terms=[],status='NO_SOURCE_TERMS',reason='NO_ALLOWED_SOURCE_TERMS',discarded_elements=[],duplicates_removed=[],truncated_valid_set=False) for h in plan['NO_SOURCE_TERMS']};results=[]
 for i,page in enumerate(plan['pages']):
  call_dir=directory/'concern'/f'page_{i+1:03d}';ret=dispatch(page['request'],page['capacity'],call_dir,resources,guard,source_hash);validation=terms_result(ret['response'],[blocks[h] for h in page['targets']]);terms.update(validation['by_TYPE'])
  result=dict(page=i+1,targets=page['targets'],request_sha256=page['request_sha256'],response_sha256=digest(ret['response']),validation=validation);exact(call_dir/'VALIDATION.json',result);results.append(result)
  print('TASK58_CONCERN_COMPLETE',directory.name,i+1,len(page['targets']),flush=True)
 require(set(terms)==set(vocabulary['TYPE_order']),'EVERY_TYPE_EXACTLY_ONCE');exact(directory/'TERM_DECISIONS.json',terms);exact(directory/'CONCERN_RESULTS.json',results)
 concern_seconds=time.perf_counter()-start
 if (directory/'PREPARED_A.json').exists():
  prepared=read(directory/'PREPARED_A.json');a=np.load(directory/'PREPARED_A.npy',allow_pickle=False);features=prepared['features'];feature_seconds=prepared['seconds'];require(sha(a.tobytes())==features['A']['sha256'],'RECOVERED_A_BINDING')
 else:
  tick=time.perf_counter();cpu=time.process_time();a,x,features=combine(source,vocabulary,{h:t['terms'] for h,t in terms.items()},calibration);feature_seconds=time.perf_counter()-tick
  np.save(directory/'PREPARED_A.npy',a,allow_pickle=False)
  prepared=dict(created_UTC=now(),features=features,canonical_source_order_sha256=digest(source['type_ids']),term_decisions_sha256=digest(terms),source_features_sha256=source_hash,seconds=feature_seconds,cpu_seconds=time.process_time()-cpu,K_independent=True,combine_calls=1)
  save(directory/'PREPARED_A.json',prepared)
 if (directory/'K_PROFILE.json').exists():
  kp=read(directory/'K_PROFILE.json');profile_receipt=read(directory/'K_PROFILE_RECEIPT.json');require(digest(kp)==profile_receipt['profile_sha256'] and profile_receipt['A_sha256']==sha(a.tobytes()),'PERSISTED_PROFILE_BINDING')
 else:
  kp,profile_receipt=make_profile(source,pool,capsules,terms,a,features);save(directory/'K_PROFILE.json',kp);save(directory/'K_PROFILE_RECEIPT.json',profile_receipt)
 req=k_payload(kp);cap=capacity(req,accounting,'K');require(cap['fits'],'CAPACITY_BLOCKED_NO_DISPATCH');exact(directory/'K_CAPACITY.json',cap)
 returned=dispatch(req,cap,directory/'K',resources,guard,source_hash)
 k=k_result(returned['response'],bounds(source['N']));k.update(source_features_sha256=source_hash,request_sha256=digest(req),raw_response_sha256=digest(returned['response']),prepared_A_sha256=digest(prepared),K_profile_sha256=digest(kp));k=persisted(directory/'K_DECISION.json',k)
 print('TASK58_K',directory.name,k['chosen_K'],k['origin'],'input_tokens',cap['input_tokens'],flush=True)
 baseline,seal=build(source,vocabulary,calibration,terms,k,directory,digest(config),a,features,feature_seconds)
 save(directory/'RUN_TIMING.json',dict(concerns_to_seal_seconds=time.perf_counter()-start,concern_dispatch_and_validation_seconds=concern_seconds,started_UTC=start_utc,sealed_UTC=seal['sealed_UTC'],source_preparation_separate=True))
 print('TASK58_BASELINE_SEALED',directory.name,baseline['chosen_K'],baseline['canonical_partition_hash'],flush=True)


def execute(a):
 tick=time.perf_counter();started=now();out=a.out;out.mkdir(parents=True,exist_ok=True);cfg=read(a.config);require(cfg['version']==VERSION,'FROZEN_CONFIG_VERSION');m=cfg['model']
 require((m['num_ctx'],m['K_num_predict'],m['concern_num_predict'],m['concern_input_limit'],m['seed'],m['temperature'])==(32768,128,2048,8192,1730,0),'FROZEN_MODEL_OPTIONS')
 gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True).strip();require('NVIDIA L4' in gpu,'L4_REQUIRED');require((np.__version__,scipy.__version__,sklearn.__version__)==('2.1.3','1.16.3','1.6.1'),'PINNED_NUMERICAL_VERSIONS');os.environ['STEERDEC_PROVIDER_DATA']=str(a.provider_data.resolve())
 runs=read(a.harness)['runs'] if a.harness else [dict(run_id='current_monolith',descriptor=str(a.descriptor),**{'pass':'primary'})]
 if a.harness:require(len(runs)==5 and [r['pass'] for r in runs]==['primary']*4+['fresh_repeat'],'FIVE_RUN_ORDER')
 primary=[r for r in runs if r['pass']=='primary'];prepared={}
 for row in primary:
  descriptor=Path(row['descriptor'])
  if row.get('descriptor_sha256'):require(sha(descriptor.read_bytes())==row['descriptor_sha256'],'DESCRIPTOR_HASH')
  prepared[row['run_id']]=prepare_run(descriptor,out/row['run_id'],a.source_root)
 if a.prepare_only:print('TASK58_SOURCE_INSPECTION_READY',flush=True);return
 code_root=Path(__file__).parent.parent
 freeze=dict(version=VERSION,created_UTC=now(),config=cfg,config_sha256=digest(cfg),code_sha256={str(p.relative_to(code_root)):sha(p.read_bytes()) for folder in ('global_k54','global_k55','global_k56','global_k57','global_k58') for p in sorted((code_root/folder).iterdir()) if p.is_file() and p.suffix in ('.py','.json')},gpu=gpu,python=sys.version,numerical_versions=[np.__version__,scipy.__version__,sklearn.__version__],primary_sources={key:dict(source_features_sha256=digest(x[0]),projection_sha256=digest(x[1]),identifier_pool_sha256=digest(x[2]),vocabulary_sha256=digest(x[3]),capsules_sha256=digest(x[4]),calibration_sha256=digest(x[5])) for key,x in prepared.items()},runs=[dict(run_id=r['run_id'],pass_name=r['pass']) for r in runs],historical_results_in_builder=False,official_metrics_before_all_sealed=False)
 if (out/'METHOD_FREEZE.json').exists():
  old=read(out/'METHOD_FREEZE.json');require(all(old[k]==v for k,v in freeze.items() if k!='created_UTC'),'FROZEN_CODE_DRIFT')
 else:save(out/'METHOD_FREEZE.json',freeze)
 resources=None;blockers={};caps={}
 try:
  t=time.perf_counter();resources,guard,accounting,identity=provider(a.cache,out/'provider');save(out/'MODEL_IDENTITY.json',dict(identity=identity,tokenizer=accounting.identity,runtime=resources.runtime,load_seconds=time.perf_counter()-t))
  for key,items in prepared.items():
   try:caps[key]=prepare_plan(items,accounting,out/key)
   except ValueError as exc:
    if not any(s in str(exc) for s in ('SINGLE_TYPE_CONCERN_CAPACITY_BLOCKER','CAPACITY_BLOCKED_NO_DISPATCH')):raise
    blockers[key]=str(exc)
  exact(out/'PREFLIGHT_CAPACITY.json',caps);print('TASK58_ALL_PREFLIGHT',json.dumps(caps),flush=True)
  if a.dispatch_gate:
   print('TASK58_WAITING_FOR_PREFLIGHT_RECORD',str(a.dispatch_gate),flush=True)
   while not a.dispatch_gate.exists():time.sleep(1)
  for row in runs:
   key=row['run_id']
   if key in blockers:continue
   if row['pass']=='fresh_repeat':
    require(all((out/r['run_id']/'FINAL_SEAL.json').exists() or r['run_id'] in blockers for r in primary),'PRIMARIES_FINISHED_FIRST')
    items=prepare_run(Path(row['descriptor']),out/key)
    try:prepare_plan(items,accounting,out/key)
    except ValueError as exc:
     if 'CAPACITY' not in str(exc):raise
     blockers[key]=str(exc);continue
   else:items=prepared[key]
   try:execute_one(items,resources,guard,accounting,out/key,cfg)
   except ValueError as exc:
    if 'CAPACITY_BLOCKED_NO_DISPATCH' not in str(exc):raise
    blockers[key]=str(exc)
  if blockers:save(out/'INCOMPLETE_CAPACITY_REPORT.json',dict(blockers=blockers));raise ValueError('UNSUPPORTED_CAPACITY; unaffected runs completed; no official evaluation')
  seals={r['run_id']:read(out/r['run_id']/'FINAL_SEAL.json') for r in runs};save(out/'ALL_OUTPUTS_SEALED.json',dict(status='COMPLETE',started_UTC=started,completed_UTC=now(),seals=seals,run_count=len(runs),actual_K_calls=len(list(out.glob('*/K/RESPONSE.json'))),actual_concern_calls=len(list(out.glob('*/concern/*/RESPONSE.json'))),actual_catalog_calls=0,actual_ownership_calls=0,final_baselines=len(seals),official_evaluations=0,historical_results_read=False,total_scientific_seconds=time.perf_counter()-tick));print('TASK58_ALL_OUTPUTS_SEALED',len(seals),flush=True)
 finally:
  if resources is not None:resources.close()

def main():
 p=argparse.ArgumentParser();p.add_argument('--harness',type=Path);p.add_argument('--descriptor',type=Path);p.add_argument('--source-root',type=Path);p.add_argument('--prepare-only',action='store_true');p.add_argument('--dispatch-gate',type=Path)
 for name in ('config','out','provider-data','cache'):p.add_argument('--'+name,type=Path,required=True)
 execute(p.parse_args())
if __name__=='__main__':main()
