"""Saved structural import; provider boundary is R2 only, never initialization."""
import argparse,time
from pathlib import Path
from va.common import ROOT,read,raw,save,exact,require
from .contract import run_spec,evidence

def provider(runtime,output):
    from r2_pair.cli import provider as maintained
    return maintained(runtime,output)

def run(descriptor,study,output,runtime,*,spec,resume=False,provider_factory=None,runtime_root=None):
    from va.report import export
    study=Path(study);output=Path(output);descriptor=Path(descriptor)
    require(run_spec(descriptor,study.name)==spec,'STRUCTURAL_RUN_SPEC_CHANGED')
    if study.exists() and any(study.iterdir()) and not resume:raise ValueError('EXISTING_RUN_REQUIRES_EXPLICIT_RESUME')
    study.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    from steerdec.v3_journal import writer_lock
    with writer_lock(study/'study'):
        exact(study/'RUN_SPEC.json',spec)
        state=read(study/'STUDY.json') if (study/'STUDY.json').exists() else dict(status='NOT_STARTED',spec=spec,r2_entry_started=False,initializer_entry_started=False)
        if state['status'] in ('COMPLETE','AMBIGUOUS','CAPACITY_BLOCKED'):return export(study,output)
        if resume and state.get('r2_entry_started') and not any((study/'r2/arms').glob('*/campaign.jsonl')):
            state.update(status='AMBIGUOUS',failure='MISSING_DURABLE_R2_WORK_AFTER_ENTRY_NO_REDISPATCH');save(study/'STUDY.json',state);return export(study,output)
        resources=None;token=None
        try:
            from va.receiver import admit
            if not (study/'admission.json').exists():exact(study/'admission.json',admit(descriptor,study/'admission',runtime_root=runtime_root))
            e=evidence(descriptor);exact(study/'MODEL_EVIDENCE.json',e);exact(study/'CONSUMPTION_PROFILE.json',e['consumption_profile'])
            from .data import prepare
            manifest,source=prepare(descriptor,study,spec,runtime_root=runtime_root)
            from va.channel import bind,NativeGate,focus_language
            token=bind(e)
            from r2_pair.runner import run_pair
            # run_pair opens this only for scientifically open work; complete
            # journals are exported without model setup on explicit resume.
            def open_provider():
                nonlocal resources
                resources=(provider_factory or (lambda:provider(runtime,output)))()
                client,accounting,native,close=resources[:4]
                gate=NativeGate(focus_language().NativeGate(native.converter,native.vocabulary,study/'native'))
                return client,accounting,gate,close
            state.update(status='R2_ENTERED',r2_entry_started=True,R2_entry_at=time.time(),P0_id=spec['P0_record_hash']);save(study/'STUDY.json',state)
            result=run_pair(manifest,study/'r2',resume=resume and (study/'r2/PAIR.json').exists(),provider_factory=open_provider,source=source,release_provider=False)
            state.update(status=result['status'],R2_result=result)
        except BaseException as exc:
            state.update(status='PARTIAL',failure=type(exc).__name__+': '+str(exc))
            if hasattr(exc,'r2_provisioning_diagnostics'):state['provisioning_failure']=exc.r2_provisioning_diagnostics
        finally:
            if token is not None:
                from va.channel import reset
                reset(token)
            if resources:
                try:resources[3]()
                except BaseException as exc:state['cleanup_error']=str(exc)
            save(study/'STUDY.json',state)
        return export(study,output)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['live_model','resume','export','inspect'])
    p.add_argument('--descriptor',type=Path);p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path)
    p.add_argument('--runtime',type=Path);p.add_argument('--run-id');a=p.parse_args()
    if a.mode=='inspect':print(raw(read(a.root/'STUDY.json')).decode());return
    if a.mode=='export':
        from va.report import export
        result=export(a.root,a.output)
    else:
        spec=run_spec(a.descriptor,a.run_id or a.root.name)
        result=run(a.descriptor,a.root,a.output,a.runtime,spec=spec,resume=a.mode=='resume')
    save(a.output/'OWNER_RESULT.json',result);print(raw(result).decode())

if __name__=='__main__':main()
