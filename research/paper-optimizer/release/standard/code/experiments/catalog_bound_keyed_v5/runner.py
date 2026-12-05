"""Conditional planner using the existing fsynced, hash-chained ledger primitives."""
from pathlib import Path
from time import perf_counter
from .contract import raw, decode, sha, identity, require, input_check, validate as validate_reply, MAP_STAGES, STAGES, NORMAL_STAGES, base_stage
from .study import validate, expected_authorization
from . import context
from .model import request,latest_state,fit_request
from experiments.boundary_planner.ledger import exact, put, get, read, writer_lock, JournalWriter

def _point(name): pass

def plan_or_resume(study,prepared,authorization,root,output,*,resources,source_identity,progress=None):
    validate(study);require(authorization==expected_authorization(study),'V5_AUTHORIZATION')
    for n,p in study['projects'].items():require(sha(prepared[n])==p['prepared_sha256'],'PREPARED_IDENTITY')
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    claim=dict(study_identity=identity(study),authorization=authorization,source_identity=source_identity)
    exact(root/'claim.json',raw(claim));path=root/'planning.jsonl'
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state:
            require(state['claim']==identity(claim),'PLANNING_CLAIM')
            for st in state['steps'].values():
                for k in ('request','native','completion','validation','transaction','binding','evidence_selection'):
                    if st.get(k):get(root,st[k])
            for p in state['projects'].values():
                for k in ('catalog','initializer','first_validation','final_validation','retained_draft'):
                    if p.get(k):get(root,p[k])
            for e in state['events']:get(root,e)
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:
                state=dict(claim=identity(claim),sealed=False,steps={},events=[],shared_integrity_failure=None,
                    projects={n:dict(sealed=False,catalog=None,initializer=None,first_validation=None,final_validation=None,
                        first_status=None,failure=None,correction_used=False,correction_route=None) for n in study['project_order']})
            def save():writer.append('checkpoint',state)
            if state['sealed']:
                require(not recovered['torn_tail'],'SEALED_TORN_TAIL');return state
            save()
            # No project reservation precedes successful exactly-two-call preflight.
            try:preflight=resources.preflight(study,root.parent,source_identity)
            except Exception as exc:
                state['shared_integrity_failure']='PREFLIGHT_INTEGRITY_FAILURE:'+type(exc).__name__+': '+str(exc)
                save();raise
            require(preflight['status']=='PASS' and preflight['calls']==2,'TWO_CALL_PREFLIGHT_REQUIRED')
            state['preflight']=put(root,preflight);save()

            def history(name,before=None):
                result={}
                # Canonical JSON sorts object keys; stage order must be explicit
                # after a journal reopen, never inferred from dict insertion order.
                for stage in STAGES:
                    if stage==before:break
                    st=state['steps'].get(name+'/'+stage)
                    if not st:continue
                    if st.get('validation'):result[st['stage']]={k:get(root,st[k]) for k in ('request','completion','validation')}
                return result

            def interpret(st):
                plan=study['projects'][st['project']];h=history(st['project'],st['stage'])
                tx=get(root,st['transaction']);context.verify(tx,plan,source_identity,st['stage'],h)
                req=get(root,st['request'])
                require(st['binding']==put(root,dict(source_identity=source_identity,plan_identity=identity(plan),
                    request_identity=identity(req),transaction_identity=tx['identity'],slot=st['id'])),'EXACT_STEP_BINDING')
                require(req==request(plan,st['stage'],tx,get(root,st['evidence_selection'])['selected_ids']),'REQUEST_SOURCE_BINDING')
                c=get(root,st['completion']);tick=perf_counter()
                v=validate_reply(c['text'],plan,st['stage'],tx['catalog'],latest_state(tx)) if c['usable'] else dict(status='PROVIDER_FAILURE',available=False,mechanically_valid=False)
                st.update(validation=put(root,v),status=v['status'],validation_seconds=perf_counter()-tick)
                if c.get('integrity_failure'):state['shared_integrity_failure']=c['status']
                save();return v

            for st in sorted(state['steps'].values(),key=lambda s:(study['project_order'].index(s['project']),STAGES.index(s['stage']))):
                if st['status']=='RESERVED':
                    if st.get('completion'):interpret(st)
                    else:st['status']='AMBIGUOUS_CHARGED';state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_NOT_REISSUED';save()
                elif st['status']=='PREPARING':
                    st['status']='BLOCKED_UNISSUED';state['projects'][st['project']]['failure']='INTERRUPTED_PREFLIGHT';save()
                elif st.get('validation'):interpret(st)

            def call(name,stage):
                plan=study['projects'][name];sid=name+'/'+stage
                require(sid not in state['steps'],'NO_REPEATED_STAGE')
                st=dict(id=sid,project=name,stage=stage,is_repair='_CORRECTION_' in stage,
                        reserved=False,physical_starts=0,status='PREPARING')
                state['steps'][sid]=st;save();tick=perf_counter()
                try:
                    tx=context.bind(plan,source_identity,stage,history(name))
                    req,selection=fit_request(plan,stage,tx,resources.gate)
                    st['evidence_selection']=put(root,selection)
                    st['transaction']=put(root,tx);st['request']=put(root,req)
                    st['binding']=put(root,dict(source_identity=source_identity,plan_identity=identity(plan),
                        request_identity=identity(req),transaction_identity=tx['identity'],slot=sid))
                    receipt,grammar=resources.check(plan,stage,req,tx)
                    st['native']=put(root,receipt);exact(root/'grammars'/(sha(grammar)+'.gbnf'),grammar)
                except Exception as exc:
                    st.update(status='PREFLIGHT_UNISSUED',reason=type(exc).__name__+': '+str(exc))
                    if str(exc) not in ('INPUT_TOKEN_CAPACITY','INPUT_BYTE_CAPACITY','OUTPUT_WITNESS_FIT','MANDATORY_INPUT_CAPACITY'):
                        state['shared_integrity_failure']='REQUEST_RUNTIME_OR_BINDING_FAILURE:'+str(exc)
                    state['projects'][name]['failure']=st['reason'];save();return
                require(sum(s['reserved'] for s in state['steps'].values())<20,'GLOBAL_START_CAP')
                require(sum(s['reserved'] for s in state['steps'].values() if s['project']==name)<5,'PROJECT_START_CAP')
                st.update(status='RESERVED',reserved=True);save();_point('after_reservation')
                st['physical_starts']=1;save()
                began=perf_counter()
                try:
                    c=resources.complete(req,sid)
                    st.update(completion=put(root,c),provider_seconds=perf_counter()-began,host_seconds=perf_counter()-tick)
                    save()
                    if c['status'] in ('TRANSPORT_UNKNOWN_CHARGED','UNKNOWN_HTTP_OUTCOME'):
                        # Persist the ambiguous charge and terminal project before touching runtime.
                        state['projects'][name]['failure']=c['status'];st['ambiguous_completion']=st['completion'];save()
                        try:
                            recovery=resources.recover_transport(sid)
                            require(recovery['status']=='PASS' and recovery['failed_reservation']==sid and recovery['placement']['status']=='PASS' and recovery['new_invocation']!=recovery['terminated_invocation'],'TRANSPORT_REVERIFICATION_REQUIRED')
                            c.update(integrity_failure=False,failure_scope='PROJECT')
                            c['details']['runtime_restart_reverification']=recovery
                        except Exception as exc:
                            c['details']['restart_failure']=type(exc).__name__+': '+str(exc)
                        st['completion']=put(root,c)
                    save();_point('after_completion');interpret(st)
                except Exception as exc:
                    st['reason']=type(exc).__name__+': '+str(exc)
                    state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_OR_DURABILITY';save()

            for name in study['project_order']:
                p=state['projects'][name];plan=study['projects'][name]
                if p['sealed']:continue
                checked=input_check(plan)
                if checked['status']=='CONFIRMED_INPUT_DEFECT':p['failure']='INPUT_DEFECT:'+checked['reason']
                while not p['failure'] and not state['shared_integrity_failure']:
                    route=context.advance(plan,history(name))
                    if route['closed']:break
                    call(name,route['stage'])
                    _point('after_stage')
                route=context.advance(plan,history(name));latest=route['latest']
                p['failure']=p['failure'] or state['shared_integrity_failure'] or route['failure']
                maps=[h['validation'] for s,h in history(name).items() if s in MAP_STAGES]
                p['first_validation']=put(root,maps[0]) if maps else None
                p['first_status']=maps[0]['status'] if maps else None
                p['final_validation']=put(root,latest) if latest else None
                p['status']=p['failure'] or (latest['status'] if latest else 'UNDELIVERED')
                revisions=[s for s in history(name) if '_CORRECTION_' in s]
                p['correction_used']=bool(revisions);p['correction_route']=revisions[-1] if revisions else None
                p['review_approved']=route['review_approved']
                p['review_disposition']=(latest or {}).get('review_disposition','UNAPPROVED')
                p['review_errors']=(route.get('rejected') or {}).get('errors',[])
                p['semantic_support']='MODEL_REVIEW_ONLY_NOT_INDEPENDENTLY_CERTIFIED' if route['review_approved'] else 'UNASSESSED'
                p['corrections_used']=len(revisions)
                p['retained_draft']=put(root,latest) if latest and latest.get('mechanically_valid') and not route['review_approved'] else None
                if route['closed'] and route['review_approved'] and not p['failure'] and latest and latest.get('mechanically_valid'):
                    p['initializer']=put(root,latest);p['catalog']=put(root,route['catalog'])
                p['sealed']=True;save();_point('project_sealed')
            state['sealed']=True;save();_point('after_global_seal')
            return state
