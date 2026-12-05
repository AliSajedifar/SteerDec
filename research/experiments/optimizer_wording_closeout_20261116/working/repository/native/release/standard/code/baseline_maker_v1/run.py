"""Generic fresh source inference. No benchmark labels or historical inputs."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
import argparse,time,sys,subprocess,traceback
import numpy as np,scipy,sklearn
from global_k58.run import prepare_run,prepare_plan,persisted
from global_k54.provider import provider
from global_k54.protocol import bounds
from global_k57.features import combine
from global_k58.profile import make_profile
from global_k58.protocol import k_payload,capacity,dispatch,k_result,terms_result
from .common import *
from va.main_seed import repetition_seed
from .build import build

def verify_frozen(config):
 meta=config.parent;release=read(meta/'RELEASE_IDENTITIES.json');root=meta.parent
 for n,h in release['files'].items():require(sha((root/n).read_bytes())==h,'FROZEN_RELEASE_DRIFT:'+n)
 cfg=read(config);require(cfg['version']==VERSION,'FROZEN_METHOD_VERSION')
 return cfg,release

def execute_one(items,resources,guard,accounting,directory,config):
 if (directory/'FINAL_SEAL.json').exists():
  require(digest(read(directory/'BASELINE.json'))==read(directory/'FINAL_SEAL.json')['baseline_sha256'],'SEALED_BASELINE_DRIFT');return
 source,profile,pool,vocabulary,capsules,calibration=items;start=time.perf_counter();start_utc=now();source_hash=digest(source)
 plan=read(directory/'PAGE_PLAN.json');blocks={b['TYPE']:b for b in capsules['blocks']};terms={h:dict(terms=[],status='NO_SOURCE_TERMS',reason='NO_ALLOWED_SOURCE_TERMS',discarded_elements=[],duplicates_removed=[],truncated_valid_set=False) for h in plan['NO_SOURCE_TERMS']};results=[]
 for i,page in enumerate(plan['pages']):
  call_dir=directory/'concern'/f'page_{i+1:03d}';ret=dispatch(page['request'],page['capacity'],call_dir,resources,guard,source_hash);validation=terms_result(ret['response'],[blocks[h] for h in page['targets']]);terms.update(validation['by_TYPE'])
  result=dict(page=i+1,targets=page['targets'],request_sha256=page['request_sha256'],response_sha256=digest(ret['response']),validation=validation);exact(call_dir/'VALIDATION.json',result);results.append(result)
  print('BASELINE_MAKER_CONCERN_COMPLETE',directory.name,i+1,len(page['targets']),flush=True)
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
 print('BASELINE_MAKER_K',directory.name,k['chosen_K'],k['origin'],'input_tokens',cap['input_tokens'],flush=True)
 baseline,seal=build(source,vocabulary,calibration,terms,k,directory,digest(config),a,features,feature_seconds)
 save(directory/'RUN_TIMING.json',dict(concerns_to_seal_seconds=time.perf_counter()-start,concern_dispatch_and_validation_seconds=concern_seconds,started_UTC=start_utc,sealed_UTC=seal['sealed_UTC'],source_preparation_separate=True))
 print('BASELINE_MAKER_BASELINE_SEALED',directory.name,baseline['chosen_K'],baseline['canonical_partition_hash'],flush=True)

def execute(a,runs):
 tick=time.perf_counter();started=now();cfg,release=verify_frozen(a.config);out=a.out
 require(not out.exists(),'FRESH_OUTPUT_NAMESPACE_REQUIRED');out.mkdir(parents=True)
 gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True).strip();require('NVIDIA L4' in gpu,'L4_REQUIRED')
 require((np.__version__,scipy.__version__,sklearn.__version__)==('2.1.3','1.16.3','1.6.1'),'PINNED_NUMERICAL_VERSIONS');os.environ['STEERDEC_PROVIDER_DATA']=str(a.provider_data.resolve())
 prepared={};terminals={};resources=None
 for row in runs:
  key=row['run_id'];directory=out/key
  try:
   descriptor=Path(row['descriptor']);require(descriptor.is_file(),'SOURCE_DESCRIPTOR_REQUIRED')
   if row.get('descriptor_sha256'):require(sha(descriptor.read_bytes())==row['descriptor_sha256'],'DESCRIPTOR_HASH')
   prepared[key]=prepare_run(descriptor,directory,a.source_root)
  except (ValueError,FileNotFoundError) as exc:
   terminals[key]=dict(status='BLOCKED_SOURCE',stage='source',cause=str(exc),completed_UTC=now());save(directory/'TERMINAL_STATUS.json',terminals[key])
 code_root=Path(__file__).parent.parent
 restoration=read(a.config.parent/'RESTORATION_RECEIPT.json')
 freeze=dict(version=VERSION,experiment_derivative="VA_MAIN_V1_SEED_0_4_REQUIRED_V1",repetition_seed=repetition_seed(),created_UTC=now(),config_sha256=digest(cfg),release_sha256=digest(release),restored_code_hashes=restoration['code_hashes'],gpu=gpu,python=sys.version,numerical_versions=[np.__version__,scipy.__version__,sklearn.__version__],source_inputs={key:dict(source_features_sha256=digest(x[0]),projection_sha256=digest(x[1]),identifier_pool_sha256=digest(x[2]),vocabulary_sha256=digest(x[3]),capsules_sha256=digest(x[4]),calibration_sha256=digest(x[5])) for key,x in prepared.items()},runs=[dict(run_id=r['run_id'],pass_name=r['pass']) for r in runs],historical_inputs=False,official_metrics_before_seal=False)
 save(out/'METHOD_FREEZE.json',freeze)
 try:
  t=time.perf_counter();resources,guard,accounting,identity=provider(a.cache,out/'provider');save(out/'MODEL_IDENTITY.json',dict(identity=identity,tokenizer=accounting.identity,runtime=resources.runtime,load_seconds=time.perf_counter()-t))
  caps={}
  for key,items in prepared.items():
   try:caps[key]=prepare_plan(items,accounting,out/key)
   except ValueError as exc:
    terminals[key]=dict(status='BLOCKED_PREFLIGHT',stage='preflight',cause=str(exc),completed_UTC=now());save(out/key/'TERMINAL_STATUS.json',terminals[key])
  save(out/'PREFLIGHT_CAPACITY.json',caps)
  save(out/'DISPATCH_FREEZE.json',dict(created_UTC=now(),method_freeze_sha256=digest(freeze),model_identity_sha256=digest(read(out/'MODEL_IDENTITY.json')),page_plan_hashes={key:digest(read(out/key/'PAGE_PLAN.json')) for key in caps},runs=freeze['runs'],all_dispatch_namespaces_initially_empty=not list(out.glob('*/K/RESPONSE.json')) and not list(out.glob('*/concern/*/RESPONSE.json')),historical_results_opened=False))
  print('TASK65_ALL_PREFLIGHT',json.dumps(caps),flush=True)
  for row in runs:
   key=row['run_id']
   if key in terminals:continue
   try:
    execute_one(prepared[key],resources,guard,accounting,out/key,cfg)
    terminals[key]=dict(status='SEALED',seal_sha256=digest(read(out/key/'FINAL_SEAL.json')),completed_UTC=now())
   except Exception as exc:
    terminals[key]=dict(status='BLOCKED_DURING_INFERENCE',stage='inference',cause=str(exc),traceback=traceback.format_exc(),completed_UTC=now(),quality_retry=False)
    print('TASK65_BLOCKED',key,str(exc),flush=True)
   save(out/key/'TERMINAL_STATUS.json',terminals[key])
 finally:
  if resources is not None:resources.close()
 seals={key:read(out/key/'FINAL_SEAL.json') for key in terminals if (out/key/'FINAL_SEAL.json').exists()}
 barrier=dict(status='COMPLETE' if len(seals)==len(runs) else 'SEALED_OR_BLOCKED',started_UTC=started,completed_UTC=now(),seals=seals,terminals=terminals,run_count=len(runs),actual_K_calls=len(list(out.glob('*/K/RESPONSE.json'))),actual_concern_calls=len(list(out.glob('*/concern/*/RESPONSE.json'))),final_baselines=len(seals),official_evaluations=0,historical_results_read=False,total_scientific_seconds=time.perf_counter()-tick,extra_repeats=0,best_of_selection=False)
 require(len(terminals)==len(runs),'EVERY_INSTANCE_TERMINAL');save(out/'ALL_OUTPUTS_SEALED.json',barrier);print('TASK65_ALL_OUTPUTS_SEALED',len(seals),len(runs),flush=True)

def arguments(parser=None):
 p=parser or argparse.ArgumentParser();p.add_argument('--source-root',type=Path)
 for n in ('config','out','provider-data','cache'):p.add_argument('--'+n,type=Path,required=True)
 return p
def main():
 p=arguments();p.add_argument('--descriptor',type=Path,required=True);a=p.parse_args();execute(a,[dict(run_id='current_monolith',descriptor=str(a.descriptor),**{'pass':'primary'})])
if __name__=='__main__':main()
