"""Ten stateless reading calls, durable accounting, no architecture path."""
import argparse,time,sys
from pathlib import Path
from va.common import ROOT,read,raw,save,exact,sha,require
from .probe import CONDITION,REVISION,NAMES,ROOT_ID,parse_and_score
from .report import export

def provider(runtime,output):
    from r2_pair.cli import provider as maintained
    return maintained(runtime,output)

def bound(subject,filename):
    binding=subject['bindings'][filename];path=ROOT/binding['member']
    require(not Path(binding['member']).is_absolute() and '..' not in Path(binding['member']).parts,'READING_SAFE_MEMBER')
    require(sha(path.read_bytes())==binding['sha256'],'READING_BOUND_MEMBER');return read(path)

def validate(plan):
    require(plan['version']==REVISION and plan['task']==CONDITION and plan['batch_id']==ROOT_ID,'READING_CONDITION')
    require(plan['subject_order']==NAMES and [s['subject'] for s in plan['subjects']]==NAMES,'READING_EXACT_SUBJECTS')
    require(plan['maximum_project_starts']==10 and plan['maximum_starts_per_subject']==2 and plan['corrections']==plan['R2_starts']==0,'READING_BUDGET')
    require((plan['model'],plan['gpu'],plan['seed'],plan['temperature'],plan['context'],plan['output_reserve'])==('qwen2.5:14b','NVIDIA L4',1730,.2,32768,4096),'READING_PINS')
    require(len(plan['published_index']['subjects'])==10 and 'foodfrenzy' in plan['published_index']['subjects'],'READING_COHORT')
    for i,s in enumerate(plan['subjects']):
        require(s['view_order']==(['A','B'] if i%2==0 else ['B','A']),'READING_COUNTERBALANCE')
        require(sha((ROOT/s['descriptor_member']).read_bytes())==s['descriptor_sha256'],'READING_DESCRIPTOR')
        p,g,c=(bound(s,n) for n in ('PROBE.json','GOLD.json','QUALIFICATION.json'))
        require(g['ledger_sha256']==sha(raw({k:v for k,v in g.items() if k!='ledger_sha256'})),'READING_GOLD_SEAL')
        require(p['gold_sha256']==g['ledger_sha256'] and p['descriptor_sha256']==s['descriptor_sha256'],'READING_PAIR_GOLD')
        require(c['status']=='PASS' and all(sha((ROOT/n).read_bytes())==h for n,h in c['source_files'].items()),'READING_SOURCE_QUALIFICATION')
        from va.prefix_view import decode_text
        require(decode_text(p['pair']['A'])==p['pair']['B'] and sha(p['pair']['B'].encode())==p['pair']['content_sha256'],'READING_EQUIVALENT_VIEWS')
        a,b=p['requests']['A'],p['requests']['B']
        require({k:v for k,v in a.items() if k!='prompt'}=={k:v for k,v in b.items() if k!='prompt'},'READING_MATCHED_PARAMETERS')
        require(a['prompt'].split('SELECTED SOURCE EVIDENCE\n',1)[0]==b['prompt'].split('SELECTED SOURCE EVIDENCE\n',1)[0],'READING_MATCHED_QUESTIONS')
        require(all(sha(raw(p['requests'][v]))==p['request_hashes'][v] for v in ('A','B')),'READING_REQUEST_BYTES')
    return plan

