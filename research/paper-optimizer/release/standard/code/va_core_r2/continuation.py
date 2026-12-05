"""Explicit, authenticated continuation of one saved unreserved preparation fault.

The original Drive root remains read-only. A separate continuation root retains
its full failed journal and appends a labelled recovery revision, never a reset.
"""
import argparse,copy,shutil,io,zipfile
from pathlib import Path
from va.common import ROOT,read,raw,sha,save,exact,require

REVISION='CORE5-R2-UNRESERVED-NULL-ASSESSMENT-CONTINUATION-1'
PARENT_ID='va-b6-core5-r2-1730-v1'
ARM='jpetstore--CPU_STRUCTURAL'

def binding():return read(ROOT/'continuation/BINDING.json')

def authenticate_arm(arm,b):
    from steerdec import verifier_refinement as engine
    arm=Path(arm)
    actual={p.relative_to(arm).as_posix():sha(p.read_bytes()) for p in arm.rglob('*') if p.is_file() and not p.name.endswith('.lock')}
    for n,h in b['arm_files'].items():
        require((arm/n).is_file(),'MISSING_SAVED_EVIDENCE:'+str(arm/n))
        require(actual.get(n)==h,'SAVED_EVIDENCE_CHANGED:'+n)
    require(actual==b['arm_files'],'SAVED_ARM_HAS_UNREGISTERED_WORK')
    recovered,state=engine.read_journal(arm/'campaign.jsonl')
    require(not recovered['torn_tail'] and len(recovered['events'])==20,'SAVED_JOURNAL_PREFIX')
    require(state['binding']==b['arm_binding'],'SAVED_ARM_BINDING')
    for line in (arm/'campaign.jsonl').read_bytes().splitlines():
        from steerdec.v3_journal import _decode
        event=_decode(line)
        for ref in event['payload']['projects'].values():engine.get(arm,ref)
        for ref in event['payload']['tables'].values():engine.get(arm,ref)
    p=state['projects']['jpetstore'];r=p['rounds'][-1];s=r['stages'][-1]
    require(state['status']=='COMPLETE' and state['stop']=='INTEGRITY_ERROR' and p['status']=='INTEGRITY_ERROR','SAVED_FAILURE_STATUS')
    require(state['new_starts']==p['new_starts']==1 and state['fresh_scans']==p['fresh_scans']==1,'SAVED_CHARGES')
    require(state['commits']==p['commits']==p['edits']==0 and len(p['states'])==1 and len(p['rounds'])==1,'SAVED_UNCHANGED_P0')
    require(r['integrity_error']=="AttributeError: 'NoneType' object has no attribute 'get'" and r['status']=='BLOCKED_INTEGRITY','EXACT_DEMONSTRATED_FAILURE')
    require([x['name'] for x in r['stages']]==['draft','refinement_1'],'SAVED_STAGE_SEQUENCE')
    require(s['reservation_status']=='NOT_RESERVED' and s['physical_starts']==0 and not s.get('request') and not s.get('completion'),'NO_REFINEMENT_RESERVATION')
    tables=engine.load_tables(arm,state,{})
    require(len(tables)==1 and r['incumbent_table'] is None and r['pending'] is None,'SAVED_NEGATIVE_NO_INCUMBENT')
    t=next(iter(tables.values()));d=r['stages'][0]
    require(t['complete'] and t['domain_exhausted'] and t['selected'] is None and len(t['candidates'])==91,'EXACT_COMPLETE_NEGATIVE_TABLE')
    require(d['status']=='COMPLETE' and d['physical_starts']==1 and d['assessment']['table_hash']==t['candidate_table_hash'],'SAVED_COMPLETED_DRAFT')
    def refs(v):
        if isinstance(v,dict):
            if set(v)=={'member','sha256'}:engine.get(arm,v)
            else:
                for x in v.values():refs(x)
        elif isinstance(v,list):
            for x in v:refs(x)
    refs(p)
    return recovered,state

def source_compatibility(b):
    for n,pair in b['source_compatibility'].items():
        require(sha((ROOT/n).read_bytes())==pair['after'],'CONTINUATION_CODE_BINDING:'+n)

