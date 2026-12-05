"""Bounded sequential stage graph using the existing fsynced hash-chain ledger."""
from pathlib import Path
from time import perf_counter
from datetime import datetime, timezone
from experiments.semantic_feasible_hybrid.contract import raw, sha, identity, require, CATALOG, PREFERENCES, SELECT
from .requests import request, fit_request, schema, validate, READ, PREF
from . import requests as q
from experiments.semantic_feasible_hybrid.solver import construct, immutable
from experiments.semantic_feasible_hybrid.selection import pool, select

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
                        correction_used=False,correction_route=None,failure=None,read_batches={},preference_batches={}) for n in study['project_order']})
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
                require(sum(s['reserved'] for s in state['steps'].values())<sum(2*len(q.batches(r))+3 for r in study['inputs'].values()),'GLOBAL_CALL_CAP')
                require(sum(s['reserved'] for s in state['steps'].values() if s['project']==name)<2*len(q.batches(study['inputs'][name]))+3,'PROJECT_CALL_CAP')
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
                tx=dict(tx,source=study['inputs'][name]);tx['schema']=schema(plan,stage,tx)
                v=call(name,stage,slot,tx)
                correction_slot=slot+'/CORRECTION'
                if v['status']=='INVALID_CONTRACT' and (not p['correction_used'] or p['correction_route']==correction_slot):
                    p.update(correction_used=True,correction_route=correction_slot);save()
                    tx=dict(tx,correction=dict(error=v['error'],original_call=name+'/'+slot))
                    v=call(name,stage,correction_slot,tx)
                return v

            def provenance(name,slot):
                base=name+'/'+slot
                sid=base+'/CORRECTION' if base+'/CORRECTION' in state['steps'] else base
                st=state['steps'].get(sid,{})
                return dict(slot=sid,request=st.get('request'),completion=st.get('completion'),
                    binding=st.get('binding'),status=st.get('status','NOT_DISPATCHED'))

            for name in study['project_order']:
                p=state['projects'][name];plan=study['projects'][name]
                if p['sealed']:continue
                rsource=study['inputs'][name]
                for i,targets in enumerate(q.batches(rsource)):
                    if str(i) in p['read_batches']:continue
                    if state['shared_integrity_failure'] or p['failure']:break
                    slot=READ+'/'+str(i)
                    v=stage_call(name,READ,slot,dict(targets=targets))
                    p['read_batches'][str(i)]=dict(validation=v,provenance=provenance(name,slot));save()
                readings=q.reading_rows(rsource,p['read_batches'])
                if not p['catalogs'] and not state['shared_integrity_failure'] and not p['failure']:
                    v=stage_call(name,CATALOG,CATALOG,dict(readings=readings))
                    if v['status']=='VALID':p['catalogs']=put(root,v['catalogs'])
                    else:p['failure']='CATALOG_UNAVAILABLE:'+v['status']
                    save()
                catalogs=get(root,p['catalogs']) if p['catalogs'] else []
                distinct=[];contents=set()
                for cat in catalogs:
                    content=identity(cat['authored_catalog'])
                    if content not in contents:distinct.append(cat);contents.add(content)
                for i,targets in enumerate(q.batches(rsource)):
                    if not distinct or state['shared_integrity_failure'] or p['failure']:break
                    if str(i) in p['preference_batches']:continue
                    slot=PREF+'/'+str(i)
                    v=stage_call(name,PREF,slot,dict(targets=targets,catalogs=distinct,readings=readings))
                    p['preference_batches'][str(i)]=dict(validation=v,
                        binding=q.fragment_binding(rsource,readings,distinct,targets),provenance=provenance(name,slot));save()
                assembled=q.assemble(plan,rsource,readings,distinct,p['preference_batches']) if distinct else {}
                seen={}
                for cat in catalogs:
                    cid=cat['catalog_id'];content=identity(cat['authored_catalog'])
                    r=p['records'].setdefault(cid,dict(catalog=put(root,cat),preferences=None,candidate=None))
                    if content in seen:
                        r.update(status='EXACT_DUPLICATE_ALIASED',alias_of=seen[content],content_identity=content);save();continue
                    seen[content]=cid
                    if r.get('candidate'):continue
                    if not r['preferences'] and not state['shared_integrity_failure'] and not p['failure']:
                        v=assembled[cid]
                        r['preference_status']=v['status']
                        if v['status']=='VALID':r['preferences']=put(root,v)
                        save()
                    if not r['preferences']:r['status']='NO_VALID_PREFERENCES';save();continue
                    if r.get('solver_reserved'):
                        r.update(candidate=r.get('partial_candidate'),status='INTERRUPTED_SOLVER_NO_RETRY');save();continue
                    r.update(solver_reserved=True,solver_started_at=now());save()
                    def partial(value):
                        r['partial_candidate']=put(root,value);save();_point('semantic_witness_saved')
                    try:
                        candidate=construct(plan,cat,get(root,r['preferences'])['preferences'],checkpoint=partial)
                        r.update(candidate=put(root,candidate),status=candidate['status'],solver_completed_at=now())
                    except Exception as exc:
                        r.update(candidate=r.get('partial_candidate'),status='CONSTRUCTION_ERROR',error=type(exc).__name__+': '+str(exc))
                    save();_point('candidate_saved')
                candidates=[get(root,r['candidate']) for r in p['records'].values() if r.get('candidate')]
                comparison=pool(plan,candidates);p['pool']=put(root,comparison);save()
                v=None;failure=p['failure'] or state['shared_integrity_failure']
                if len(comparison['eligible'])>1 and not failure:
                    v=stage_call(name,SELECT,SELECT,dict(comparison,readings=readings))
                    if v['status']!='VALID':failure='SELECTOR_'+v['status']
                p['selection']=put(root,select(candidates,comparison,v,failure=failure))
                p['failure']=p['failure'] or state['shared_integrity_failure']
                p['reading_coverage']=dict(total=len(readings),available=sum(x['status']=='AVAILABLE' for x in readings.values()))
                p['count_diversity']=dict(proposed_counts=sorted({c['service_count'] for c in catalogs}),
                    hard_valid_counts=sorted({c['catalog']['service_count'] for c in candidates if c['hard_valid']}),
                    eligible_counts=sorted({c['catalog']['service_count'] for c in candidates if c['candidate_id'] in comparison['eligible']}),
                    compared_counts=sorted({c['catalog']['service_count'] for c in candidates if c['candidate_id'] in comparison['eligible']}) if v and v['status']=='VALID' else [],
                    proposal_count=len(catalogs),unique_catalog_count=len(seen),
                    legal_candidate_count=sum(c['hard_valid'] for c in candidates),
                    supported_candidate_count=sum(c['model_supported'] for c in candidates))
                p.update(sealed=True,sealed_at=now());save();_point('project_sealed')
            state.update(sealed=True,sealed_at=now())
            state['preseal_identity']=identity({k:v for k,v in state.items() if k!='preseal_identity'})
            save();_point('global_seal');return state
