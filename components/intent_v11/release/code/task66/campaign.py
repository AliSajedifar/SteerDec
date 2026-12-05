"""Exactly ten fresh Baseline Maker runs, then ten existing R2 arms."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,time,traceback,sys,json,zipfile,datetime
from types import SimpleNamespace
from global_k54.common import read,raw,sha,digest,save,exact,require,now
from .adapter import CAMPAIGN,verify_freeze,prepare

def read_endpoint(result, *, evidence_root=None):
 from r2_pair.native_export import read_endpoint as consume
 return consume(result,evidence_root=evidence_root)

class TimedClient:
 def __init__(self,client,path,subject):self.client=client;self.path=path;self.subject=subject
 def __getattr__(self,n):return getattr(self.client,n)
 def complete(self,request,logical_id,*args,**kwargs):
  tick=time.perf_counter();started=now();result=None;error=None
  try:result=self.client.complete(request,logical_id,*args,**kwargs);return result
  except BaseException as exc:error=type(exc).__name__+': '+str(exc);raise
  finally:
   record=dict(subject=self.subject,logical_id=logical_id,started_UTC=started,ended_UTC=now(),model_wall_seconds=time.perf_counter()-tick,request_sha256=digest(request.payload),effective_options=request.payload.get('options'),returned=result is not None,error=error,usage=None if result is None else result.details.get('usage'))
   self.path.parent.mkdir(parents=True,exist_ok=True)
   with self.path.open('ab') as f:f.write(raw(record));f.flush();os.fsync(f.fileno())
   print('TASK66_R2_CALL',self.subject,logical_id,record['model_wall_seconds'],record['returned'],flush=True)

def run(root,durable,resume=False):
 root=Path(root).resolve();durable=Path(durable).resolve();plan,freeze=verify_freeze(root);tick=time.perf_counter();campaign_start=now()
 require('/content/' in str(root) and '/content/' in str(durable),'COLAB_EXECUTION_ONLY')
 import subprocess
 gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True).strip();require('NVIDIA L4' in gpu,'TASK66_L4_REQUIRED')
 durable.mkdir(parents=True,exist_ok=True);entry=durable/'TASK66_CAMPAIGN_ENTRY.json'
 if 'base_freeze_sha256' in freeze:require(resume and read(root/'metadata/TASK66_INTEGRATION_AMENDMENT.json')['durable_root']==str(durable),'TASK66_AMENDMENT_SAME_CAMPAIGN_ONLY')
 if entry.exists():require(resume and read(entry)['freeze_sha256']==freeze.get('base_freeze_sha256',digest(freeze)),'TASK66_EXPLICIT_SAME_CAMPAIGN_RESUME')
 else:exact(entry,dict(campaign_id=CAMPAIGN,started_UTC=campaign_start,plan_sha256=digest(plan),freeze_sha256=digest(freeze),gpu=gpu,root=str(root),durable=str(durable)))
 os.environ['STEERDEC_PROVIDER_DATA']=str(root/'provider_data');work=durable/'baselines';barrier=work/'ALL_OUTPUTS_SEALED.json'
 if not barrier.exists():
  require(not work.exists(),'TASK66_BASELINE_PARTIAL_REQUIRES_RESERVATION_INSPECTION')
  from baseline_maker_v1.run import execute
  cohort=read(root/'metadata/COHORT66.json')
  rows=[dict(run_id=r['subject']+'__primary',subject_label_for_report=r['subject'],descriptor=str(root/'source_inputs'/r['subject']/'veriarch-input.json'),descriptor_sha256=r['descriptor_sha256'],**{'pass':'primary'}) for r in cohort]
  args=SimpleNamespace(config=root/'metadata/METHOD_CONFIG.json',out=work,provider_data=root/'provider_data',cache=root/'runtime_cache',source_root=None)
  execute(args,rows)
 exact(work/'TASK66_ORIGIN.json',dict(campaign_id=CAMPAIGN,prospective_entry_sha256=digest(read(entry)),outer_plan_sha256=digest(plan),schedule='TEN_PRIMARIES_NO_REPEATS'))
 saved=read(barrier);require(saved['run_count']==10,'TASK66_TEN_BASELINE_BARRIER')
 print('TASK66_TEN_BASELINES_TERMINAL',saved['final_baselines'],flush=True)
 native={};terminals={}
 for row in read(root/'metadata/COHORT66.json'):
  subject=row['subject'];base=work/(subject+'__primary');study=durable/'subjects'/subject
  if not (base/'FINAL_SEAL.json').exists():terminals[subject]=dict(status='BASELINE_BLOCKED',detail=read(base/'TERMINAL_STATUS.json'));continue
  if (study/'ENDPOINT_SEAL.json').exists():terminals[subject]=read(study/'ENDPOINT_SEAL.json');continue
  try:
   m,source=prepare(base,root/'source_inputs'/subject/'veriarch-input.json',study,root);native[subject]=(m,source,study)
   print('TASK66_NATIVE_HANDOFF_PASS',subject,m['arms'][0]['k'],flush=True)
  except Exception as exc:
   terminals[subject]=dict(status='NATIVE_OR_REGISTRATION_FAILED',error=type(exc).__name__+': '+str(exc),traceback=traceback.format_exc(),ended_UTC=now(),baseline_preserved=True)
   save(study/'INTEGRATION_FAILURE.json',terminals[subject]);print('TASK66_NATIVE_FAILURE',subject,str(exc),flush=True)
 resources=None;loads=[]
 def close():
  nonlocal resources
  if resources is not None:
   old=resources;resources=None;old[3]()
 try:
  for subject,(m,source,study) in native.items():
   try:
    from va.evidence import assemble
    from va.budgeted_history import VIEW
    from va.channel import bind,reset,NativeGate,focus_language
    e=assemble(root/'source_inputs'/subject/'veriarch-input.json',view=VIEW);exact(study/'MODEL_EVIDENCE.json',e);token=bind(e)
    try:
     def provider_factory():
      nonlocal resources
      if resources is None:
       from r2_pair.cli import provider
       t=time.perf_counter();started=now();where=durable/'r2_provider'/('invocation_'+str(len(loads)+1));where.mkdir(parents=True,exist_ok=False)
       resources=provider(root/'runtime_cache',where);loads.append(dict(started_UTC=started,seconds=time.perf_counter()-t,path=str(where)));save(durable/'R2_PROVIDER_LOADS.json',loads)
      client,accounting,native_gate,_=resources[:4]
      gate=NativeGate(focus_language().NativeGate(native_gate.converter,native_gate.vocabulary,study/'native-focus'))
      return TimedClient(client,study/'MODEL_CALL_TIMING.jsonl',subject),accounting,gate,close
     from r2_pair.runner import run_pair
     start=time.perf_counter();print('TASK66_R2_START',subject,flush=True)
     result=run_pair(m,study/'r2',resume=(study/'r2/PAIR.json').exists(),provider_factory=provider_factory,source=source,release_provider=False,export_mode="compact-v1")
     save(study/'R2_RESULT.json',result)
    finally:reset(token)
    endpoint,export_verification=read_endpoint(result,evidence_root=study/'r2')
    terminal=dict(status=result['status'],sealed_UTC=now(),endpoint=endpoint,arm=result['arms'][0],manifest_sha256=digest(m),result_sha256=digest(result),r2_wall_seconds=time.perf_counter()-start,endpoint_rule='LAST_AUTHENTICATED_CONFIRMED_STATE',official_final_evaluation=False)
    exact(study/'ENDPOINT_SEAL.json',terminal);terminals[subject]=terminal
    print('TASK66_R2_ENDPOINT_SEALED',subject,result['status'],result['arms'][0].get('status'),result['arms'][0].get('stop'),flush=True)
   except Exception as exc:
    terminals[subject]=dict(status='R2_INFRASTRUCTURE_FAILURE',error=type(exc).__name__+': '+str(exc),traceback=traceback.format_exc(),ended_UTC=now(),baseline_preserved=True)
    save(study/'R2_FAILURE.json',terminals[subject]);close();print('TASK66_R2_FAILURE',subject,str(exc),flush=True)
 finally:close()
 require(len(terminals)==10,'TASK66_ALL_TEN_TERMINAL')
 final=dict(campaign_id=CAMPAIGN,started_UTC=read(entry)['started_UTC'],completed_UTC=now(),invocation_elapsed_seconds=time.perf_counter()-tick,terminals=terminals,baseline_barrier_sha256=digest(saved),new_historical_results_read=False,all_endpoints_fixed=True)
 save(durable/'ALL_ENDPOINTS_FIXED.json',final);print('TASK66_ALL_ENDPOINTS_FIXED',json.dumps({s:r['status'] for s,r in terminals.items()}),flush=True)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--durable',type=Path,required=True);p.add_argument('--resume',action='store_true');a=p.parse_args();run(a.root,a.durable,a.resume)
