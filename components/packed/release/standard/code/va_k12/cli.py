"""Thirty isolated fixed-K candidates; selection only after generation closes."""
import argparse,time,sys
from pathlib import Path
from va.common import ROOT,read,raw,sha,save,exact,require
from .protocol import CONDITION,REVISION,NAMES,ROOT_ID,ORDER

def provider(runtime,output):
    from r2_pair.cli import provider as maintained
    return maintained(runtime,output)

def bound(binding):
    n=binding['member'];require(not Path(n).is_absolute() and '..' not in Path(n).parts,'K12_SAFE_MEMBER')
    p=ROOT/n;require(sha(p.read_bytes())==binding['sha256'],'K12_MEMBER_BYTES');return read(p)

def validate(plan):
    require(plan['condition']==CONDITION and plan['version']==REVISION and plan['batch_id']==ROOT_ID,'K12_PLAN_CONDITION')
    require([s['subject'] for s in plan['subjects']]==NAMES,'K12_SUBJECTS')
    require(plan['subject_order']==NAMES and [(x['subject'],x['fixed_k']) for x in plan['cells']]==ORDER,'K12_EXACT_CELL_ORDER')
    require(plan['ordinary_starts']==30 and plan['maximum_project_starts']==60 and plan['R2_starts']==0,'K12_PLAN_BUDGET')
    require(all(c['id']==c['subject']+f"-K{c['fixed_k']:02d}" and c['ordinary_starts']==1 and c['maximum_starts']==2 for c in plan['cells']),'K12_CELL_LIMITS')
    require(plan['pins']==dict(model='qwen2.5:14b',gpu='NVIDIA L4',seed=1730,temperature=.2,num_ctx=32768,num_predict=4096),'K12_PLAN_PINS')
    require(len(plan['all_ten_retained'])==10 and 'foodfrenzy' in plan['all_ten_retained'],'K12_ALL_TEN')
    for s in plan['subjects']:
        require(sha((ROOT/s['descriptor_member']).read_bytes())==s['descriptor_sha256'],'K12_DESCRIPTOR')
        e=bound(s['evidence']);q=bound(s['qualification'])
        require(q['status']=='PASS' and q['descriptor_sha256']==s['descriptor_sha256'] and q['evidence_sha256']==sha(raw(e)),'K12_NATIVE_BINDING')
        require(all(sha((ROOT/n).read_bytes())==h for n,h in q['source_files'].items()),'K12_QUALIFIED_SOURCE')
        require(e['representation']['envelope_sha256']==sha(e['text'].encode()),'K12_ENVELOPE')
        require(list(e['owner_aliases'])==sorted(e['owner_aliases']) and set(e['owner_aliases'].values())==set(e['components']),'K12_ALIAS_COVER')
        from .profile import check
        check(e,12);require(e['consumption_profile']['descriptor_sha256']==s['descriptor_sha256'],'K12_PROFILE_DESCRIPTOR')
        require([(r['K'],r['stage']) for r in q['native_rows']]==[(k,stage) for k in range(3,13) for stage in ('ORDINARY','CORRECTION_MAX_MEMBERS')],'K12_ALL_NATIVE_RECEIPTS')
        bound(s['references']) # Bound for later reporting; never passed into a request.
    return plan

def spec(subject,k,e):
    return dict(version=REVISION,run_id=subject['subject']+f'-K{k:02d}',subject=subject['subject'],arm=f'K{k:02d}',fixed_k=k,condition=CONDITION,mode='live_model',
        descriptor_sha256=subject['descriptor_sha256'],input_id=e['input_id'],view=e['version'],model='qwen2.5:14b',gpu='NVIDIA L4',seed=1730,temperature=.2,
        k_min=3,k_max=12,initializer_starts=2,total_starts=2,R2_starts=0,rounds=0,movements=0,pilot_scope='INITIALIZER_ONLY',
        envelope_sha256=e['representation']['envelope_sha256'],consumption_profile_sha256=e['consumption_profile']['profile_sha256'],shared_correction=1)

