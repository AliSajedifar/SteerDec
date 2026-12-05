"""Shared A, independent B branches, durable reservation and local-failure recovery."""
from pathlib import Path
from time import perf_counter
from .contract import raw,decode,sha,identity,require,validate_catalog,validate_assignment,input_check
from .study import validate,expected_authorization,MODES,LIMITS
from .model import request
from experiments.bounded_revision.runner import integrity_failure as inherited_integrity_failure
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from steerdec.study_progress import notify

def _point(name):pass

def integrity_failure(completion):
    details=completion.get('details') or {}
    # An acknowledged transport-failure receipt can still describe an unknown
    # generation. It is charged and closes the shared dispatch scope.
    if any(p.get('ambiguous_generation') is True for p in details.get('physical_requests',[]) if type(p) is dict):return True
    return inherited_integrity_failure(completion)

def interpret(plan,stage,completion,catalog,mode):
    if not completion['usable']:
        return dict(status='PROVIDER_'+completion['status'].upper(),repairable=False,mechanically_valid=False,
            failure_scope='SHARED_INTEGRITY' if integrity_failure(completion) else 'LOCAL_PROVIDER',raw_provider_status_preserved=True)
    return validate_catalog(completion['text'],plan) if stage=='A' else validate_assignment(completion['text'],plan,catalog,mode)