def run(plan,root,output,runtime,*,resume=False):
    root=Path(root);output=Path(output);validate(plan);require(root.name==ROOT_ID,'READING_NEW_ROOT_IDENTITY')
    if root.exists() and any(root.iterdir()) and not resume:raise ValueError('EXISTING_READING_ROOT_NO_RESET')
    root.mkdir(parents=True,exist_ok=True)
    from steerdec.v3_journal import writer_lock
    with writer_lock(root/'reading'):
        exact(root/'BATCH_PLAN.json',plan)
        state=read(root/'BATCH.json') if (root/'BATCH.json').exists() else dict(version=REVISION,plan_sha256=sha(raw(plan)),status='RUNNING',calls={},model_p0=None,R2_starts=0)
        require(state['plan_sha256']==sha(raw(plan)),'READING_RESUME_PLAN')
        if state['status'] in ('COMPLETE','HALTED_SHARED_OR_UNKNOWN','CAPACITY_BLOCKED'):return export(root,output)
        for s in plan['subjects']:
            for filename in ('PROBE.json','GOLD.json','QUALIFICATION.json'):exact(root/s['subject']/filename,bound(s,filename))
        save(root/'BATCH.json',state)
        client=None;close=None
        try:
            # Data-only admission binds every complete input before model setup.
            from va.receiver import admit
            for s in plan['subjects']:
                folder=root/s['subject']/'admission';receipt=folder/'load-receipt.json'
                if receipt.exists():require(read(receipt)['descriptor_sha256']==s['descriptor_sha256'] and read(receipt)['output_sha256']==sha((folder/'load.json').read_bytes()),'READING_SAVED_ADMISSION')
                else:admit(ROOT/s['descriptor_member'],folder)
            for row in state['calls'].values():
                if row['status']=='RESERVED':raise ValueError('READING_UNKNOWN_PAID_WORK_NO_REDISPATCH')
            client,accounting,native,close=provider(runtime,root/'infrastructure')
            from va.initializer import Request,CapacityBlocked
            from steerdec.medium_capacity import MODEL_DIGEST
            for s in plan['subjects']:
                name=s['subject'];p=read(root/name/'PROBE.json');g=read(root/name/'GOLD.json')
                for view in s['view_order']:
                    key=name+':'+view;payload=p['requests'][view];row=state['calls'].get(key)
                    if row is not None:
                        require(row['request']==payload and row['status']=='RESPONSE_SAVED','READING_NO_REDISPATCH')
                        if not row.get('usable'):raise ValueError('READING_PRIOR_UNUSABLE_NO_RETRY')
                    else:
                        req=Request(payload,accounting,native,catalog_policy=REVISION);require(len(state['calls'])<10,'READING_TEN_START_LIMIT')
                        row=dict(role='SOURCE_READING',subject=name,view=view,status='RESERVED',request=payload,capacity=req.receipt,charged_starts=1,physical_starts=0,events=[],reserved_at=time.time())
                        state['calls'][key]=row;save(root/'BATCH.json',state)
                        def record(kind,**data):
                            if kind=='transport_start':require(row['physical_starts']==0 and data['payload']==payload,'READING_SINGLE_EXACT_DISPATCH');row['physical_starts']=1
                            row['events'].append(dict(kind=kind,data=data));save(root/'BATCH.json',state)
                        start=time.monotonic()
                        try:completion=client.complete(req,'reading:'+key,record,expected_digest=MODEL_DIGEST)
                        except BaseException as exc:
                            row.update(failure=type(exc).__name__+': '+str(exc),elapsed_host_seconds=time.monotonic()-start)
                            completion=getattr(exc,'completion',None)
                            if completion is not None:row.update(raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status,returned_after_failure=True)
                            save(root/'BATCH.json',state);raise
                        row.update(status='RESPONSE_SAVED',raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status,elapsed_host_seconds=time.monotonic()-start,
                            source='SCRIPTED_PROVIDER_FIXTURE' if getattr(client,'qualification_only',False) else 'ACTUAL_MODEL_RESPONSE');save(root/'BATCH.json',state)
                    row['score']=parse_and_score(row['raw_response'],g,payload['format'],usable=row['usable']);save(root/'BATCH.json',state)
                    print('READING RESULT:',key,row['score']['counts'],flush=True);export(root,output)
                    if not row['usable']:raise ValueError('READING_UNUSABLE_RESPONSE_NO_RETRY')
            state['status']='COMPLETE';save(root/'BATCH.json',state)
        except (Exception,KeyboardInterrupt) as exc:
            state.update(status='CAPACITY_BLOCKED' if type(exc).__name__=='CapacityBlocked' else 'HALTED_SHARED_OR_UNKNOWN',failure=type(exc).__name__+': '+str(exc));save(root/'BATCH.json',state)
            if getattr(exc,'r2_provisioning_diagnostics',None):state['provisioning_diagnostics']=exc.r2_provisioning_diagnostics;save(root/'BATCH.json',state)
        finally:
            if close:
                try:close()
                except Exception as exc:state.update(cleanup_error=str(exc),status='HALTED_SHARED_OR_UNKNOWN');save(root/'BATCH.json',state)
        return export(root,output)

def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8',errors='replace')
    if hasattr(sys.stderr,'reconfigure'):sys.stderr.reconfigure(encoding='utf8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['live_model','resume','inspect','export','evaluate-saved','download']);p.add_argument('--plan',type=Path);p.add_argument('--root',type=Path);p.add_argument('--output',type=Path);p.add_argument('--runtime',type=Path);p.add_argument('--result',type=Path);a=p.parse_args()
    if a.mode=='download':require(a.result.is_file(),'READING_SAVED_RESULT_MISSING');print('SAVED RESULT PATH:',a.result);return
    if a.mode=='inspect':
        plan=read(a.root/'BATCH_PLAN.json') if (a.root/'BATCH_PLAN.json').exists() else read(a.plan)
        state=read(a.root/'BATCH.json') if (a.root/'BATCH.json').exists() else dict(status='NOT_STARTED',calls={})
        from .report import counts
        summary=dict(status=state['status'],counts=counts(state),subjects=[{k:s[k] for k in ('subject','TYPEs','scope','exposed_TYPEs','view_order')} for s in plan['subjects']],
            calls={k:dict(status=c['status'],charged=c['charged_starts'],physical=c['physical_starts'],score=(c.get('score') or {}).get('counts'),failure=c.get('failure')) for k,c in state['calls'].items()},
            durable_root=str(a.root),R2='NOT_SCHEDULED',automatic_followup=False)
        print(raw(summary).decode());return
    if a.mode in ('export','evaluate-saved'):result=export(a.root,a.output)
    else:result=run(read(a.plan),a.root,a.output,a.runtime,resume=a.mode=='resume')
    print(raw(result).decode())
if __name__=='__main__':main()
