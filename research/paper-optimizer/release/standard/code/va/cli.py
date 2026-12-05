"""Explicit descriptor/run modes; reporting branches precede scientific imports."""
import argparse,re,time
from pathlib import Path
from .common import ROOT,read,raw,save,exact,sha,require
from .policy import K_MIN,K_MAX,INITIALIZER_STARTS,R2_STARTS,ROUNDS,MOVEMENTS,FOCUS,EXCLUDED_SETS
from .catalog_anchor import CONDITION as ANCHOR_CONDITION
from .oneway import CONDITION as ONEWAY_CONDITION
from .staged_view import CONDITION as STAGED_CONDITION,VIEW as STAGED_VIEW
from .saved_prefix import CONDITION as PREFIX_REPAIR
from .full_tables import CONDITION as FULL_CONDITION,VIEW as FULL_VIEW
from .budgeted_history import CONDITION as BUDGET_CONDITION,VIEW as BUDGET_VIEW
from .quality import CONDITION as QUALITY_CONDITION,VIEW as QUALITY_VIEW
from .joint import CONDITION as JOINT_CONDITION,VIEW as JOINT_VIEW
CONDITION='STEERDEC-FRESH-B-INTEGRATION-1/full-B-readable-canonical-order-v1'

def run_spec(descriptor,run_id,*,mode='live_model',condition=CONDITION,view='bounded-readable-v1',stage_plan=None,prefix_binding=None):
    d=read(descriptor)
    require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}',run_id) is not None,'SAFE_EXPLICIT_RUN_ID_REQUIRED')
    require(mode in ('live_model','saved_response_replay'),'EXPLICIT_SCIENTIFIC_MODE')
    require(condition in (CONDITION,ANCHOR_CONDITION,ONEWAY_CONDITION,STAGED_CONDITION,PREFIX_REPAIR,FULL_CONDITION,BUDGET_CONDITION,QUALITY_CONDITION,JOINT_CONDITION),'REGISTERED_INITIALIZER_CONDITION')
    require(condition==CONDITION or mode=='live_model','ANCHOR_CONDITION_REQUIRES_FRESH_MODEL')
    from .compact_view import VIEW
    from .prefix_view import VIEW as PREFIX_VIEW
    require(view in ('bounded-readable-v1',VIEW,PREFIX_VIEW,STAGED_VIEW,FULL_VIEW,BUDGET_VIEW,QUALITY_VIEW,JOINT_VIEW),'REGISTERED_MODEL_VIEW')
    require((condition==QUALITY_CONDITION)==(view==QUALITY_VIEW),'QUALITY_CONDITION_VIEW')
    require((condition==JOINT_CONDITION)==(view==JOINT_VIEW),'JOINT_CONDITION_VIEW')
    require(view not in (VIEW,PREFIX_VIEW) or condition in (ANCHOR_CONDITION,ONEWAY_CONDITION),'COMPACT_VIEW_ANCHORED_CONDITION')
    require((condition in (STAGED_CONDITION,PREFIX_REPAIR,FULL_CONDITION,BUDGET_CONDITION))==(view in (STAGED_VIEW,FULL_VIEW,BUDGET_VIEW))==(stage_plan is not None),'STAGED_CONDITION_VIEW_PLAN')
    require((condition==FULL_CONDITION)==(view==FULL_VIEW),'FULL_TABLES_CONDITION_VIEW')
    require((condition==BUDGET_CONDITION)==(view==BUDGET_VIEW),'BUDGET_HISTORY_CONDITION_VIEW')
    require((condition==PREFIX_REPAIR)==(prefix_binding is not None),'PREFIX_CONDITION_BINDING')
    starts=INITIALIZER_STARTS
    if stage_plan is not None:
        require(stage_plan['condition']==(BUDGET_CONDITION if condition==BUDGET_CONDITION else FULL_CONDITION if condition==FULL_CONDITION else STAGED_CONDITION) and stage_plan['descriptor_sha256']==sha(Path(descriptor).read_bytes())
            and type(stage_plan['B']) is int and 1<=stage_plan['B']<=(24 if condition in (FULL_CONDITION,BUDGET_CONDITION) else 8) and stage_plan['initializer_starts']==stage_plan['B']+2
            and stage_plan['total_starts']==stage_plan['B']+47,'STAGED_SPEC_BUDGET_BINDING')
        starts=stage_plan['initializer_starts']
    if prefix_binding is not None:
        require(prefix_binding['historical_starts']==9 and prefix_binding['lineage_ceiling']==55,'PREFIX_LINEAGE_BUDGET');starts=1
    spec=dict(version='va-run-spec-v1',run_id=run_id,condition=condition,mode=mode,
        descriptor_sha256=sha(Path(descriptor).read_bytes()),input_id=d['preparation_id'],subject=d['subject_id'],
        view=view,model='qwen2.5:14b',gpu='NVIDIA L4',seed=1730,temperature=.2,
        k_min=K_MIN,k_max=K_MAX,initializer_starts=starts if mode=='live_model' else 0,
        R2_starts=R2_STARTS,total_starts=starts+R2_STARTS if mode=='live_model' else R2_STARTS,
        rounds=ROUNDS,movements=MOVEMENTS,focus=FOCUS,native_excluded_sets=EXCLUDED_SETS,row_policy='max(220,41*(k-1))')
    if stage_plan is not None:spec['stage_plan']=stage_plan
    if prefix_binding is not None:spec.update(prefix_binding=prefix_binding,historical_starts=9,lineage_ceiling=55)
    if condition in (QUALITY_CONDITION,JOINT_CONDITION):spec.update(R2_starts=0,total_starts=3,rounds=0,movements=0,pilot_scope='INITIALIZER_ONLY')
    return spec

