"""Bounded intake/recovery branch reusing Task24's guarded native transactions."""
import collections,copy,time,traceback
from .binding import HERE as HERE_B,BASE,read,raw,sha,require
from . import stability as s
from . import guard as guard24
from .intake import intake
REVISION='VA_B6_Q25_RESPONSE_COMPLETION_24B_V1'
KINDS=('initial','validity_recovery','assignment','overload_release','empty_release')
FULL=('initial','validity_recovery')

def guard_request(payload,kind,model=None):
    guard24.check(kind in KINDS,'TASK24B_KIND')
    guard24.check(payload.get('options',{}).get('seed')in (1730,2718),'RC1_SEED')
    return guard24.request(payload,'initial' if kind in FULL else kind,model)

class Request(s.Request):
    def __init__(self,payload,kind,accounting,native=None,choices=None):
        self.kind_b=kind;guard_request(payload,kind)
        super().__init__(payload,'initial' if kind in FULL else kind,accounting,native,choices)
        self.receipt.update(route=REVISION,source_kind=kind)
    def verify(self,model):
        guard_request(self.payload,self.kind_b,model)
        return super().verify(model)

def lower_bound(p,e):
    s.validate_partial(p,e);loads=s.loads(p);U=len(p['unresolved']);E=sum(n==0 for n in loads.values())
    O=sum(max(0,n-e['constraints']['max_mass']) for n in loads.values())
    extra=max(0,E-U-O);R=O+extra
    return dict(U=U,loads=loads,empty=E,overload_releases=O,extra_empty_releases=extra,
        releases=R,minimum_calls=R+(U+R+1)//2,
        scope='Unit masses, min1, cap floor(N/2), no additional constraints; scheduling bound only')

def diagnose(value,e):
    s.supported(e)
    validation,owners=s.direct.validate(value,e)
    rows=value.get('services') if type(value) is dict else None
    schema=(type(value) is dict and set(value)=={'services'} and type(rows) is list and
        all(type(r) is dict and set(r)=={'name','responsibility','members'} and
            type(r['name']) is str and type(r['responsibility']) is str and
            type(r['members']) is list and all(type(h) is str for h in r['members']) for r in rows))
    K=len(rows) if type(rows) is list else None
    known=set(e['components']);occ=collections.defaultdict(list);sizes=[]
    for i,r in enumerate(rows if type(rows) is list else [],1):
        members=r.get('members') if type(r) is dict else None
        sizes.append(len(members) if type(members) is list else None)
        for pos,h in enumerate(members if type(members) is list else []):
            if type(h) is str:occ[h].append(dict(service=f'S{i:02d}',position=pos))
    unknown=sorted(set(occ)-known)
    catalog=[dict(id=f'S{i:02d}',name=r['name'],responsibility=r['responsibility']) for i,r in enumerate(rows,1)] if schema and 3<=K<=12 else None
    compatible=bool(catalog is not None and not unknown)
    p=s.partial(value,e) if compatible else None
    d=dict(validation=validation,schema_compatible=schema,K=K,K_legal=K is not None and 3<=K<=12,
        raw_group_sizes=sizes,capacity=e['constraints']['max_mass'],unknown=unknown,
        missing=sorted(known-set(occ)),duplicates={h:v for h,v in occ.items() if len(v)>1},
        uncontested_owners={h:v[0]['service'] for h,v in occ.items() if h in known and len(v)==1},
        catalog_lock=catalog,compatible=compatible,lower_bound=lower_bound(p,e) if p is not None else None)
    return d,p

def route(d,remaining=16):
    if d['validation']['valid']:return 'VALID'
    if not d['compatible']:return 'VALIDITY_RECOVERY'
    return 'VALIDITY_RECOVERY' if d['lower_bound']['minimum_calls']>remaining else 'NATIVE_REPAIR'

def recovery_payload(e,cell,received,diagnostic,reason):
    payload=s.initial_payload(e,cell)
    template=(HERE_B/'RECOVERY_PROMPT.txt').read_text(encoding='utf-8')
    data=dict(source_id=received['source_id'],raw_draft=received['content'],
        raw_response_sha256=sha((received['content'] or '').encode()),
        branch_reason=reason,diagnostics=diagnostic,
        required_catalog=None if diagnostic is None else diagnostic.get('catalog_lock'))
    payload['prompt']+='\n\n'+template+'\n'+raw(data).decode()
    guard_request(payload,'validity_recovery')
    return payload

