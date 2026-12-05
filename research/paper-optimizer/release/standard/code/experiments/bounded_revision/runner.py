"""Independent complete pipelines, bounded correction and durable charged recovery."""
from pathlib import Path
from time import perf_counter
from .contract import *
from .model import request
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from steerdec.study_progress import notify

def expected_authorization(plan):return dict(study_id=plan['study_id'],plan_identity=identity(plan),enabled=True,limits=LIMITS,conditional_r2=True,
    condition='all planning sealed; each valid FLEX/KEEP_ONLY independently enters ordinary R2; shared integrity blocks',return_to='CURRENT ChatGPT conversation')

def _point(name):pass # Fault-injection seam; no live behavior.

def integrity_failure(completion):
    d=completion.get('details') or {};s=completion.get('status','')
    identity=d.get('identity_failure') or (s if s.startswith('identity_') else None)
    if identity:
        # Unavailable metadata is not positive evidence of a changed model.
        reason=str(identity).removeprefix('identity_before_').removeprefix('identity_after_')
        if reason not in ('metadata_transport_failure','metadata_http_failure','metadata_protocol_error','metadata_malformed_response','model_not_installed','model_unloaded','installed_digest_unverified','loaded_digest_unverified','allocated_context_unverified'):return True
        return False
    if s=='reported_model_mismatch':return True
    if d.get('input_integrity_status','').startswith('failed_') or (d.get('prompt_budget') or {}).get('input_integrity_status','').startswith('failed_'):return True
    if s=='input_integrity_failure':
        # Reused ReplayOllamaClient attempts token reconciliation even on HTTP
        # errors. Missing counts on an error are not a contradictory receipt.
        provider=d.get('provider_object') or {};count=provider.get('prompt_eval_count')
        if d.get('http_status') is not None and d['http_status']!=200 and count is None:return False
        if d.get('http_status')==200 and ('error' in provider or not isinstance(provider.get('response'),str)) and count is None:return False
        return True
    return False

def interpret(plan,stage,completion,catalog,mode):
    if not completion['usable']:return dict(status='PROVIDER_'+completion['status'].upper(),repairable=False,mechanically_valid=False,failure_scope='SHARED_INTEGRITY' if integrity_failure(completion) else 'LOCAL_PROVIDER',raw_provider_status_preserved=True)
    try:return validate_catalog(completion['text'],plan) if stage=='A' else validate_assignment(completion['text'],plan,catalog,mode)
    except (ValueError,TypeError,KeyError,RecursionError) as exc:return dict(status='CONTRACT_FAILURE',reason=str(exc),repairable=True,mechanically_valid=False)