def provider(runtime,output):
    from r2_pair.cli import provider as maintained
    return maintained(runtime,output)

def run(descriptor,study,output,runtime,*,spec,resume=False,provider_factory=None,evidence_override=None,runtime_root=None,replay=None):
    study=Path(study);output=Path(output);descriptor=Path(descriptor)
    from .report import export
    require(sha(descriptor.read_bytes())==spec['descriptor_sha256'] and read(descriptor)['preparation_id']==spec['input_id'],'DESCRIPTOR_RUN_SPEC_BINDING')
    require(study.name==spec['run_id'],'RUN_ROOT_IDENTITY')
    if study.exists() and any(study.iterdir()) and not resume:raise ValueError('EXISTING_RUN_REQUIRES_EXPLICIT_RESUME')
    study.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    from steerdec.v3_journal import writer_lock
    with writer_lock(study/'study'):
        exact(study/'RUN_SPEC.json',spec)
        state=read(study/'STUDY.json') if (study/'STUDY.json').exists() else dict(status='NOT_STARTED',spec=spec,r2_entry_started=False,initializer_entry_started=False)
        if state['status'] in ('COMPLETE','INITIALIZER_FAILED','AMBIGUOUS','CAPACITY_BLOCKED'):return export(study,output)
        if resume:
            missing_init=state.get('initializer_entry_started') and not (study/'initializer/INIT.json').is_file()
            journals=list((study/'r2/arms').glob('*/campaign.jsonl'))
            missing_r2=state.get('r2_entry_started') and (not journals or any(p.stat().st_size==0 for p in journals))
            if missing_init or missing_r2:
                state.update(status='AMBIGUOUS',failure='MISSING_DURABLE_WORK_AFTER_ENTRY_NO_REDISPATCH')
                save(study/'STUDY.json',state);return export(study,output)
        resources=None;token=None
        try:
            from .receiver import admit,profile
            if not (study/'admission.json').exists():save(study/'admission.json',admit(descriptor,study/'admission',runtime_root=runtime_root))
            else:
                admission=read(study/'admission.json');require(admission['consumer_receipt']['descriptor_sha256']==spec['descriptor_sha256'],'ADMISSION_BINDING_CHANGED')
            exact(study/'CONSUMPTION_PROFILE.json',profile(descriptor,view=spec['view']))
            from .evidence import assemble
            evidence=evidence_override or assemble(descriptor,view=spec['view'])
            require(evidence_override is None or getattr(provider_factory,'qualification_only',False),'EVIDENCE_OVERRIDE_TEST_ONLY')
            from .initializer import run as initialize
            init_options={}
            if spec['condition']==QUALITY_CONDITION:
                from .quality import run as initialize
            if spec['condition']==JOINT_CONDITION:
                from .joint import run as initialize
            if spec['condition'] in (STAGED_CONDITION,PREFIX_REPAIR,FULL_CONDITION,BUDGET_CONDITION):
                from .staged import run as initialize,validate_plan
                validate_plan(spec['stage_plan'],evidence);init_options['stage_plan']=spec['stage_plan']
            if spec['condition']==PREFIX_REPAIR:
                from .saved_prefix import run as initialize,validate as validate_prefix
                binding=spec['prefix_binding'];prefix_path=ROOT/binding['member']
                require(prefix_path.resolve().is_relative_to(ROOT.resolve()),'PREFIX_MEMBER_PATH')
                validate_prefix(prefix_path,evidence,binding)
                init_options=dict(prefix_path=prefix_path,prefix_binding=binding)
            if spec['mode']=='live_model':
                saved=read(study/'initializer/INIT.json') if (study/'initializer/INIT.json').exists() else None
                if saved and saved['status'] in ('FAILED','CAPACITY_BLOCKED','AMBIGUOUS'):
                    state['status']='INITIALIZER_FAILED' if saved['status']=='FAILED' else saved['status'];save(study/'STUDY.json',state);return export(study,output)
                if saved and saved['status']=='SEALED':init=saved
                else:
                    resources=(provider_factory or (lambda:provider(runtime,output)))()
                    state['initializer_entry_started']=True;save(study/'STUDY.json',state)
                    init=initialize(study/'initializer',evidence,*resources[:3],mode='live_model',condition=spec['condition'],**init_options)
            else:
                from .replay import import_responses
                init=import_responses(replay,study/'initializer',evidence,spec)
            if init['status']!='SEALED':
                state['status']='INITIALIZER_FAILED' if init['status']=='FAILED' else init['status'];save(study/'STUDY.json',state)
                return export(study,output)
            if spec['condition'] in (QUALITY_CONDITION,JOINT_CONDITION):
                from .quality import prepare as prepare_quality
                p0=prepare_quality(descriptor,study,init,spec,runtime_root=runtime_root)
                state.update(status='COMPLETE',P0_id=p0['record_hash'],pilot_scope='INITIALIZER_ONLY',r2_entry_started=False)
                save(study/'STUDY.json',state)
                return export(study,output)
            from .data import prepare
            m,source=prepare(descriptor,study,init,spec,runtime_root=runtime_root)
            if resources is None:resources=(provider_factory or (lambda:provider(runtime,output)))()
            from .channel import bind,NativeGate
            from steerdec.distinct_focus import NativeGate as DistinctGate
            token=bind(evidence);client,accounting,native,close=resources[:4]
            from .channel import focus_language
            gate=NativeGate(focus_language().NativeGate(native.converter,native.vocabulary,study/'native'))
            from r2_pair.runner import run_pair
            state.update(status='R2_ENTERED',r2_entry_started=True,R2_entry_at=time.time(),P0_id=m['arms'][0]['state_id']);save(study/'STUDY.json',state)
            result=run_pair(m,study/'r2',resume=resume,provider_factory=lambda:(client,accounting,gate,close),source=source,release_provider=False)
            state.update(status=result['status'],R2_result=result);save(study/'STUDY.json',state)
        except BaseException as exc:
            state.update(status='PARTIAL',failure=type(exc).__name__+': '+str(exc))
            if hasattr(exc,'r2_provisioning_diagnostics'):state['provisioning_failure']=exc.r2_provisioning_diagnostics
        finally:
            if token is not None:
                from .channel import reset
                reset(token)
            if resources:
                try:resources[3]()
                except BaseException as exc:state['cleanup_error']=str(exc)
            save(study/'STUDY.json',state)
        return export(study,output)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=['live_model','saved_response_replay','inspect','resume','export','download'])
    ap.add_argument('--descriptor',type=Path);ap.add_argument('--index',type=Path);ap.add_argument('--subject')
    ap.add_argument('--run-id');ap.add_argument('--root',type=Path);ap.add_argument('--output',type=Path)
    ap.add_argument('--runtime',type=Path);ap.add_argument('--replay',type=Path);ap.add_argument('--result',type=Path)
    ap.add_argument('--condition',choices=[CONDITION,ANCHOR_CONDITION,ONEWAY_CONDITION,STAGED_CONDITION,PREFIX_REPAIR,FULL_CONDITION,BUDGET_CONDITION,QUALITY_CONDITION,JOINT_CONDITION],default=CONDITION)
    ap.add_argument('--stage-plan',type=Path)
    ap.add_argument('--prefix-binding',type=Path)
    from .compact_view import VIEW
    from .prefix_view import VIEW as PREFIX_VIEW
    ap.add_argument('--view',choices=['bounded-readable-v1',VIEW,PREFIX_VIEW,STAGED_VIEW,FULL_VIEW,BUDGET_VIEW,QUALITY_VIEW,JOINT_VIEW],default='bounded-readable-v1')
    a=ap.parse_args()
    if a.mode=='download':
        path=a.result or a.output/'va_result.zip';require(path.is_file(),'SAVED_RESULT_MISSING');print('SAVED RESULT PATH:',str(path));return
    if a.mode=='export':
        from .report import export
        result=export(a.root,a.output);save(a.output/'OWNER_RESULT.json',result);return
    if a.mode=='inspect':
        if a.root and (a.root/'STUDY.json').exists():print(raw(read(a.root/'STUDY.json')).decode())
        else:
            require(a.descriptor is not None,'DESCRIPTOR_REQUIRED');d=read(a.descriptor)
            print(raw(dict(mode='inspect',descriptor=d,manifest_sha256=sha((a.descriptor.parent/'manifest.json').read_bytes()),P0=None,capacity='NOT_IMPLIED_BY_DATA_PUBLICATION')).decode())
        return
    from .receiver import selected
    descriptor=a.descriptor or selected(a.index,a.subject)
    require(a.root is not None and a.output is not None and a.runtime is not None,'RUN_PATHS_REQUIRED')
    spec=read(a.root/'RUN_SPEC.json') if a.mode=='resume' else run_spec(descriptor,a.run_id,mode=a.mode,condition=a.condition,view=a.view,stage_plan=read(a.stage_plan) if a.stage_plan else None,prefix_binding=read(a.prefix_binding) if a.prefix_binding else None)
    result=run(descriptor,a.root,a.output,a.runtime,spec=spec,resume=a.mode=='resume',replay=a.replay)
    save(a.output/'OWNER_RESULT.json',result);print(raw(result).decode())
if __name__=='__main__':main()
