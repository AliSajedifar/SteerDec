"""Durable two-slot project-local planner. Interrupted dispatches are never retried."""
from pathlib import Path
from time import perf_counter
from .contract import raw,decode,sha,identity,require,validate_joint,input_check,catalog
from .study import validate,expected_authorization,LIMITS
from .model import request
from . import replacement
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
                for k in ('request','native','completion','validation','transaction','binding'):
                    if step.get(k):get(root,step[k])
            for ref in state['events']:get(root,ref)
            for p in state['projects'].values():
                for k in ('catalog','initializer','first_validation','final_validation'):
                    if p.get(k):get(root,p[k])
            if state['sealed']:require(not recovered['torn_tail'],'SEALED_TORN_TAIL');return state
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:
                state=dict(claim=identity(claim),sealed=False,steps={},events=[],shared_integrity_failure=None,
                    projects={n:dict(sealed=False,catalog=None,correction_used=False,correction_route=None,
                        initializer=None,first_validation=None,final_validation=None,failure=None) for n in study['project_order']})
            def save():writer.append('checkpoint',state)
            save()

            def prior(name):
                st=state['steps'][name+'/JOINT_PLAN']
                return get(root,st['request']),get(root,st['completion'])['text'],get(root,st['validation'])

            def interpret(st):
                if st.get('validation'):return get(root,st['validation'])
                tick=perf_counter();name=st['project'];plan=study['projects'][name];p=state['projects'][name]
                c=get(root,st['completion']);binding=get(root,st['binding']);req=get(root,st['request'])
                require(binding==dict(source_identity=source_identity,plan_identity=identity(plan),
                    evidence_identity=plan['joint_evidence']['identity'],request_identity=identity(req),slot=st['id'],
                    transaction_identity=get(root,st['transaction'])['identity'] if st.get('transaction') else None),'STEP_CURRENT_BINDING')
                if not c['usable']:
                    v=dict(status='PROVIDER_'+c['status'].upper(),repairable=False,mechanically_valid=False,
                        failure_scope='SHARED_INTEGRITY' if integrity_failure(c) else 'LOCAL_PROVIDER')
                elif st['is_repair']:
                    previous,body,validation=prior(name)
                    v=replacement.apply(c['text'],plan,get(root,st['transaction']),source_identity,previous,body,validation)
                else:v=validate_joint(c['text'],plan)
                st.update(validation=put(root,v),status=v['status'],validation_seconds=perf_counter()-tick)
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

            def call(name,stage,tx=None):
                p=state['projects'][name];plan=study['projects'][name];repair=stage=='FULL_PLAN_REPLACEMENT';sid=name+'/'+stage
                if sid in state['steps']:
                    st=state['steps'][sid]
                    return get(root,st['validation']) if st.get('validation') else dict(status=st['status'],repairable=False,mechanically_valid=False)
                st=dict(id=sid,project=name,stage=stage,is_repair=repair,status='PREPARING',reserved=False,physical_starts=0)
                state['steps'][sid]=st;save();tick=perf_counter()
                if state['shared_integrity_failure'] or p['failure']:
                    st.update(status='BLOCKED_UNISSUED',reason=state['shared_integrity_failure'] or p['failure']);save()
                    return dict(status=st['status'],repairable=False,mechanically_valid=False)
                notify(progress,'phase',phase=name+' / '+stage,task='Validate exact request before reserving one start',
                    detail='Planner starts '+str(sum(s['reserved'] for s in state['steps'].values()))+'/8; optimizer authority 0.')
                try:
                    if repair:
                        previous,body,validation=prior(name);replacement.verify(tx,plan,source_identity,previous,body,validation)
                        st['transaction']=put(root,tx)
                    client,acc,gate=resources.planner(plan,output);req=request(plan,stage,acc,transaction=tx)
                    st['request']=put(root,req.payload)
                    st['binding']=put(root,dict(source_identity=source_identity,plan_identity=identity(plan),evidence_identity=plan['joint_evidence']['identity'],
                        request_identity=identity(req.payload),slot=sid,transaction_identity=tx['identity'] if tx else None));save()
                    receipt,grammar=gate.check(plan,stage,req)
                    st['native']=put(root,receipt);exact(root/'grammars'/(receipt['grammar_sha256']+'.gbnf'),grammar)
                except Exception as exc:
                    reason=type(exc).__name__+': '+str(exc);st.update(status='PREFLIGHT_UNISSUED',reason=reason,host_seconds=perf_counter()-tick);p['failure']=reason
                    if isinstance(exc,OSError) or any(x in reason for x in ('IDENTITY','DIGEST','HASH','BINDING','PINNED','IMMUTABLE','SHORT_FILE')):state['shared_integrity_failure']=reason
                    save();return dict(status=st['status'],repairable=False,mechanically_valid=False)
                require(sum(s['reserved'] for s in state['steps'].values())<8,'PLANNER_GLOBAL_CAP')
                require(sum(s['reserved'] for s in state['steps'].values() if s['project']==name)<2,'PLANNER_PROJECT_CAP')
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
                    state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_OR_DURABILITY';save()
                    return dict(status=st['status'],repairable=False,mechanically_valid=False)

            for name in study['project_order']:
                p=state['projects'][name];plan=study['projects'][name]
                if p['sealed']:continue
                checked=input_check(plan)
                if checked['status']=='CONFIRMED_INPUT_DEFECT':p['failure']='INPUT_DEFECT:'+checked['reason'];save()
                first=call(name,'JOINT_PLAN');p['first_validation']=put(root,first);p['first_status']=first['status'];save();final=first
                if p['correction_used'] or (first.get('repairable') and not first.get('mechanically_valid') and not state['shared_integrity_failure']):
                    if not p['correction_used']:
                        p.update(correction_used=True,correction_route='FULL_PLAN_REPLACEMENT');save();_point('after_correction_intent')
                    previous,body,validation=prior(name);tx=replacement.bind(plan,source_identity,previous,body,validation)
                    final=call(name,'FULL_PLAN_REPLACEMENT',tx)
                p['final_validation']=put(root,final);p['status']=final['status']
                if final['status']=='VALID_INITIALIZER':
                    p['initializer']=put(root,final);p['catalog']=put(root,catalog(final['joint_response']));save();_point('after_initializer')
                p['sealed']=True;save();_point('project_sealed')
            state['sealed']=True;require(sum(s['reserved'] for s in state['steps'].values())<=8,'FINAL_PLANNER_CAP');save();_point('after_global_seal')
            return state