def plan_or_resume(plan,prepared,authorization,root,output,*,resources,source_identity,progress=None):
    validate_plan(plan);require(authorization==expected_authorization(plan),'OWNER_AUTHORIZATION');require(sha(prepared)==plan['prepared_sha256'],'PREPARED_INPUT_IDENTITY')
    root=Path(root);root.mkdir(parents=True,exist_ok=True);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    claim=dict(plan_identity=identity(plan),authorization=authorization,source_identity=source_identity);exact(root/'claim.json',raw(claim));path=root/'planning.jsonl'
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state:
            require(state['claim']==identity(claim),'PLANNING_CLAIM')
            for step in state['steps'].values():
                for k in ('request','native','completion','validation'):
                    if step.get(k):get(root,step[k])
            for ref in state['events']:get(root,ref)
            for pipe in state['pipelines'].values():
                for k in ('catalog','initializer'):
                    if pipe.get(k):get(root,pipe[k])
            if state['sealed']:require(not recovered['torn_tail'],'SEALED_TORN_TAIL');return state
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:state=dict(claim=identity(claim),sealed=False,steps={},events=[],shared_integrity_failure=None,
                pipelines={p:dict(sealed=False,correction_used=False,correction_stage=None,catalog=None,initializer=None,failure=None) for p in plan['mode_order']})
            def save():writer.append('checkpoint',state)
            save()
            for step in state['steps'].values():
                pipe=state['pipelines'][step['pipeline']]
                if step['status']=='RESERVED':
                    if step.get('completion'):
                        c=get(root,step['completion']);cat=get(root,pipe['catalog']) if pipe['catalog'] else None
                        step['validation']=put(root,interpret(plan,step['stage'],c,cat,step['pipeline']));step['status']=get(root,step['validation'])['status']
                        if integrity_failure(c):state['shared_integrity_failure']='RECOVERED_PROVIDER_INTEGRITY_FAILURE'
                    else:step['status']='AMBIGUOUS_CHARGED';pipe['failure']='UNKNOWN_DISPATCH_NOT_REISSUED';state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_NOT_REISSUED'
                    save()
                elif step['status']=='PREPARING':step['status']='BLOCKED_UNISSUED';pipe['failure']='INTERRUPTED_PREFLIGHT';save()

            def step_call(pipeline,stage,repair=None):
                pipe=state['pipelines'][pipeline];name=pipeline+'_'+stage+('_CORRECTION' if repair is not None else '')
                if name in state['steps']:
                    step=state['steps'][name];return get(root,step['validation']) if step.get('validation') else dict(status=step['status'],repairable=False)
                step=dict(id=name,pipeline=pipeline,stage=stage,audit=pipeline=='KEEP_ONLY',is_repair=repair is not None,status='PREPARING',reserved=False,physical_starts=0)
                state['steps'][name]=step;save()
                if state['shared_integrity_failure'] or pipe['failure']:
                    step.update(status='BLOCKED_UNISSUED',reason=state['shared_integrity_failure'] or pipe['failure']);save();return dict(status=step['status'],repairable=False)
                notify(progress,'phase',phase=pipeline+' '+('CORRECTION' if repair else 'CATALOG' if stage=='A' else 'MAPPING'),task=name+' | qualify exact request before reservation')
                cat=get(root,pipe['catalog']) if pipe['catalog'] else None
                try:
                    client,acc,gate=resources.planner(plan,output);req=request(plan,stage,acc,catalog=cat,mode=pipeline,repair=repair)
                    step['request']=put(root,req.payload);save()
                    receipt,grammar=gate.check(plan,stage,req,catalog=cat,mode=pipeline);step['native']=put(root,receipt)
                    exact(root/'grammars'/(receipt['grammar_sha256']+'.gbnf'),grammar)
                except Exception as exc:
                    reason=type(exc).__name__+': '+str(exc);step.update(status='PREFLIGHT_UNISSUED',reason=reason);pipe['failure']=reason
                    if isinstance(exc,OSError) or any(x in reason for x in ('IDENTITY','DIGEST','HASH','BINDING','PINNED','UNQUALIFIED_RUNTIME','IMMUTABLE','SHORT_FILE')):state['shared_integrity_failure']=reason
                    save();return dict(status=step['status'],repairable=False)
                require(sum(s['reserved'] for s in state['steps'].values())<plan['limits']['planner_starts'],'PLANNER_START_CAP')
                require(sum(s['reserved'] for s in state['steps'].values() if s['pipeline']==pipeline)<(2 if plan['execution_mode']=='FROZEN_A_PAIR' else 3),'PIPELINE_START_CAP')
                step.update(status='RESERVED',reserved=True);save();tick=perf_counter()
                def record(event,**data):
                    if event=='transport_start':step['physical_starts']+=1;require(step['physical_starts']==1,'ONE_PHYSICAL_START_PER_SLOT')
                    state['events'].append(put(root,dict(step=name,event=event,values=data)));save()
                try:
                    completion=client.complete(req,name,record,expected_digest=plan['model_profile']['model_digest'])
                    c=dict(text=completion.content,status=completion.status,usable=completion.usable,terminal_failure=completion.terminal_failure,details=decode(completion.details_json))
                    step['completion']=put(root,c);step['host_seconds']=perf_counter()-tick;save();_point('after_completion')
                    validation=interpret(plan,stage,c,cat,pipeline);step['validation']=put(root,validation);step['status']=validation['status']
                    if integrity_failure(c):state['shared_integrity_failure']='PROVIDER_INTEGRITY_FAILURE:'+c['status']
                    elif not c['usable']:pipe['failure']='LOCAL_PROVIDER_FAILURE:'+c['status']
                    save();return validation
                except Exception as exc:
                    # Durability exceptions cannot buy a dispatch retry. If an object
                    # was acknowledged, recovery processes it, otherwise ambiguity remains.
                    step.update(status='RESERVED' if step.get('completion') else 'AMBIGUOUS_CHARGED',reason=type(exc).__name__+': '+str(exc))
                    pipe['failure']='UNKNOWN_PROVIDER_OR_DURABILITY_FAILURE';state['shared_integrity_failure']='AMBIGUOUS_DISPATCH_OR_DURABILITY'
                    if step.get('completion') or isinstance(exc,OSError) or any(x in str(exc) for x in ('IMMUTABLE','SHORT_FILE','OBJECT_HASH','PLANNER_CHAIN')):state['shared_integrity_failure']='DURABILITY_OR_HOST_INTEGRITY_FAILURE:'+str(exc)
                    save();return dict(status=step['status'],repairable=False)

            def run_stage(pipeline,stage):
                pipe=state['pipelines'][pipeline];first=step_call(pipeline,stage)
                if pipe['correction_stage']==stage:
                    original=get(root,state['steps'][pipeline+'_'+stage]['completion'])['text']
                    return step_call(pipeline,stage,dict(error=first.get('reason','Previously reserved contract correction'),original_response=original))
                if first.get('repairable') and not pipe['correction_used'] and not pipe['failure'] and not state['shared_integrity_failure']:
                    pipe.update(correction_used=True,correction_stage=stage);save();_point('after_correction_intent')
                    original=get(root,state['steps'][pipeline+'_'+stage]['completion'])['text']
                    return step_call(pipeline,stage,dict(error=first['reason'],original_response=original))
                return first

            if plan['execution_mode']=='FROZEN_A_PAIR' and not state.get('common_A'):
                cat=validate_catalog(plan['common_A']['raw_response'],plan)
                require(cat['status']=='VALID_CATALOG','FROZEN_A_VALIDITY')
                state['common_A']=put(root,cat)
                for pipe in state['pipelines'].values():pipe['catalog']=state['common_A']
                save();_point('after_A_binding')

            preflight=input_check(plan)
            if preflight['status']=='CONFIRMED_INPUT_DEFECT':state['shared_integrity_failure']='INPUT_DEFECT:'+preflight['reason'];save()
            for pipeline in plan['mode_order']:
                pipe=state['pipelines'][pipeline]
                if pipe['sealed']:continue
                if pipeline=='KEEP_ONLY':require(state['pipelines']['FLEX']['sealed'],'FLEX_SEALED_BEFORE_KEEP')
                if not pipe['catalog']:
                    cat=run_stage(pipeline,'A')
                    if cat['status']=='VALID_CATALOG':pipe['catalog']=put(root,cat);save()
                if pipe['catalog'] and not pipe['initializer']:
                    initial=run_stage(pipeline,'B')
                    if initial['status']=='VALID_INITIALIZER':pipe['initializer']=put(root,initial);save()
                pipe['status']='VALID_INITIALIZER' if pipe['initializer'] else 'INITIALIZER_UNAVAILABLE';pipe['sealed']=True;save();_point('pipeline_sealed')
            state['valid_modes']=[m for m,p in state['pipelines'].items() if p['initializer']]
            state['primary_status']=state['pipelines']['FLEX']['status']
            state['sealed']=True;state['downstream_eligible']=bool(state['valid_modes'] and not state['shared_integrity_failure']);save()
            notify(progress,'planning_sealed',phase='PLANNING SEALED',task='FLEX and KEEP planning complete; every valid branch independently eligible',science_closed=False,
                detail='Planner starts reserved '+str(sum(s['reserved'] for s in state['steps'].values()))+'/'+str(plan['limits']['planner_starts']))
            return state