def run(plan,root,output,runtime,*,resume=False,workflow=None):
    from .report import export
    if workflow is None:
        validate_plan,root_id,make_spec,make_provider=validate,ROOT_ID,spec,provider
    else:
        validate_plan,root_id,make_spec,make_provider,export=workflow.validate,workflow.ROOT_ID,workflow.spec,workflow.provider,workflow.export
    root=Path(root);output=Path(output);validate_plan(plan);require(root.name==root_id,'K12_NEW_ROOT')
    if root.exists() and any(root.iterdir()) and not resume:raise ValueError('K12_EXISTING_ROOT_NO_RESET')
    root.mkdir(parents=True,exist_ok=True)
    from steerdec.v3_journal import writer_lock
    with writer_lock(root/'batch'):
        exact(root/'BATCH_PLAN.json',plan)
        state=read(root/'BATCH.json') if (root/'BATCH.json').exists() else dict(status='RUNNING',plan_sha256=sha(raw(plan)),cells={},R2_starts=0)
        require(state['plan_sha256']==sha(raw(plan)),'K12_RESUME_PLAN')
        if state['status'] in ('COMPLETE','HALTED_SHARED_OR_UNKNOWN'):return export(root,output)
        save(root/'BATCH.json',state);resources=None
        try:
            from va.receiver import admit
            for s in plan['subjects']:
                n=s['subject'];ad=root/'_admission'/n
                if (ad/'load-receipt.json').exists():
                    r=read(ad/'load-receipt.json');require(r['descriptor_sha256']==s['descriptor_sha256'] and r['output_sha256']==sha((ad/'load.json').read_bytes()),'K12_SAVED_DATA_ONLY_ADMISSION')
                else:admit(ROOT/s['descriptor_member'],ad)
                exact(root/'_bindings'/(n+'-references.json'),bound(s['references']))
            # An entered cell with no committed terminal summary is not redispatched.
            require(all(x['status']=='FINISHED' for x in state['cells'].values()),'K12_UNKNOWN_CELL_ENTRY_NO_REDISPATCH')
            from .protocol import run as initialize,decoded_final
            from .profile import prepare
            if workflow is not None:initialize,decoded_final,prepare=workflow.initialize,workflow.decoded_final,workflow.prepare
            from va.report import export as child_export
            from va.common import decode
            for cell in plan['cells']:
                key=cell['id'];subject=next(s for s in plan['subjects'] if s['subject']==cell['subject']);k=cell['fixed_k']
                if key in state['cells']:continue
                e=bound(subject['evidence']);study=root/key;out=root/'_results'/key;study.mkdir(parents=True,exist_ok=True);sp=make_spec(subject,k,e);exact(study/'RUN_SPEC.json',sp)
                child=dict(status='NOT_STARTED',spec=sp,r2_entry_started=False,initializer_entry_started=False);save(study/'STUDY.json',child)
                if resources is None:resources=make_provider(runtime,root/'infrastructure')
                entry=dict(status='ENTERED',subject=cell['subject'],fixed_k=k,entered_at=time.time());state['cells'][key]=entry;save(root/'BATCH.json',state)
                child['initializer_entry_started']=True;save(study/'STUDY.json',child)
                init=initialize(study/'initializer',e,*resources[:3],fixed_k=k)
                if init['status']=='SEALED':
                    p0=prepare(ROOT/subject['descriptor_member'],study,init,sp)
                    raw_reply=init['calls'][init['P0']['map_response_ordinal']-1]['raw_response'];model=decoded_final(decode(raw_reply),e,k)
                    expected={eid:model['owners'][h] for h,ids in e['component_entities'].items() for eid in ids}
                    require({x['entity_id']:x['service_id'] for x in p0['validated_state']['assignments']}==expected,'K12_RAW_TO_CONSUMER_EXACT')
                    exact(study/'ALIAS_BINDING.json',dict(status='EXACT',raw_response_sha256=sha(raw_reply.encode()),named_keys=e['owner_aliases'],canonical_owners_sha256=sha(raw(expected)),consumer_state_id=p0['validated_state']['state_id']))
                    child.update(status='COMPLETE',P0_id=p0['record_hash'])
                else:child.update(status='INITIALIZER_FAILED' if init['status']=='FAILED' else init['status'])
                save(study/'STUDY.json',child);result=child_export(study,out);save(out/'OWNER_RESULT.json',result)
                require(result['counts']['R2_starts']==0 and len(init['calls'])<=sp['initializer_starts'],'K12_CELL_COUNTS')
                entry.update(status='FINISHED',child_status=child['status'],result_sha256=result['review']['sha256'],result_path=result['review']['path'],returned_at=time.time())
                save(root/'BATCH.json',state);print('FIXED-K CELL:',key,child['status'],'starts',len(init['calls']),flush=True)
                export(root,output)
                if init['status']=='AMBIGUOUS' or any(r['status']=='RESERVED' or not r.get('usable',False) for r in init['calls']):raise ValueError('K12_UNKNOWN_PAID_WORK_HALT')
            state['status']='COMPLETE';state['all_cells_closed_at']=time.time();save(root/'BATCH.json',state)
        except (Exception,KeyboardInterrupt) as exc:
            state.update(status='HALTED_SHARED_OR_UNKNOWN',failure=type(exc).__name__+': '+str(exc))
            if getattr(exc,'r2_provisioning_diagnostics',None):state['provisioning_diagnostics']=exc.r2_provisioning_diagnostics
            save(root/'BATCH.json',state)
        finally:
            if resources:
                try:resources[3]()
                except Exception as exc:state.update(status='HALTED_SHARED_OR_UNKNOWN',cleanup_error=str(exc));save(root/'BATCH.json',state)
        if state['status']=='COMPLETE':
            from .evaluate import evaluate
            if workflow is not None:evaluate=workflow.evaluate
            evaluate(root,plan)
        return export(root,output)