def saved_full(store,label,e,*,locked_catalog=None,contract=None):
    """Deterministic saved-byte interpretation; never sends, binds or evaluates."""
    r=store.get(label+'/RECEIVED.json');reservation=store.get(label+'/RESERVED.json');request=store.get(label+'/REQUEST.json')
    guard24.identity(r['model_identity'],'TASK24B_SAVED_FULL')
    (contract.guard_request if contract else guard_request)(request,reservation['kind'])
    require(reservation['kind'] in FULL and r['source_id']==reservation['source_id'],'FULL_SOURCE_BINDING')
    require(r['request_sha256']==reservation['request_sha256']==sha(raw(request)) and
        r['parent_sha256']==reservation['parent_sha256'],'FULL_SAVED_PARENT_BINDING')
    value,receipt,literal=intake(r['content'],complete=r['usable'])
    store.put(label+'/INTAKE.json',receipt,True)
    if literal is not None:store.bytes(label+'/EXTRACTED.json.txt',literal,True)
    if not receipt['accepted']:
        stage=dict(source_id=r['source_id'],valid=False,branch='VALIDITY_RECOVERY',category='incomplete_generation' if r['status']=='truncated' else 'format',
            reason=receipt['error'],diagnostic=None,partial=None)
    else:
        d,p=diagnose(value,e)
        changed=locked_catalog is not None and d['catalog_lock']!=locked_catalog
        category='schema' if not d['schema_compatible'] else 'K' if not d['K_legal'] else 'membership'
        if changed:
            stage=dict(source_id=r['source_id'],valid=False,branch='STOP',category='schema',reason='RECOVERY_CATALOG_CHANGED',diagnostic=d,partial=None)
        else:
            branch=route(d)
            stage=dict(source_id=r['source_id'],valid=d['validation']['valid'],branch=branch,category=None if branch=='VALID' else category,
                reason='MICRO_LOWER_BOUND_EXCEEDS_16' if d['compatible'] and d['lower_bound']['minimum_calls']>16 else branch,
                diagnostic=d,partial=p)
    store.put(label+'/ANALYSIS.json',stage,True)
    if stage['partial'] is not None:store.put(label+'/PARTIAL.json',stage['partial'],True)
    return stage

def known_full_return(r):
    d=r['details'];p=d.get('provider_object') or {}
    return (r['status'] in ('complete','empty_output','truncated') and type(r['content']) is str and
        d.get('http_status')==200 and p.get('done') is True and p.get('done_reason') in ('stop','length') and
        d.get('matched_token_accounting',{}).get('status')=='MATCHED' and not r['terminal_failure'] and
        not any(x.get('ambiguous_generation') for x in d.get('physical_requests',[])))

