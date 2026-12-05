"""Bounded sequential stage graph using the existing fsynced hash-chain ledger."""
from pathlib import Path
from time import perf_counter
from datetime import datetime, timezone
from experiments.semantic_feasible_hybrid.contract import raw, sha, identity, require, CATALOG, PREFERENCES, SELECT
from .composition_requests import request, fit_request, schema, validate, R, H
from . import composition_requests as q
from experiments.semantic_feasible_hybrid.solver import construct, immutable
from .bounded_mapping import catalog_adapter, preferences
from .reporting import report_witness

from experiments.boundary_planner.ledger import exact, put, get, read, writer_lock, JournalWriter

def now():return datetime.now(timezone.utc).isoformat()
def _point(name):pass

def plan_or_resume(study, prepared, authorization, root, *, resources, source_identity):
    for n,p in study['projects'].items():require(sha(prepared[n])==p['prepared_sha256'],'PREPARED_IDENTITY')
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    claim=dict(study_identity=identity(study),authorization=authorization,source_identity=source_identity)
    exact(root/'claim.json',raw(claim));path=root/'planning.jsonl'
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state:
            require(state['claim']==identity(claim),'PLANNING_CLAIM')
            for st in state['steps'].values():
                for k in ('request','transaction','binding','completion','validation','native','evidence_selection'):
                    if st.get(k):get(root,st[k])
            for p in state['projects'].values():
                for r in p['records'].values():
                    for k in ('catalog','preferences','candidate','partial_candidate'):
                        if r.get(k):get(root,r[k])
            if state['sealed']:
                require(not recovered['torn_tail'],'SEALED_TORN_TAIL');return state
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:
                state=dict(claim=identity(claim),sealed=False,steps={},shared_integrity_failure=None,
                    created_at=now(),projects={n:dict(sealed=False,records={},catalogs=None,selection=None,
                        correction_used=False,correction_route=None,failure=None,roster=None,home_map=None,skipped_slots=[],stage_failures={}) for n in study['project_order']})
            def save():writer.append('checkpoint',state)
            save()
            for st in state['steps'].values():
                if st.get('reserved') and not st.get('completion'):
                    st['status']='AMBIGUOUS_CHARGED';state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_NOT_REISSUED'
                elif st['status']=='PREPARING':st['status']='INTERRUPTED_UNISSUED'
            save()
            if not state['shared_integrity_failure']:
                try:
                    preflight=resources.preflight(study,root.parent,source_identity)
                    require(preflight['status']=='PASS' and preflight['calls']==2,'TWO_CALL_PREFLIGHT_REQUIRED')
                    state['preflight']=put(root,preflight);save()
                except Exception as exc:
                    state['shared_integrity_failure']='PREFLIGHT_INTEGRITY_FAILURE:'+type(exc).__name__+': '+str(exc);save()

            def call(name,stage,slot,tx):
                sid=name+'/'+slot;plan=study['projects'][name]
                if sid in state['steps']:
                    st=state['steps'][sid]
                    if st.get('completion') and not st.get('validation'):
                        interpret(st,plan)
                    return get(root,st['validation']) if st.get('validation') else dict(status=st['status'])
                if state['shared_integrity_failure']:return dict(status='BLOCKED_INTEGRITY')
                st=dict(id=sid,project=name,stage=stage,slot=slot,reserved=False,physical_starts=0,
                    is_correction=bool(tx.get('correction')),status='PREPARING',created_at=now())
                state['steps'][sid]=st;save();started=perf_counter()
                try:
                    req,coverage=fit_request(plan,stage,tx,resources.gate)
                    st.update(transaction=put(root,tx),request=put(root,req),evidence_selection=put(root,coverage))
                    st['binding']=put(root,dict(source_identity=source_identity,plan_identity=identity(plan),
                        request_identity=identity(req),transaction_identity=identity(tx),slot=sid))
                    receipt,grammar=resources.check(plan,stage,req,tx)
                    st['native']=put(root,receipt);exact(root/'grammars'/(sha(grammar)+'.gbnf'),grammar)
                except Exception as exc:
                    if isinstance(exc,q.CapacityBlocked):
                        st.update(blocked_request=put(root,exc.request),
                                  evidence_selection=put(root,exc.coverage))
                    st.update(status='PREFLIGHT_UNISSUED',error=type(exc).__name__+': '+str(exc));save()
                    if str(exc) not in ('INPUT_TOKEN_CAPACITY','INPUT_BYTE_CAPACITY','OUTPUT_WITNESS_FIT','MANDATORY_INPUT_CAPACITY'):
                        state['shared_integrity_failure']='REQUEST_INTEGRITY_FAILURE:'+str(exc);save()
                    return dict(status=st['status'],error=st['error'])
                require(sum(s['reserved'] for s in state['steps'].values())<3*len(study['project_order']),'GLOBAL_CALL_CAP')
                require(sum(s['reserved'] for s in state['steps'].values() if s['project']==name)<3,'PROJECT_CALL_CAP')
                st.update(status='RESERVED',reserved=True,reserved_at=now());save();_point('after_reservation')
                st['physical_starts']=1;save();tick=perf_counter()
                try:
                    c=resources.complete(req,sid)
                    st.update(completion=put(root,c),provider_seconds=perf_counter()-tick,host_seconds=perf_counter()-started)
                    save();_point('after_completion')
                    if c['status'] in ('TRANSPORT_UNKNOWN_CHARGED','UNKNOWN_HTTP_OUTCOME'):
                        # Existing policy: charged project closes; current runtime must be
                        # terminated and independently reverified before another project.
                        state['projects'][name]['failure']=c['status'];st['ambiguous_completion']=st['completion'];save()
                        try:
                            recovery=resources.recover_transport(sid)
                            require(recovery['status']=='PASS' and recovery['failed_reservation']==sid and
                                recovery['placement']['status']=='PASS' and recovery['new_invocation']!=recovery['terminated_invocation'],'TRANSPORT_REVERIFICATION')
                            c.update(integrity_failure=False,failure_scope='PROJECT')
                            c['details']['runtime_restart_reverification']=recovery
                        except Exception as exc:c['details']['restart_failure']=type(exc).__name__+': '+str(exc)
                        st['completion']=put(root,c);save()
                    return interpret(st,plan)
                except Exception as exc:
                    state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_OR_DURABILITY:'+type(exc).__name__+': '+str(exc)
                    st['status']='AMBIGUOUS_CHARGED';save();return dict(status=st['status'])

            def interpret(st,plan):
                tx=get(root,st['transaction']);req=get(root,st['request']);coverage=get(root,st['evidence_selection'])
                require(req==request(plan,st['stage'],tx,coverage['selected_ids']),'REQUEST_SOURCE_BINDING')
                require(get(root,st['binding'])==dict(source_identity=source_identity,plan_identity=identity(plan),
                    request_identity=identity(req),transaction_identity=identity(tx),slot=st['id']),'EXACT_STEP_BINDING')
                c=get(root,st['completion'])
                v=validate(c['text'],plan,st['stage'],tx) if c['usable'] else dict(status=c['status'])
                st.update(validation=put(root,v),status=v['status'],completed_at=now())
                if c.get('integrity_failure'):state['shared_integrity_failure']=c['status']
                save();return v

            def stage_call(name,stage,slot,tx):
                p=state['projects'][name];plan=study['projects'][name]
                require(stage in (R,H),'TWO_STAGE_ONLY')
                tx=dict(tx,case=study['frozen'][name]['payload']);tx['schema']=schema(plan,stage,tx)
                v=call(name,stage,slot,tx)
                correction_slot=slot+'/CORRECTION'
                if v['status']=='INVALID_CONTRACT' and v.get('correction_eligible') and (not p['correction_used'] or p['correction_route']==correction_slot):
                    p.update(correction_used=True,correction_route=correction_slot);save()
                    original=get(root,state['steps'][name+'/'+slot]['completion'])
                    tx=dict(tx,correction=dict(error=v['error'],original_call=name+'/'+slot,raw_reply=original['text']))
                    v=call(name,stage,correction_slot,tx)
                return v

            for name in study['project_order']:
                p=state['projects'][name];plan=study['projects'][name];source=study['inputs'][name];case=study['frozen'][name]['payload']
                if p['sealed']:continue
                if not p['roster'] and not p['failure'] and not state['shared_integrity_failure']:
                    v=stage_call(name,R,R,{})
                    p['roster']=put(root,v)
                    if v['status']!='VALID':p['failure']='ROSTER_'+v['status']
                    save()
                roster=get(root,p['roster']) if p['roster'] else None
                if roster and roster['status']=='VALID' and not p['failure'] and not state['shared_integrity_failure']:
                    if not p['home_map']:
                        v=stage_call(name,H,H,dict(roster=roster['roster']))
                        p['home_map']=put(root,v)
                        if v['status']!='VALID':p['failure']='HOMES_'+v['status']
                        save()
                    v=get(root,p['home_map'])
                    if v['status']=='VALID':
                        composition=v['response'];cid='c01'
                        record=p['records'].setdefault(cid,dict(catalog=None,preferences=None,candidate=None,composition=p['home_map'],roster=p['roster']))
                        if not record.get('catalog'):
                            cat,adapter=catalog_adapter(plan,composition,case,roster['roster'])
                            derived=preferences(source,case['registry'],case['tags'],composition,adapter)
                            record.update(catalog=put(root,cat),adapter=put(root,adapter),preferences=put(root,derived));save()
                        if not record.get('candidate'):
                            if record.get('solver_reserved'):
                                record.update(candidate=record.get('partial_candidate'),status='INTERRUPTED_SOLVER_NO_RETRY');save()
                            else:
                                record.update(solver_reserved=True,solver_started_at=now());save()
                                def partial(value):
                                    record['partial_candidate']=put(root,value);save();_point('semantic_witness_saved')
                                try:
                                    candidate=construct(plan,get(root,record['catalog']),get(root,record['preferences'])['preferences'],checkpoint=partial)
                                    record.update(candidate=put(root,candidate),status=candidate['status'],solver_completed_at=now())
                                except Exception as exc:
                                    record.update(candidate=record.get('partial_candidate'),status='CONSTRUCTION_ERROR',error=type(exc).__name__+': '+str(exc))
                                save();_point('candidate_saved')
                        if record.get('candidate') and not record.get('report'):
                            record['report']=put(root,report_witness(plan,get(root,record['candidate']),get(root,record['preferences'])));save()
                for stage in (R,H):
                    if not any(st['project']==name and st['stage']==stage and st['reserved'] for st in state['steps'].values()):
                        p['skipped_slots'].append(dict(stage=stage,reason=p['failure'] or state['shared_integrity_failure'] or 'PRE_DISPATCH_BLOCK'))
                candidate=get(root,p['records']['c01']['candidate']) if p['records'].get('c01',{}).get('candidate') else None
                retained=bool(candidate and candidate['hard_valid'])
                p['selection']=put(root,dict(candidate_id='c01' if retained else None,retained_candidate_ids=['c01'] if retained else [],
                    selection_status='SINGLE_VALID_CANDIDATE_RETAINED' if retained else 'NO_VALID_CONSTRUCTED_CANDIDATE',
                    count_status='COUNT_COMPARISON_NOT_RUN',independent_semantic_review='INDEPENDENT_SEMANTIC_REVIEW_NOT_RUN',selected_by_model=False))
                p['upstream']=dict(case_sha256=study['frozen'][name]['case_sha256'],augmentation_identity=case['augmentation_identity'],atoms=len(case['tags']),concerns=len(case['registry']))
                p.update(sealed=True,sealed_at=now());save();_point('project_sealed')
            state.update(sealed=True,sealed_at=now())
            state['preseal_identity']=identity({k:v for k,v in state.items() if k!='preseal_identity'})
            save();_point('global_seal');return state