def main(workflow=None):
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8',errors='replace')
    if hasattr(sys.stderr,'reconfigure'):sys.stderr.reconfigure(encoding='utf8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['live_model','resume','inspect','export','evaluate-saved','download']);p.add_argument('--plan',type=Path);p.add_argument('--root',type=Path);p.add_argument('--output',type=Path);p.add_argument('--runtime',type=Path);p.add_argument('--result',type=Path);a=p.parse_args()
    if a.mode=='download':require(a.result.is_file(),'K12_SAVED_RESULT_MISSING');print('SAVED RESULT PATH:',a.result);return
    if a.mode=='inspect':
        plan=read(a.root/'BATCH_PLAN.json') if (a.root/'BATCH_PLAN.json').exists() else read(a.plan);state=read(a.root/'BATCH.json') if (a.root/'BATCH.json').exists() else dict(status='NOT_STARTED',cells={})
        print(raw(dict(status=state['status'],cells=state['cells'],order=plan['cells'],ordinary_starts=plan['ordinary_starts'],maximum_starts=plan['maximum_project_starts'],R2='NOT_SCHEDULED')).decode());return
    if a.mode in ('export','evaluate-saved'):
        if a.mode=='evaluate-saved':
            from .evaluate import evaluate
            if workflow is not None:evaluate=workflow.evaluate
            evaluate(a.root,read(a.root/'BATCH_PLAN.json'))
        from .report import export
        if workflow is not None:export=workflow.export
        result=export(a.root,a.output)
    else:result=run(read(a.plan),a.root,a.output,a.runtime,resume=a.mode=='resume',workflow=workflow)
    save(a.output/'OWNER_RESULT.json',result);print(raw(result).decode())
if __name__=='__main__':main()
