"""A small durable sequence, one existing va.cli child at a time; no optimizer."""
import argparse,os,subprocess,sys,time
from pathlib import Path
from va.common import ROOT,read,raw,save,exact,sha,require
from .report import export,child_summary

LAUNCH="""import sys,runpy
from pathlib import Path
sys.dont_write_bytecode=True
code=Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0,str(code))
module=sys.argv[2]
if module not in ('va.cli','va_core_r2.cli'):raise ValueError('BATCH_CHILD_MODULE')
sys.argv=[module,*sys.argv[3:]]
runpy.run_module(module,run_name='__main__',alter_sys=True)
"""
SAFE_TERMINAL={'COMPLETE','INITIALIZER_FAILED','CAPACITY_BLOCKED'}

def validate(plan):
    if plan.get('task')=='VA-B6-STRUCT-CORE-R2-1':
        from va_core_r2.contract import validate_plan
        return validate_plan(plan)
    from va.quality import CONDITION as QUALITY,VIEW as QUALITY_VIEW
    from va.joint import CONDITION as JOINT,VIEW as JOINT_VIEW
    if plan.get('task') in (QUALITY,JOINT):
        joint=plan['task']==JOINT;names=['jpetstore','plants','spring-petclinic','daytrader','acemair'] if joint else ['jpetstore','plants']
        require(plan['version']=='va-sequential-plan-v1' and plan['batch_id']==('va-legacy5-joint-1730-v1' if joint else 'va-quality2-1730-v1') and plan['result_name']==('va_legacy5_result.zip' if joint else 'va_quality2_result.zip'),'QUALITY_BATCH_IDENTITY')
        require(plan['maximum_project_starts']==3*len(names) and plan['maximum_starts_per_subject']==3 and plan['subject_order']==names,'QUALITY_PILOT_BUDGET')
        require([s['subject'] for s in plan['subjects']]==plan['subject_order'],'QUALITY_SUBJECT_SEQUENCE')
        from va.cli import run_spec
        for s in plan['subjects']:
            path=Path(s['descriptor_member']);require(not path.is_absolute() and '..' not in path.parts,'QUALITY_DESCRIPTOR_PATH')
            require(run_spec(ROOT/path,s['subject'],condition=JOINT if joint else QUALITY,view=JOINT_VIEW if joint else QUALITY_VIEW)==s['run_spec'],'QUALITY_SPEC_BINDING')
        require(not set(plan['completed_not_scheduled'])&set(plan['subject_order']),'QUALITY_OTHER_COMPLETED_SCHEDULED')
        return
    from va.oneway import CONDITION as ONEWAY
    from va.staged_view import CONDITION as STAGED,VIEW as STAGED_VIEW
    from va.full_tables import CONDITION as FULL,VIEW as FULL_VIEW
    from va.budgeted_history import CONDITION as BUDGET,VIEW as BUDGET_VIEW
    budgeted=plan.get('task')==BUDGET
    full=budgeted or plan.get('task')==FULL
    repair=plan.get('task')=='VA-SD-SAVED-PREFIX-REPAIR-1'
    staged=full or repair or plan.get('task')==STAGED
    prefix=plan.get('task')=='VA-DT-CAPACITY-3'
    oneway=prefix or plan.get('task')==ONEWAY
    capacity=oneway or plan.get('task')=='VA-PF-CAPACITY-1'
    anchored=capacity or plan.get('task')=='VA-CATALOG-ANCHOR-1'
    expected=['apache-roller'] if full else ['sismics-docs'] if staged else ['daytrader'] if prefix else ['personal-finance'] if capacity else ['jpetstore','acemair'] if anchored else ['foodfrenzy','jpetstore','spring-petclinic','plants','acemair']
    ceiling=46 if repair else plan['subjects'][0]['run_spec']['stage_plan']['B']+47 if staged else 48*len(expected)
    require(plan['version']=='va-sequential-plan-v1' and plan['maximum_project_starts']==ceiling,'BATCH_PLAN_POLICY')
    require(plan.get('result_name','va5_result.zip')==('va_ar_result.zip' if full else 'va_sd_result.zip' if staged else 'va_dt_result.zip' if prefix else 'pf_fix_result.zip' if oneway else 'va_pf_result.zip' if capacity else 'va2_result.zip' if anchored else 'va5_result.zip'),'BATCH_RESULT_CONTRACT')
    if staged:require(plan['batch_id']==('va-ar-budgeted-1730-v1' if budgeted else 'va-ar-staged-1730-v1' if full else 'va-sd-repair-eval-1730-v1' if repair else 'va-sd-staged-1730-v1'),'SISMICS_FRESH_ROOT')
    if prefix:require(plan['batch_id']=='va-dt-capacity-1730-v1','DAYTRADER_FRESH_ROOT')
    names=[s['subject'] for s in plan['subjects']]
    require(names==plan['subject_order']==expected,'EXACT_REGISTERED_SUBJECT_SEQUENCE')
    require(not set(names)&set(plan['completed_not_scheduled']),'COMPLETED_SUBJECT_SCHEDULED')
    require(not set(names)&{r['subject'] for r in plan['deferred_not_removed']},'DEFERRED_SUBJECT_SCHEDULED')
    for subject in plan['subjects']:
        spec=subject['run_spec'];n=subject['subject']
        require(spec['subject']==n and spec['run_id']==n and spec['mode']=='live_model','CHILD_IDENTITY')
        from va.catalog_anchor import CONDITION,LEGACY_CONDITION
        require(spec['condition']==(BUDGET if budgeted else FULL if full else 'VA-SD-SAVED-PREFIX-REPAIR-1' if repair else STAGED if staged else ONEWAY if oneway else CONDITION if anchored else LEGACY_CONDITION),'BATCH_INITIALIZER_CONDITION')
        from va.compact_view import VIEW
        from va.prefix_view import VIEW as PREFIX_VIEW
        require(spec['view']==(BUDGET_VIEW if budgeted else FULL_VIEW if full else STAGED_VIEW if staged else PREFIX_VIEW if prefix else VIEW if capacity else 'bounded-readable-v1'),'BATCH_MODEL_VIEW')
        require(spec['initializer_starts']==(ceiling-45 if staged else 3) and spec['R2_starts']==45 and spec['total_starts']==(ceiling if staged else 48),'CHILD_BUDGET')
        p=Path(subject['descriptor_member'])
        require(not p.is_absolute() and '..' not in p.parts and (ROOT/p).is_relative_to(ROOT),'CHILD_DESCRIPTOR_PATH')
        require(sha((ROOT/p).read_bytes())==spec['descriptor_sha256'],'CHILD_DESCRIPTOR_BYTES')
        if staged:
            stage_path=ROOT/'batch/subjects'/n/'STAGED_PLAN.json'
            require(read(stage_path)==spec['stage_plan'],'BATCH_STAGE_PLAN_BINDING')
            from va.cli import run_spec
            require(run_spec(ROOT/p,n,condition=spec['condition'],view=spec['view'],stage_plan=spec['stage_plan'],prefix_binding=spec.get('prefix_binding'))==spec,'BATCH_STAGED_SPEC')

