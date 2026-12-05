"""Four stateless calls, global sealing, then charged read-only diagnostics."""
from pathlib import Path
from time import perf_counter
from .contract import JOBS,structural_plan,validate,raw,sha,identity,require,decode
from .ledger import exact,put,get,read,JournalWriter,writer_lock
from .model import request
from .diagnostics import evaluate_initial
from steerdec.study_progress import notify

def run(plan,prepared,authorization,root,output,*,resources,readiness,source_identity,progress=None,evaluator=None):
    structural_plan(plan);root=Path(root);output=Path(output);root.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    require(authorization==dict(study_id=plan['study_id'],plan_sha256=identity(plan),enabled=True,limits=plan['limits'],owner_only=True,
        return_report='CURRENT ChatGPT conversation',quality_retry=False),'EXACT_OWNER_AUTHORIZATION')
    require(sha(prepared)==plan['prepared_sha256'],'PREPARED_INPUT_BINDING')
    claim=dict(plan_sha256=identity(plan),source_identity=source_identity,authorization=authorization,readiness_sha256=identity(readiness))
    exact(root/'claim.json',raw(claim));path=root/'ledger.jsonl'
    notify(progress,'recovery',phase='RECOVERY',task='Reading four durable job claims')
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state is not None:
            require(state['claim']==identity(claim),'LEDGER_CLAIM_MISMATCH')
            for row in state['jobs']:
                for k in ('request','receipt','reply','validation','diagnostic'):
                    if row.get(k):get(root,row[k])
            for ref in state['events']:get(root,ref)
        if state and state['closed']:
            require(not recovered['torn_tail'],'CLOSED_TORN_TAIL')
            return state
        with JournalWriter(path,recovered=recovered) as journal:
            if state is None:
                state=dict(claim=identity(claim),closed=False,sealed=False,setup='PENDING',events=[],
                    jobs=[dict(**j,status='PENDING',reserved=False,transport_starts=0,diagnostic_reserved=False) for j in JOBS])
            def save():journal.append('checkpoint',state)
            def block(reason):
                state['shared_failure']=reason
                for row in state['jobs']:
                    if row['status']=='PENDING':row.update(status='BLOCKED_UNISSUED',reason=reason)
                save()
            save()
            # Reserved generation/metric work is never reissued after interruption.
            for row in state['jobs']:
                if row['status']=='RESERVED':
                    if row.get('reply'):
                        completion=get(root,row['reply']);finish(row,completion,plan,root)
                        if completion['terminal_failure']:block('RECOVERED_SHARED_PROVIDER_FAILURE:'+completion['status'])
                    else:row.update(status='AMBIGUOUS_CHARGED',reason='Interrupted after durable reservation; no retry')
                    save()
                if row['diagnostic_reserved'] and not row.get('diagnostic'):
                    row['diagnostic']=put(root,dict(status='UNAVAILABLE_INTERRUPTED_CHARGED',evaluation_charge=1));save()
            pending=any(r['status']=='PENDING' for r in state['jobs'])
            if pending and state['setup']=='STARTED':block('INTERRUPTED_SHARED_SETUP')
            elif pending:
                state['setup']='STARTED';save()
                try:
                    notify(progress,'setup',phase='RUNTIME SETUP',task='Pinned runtime, model, tokenizer and planner native qualification')
                    client,acc,gate=resources(plan,output)
                    requests={}
                    for job in JOBS:
                        req=request(plan,job,acc);receipt,grammar=gate.check(plan,job,req)
                        expected=readiness['jobs'][job['id']]
                        require(all(receipt[k]==expected[k] for k in ('schema_sha256','ordered_schema_sha256','ordered_wire_sha256','payload_sha256','grammar_sha256','grammar_bytes')),'OWNER_NATIVE_FORMAT_IDENTITY')
                        row=next(r for r in state['jobs'] if r['id']==job['id'])
                        row['request']=put(root,req.payload);row['receipt']=put(root,receipt)
                        exact(root/'grammars'/(receipt['grammar_sha256']+'.gbnf'),grammar)
                        requests[job['id']]=req
                    state['setup']='READY';save()
                except Exception as exc:block(type(exc).__name__+': '+str(exc));client=None
                if client is not None:
                    for row in state['jobs']:
                        if row['status']!='PENDING':continue
                        row.update(status='RESERVED',reserved=True);save()
                        notify(progress,'generation',phase='PLANNER GENERATION',task=row['id']+' | one stateless call',detail='Reserved '+str(sum(r['reserved'] for r in state['jobs']))+'/4; no quality retry')
                        def record(event,**values):
                            if event=='transport_start':
                                row['transport_starts']+=1;require(row['transport_starts']<=1,'ONE_PHYSICAL_START')
                            ref=put(root,dict(job=row['id'],event=event,values=values));state['events'].append(ref);save()
                        tick=perf_counter()
                        try:
                            response=client.complete(requests[row['id']],row['id'],record,expected_digest=plan['model_profile']['model_digest'])
                            completion=dict(text=response.content,status=response.status,usable=response.usable,
                                terminal_failure=response.terminal_failure,details=decode(response.details_json))
                            row['reply']=put(root,completion);row['generation_host_seconds']=perf_counter()-tick;save()
                            finish(row,completion,plan,root);save()
                            if completion['terminal_failure']:
                                block('SHARED_PROVIDER_FAILURE:'+completion['status']);break
                        except Exception as exc:
                            row.update(status='AMBIGUOUS_CHARGED',reason=type(exc).__name__+': '+str(exc));save()
                            block('SHARED_GENERATION_EXCEPTION');break
                        notify(progress,'job_sealed',phase='SEALING',task=row['id']+' | '+row['status'])
            require(all(r['status'] not in ('PENDING','RESERVED') for r in state['jobs']),'ALL_JOBS_TERMINAL')
            state['sealed']=True;save()
            notify(progress,'sealed',phase='POST-SEAL DIAGNOSTICS',task='All proposals sealed; computing charged initial-state display diagnostics')
            prepared_object=None
            for row in state['jobs']:
                if row['status']!='VALID' or row.get('diagnostic'):continue
                row['diagnostic_reserved']=True;save();tick=perf_counter()
                try:
                    if prepared_object is None:prepared_object=decode(prepared)
                    diagnostic=(evaluator or evaluate_initial)(plan,prepared_object,get(root,row['validation']),all_sealed=state['sealed'])
                except Exception as exc:diagnostic=dict(status='UNAVAILABLE_EVALUATOR_FAILURE',reason=type(exc).__name__+': '+str(exc),evaluation_charge=1)
                diagnostic['seconds']=perf_counter()-tick;row['diagnostic']=put(root,diagnostic);save()
            state['closed']=True;save()
            notify(progress,'closed',phase='CLOSED',task='Four job outcomes retained; no downstream execution authority',science_closed=True)
            return state

def finish(row,completion,plan,root):
    if completion['usable']:
        try:validation=validate(completion['text'],plan,row)
        except (ValueError,TypeError,KeyError,RecursionError) as exc:
            validation=dict(status='INVALID_MAPPING',mechanically_valid=False,semantic_assessment='NOT_ASSESSED',reason=type(exc).__name__+': '+str(exc))
    else:validation=dict(status='PROVIDER_'+completion['status'].upper(),mechanically_valid=False,semantic_assessment='NOT_ASSESSED')
    row['validation']=put(root,validation);row['status']=validation['status']