def authenticate_parent(parent,b):
    require(parent.name==PARENT_ID,'CONTINUATION_PARENT_ID')
    source_compatibility(b)
    for n,h in b['parent_json_bindings'].items():
        path=parent/n;require(path.is_file(),'MISSING_SAVED_EVIDENCE:'+str(path))
        require(sha(raw(read(path)))==h,'PARENT_RECORD_CHANGED:'+n)
    for n in b['unstarted']:
        require(not (parent/n).exists() or not any((parent/n).iterdir()),'SUBJECT_ALREADY_HAS_WORK:'+n)
    authenticate_arm(parent/'jpetstore/r2/arms'/ARM,b)
    manifest=read(parent/'jpetstore/prepared/pair_data/CAMPAIGN.json')
    prepared=parent/'jpetstore/prepared'
    for n,h in {**manifest['engine_sources'],**manifest['maintenance_sources'],**manifest['b6_sources']}.items():
        require((prepared/n).is_file() and sha((prepared/n).read_bytes())==h,'PARENT_PREPARED_SOURCE:'+n)
    for row in manifest['arms']:
        require(sha((prepared/row['member']).read_bytes())==row['sha256'],'PARENT_PREPARED_INPUT')
    for n,key in [('P0.jsonl','p0_sha256'),('METRICS.jsonl','initial_metrics_sha256'),('BOUNDARY_SIDECAR.json','boundary_sidecar_sha256')]:
        require(sha((prepared/'pair_data'/n).read_bytes())==manifest[key],'PARENT_PREPARED_BINDING:'+n)
    return manifest

def activate(arm,b):
    """Append one explicit recovery revision, retaining every prior byte/status."""
    from steerdec import verifier_refinement as engine
    from steerdec.v3_journal import JournalWriter,writer_lock
    arm=Path(arm)
    with writer_lock(arm/'campaign.jsonl'):
        recovered,state=engine.read_journal(arm/'campaign.jsonl')
        if state.get('continuation_history'):
            require(state['continuation_history'][0]['authorization_sha256']==sha(raw(b)),'CONTINUATION_AUTHORIZATION_CHANGED')
            return
        authenticate_arm(arm,b)
        p=state['projects']['jpetstore'];r=p['rounds'][-1]
        history=dict(revision=REVISION,authorization_sha256=sha(raw(b)),parent_result_sha256=b['parent_result_sha256'],
            original_status=state['status'],original_stop=state['stop'],original_project_status=p['status'],
            original_round=copy.deepcopy(r),original_journal_sha256=b['arm_files']['campaign.jsonl'],
            historical_starts=1,historical_scans=1,new_starts_ceiling=224,project_remaining_starts=44,
            policy='Explicit new continuation revision; old failure is immutable history, no reservation/response/table replay.')
        state['continuation_history']=[history]
        # The active projection resumes the last pre-fault stage boundary. The
        # exact failed round remains above and in the unchanged journal prefix.
        r.pop('integrity_error');r.pop('integrity_traceback',None);r['stages']=r['stages'][:-1]
        r['status']='OPEN';r['unissued_continuation']=REVISION;r.pop('_clock',None)
        p['status']='READY';state['status']='RUNNING';state['stop']=None
        with JournalWriter(arm/'campaign.jsonl',recovered=recovered) as writer:engine.checkpoint(arm,state,writer)