def launch(subject,study,output,runtime,log,*,resume=False):
    structural=subject['run_spec'].get('P0_origin')=='CPU_STRUCTURAL'
    args=['resume' if resume else 'live_model','--descriptor',str(ROOT/subject['descriptor_member']),'--root',str(study),
          '--output',str(output),'--runtime',str(runtime),'--run-id',subject['run_spec']['run_id'],'--condition',subject['run_spec']['condition'],'--view',subject['run_spec']['view']]
    if subject['run_spec'].get('stage_plan'):args+=['--stage-plan',str(ROOT/'batch/subjects'/subject['subject']/'STAGED_PLAN.json')]
    if subject['run_spec'].get('prefix_binding'):args+=['--prefix-binding',str(ROOT/'batch/subjects'/subject['subject']/'PREFIX_BINDING.json')]
    if structural:args=args[:args.index('--condition')]
    command=[sys.executable,'-I','-B','-c',LAUNCH,str(ROOT),'va_core_r2.cli' if structural else 'va.cli',*args]
    env=dict(os.environ)
    for key in ('PYTHONPATH','PYTHONHOME','PYTHONSTARTUP','PYTHONUSERBASE'):env.pop(key,None)
    env['PYTHONNOUSERSITE']='1'
    log.parent.mkdir(parents=True,exist_ok=True)
    with log.open('x',encoding='utf8') as stream:
        child=subprocess.Popen(command,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf8',errors='replace')
        for line in child.stdout:
            stream.write(line);stream.flush();print('['+subject['subject']+'] '+line,end='',flush=True)
        return child.wait()

def frozen(root,plan):
    stored=read(root/'BATCH_PLAN.json');require(stored==plan,'BATCH_PLAN_CHANGED')
    state=read(root/'BATCH.json');require(state['plan_sha256']==sha(raw(plan)),'BATCH_STATE_PLAN_BINDING')
    require(set(state['subjects'])==set(plan['subject_order']),'BATCH_STATE_SUBJECTS')
    return state

def run(plan,root,output,runtime,*,resume=False):
    validate(plan);root=Path(root);output=Path(output)
    require(root.name==plan['batch_id'],'BATCH_ROOT_IDENTITY')
    # Same maintained single-writer lock, no new journal/recovery protocol.
    from steerdec.v3_journal import writer_lock
    if root.exists() and any(root.iterdir()) and not resume:raise ValueError('POPULATED_BATCH_REQUIRES_EXPLICIT_RESUME_OR_EXPORT')
    root.mkdir(parents=True,exist_ok=True)
    with writer_lock(root/'batch'):
        if resume:state=frozen(root,plan)
        else:
            exact(root/'BATCH_PLAN.json',plan)
            state=dict(version='va-sequential-state-v1',plan_sha256=sha(raw(plan)),status='RUNNING',subjects={n:dict(status='NOT_STARTED',entry_started=False) for n in plan['subject_order']})
            save(root/'BATCH.json',state)
        if state['status'] in ('COMPLETE','HALTED_SHARED_OR_UNKNOWN'):return export(root,output)
        for subject in plan['subjects']:
            n=subject['subject'];entry=state['subjects'][n];study=root/n;child_output=root/'_results'/n
            if not entry['entry_started']:
                require(not study.exists() or not any(study.iterdir()),'POPULATED_CHILD_WITHOUT_BATCH_ENTRY:'+n)
                print('SUBJECT START:',n,'input',subject['run_spec']['input_id'],'root',str(study),flush=True)
                child_output.mkdir(parents=True,exist_ok=True)
                require(not any(child_output.iterdir()),'EXISTING_CHILD_OUTPUT_WITHOUT_ENTRY')
                entry.update(status='ENTERED',entry_started=True,entered_at=time.time(),study_root=str(study),output_root=str(child_output))
                save(root/'BATCH.json',state)
                try:entry['returncode']=launch(subject,study,child_output,runtime,root/'_logs'/(n+'.log'))
                except (Exception,KeyboardInterrupt) as exc:
                    entry['process_error']=type(exc).__name__+': '+str(exc)
                entry['returned_at']=time.time();save(root/'BATCH.json',state)
            # Reconcile a returned child after interruption using saved artifacts
            # only. An uncertain entered child is never automatically retried.
            target=child_output/'va_result.zip';marker=child_output/'OWNER_RESULT.json'
            if (resume and plan.get('task')=='VA-B6-STRUCT-CORE-R2-1' and not marker.exists()
                and (study/'r2/PAIR.json').exists() and not entry.get('checkpoint_resume_entered')):
                entry['checkpoint_resume_entered']=True;save(root/'BATCH.json',state)
                try:entry['returncode']=launch(subject,study,child_output,runtime,root/'_logs'/(n+'-resume.log'),resume=True)
                except (Exception,KeyboardInterrupt) as exc:entry['process_error']=type(exc).__name__+': '+str(exc)
                save(root/'BATCH.json',state)
            try:
                require(marker.is_file() and target.is_file(),'CHILD_RESULT_MISSING_AFTER_ENTRY')
                owner=read(marker);require(owner['review']['sha256']==sha(target.read_bytes()),'CHILD_RESULT_HASH')
                require(Path(owner['review']['path']).resolve()==target.resolve(),'CHILD_RESULT_LOCATION')
                summary,details=child_summary(target,subject)
                require(summary['total_starts'] is not None,'UNKNOWN_CHILD_WORK')
                require(summary['total_starts']<=subject['run_spec']['total_starts'],'CHILD_BUDGET_EXCEEDED')
                local_closed=(plan.get('task')=='VA-B6-STRUCT-CORE-R2-1' and summary['status']=='PARTIAL'
                    and details.get('safe_subject_local_failure') is True)
                require(summary['status'] in SAFE_TERMINAL or local_closed,'SHARED_OR_UNCLASSIFIED_CHILD_FAILURE:'+str(summary['status']))
                require(not details['shared_failure'],'SHARED_PROVIDER_OR_RUNTIME_FAILURE')
                require(entry.get('returncode') in (None,0),'CHILD_PROCESS_NONZERO')
                entry.update(status='FINISHED',child_status=summary['status'],result_sha256=sha(target.read_bytes()),result_path=str(target),
                    confirmed_counts={k:summary[k] for k in ('initializer_starts','R2_starts','total_starts','known_total_lower_bound')})
                print('SUBJECT RESULT:',n,'k',summary['k'],'valid P0',summary['valid_P0'],'end',summary['end_status'],
                      'starts',summary['total_starts'],'path',str(target),flush=True)
            except Exception as exc:
                entry.update(status='UNKNOWN_OR_UNSAFE',failure=type(exc).__name__+': '+str(exc))
                state.update(status='HALTED_SHARED_OR_UNKNOWN',stop_subject=n,stop_reason=entry['failure'])
                save(root/'BATCH.json',state);return export(root,output)
            save(root/'BATCH.json',state)
            if plan.get('external_evaluation'):evaluate_saved(root,plan,subject)
            export(root,output)
        state['status']='COMPLETE';save(root/'BATCH.json',state);return export(root,output)

def evaluate_saved(root,plan,subject):
    from va.external_eval import saved_states,code_closure
    n=subject['subject'];target=Path(root)/'_results'/n/'va_result.zip';out=target.parent/'EXTERNAL_EVALUATION.json'
    if not target.is_file():return
    try:
        if out.is_file():
            cached=read(out)
            from va.quality_eval import comparison_closure
            compared=(not subject.get('archived_reference') or (cached.get('comparison_closure')==comparison_closure() and sha(raw(cached.get('reference_provenance')))==subject['archived_reference']['sha256']))
            if (cached.get('parent_sha256')==sha(target.read_bytes()) and cached.get('code_closure')==code_closure()
                and cached.get('descriptor_sha256')==sha((ROOT/subject['descriptor_member']).read_bytes()) and compared):return
            archive=out.parent/('EXTERNAL_EVALUATION-'+sha(out.read_bytes())+'.json')
            exact(archive,cached)
        if plan.get('task')=='VA-B6-STRUCT-CORE-R2-1':
            from va_core_r2.evaluate import saved_states as structural_saved_states
            ledger=structural_saved_states(target,ROOT/subject['descriptor_member'])
        else:ledger=saved_states(target,ROOT/subject['descriptor_member'])
        if subject.get('archived_reference'):
            from va.quality_eval import compare
            ledger=compare(ledger,subject,Path(root)/n)
        save(out,ledger)
    except Exception as exc:
        from va.external_eval import COLS
        from mono2micro_eval.contracts import outcome
        reason=type(exc).__name__+': '+str(exc)
        save(out,dict(subject=n,parent_sha256=sha(target.read_bytes()),evaluation_status='UNAVAILABLE',error=reason,
            rows=[dict(label=label,evaluation_status='UNAVAILABLE',metrics={k:outcome('UNAVAILABLE','EVALUATION_DEPENDENCY_OR_VALIDATION_FAILURE',support=dict(detail=reason)) for k in COLS})
                  for label in (('SteerDec pilot P0',) if subject['run_spec'].get('pilot_scope')=='INITIALIZER_ONLY' else ('SteerDec P0','SteerDec last confirmed endpoint'))]))

def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8',errors='replace')
    if hasattr(sys.stderr,'reconfigure'):sys.stderr.reconfigure(encoding='utf8',errors='replace')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['live_model','resume','inspect','export','evaluate-saved','download'])
    p.add_argument('--plan',type=Path);p.add_argument('--root',type=Path);p.add_argument('--output',type=Path);p.add_argument('--runtime',type=Path);p.add_argument('--result',type=Path)
    a=p.parse_args()
    if a.mode=='download':
        require(a.result.is_file(),'SAVED_BATCH_RESULT_MISSING');print('SAVED RESULT PATH:',a.result);return
    if a.mode=='inspect':
        print(raw(read(a.root/'BATCH.json') if (a.root/'BATCH.json').exists() else dict(status='NOT_STARTED',plan=read(a.plan))).decode());return
    if a.mode=='evaluate-saved':
        plan=read(a.root/'BATCH_PLAN.json')
        for subject in plan['subjects']:evaluate_saved(a.root,plan,subject)
        result=export(a.root,a.output)
    elif a.mode=='export':result=export(a.root,a.output)
    else:result=run(read(a.plan),a.root,a.output,a.runtime,resume=a.mode=='resume')
    save(a.output/'OWNER_RESULT.json',result);print(raw(result).decode())
if __name__=='__main__':main()
