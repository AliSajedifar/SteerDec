"""Durable single-map planning with one atomic, model-authored correction."""
from pathlib import Path
from time import perf_counter
from .contract import raw,decode,sha,identity,require,validate_catalog,validate_assignment,input_check
from .study import validate,expected_authorization,LIMITS
from .model import request
from . import repair as transaction
from experiments.initializer_repair.runner import integrity_failure
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from steerdec.study_progress import notify

def _point(name):pass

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
                for k in ('request','native','completion','validation','transaction','application','binding'):
                    if step.get(k):get(root,step[k])
            for ref in state['events']:get(root,ref)
            for p in state['projects'].values():
                for k in ('catalog','initializer','first_validation','final_validation'):
                    if p.get(k):get(root,p[k])
            if state['sealed']:require(not recovered['torn_tail'],'SEALED_TORN_TAIL');return state
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:
                state=dict(claim=identity(claim),sealed=False,steps={},events=[],shared_integrity_failure=None,
                    projects={n:dict(sealed=False,catalog=None,A_status=None,A_correction_used=False,correction_used=False,
                        correction_route=None,initializer=None,first_validation=None,final_validation=None,failure=None) for n in study['project_order']})
            def save():writer.append('checkpoint',state)
            save()

            def interpret(st):
                if st.get('validation'):return get(root,st['validation'])
                validation_tick=perf_counter()
                name=st['project'];p=state['projects'][name];plan=study['projects'][name]
                c=get(root,st['completion']);cat=get(root,p['catalog']) if p['catalog'] else None
                binding=get(root,st['binding'])
                require(binding['source_identity']==source_identity and binding['plan_identity']==identity(plan) and binding['catalog_identity']==(identity(cat) if cat else None),'STEP_CURRENT_BINDING')
                require(binding['request_identity']==identity(get(root,st['request'])) and binding['slot']==(name+'/SHARED_CORRECTION' if st['is_repair'] else st['id']),'STEP_REQUEST_SLOT_BINDING')
                if not c['usable']:
                    v=dict(status='PROVIDER_'+c['status'].upper(),repairable=False,mechanically_valid=False,
                        failure_scope='SHARED_INTEGRITY' if integrity_failure(c) else 'LOCAL_PROVIDER')
                elif st['stage']=='A':v=validate_catalog(c['text'],plan)
                elif st['stage']=='DELTA':
                    if st.get('application'):v=get(root,st['application'])
                    else:
                        tx=get(root,st['transaction']);req=get(root,st['request'])
                        application_tick=perf_counter();v=transaction.apply(c['text'],plan,cat,tx,request_binding=identity(req),expected_source_binding=source_identity,expected_slot=name+'/SHARED_CORRECTION')
                        # Persist one immutable application result before publishing
                        # any accepted initializer. Recovery never applies to a child.
                        st['application']=put(root,v);st['application_seconds']=perf_counter()-application_tick;save();_point('after_patch_persistence')
                else:v=validate_assignment(c['text'],plan,cat)
                st.update(validation=put(root,v),status=v['status'],validation_seconds=perf_counter()-validation_tick)
                if integrity_failure(c):state['shared_integrity_failure']='PROVIDER_INTEGRITY_FAILURE:'+c['status']
                elif not c['usable']:p['failure']='LOCAL_PROVIDER_FAILURE:'+c['status']
                save();return v

            for st in state['steps'].values():
                if st['status']=='RESERVED':
                    if st.get('completion'):
                        try:interpret(st)
                        except ValueError as exc:state['shared_integrity_failure']='RECOVERY_BINDING:'+str(exc);st['status']='INTEGRITY_FAILURE';save()
                    else:st['status']='AMBIGUOUS_CHARGED';state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_NOT_REISSUED';save()
                elif st['status']=='PREPARING':
                    st['status']='BLOCKED_UNISSUED';state['projects'][st['project']]['failure']='INTERRUPTED_PREFLIGHT';save()

            def call(name,stage,repair=None,tx=None):
                p=state['projects'][name];plan=study['projects'][name];sid=name+'/'+('CORRECTION' if repair is not None or tx is not None else stage)
                if sid in state['steps']:
                    st=state['steps'][sid]
                    return get(root,st['validation']) if st.get('validation') else dict(status=st['status'],repairable=False)
                st=dict(id=sid,project=name,stage=stage,is_repair=repair is not None or tx is not None,status='PREPARING',reserved=False,physical_starts=0)
                if tx is not None:st['transaction']=put(root,tx)
                state['steps'][sid]=st;save();tick=perf_counter()
                failure=state['shared_integrity_failure'] or p['failure']
                if failure:st.update(status='BLOCKED_UNISSUED',reason=failure,host_seconds=perf_counter()-tick);save();return dict(status=st['status'],repairable=False)
                closed=sum(x['sealed'] for x in state['projects'].values())
                notify(progress,'phase',phase=name+' / '+stage,task='Qualify exact request before reserving one start',
                    detail=f'Projects closed {closed}/4; current {name}; unissued projects {3-closed}. Planner starts {sum(s["reserved"] for s in state["steps"].values())}/12; optimizer authority 0.')
                cat=get(root,p['catalog']) if p['catalog'] else None
                try:
                    client,acc,gate=resources.planner(plan,output)
                    req=request(plan,stage,acc,catalog=cat,repair=repair,transaction=tx)
                    st['request']=put(root,req.payload)
                    st['binding']=put(root,dict(source_identity=source_identity,plan_identity=identity(plan),catalog_identity=identity(cat) if cat else None,
                        request_identity=identity(req.payload),slot=name+'/SHARED_CORRECTION' if st['is_repair'] else sid,
                        original_raw_sha256=sha(repair['original_response'].encode()) if repair else tx['original_raw_sha256'] if tx else None,
                        original_validation_identity=identity(repair['validation']) if repair else tx['validation_identity'] if tx else None,
                        transaction_identity=tx['transaction_identity'] if tx else None));save()
                    receipt,grammar=gate.check(plan,stage,req,catalog=cat,transaction=tx)
                    st['native']=put(root,receipt);exact(root/'grammars'/(receipt['grammar_sha256']+'.gbnf'),grammar)
                except Exception as exc:
                    reason=type(exc).__name__+': '+str(exc);st.update(status='PREFLIGHT_UNISSUED',reason=reason,host_seconds=perf_counter()-tick);p['failure']=reason
                    if isinstance(exc,OSError) or any(x in reason for x in ('IDENTITY','DIGEST','HASH','BINDING','PINNED','IMMUTABLE','SHORT_FILE')):state['shared_integrity_failure']=reason
                    save();return dict(status=st['status'],repairable=False)
                require(sum(s['reserved'] for s in state['steps'].values())<12,'PLANNER_GLOBAL_CAP')
                require(sum(s['reserved'] for s in state['steps'].values() if s['project']==name)<3,'PLANNER_PROJECT_CAP')
                st.update(status='RESERVED',reserved=True);save();_point('after_reservation');http_tick=perf_counter()
                def record(event,**data):
                    if event=='transport_start':st['physical_starts']+=1;require(st['physical_starts']==1,'ONE_PHYSICAL_START_PER_SLOT')
                    state['events'].append(put(root,dict(step=sid,event=event,values=data)));save()
                try:
                    c=client.complete(req,sid,record,expected_digest=plan['model_profile']['model_digest'])
                    completion=dict(text=c.content,status=c.status,usable=c.usable,terminal_failure=c.terminal_failure,details=decode(c.details_json))
                    st.update(completion=put(root,completion),provider_seconds=perf_counter()-http_tick,host_seconds=perf_counter()-tick);save();_point('after_completion')
                    return interpret(st)
                except Exception as exc:
                    st.update(status='RESERVED' if st.get('completion') else 'AMBIGUOUS_CHARGED',reason=type(exc).__name__+': '+str(exc))
                    state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_OR_DURABILITY';save();return dict(status=st['status'],repairable=False)

            for name in study['project_order']:
                p=state['projects'][name];plan=study['projects'][name]
                if p['sealed']:continue
                checked=input_check(plan)
                if checked['status']=='CONFIRMED_INPUT_DEFECT':p['failure']='INPUT_DEFECT:'+checked['reason'];save()
                if p['A_status'] is None:
                    a=call(name,'A')
                    if p['A_correction_used'] or (a.get('repairable') and not p['correction_used'] and not state['shared_integrity_failure']):
                        if not p['A_correction_used']:
                            p.update(A_correction_used=True,correction_used=True,correction_route='A_FULL');save();_point('after_correction_intent')
                        original=get(root,state['steps'][name+'/A']['completion'])['text']
                        a=call(name,'A',repair=dict(validation=a,original_response=original))
                    p['A_status']=a['status']
                    if a['status']=='VALID_CATALOG':p['catalog']=put(root,a)
                    save();_point('after_A_binding')
                if p['catalog']:
                    first=call(name,'B');p['first_validation']=put(root,first);p['first_status']=first['status'];save()
                    final=first
                    b_repair=p['correction_route'] in ('DELTA','FULL')
                    if b_repair or (first.get('repairable') and not p['correction_used'] and not state['shared_integrity_failure']):
                        if not b_repair:
                            p.update(correction_used=True,correction_route='DELTA' if first.get('has_unique_complete_base') else 'FULL');save();_point('after_correction_intent')
                        original=get(root,state['steps'][name+'/B']['completion'])['text'];cat=get(root,p['catalog'])
                        if p['correction_route']=='DELTA':
                            sid=name+'/CORRECTION';st=state['steps'].get(sid)
                            tx=get(root,st['transaction']) if st and st.get('transaction') else transaction.bind(plan,cat,original,first,slot=name+'/SHARED_CORRECTION',source_binding=source_identity)
                            final=call(name,'DELTA',tx=tx)
                        else:final=call(name,'B',repair=dict(validation=first,original_response=original))
                    p['final_validation']=put(root,final);p['status']=final['status']
                    if final['status']=='VALID_INITIALIZER':p['initializer']=put(root,final);save();_point('after_initializer')
                else:p.update(first_status='UNAVAILABLE_CATALOG',status='UNAVAILABLE_CATALOG')
                p['sealed']=True;save();_point('project_sealed')
            state['sealed']=True;require(sum(s['reserved'] for s in state['steps'].values())<=12,'FINAL_PLANNER_CAP');save();_point('after_global_seal')
            notify(progress,'planning_sealed',phase='ALL FOUR PROJECTS SEALED',task='Accepted-only diagnostics and future P0 export; no optimizer authority',
                detail='Reserved starts '+str(sum(s['reserved'] for s in state['steps'].values()))+'/12; unused allowance stays unused.')
            return state
