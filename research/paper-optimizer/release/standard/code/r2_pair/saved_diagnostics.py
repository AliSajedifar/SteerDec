"""Self-contained byte-faithful journal/artifact export; no recovery or scoring."""
import base64
from pathlib import Path
from .common import sha

def capture(root, *, references=False, timings=None):
    from steerdec.verifier_refinement import read_journal
    from .native_export import file_identity, resolve, phase
    root=Path(root);arms={};errors=[]
    for arm in sorted((root/'arms').glob('*')):
        if not arm.is_dir():continue
        files={};exceptions=[];failure=None
        for path in sorted(arm.rglob('*')):
            if not path.is_file() or path.name.endswith(('.lock','.part')):continue
            name=path.relative_to(arm).as_posix()
            if references:
                with phase(timings,'evidence_read_hash'):
                    record=file_identity(resolve(root,path.relative_to(root).as_posix()))
                files[name]=dict(**record,encoding='external-reference-v1')
            else:
                with phase(timings,'evidence_read_hash'):
                    body=path.read_bytes();record=dict(bytes=len(body),sha256=sha(body))
                with phase(timings,'raw_body_encoding'):
                    files[name]=dict(**record,encoding='base64',data=base64.b64encode(body).decode('ascii'))
        try:
            _,state=read_journal(arm/'campaign.jsonl')
            for project,p in state['projects'].items():
                for r in p.get('rounds',[]):
                    for key in ('integrity_error','failure','integrity_traceback'):
                        if r.get(key):exceptions.append(dict(project=project,round=r['number'],stage=r['stages'][-1]['name'] if r.get('stages') else None,field=key,value=r[key]))
            history=state.get('continuation_history',[])
        except Exception as exc:
            failure=type(exc).__name__+': '+str(exc);history=[]
            errors.append(dict(arm=arm.name,error=failure))
        arms[arm.name]=dict(files=files,exceptions=exceptions,read_error=failure,continuation_history=history)
    return dict(version='r2-reference-diagnostics-v1' if references else 'r2-disconnected-diagnostics-v1',encoding='external authenticated references; explicit root required' if references else 'base64 of exact original bytes; SHA-256 for each member',arms=arms,errors=errors,
                model_calls=0,candidate_scans=0,metric_recomputation=0)

def messages(diagnostics):
    rows=[a+': '+str(e['stage'])+' '+e['field']+': '+e['value']
          for a,v in diagnostics['arms'].items() for e in v['exceptions'] if e['field']!='integrity_traceback']
    for a,v in diagnostics['arms'].items():
        for h in v['continuation_history']:
            r=h['original_round']
            rows.append(a+': PRESERVED_PARENT_FAILURE '+r['stages'][-1]['name']+' '+r['integrity_error'])
    return rows