def run_attempt(store,e,cell,client,accounting,native,guard,reserve,*,contract=None):
    s.supported(e);guard.live()
    require(not store.exists('INIT.json'),'ATTEMPT_ALREADY_EXISTS_NO_REDISPATCH')
    out=dict(cell=cell,status='RUNNING',calls=[],stages=[],first_valid=False,final_valid=False,stop_dispatch=False,recovery_used=False)
    store.put('INIT.json',out)
    def call(payload,kind,parent_sha=None,q=None,p=None):
        (contract.guard_request if contract else guard_request)(payload,kind)
        req=(contract.Request if contract else Request)(payload,kind,accounting,native,None if q is None else q['choices'])
        label=f"calls/{len(out['calls']):02d}";sid=cell['cell_id']+':'+label+':'+kind
        require(not store.exists(label+'/RESERVED.json'),'AMBIGUOUS_RESERVATION_NO_REDISPATCH')
        before=guard.live()
        store.put(label+'/REQUEST.json',payload,True);store.put(label+'/CAPACITY.json',req.receipt,True)
        if q is not None:
            store.put(label+'/QUESTION.json',q,True);store.put(label+'/PARENT.json',p,True)
        if req.grammar is not None:store.bytes(label+'/compiled.gbnf',req.grammar,True)
        reserve(cell,kind,sid)
        store.put(label+'/RESERVED.json',dict(request_id=sid,source_id=sid,kind=kind,request_sha256=req.binding,
            parent_sha256=parent_sha,model=before,time=time.time()),True)
        row=dict(request_id=sid,source_id=sid,kind=kind,label=label,status='RESERVED',physical_starts=0)
        out['calls'].append(row);store.put('INIT.json',out);events=[]
        def event(kind,**data):
            if kind=='transport_start':
                require(row['physical_starts']==0 and data['payload']==payload,'ONE_EXACT_DISPATCH')
                row['physical_starts']=1
            events.append(dict(kind=kind,data=data));store.put(label+f'/events/{len(events):03d}.json',events[-1],True)
            row['events']=len(events);store.put('INIT.json',out)
        c=client.complete(req,sid,event,expected_digest=guard24.lock()['model_manifest_digest'])
        received=dict(source_id=sid,kind=kind,content=c.content,details=c.details,usable=c.usable,status=c.status,terminal_failure=c.terminal_failure,
            request_sha256=req.binding,parent_sha256=parent_sha,model_identity=before['identity'])
        store.put(label+'/RECEIVED.json',received,True)
        if c.content is not None:store.bytes(label+'/RAW_RESPONSE.txt',c.content.encode(),True)
        after=guard.live();store.put(label+'/AFTER_MODEL.json',after,True)
        require(after['identity']==before['identity'],'MODEL_CHANGED_DURING_CALL')
        row.update(status=c.status,returned=True);store.put('INIT.json',out)
        unknown=any(x['data'].get('ambiguous_generation') for x in events if x['kind']=='transport_result')
        if unknown or c.terminal_failure:
            out.update(status='TRANSPORT_UNKNOWN' if unknown else c.status.upper(),stop_dispatch=True,category='unknown_dispatch' if unknown else 'provider')
        return received,req,label
    try:
        r,req,label=call((contract.initial_payload if contract else s.initial_payload)(e,cell),'initial')
        if out['stop_dispatch']:return out
        if contract:contract.check_full(native,req,r)
        initial=saved_full(store,label,e,contract=contract);out['stages'].append(initial);store.put('INIT.json',out)
        if not known_full_return(r):
            out.update(status='INITIAL_'+r['status'].upper(),category='incomplete_generation' if r['status']=='completion_unverified' else 'provider');return out
        out['first_valid']=initial['valid'];stage=initial
        if initial['branch']=='VALIDITY_RECOVERY':
            out['recovery_used']=True;out['recovery_reason']=initial['reason']
            prior=r;locked=None if initial['diagnostic'] is None else initial['diagnostic']['catalog_lock']
            if contract:store.put('RECOVERY_BINDING.json',contract.recovery_receipt(prior,initial['diagnostic'],e,initial['reason']),True)
            r,req,label=call((contract.recovery_payload if contract else recovery_payload)(e,cell,prior,initial['diagnostic'],initial['reason']),'validity_recovery',sha(raw(prior)))
            if out['stop_dispatch']:return out
            if contract:contract.check_full(native,req,r)
            stage=saved_full(store,label,e,locked_catalog=locked,contract=contract);out['stages'].append(stage);store.put('INIT.json',out)
            if not known_full_return(r) or not r['usable'] or stage['branch'] in ('VALIDITY_RECOVERY','STOP'):
                out.update(status='INVALID_RECOVERY_STOP',category=stage['category'],failure=stage['reason']);return out
        p=stage['partial'];require(p is not None,'FINAL_FULL_STAGE_PARTIAL')
        full_source=r['source_id'];out['full_membership_source']=full_source
        store.put('CHECKPOINT.json',p)
        micro=0;validation,owners=s.direct.validate(s.full_value(p),e)
        while not validation['valid']:
            bound=lower_bound(p,e)
            if micro>=16 or bound['minimum_calls']>16-micro:
                out.update(status='MICRO_BUDGET_EXHAUSTED',category='membership',failure='Remaining lower bound exceeds available micro calls');return out
            q=s.next_question(p,e);require(q is not None,'MISSING_REPAIR_QUESTION')
            r,req,label=call((contract.repair_payload if contract else s.repair_payload)(e,cell,p,q),q['kind'],sha(raw(p)),q,p);micro+=1
            if out['stop_dispatch']:return out
            if not r['usable']:
                out.update(status='REPAIR_'+r['status'].upper(),category='incomplete_generation' if r['status']=='truncated' else 'provider');return out
            p=s.replay_commit(store,label,p,e,q,r,r['model_identity'],req.binding,native,req.grammar)
            validation,owners=s.direct.validate(s.full_value(p),e)
        require(validation['valid'] and owners==p['owners'] and not p['unresolved'],'ORIGINAL_FINAL_VALIDATOR')
        final=dict(owners=owners,assignment=s.direct.membership(owners,e),score=s.direct.score(owners,e),catalog=p['catalog'],
            partition_sha256=sha(raw(s.direct.partition_key(owners))),checkpoint_sha256=sha(raw(p)),
            origin='FRESH_QWEN_FULL_VALIDITY_RECOVERY' if out['recovery_used'] else 'FRESH_QWEN_UNCHANGED_INITIAL' if out['first_valid'] else 'FRESH_QWEN_TRANSACTION_REPAIR',
            full_membership_source=full_source,raw_response_sha256=sha(r['content'].encode()),
            initial_response_sha256=sha(store.get('calls/00/RECEIVED.json')['content'].encode()))
        store.put('FINAL_VALIDATION.json',validation,True);store.put('FINAL.json',final,True)
        out.update(status='VALID_RECOVERED' if out['recovery_used'] else 'VALID_FIRST' if out['first_valid'] else 'VALID_REPAIRED',final_valid=True,final=final)
    except s.CapacityBlocked as exc:out.update(status='CAPACITY_BLOCKED',category='capacity',failure=str(exc))
    except BaseException as exc:
        uncertain=bool(out['calls'] and out['calls'][-1]['physical_starts'] and not out['calls'][-1].get('returned'))
        out.update(status='TRANSPORT_UNKNOWN' if uncertain else 'SHARED_INTEGRITY_FAILURE',category='unknown_dispatch' if uncertain else 'integrity',
            stop_dispatch=True,failure=repr(exc),traceback=traceback.format_exc())
    finally:
        out['ended']=time.time();store.put('INIT.json',out)
    return out