def prepare(parent,root,plan):
    b=binding();parent=Path(parent);root=Path(root)
    require(root.resolve()!=parent.resolve() and not root.resolve().is_relative_to(parent.resolve()),'ORIGINAL_ROOT_IS_READ_ONLY')
    require(root.name==PARENT_ID and root.parent.name=='va-core5-r2-continuation-1','EXPLICIT_CONTINUATION_ROOT_REQUIRED')
    authenticate_parent(parent,b)
    require(plan==read(parent/'BATCH_PLAN.json'),'EXACT_ORIGINAL_PLAN')
    marker=root/'CONTINUATION.json'
    if marker.exists():
        require(read(marker)==b,'CONTINUATION_BINDING_CHANGED')
        return
    require(not root.exists() or not any(root.iterdir()),'PARTIAL_CONTINUATION_COPY_REQUIRES_INSPECTION_NO_DISPATCH')
    root.mkdir(parents=True)
    # Copy is local to the new Drive lineage. No writes touch the failed root.
    shutil.copytree(parent/'jpetstore',root/'jpetstore',ignore=shutil.ignore_patterns('*.lock'))
    exact(root/'PARENT_BATCH.json',read(parent/'BATCH.json'))
    exact(root/'PARENT_STUDY.json',read(parent/'jpetstore/STUDY.json'))
    exact(root/'BATCH_PLAN.json',plan)
    activate(root/'jpetstore/r2/arms'/ARM,b)
    state=copy.deepcopy(read(parent/'BATCH.json'))
    state.update(status='CONTINUATION_READY',continuation=dict(revision=REVISION,parent_root=str(parent),parent_result_sha256=b['parent_result_sha256'],
        historical_starts=1,historical_scans=1,maximum_new_starts=224,prior_status=state['status'],prior_stop_reason=state['stop_reason']))
    entry=state['subjects']['jpetstore'];entry.update(status='CONTINUATION_AUTHORIZED',study_root=str(root/'jpetstore'),output_root=str(root/'_results/jpetstore'),returncode=None)
    save(root/'BATCH.json',state)
    exact(marker,b)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['live_model','resume','export','inspect','evaluate-saved'])
    p.add_argument('--plan',type=Path);p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path);p.add_argument('--runtime',type=Path)
    a=p.parse_args()
    from va_batch import cli as batch
    from va_batch.report import export
    if a.mode in ('export','inspect','evaluate-saved'):
        if a.mode=='inspect':print(raw(read(a.root/'BATCH.json')).decode());return
        if a.mode=='evaluate-saved':
            plan=read(a.root/'BATCH_PLAN.json')
            for s in plan['subjects']:batch.evaluate_saved(a.root,plan,s)
        result=export(a.root,a.output)
    else:
        plan=read(a.plan);parent=a.root.parent.parent/PARENT_ID
        try:prepare(parent,a.root,plan)
        except Exception as exc:
            # This branch is before batch.run/provider creation. Preserve the
            # authenticated historical charge even when Drive state is missing.
            import traceback
            b=binding();prior=(ROOT/'continuation/PARENT_RESULT.zip').read_bytes()
            require(sha(prior)==b['parent_result_sha256'],'PARENT_RESULT_BYTES_CHANGED')
            failure=dict(stage='SAVED_STATE_AUTHENTICATION_OR_COPY_BEFORE_DISPATCH',error=type(exc).__name__+': '+str(exc),
                traceback=traceback.format_exc(),new_dispatches=0,new_scans=0,original_root_modified=False)
            counts=dict(total_starts=1,known_total_lower_bound=1,historical_R2_starts=1,historical_scans=1,new_starts_after_continuation=0,new_starts_ceiling=224,ceiling=225)
            files={'REPORT.md':('Continuation blocked before dispatch: '+failure['error']+'\nHistorical starts/scans: 1/1; new starts/scans: 0/0. Original failure remains unchanged.\n').encode(),
                   'CONTINUATION_FAILURE.json':raw(failure),'PARENT_RESULT.zip':prior}
            index=dict(status='BLOCKED_SAVED_STATE_AUTHENTICATION',plan=plan,counts=counts,continuation_failure=failure,
                       archive_member_hashes={n:sha(v) for n,v in files.items()})
            files['INDEX.json']=raw(index);a.output.mkdir(parents=True,exist_ok=True);target=a.output/'va_core5_r2_result.zip'
            with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
                for n,v in files.items():z.writestr(n,v)
            result=dict(status=index['status'],study_root=str(a.root),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=counts)
        else:result=batch.run(plan,a.root,a.output,a.runtime,resume=True)
    save(a.output/'OWNER_RESULT.json',result);print(raw(result).decode())

if __name__=='__main__':main()