def plan_or_resume(study,prepared,authorization,root,output,*,resources,source_identity,progress=None):
    validate(study);require(authorization==expected_authorization(study),'OWNER_AUTHORIZATION')
    for n,p in study['projects'].items():require(sha(prepared[n])==p['prepared_sha256'],'PREPARED_INPUT_IDENTITY:'+n)
    root=Path(root);root.mkdir(parents=True,exist_ok=True);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    claim=dict(study_identity=identity(study),authorization=authorization,source_identity=source_identity)
    exact(root/'claim.json',raw(claim));path=root/'planning.jsonl'
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state:
            require(state['claim']==identity(claim),'PLANNING_CLAIM')
            for step in state['steps'].values():
                for key in ('request','native','completion','validation'):
                    if step.get(key):get(root,step[key])
            for ref in state['events']:get(root,ref)
            for project in state['projects'].values():
                if project.get('catalog'):get(root,project['catalog'])
                for pipe in project['pipelines'].values():
                    if pipe.get('initializer'):get(root,pipe['initializer'])
            if state['sealed']:require(not recovered['torn_tail'],'SEALED_TORN_TAIL');return state
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:
                state=dict(claim=identity(claim),sealed=False,steps={},events=[],shared_integrity_failure=None,
                    projects={n:dict(sealed=False,catalog=None,A_correction_used=False,A_status=None,A_failure=None,
                        pipelines={m:dict(sealed=False,correction_used=False,initializer=None,failure=None) for m in study['b_order'][n]}) for n in study['project_order']})
            def save():writer.append('checkpoint',state)
            def progress_row(project,mode,stage,task):
                pipes=[p for j in state['projects'].values() for p in j['pipelines'].values()]
                closed=sum(p['sealed'] for p in pipes)
                notify(progress,'phase',phase=project+' / '+mode+' / '+stage,task=task,
                    detail=f'Initializer attempts closed {closed}/12; running {int(not state["sealed"])}; unissued {12-closed-int(not state["sealed"])}. Allowances are ceilings.')
            save()
            # A reply is always durably written before it can be interpreted.
            for step in state['steps'].values():
                project=state['projects'][step['project']];pipe=project['pipelines'].get(step['mode'])
                if step['status']=='RESERVED':
                    if step.get('completion'):
                        c=get(root,step['completion']);cat=get(root,project['catalog']) if project['catalog'] else None
                        v=interpret(study['projects'][step['project']],step['stage'],c,cat,step['mode'])
                        step.update(validation=put(root,v),status=v['status'])
                        if integrity_failure(c):state['shared_integrity_failure']='RECOVERED_PROVIDER_INTEGRITY_FAILURE'
                    else:
                        step['status']='AMBIGUOUS_CHARGED';state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_NOT_REISSUED'
                    save()
                elif step['status']=='PREPARING':
                    step['status']='BLOCKED_UNISSUED'
                    if pipe:pipe['failure']='INTERRUPTED_PREFLIGHT'
                    else:project['A_failure']='INTERRUPTED_PREFLIGHT'
                    save()

            def step_call(name,mode,stage,repair=None):
                project=state['projects'][name];pipe=project['pipelines'].get(mode);plan=study['projects'][name]
                sid=name+'/'+('COMMON_A' if stage=='A' else mode+'_B')+('_CORRECTION' if repair is not None else '')
                if sid in state['steps']:
                    st=state['steps'][sid];return get(root,st['validation']) if st.get('validation') else dict(status=st['status'],repairable=False)
                st=dict(id=sid,project=name,mode=mode,stage=stage,is_repair=repair is not None,status='PREPARING',reserved=False,physical_starts=0)
                state['steps'][sid]=st;save();tick=perf_counter()
                failure=state['shared_integrity_failure'] or (pipe['failure'] if pipe else project['A_failure'])
                if failure:
                    st.update(status='BLOCKED_UNISSUED',reason=failure,host_seconds=perf_counter()-tick);save();return dict(status=st['status'],repairable=False)
                progress_row(name,mode,stage,'Qualify exact request before reserving one start')
                cat=get(root,project['catalog']) if project['catalog'] else None
                try:
                    client,acc,gate=resources.planner(plan,output);req=request(plan,stage,acc,catalog=cat,mode=mode,repair=repair)
                    st['request']=put(root,req.payload);save()
                    receipt,grammar=gate.check(plan,stage,req,catalog=cat,mode=mode)
                    st['native']=put(root,receipt);exact(root/'grammars'/(receipt['grammar_sha256']+'.gbnf'),grammar)
                except Exception as exc:
                    reason=type(exc).__name__+': '+str(exc);st.update(status='PREFLIGHT_UNISSUED',reason=reason,host_seconds=perf_counter()-tick)
                    if pipe:pipe['failure']=reason
                    else:project['A_failure']=reason
                    if isinstance(exc,OSError) or any(x in reason for x in ('IDENTITY','DIGEST','HASH','BINDING','PINNED','UNQUALIFIED_RUNTIME','IMMUTABLE','SHORT_FILE')):state['shared_integrity_failure']=reason
                    save();return dict(status=st['status'],repairable=False)
                require(sum(s['reserved'] for s in state['steps'].values())<28,'PLANNER_GLOBAL_CAP')
                local=[s for s in state['steps'].values() if s['project']==name]
                require(sum(s['reserved'] for s in local)<7-2*int(project['A_correction_used']),'PLANNER_PROJECT_CAP')
                st.update(status='RESERVED',reserved=True);save();_point('after_reservation');http_tick=perf_counter()
                def record(event,**data):
                    if event=='transport_start':st['physical_starts']+=1;require(st['physical_starts']==1,'ONE_PHYSICAL_START_PER_SLOT')
                    state['events'].append(put(root,dict(step=sid,event=event,values=data)));save()
                try:
                    c=client.complete(req,sid,record,expected_digest=plan['model_profile']['model_digest'])
                    completion=dict(text=c.content,status=c.status,usable=c.usable,terminal_failure=c.terminal_failure,details=decode(c.details_json))
                    st.update(completion=put(root,completion),provider_seconds=perf_counter()-http_tick,host_seconds=perf_counter()-tick);save();_point('after_completion')
                    v=interpret(plan,stage,completion,cat,mode);st.update(validation=put(root,v),status=v['status'])
                    if integrity_failure(completion):state['shared_integrity_failure']='PROVIDER_INTEGRITY_FAILURE:'+completion['status']
                    elif not completion['usable']:
                        if pipe:pipe['failure']='LOCAL_PROVIDER_FAILURE:'+completion['status']
                        else:project['A_failure']='LOCAL_PROVIDER_FAILURE:'+completion['status']
                    save();return v
                except Exception as exc:
                    st.update(status='RESERVED' if st.get('completion') else 'AMBIGUOUS_CHARGED',reason=type(exc).__name__+': '+str(exc))
                    state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_OR_DURABILITY';save();return dict(status=st['status'],repairable=False)

            def run_stage(name,mode,stage):
                project=state['projects'][name];pipe=project['pipelines'].get(mode)
                first=step_call(name,mode,stage)
                used=project['A_correction_used'] if stage=='A' else pipe['correction_used']
                available=not project['A_correction_used'] and (stage=='A' or not pipe['correction_used'])
                if used or (first.get('repairable') and available and not state['shared_integrity_failure']):
                    if not used:
                        if stage=='A':project['A_correction_used']=True
                        else:pipe['correction_used']=True
                        save();_point('after_correction_intent')
                    sid=name+'/'+('COMMON_A' if stage=='A' else mode+'_B')
                    original=get(root,state['steps'][sid]['completion'])['text']
                    return step_call(name,mode,stage,dict(validation=first,original_response=original))
                return first

            for name in study['project_order']:
                project=state['projects'][name]
                if project['sealed']:continue
                checked=input_check(study['projects'][name])
                if checked['status']=='CONFIRMED_INPUT_DEFECT':project['A_failure']='INPUT_DEFECT:'+checked['reason'];save()
                if not project['catalog'] and project['A_status'] is None:
                    cat=run_stage(name,'COMMON_A','A');project['A_status']=cat['status']
                    if cat['status']=='VALID_CATALOG':project['catalog']=put(root,cat)
                    save();_point('after_A_binding')
                for mode in study['b_order'][name]:
                    pipe=project['pipelines'][mode]
                    if pipe['sealed']:continue
                    if project['catalog']:
                        initial=run_stage(name,mode,'B')
                        if initial['status']=='VALID_INITIALIZER':pipe['initializer']=put(root,initial);save();_point('after_initializer')
                        pipe['status']=initial['status']
                    else:pipe['status']='UNAVAILABLE_COMMON_A';pipe['failure']=project['A_failure'] or project['A_status']
                    pipe['catalog']=project['catalog'];pipe['common_A_correction_consumes_slot']=project['A_correction_used']
                    pipe['sealed']=True;save();_point('pipeline_sealed')
                project['valid_modes']=[m for m in MODES if project['pipelines'][m]['initializer']]
                project['sealed']=True;save()
            state['sealed']=True
            state['downstream_eligible']=bool(state['projects'][study['downstream_project']]['valid_modes'] and not state['shared_integrity_failure'])
            require(sum(s['reserved'] for s in state['steps'].values())<=28,'FINAL_PLANNER_CAP');save();_point('after_global_seal')
            notify(progress,'planning_sealed',phase='ALL PROJECTS SEALED',task='All twelve initializer attempts closed before diagnostics or R2',science_closed=False,
                detail='Reserved starts '+str(sum(s['reserved'] for s in state['steps'].values()))+'/28; unused allowance is not remaining work.')
            return state
