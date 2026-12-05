"""Opt-in Task22 flat plaintext initializer. Host validation never changes ownership."""
import collections,json,pathlib,re,time,traceback
from .common import raw,sha,read,save,exact,decode,require
from .initializer import template,CapacityBlocked,validate_map
from .graph_initializer import score,membership,partition_key

REVISION='VA_B6_DIRECT_FLAT_PLAINTEXT_22_V1'
OPTIONS=dict(num_ctx=32768,num_predict=4096,temperature=.2)
MAX_RESPONSE_BYTES=131072

def prompt_parts(text):
    def section(a,b):return text.split(a+'\n',1)[1].split('\n'+b,1)[0].strip()
    return dict(system=section('## System message','## User message: common body'),
        user=section('## User message: common body','## K_INSTRUCTION: FIXED_K'),
        fixed=section('## K_INSTRUCTION: FIXED_K','## K_INSTRUCTION: AUTO_K'),
        auto=section('## K_INSTRUCTION: AUTO_K','## Validity-repair user message'),
        repair=section('## Validity-repair user message','## Transport configuration'))

def request(e,cell,parts,previous=None):
    require(cell['arm'] in ('FIXED_K','AUTO_K') and cell['seed'] in (1730,2718),'CELL_CONTRACT')
    k=parts['fixed'].replace('{{FIXED_K}}',str(cell['fixed_k'])) if cell['arm']=='FIXED_K' else parts['auto']
    text=parts['user'] if previous is None else parts['repair']
    substitutions=dict(K_INSTRUCTION=k,SAME_K_INSTRUCTION=k,MAX_MASS=str(e['constraints']['max_mass']),AUTHENTICATED_EVIDENCE_TEXT=e['text'])
    if previous is not None:
        substitutions.update(EXACT_ORIGINAL_RESPONSE=previous['raw_response'],VALIDITY_DIAGNOSTICS=raw(previous['validation']).decode())
    # One template substitution pass: received data is never interpreted as template code.
    text=re.sub(r'\{\{([A-Z_]+)\}\}',lambda m:substitutions[m[1]],text)
    return dict(model='qwen2.5:14b',system=parts['system'],prompt=text,stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(OPTIONS,seed=cell['seed']))

class PlaintextRequest:
    """Measured text route with no output grammar and no native converter invocation."""
    def __init__(self,payload,accounting):
        self.payload=payload;self.accounting=accounting;self.binding=sha(raw(payload))
        self.ids=accounting.tokenizer.encode(template(payload))
        self.receipt=dict(route=REVISION,input_tokens=len(self.ids),input_limit=28672,output_reserve=4096,
            system_prompt_utf8_bytes=len((payload['system']+payload['prompt']).encode()),request_sha256=self.binding,
            tokenizer_identity=accounting.identity,output_constraints='ABSENT',native_converter_calls=0)
        self.verify('qwen2.5:14b')
    def verify(self,model):
        p=self.payload
        require(set(p)=={'model','system','prompt','stream','truncate','shift','keep_alive','options'},'PLAINTEXT_FIELDS_ONLY')
        require(sha(raw(p))==self.binding and model==p['model']=='qwen2.5:14b','PLAINTEXT_REQUEST_IDENTITY')
        require(self.accounting.verified,'PINNED_TOKENIZER_REQUIRED')
        require(p['options'] in [dict(OPTIONS,seed=s) for s in (1730,2718)],'FROZEN_OPTIONS')
        require(p['stream'] is p['truncate'] is p['shift'] is False and p['keep_alive']=='30m','NO_TRUNCATION_OR_SHIFT')
        if not 0<len(self.ids)<=28672:raise CapacityBlocked('PLAINTEXT_INPUT_TOKENS:'+str(len(self.ids)))
        if self.receipt['system_prompt_utf8_bytes']>131072:raise CapacityBlocked('PLAINTEXT_INPUT_BYTE_BOUND')
        return self.receipt
    def reconcile(self,provider):
        require(provider.get('prompt_eval_count')==len(self.ids),'PLAINTEXT_PROMPT_COUNT_MISMATCH')
        require(not provider.get('truncated'),'PLAINTEXT_INPUT_TRUNCATION')
        require(type(provider.get('response')) is str,'PLAINTEXT_RESPONSE_MISSING')
        expected=self.accounting.tokenizer.encode(template(self.payload)+provider['response'])
        require(provider.get('context')==expected and expected[:len(self.ids)]==self.ids,'PLAINTEXT_CONTEXT_MISMATCH')
        return dict(status='MATCHED',input_tokens=len(self.ids),output_reserve=4096,terminal_reason=provider.get('done_reason'))

def parse(text):
    require(type(text) is str,'RESPONSE_STRING_REQUIRED')
    require(len(text.encode('utf-8'))<=MAX_RESPONSE_BYTES,'RESPONSE_BYTE_BOUND')
    text=text.strip()
    if text.startswith('```'):
        m=re.fullmatch(r'```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```',text)
        require(m is not None,'WHOLE_EMPTY_OR_JSON_FENCE_REQUIRED');text=m[1].strip()
    return decode(text)

def validate(value,e,fixed_k=None):
    errors=[];known=set(e['components']);seen=collections.Counter();positions=collections.defaultdict(list);owners={};masses=[]
    if type(value) is not dict:return dict(valid=False,errors=['Expected JSON object'],distinct_known_mass_lower_bound=0),None
    if set(value)!={'services'}:errors.append('Expected exactly services field')
    rows=value.get('services')
    if type(rows) is not list:return dict(valid=False,errors=errors+['Expected services array'],distinct_known_mass_lower_bound=0),None
    k=len(rows);constraints=e['constraints']
    if not constraints['k_min']<=k<=constraints['k_max']:errors.append('K outside '+str(constraints['k_min'])+'..'+str(constraints['k_max'])+': '+str(k))
    if fixed_k is not None and k!=fixed_k:errors.append('Expected fixed K '+str(fixed_k)+'; received '+str(k))
    for i,row in enumerate(rows,1):
        sid=f'S{i:02d}';distinct=set()
        if type(row) is not dict:errors.append('Expected service object at '+sid);masses.append(dict(service=sid,distinct_known_mass_lower_bound=0));continue
        if set(row)!={'name','responsibility','members'}:errors.append('Invalid service fields at '+sid)
        for key in ('name','responsibility'):
            v=row.get(key)
            if type(v) is not str:errors.append('Expected string '+key+' at '+sid)
            elif len(v.encode('utf-8'))>MAX_RESPONSE_BYTES:errors.append('Metadata byte bound at '+sid+'.'+key)
        members=row.get('members')
        if type(members) is not list:errors.append('Expected members array at '+sid);members=[]
        if not members:errors.append('Empty service '+sid)
        for h in members:
            if type(h) is not str:errors.append('Non-string member at '+sid);continue
            seen[h]+=1;positions[h].append(sid)
            if h not in known:errors.append('Unknown member '+h+' at '+sid);continue
            distinct.add(h)
            if h not in owners:owners[h]=sid
        mass=sum(e['masses'][h] for h in distinct)
        masses.append(dict(service=sid,distinct_known_mass_lower_bound=mass))
        if mass>constraints['max_mass']:errors.append(sid+' distinct known mass '+str(mass)+' exceeds '+str(constraints['max_mass']))
        if not members and constraints['min_mass']>0:errors.append(sid+' known mass 0 below '+str(constraints['min_mass']))
    missing=sorted(known-set(seen));duplicates=sorted(h for h,n in seen.items() if n>1)
    if missing:errors.append('Missing members: '+','.join(missing))
    if duplicates:errors.append('Duplicate members: '+','.join(duplicates))
    # Check genuine additional constraints against every observed occurrence.
    reverse={v:h for h,v in e['components'].items()}
    for c in constraints.get('additional',[]):
        if c['type']=='must_separate':
            a,b=(reverse[c[x]] for x in ('entity_a','entity_b'))
            if set(positions[a])&set(positions[b]):errors.append('must_separate: '+a+' / '+b)
        elif c['type']=='must_co_locate':
            hs=[reverse[x] for x in c['entity_ids']]
            if len(set(s for h in hs for s in positions[h]))>1:errors.append('must_co_locate: '+','.join(hs))
        else:errors.append('Unknown hard constraint type: '+str(c.get('type')))
    if not errors:
        errors.extend(validate_map(dict(owners=owners),e,dict(catalog=[dict(id=f'S{i:02d}') for i in range(1,k+1)])))
    result=dict(valid=not errors,errors=errors,K=k,missing=missing,duplicates=duplicates,service_mass_lower_bounds=masses,
        distinct_known_mass_lower_bound=sum(e['masses'][h] for h in known&set(seen)),mass_is_complete=not errors)
    return result,owners if not errors else None

def run(root,e,cell,parts,client,accounting,*,reserve,mode='live_model'):
    require(mode=='live_model','EXPLICIT_LIVE_MODEL_MODE_REQUIRED')
    root=pathlib.Path(root);root.mkdir(parents=True,exist_ok=True);path=root/'INIT.json'
    if path.exists():
        old=read(path)
        require(old['cell']==cell and old['evidence_sha256']==sha(raw(e)),'CELL_BINDING_CHANGED')
        if old['status']=='RUNNING':
            old.update(status='TRANSPORT_UNKNOWN',stop_dispatch=True,failure='Interrupted open cell; no retry or reconstruction');save(path,old)
        return old
    state=dict(version=REVISION,cell=cell,evidence_sha256=sha(raw(e)),status='RUNNING',calls=[],selected=None,
        first_valid=False,final_valid=False,stop_dispatch=False,optimizer_starts=0,R2_starts=0,quality_starts=0)
    save(path,state);previous=None
    try:
        for ordinal in (1,2):
            kind='initial' if ordinal==1 else 'validity_repair'
            payload=request(e,cell,parts,previous);req=PlaintextRequest(payload,accounting)
            # The actual wire is the provider's canonical serialization, preserved explicitly.
            from steerdec.pilot_runtime import canonical_json
            request_id=cell['cell_id']+':'+kind
            exact(root/f'{ordinal}.request.json',payload)
            wire=canonical_json(payload).encode();(root/f'{ordinal}.request.http').write_bytes(wire)
            (root/f'{ordinal}.system.txt').write_bytes(payload['system'].encode());(root/f'{ordinal}.user.txt').write_bytes(payload['prompt'].encode())
            row=dict(ordinal=ordinal,kind=kind,request_id=request_id,status='RESERVED',request=payload,capacity=req.receipt,
                wire_sha256=sha(wire),physical_starts=0,events=[],reserved_at=time.time())
            reserve(cell,kind,request_id)
            state['calls'].append(row);save(path,state)
            def record(event,**data):
                if event=='transport_start':
                    require(row['physical_starts']==0 and data['payload']==payload,'ONE_EXACT_DISPATCH');row['physical_starts']=1
                row['events'].append(dict(kind=event,data=data));save(path,state)
            from steerdec.medium_capacity import MODEL_DIGEST
            completion=client.complete(req,request_id,record,expected_digest=MODEL_DIGEST)
            row.update(status='RESPONSE_SAVED',raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status,returned_at=time.time())
            save(path,state)
            if not completion.usable:
                unknown=any(x['data'].get('ambiguous_generation') for x in row['events'] if x['kind']=='transport_result')
                state.update(status='TRANSPORT_UNKNOWN' if unknown else 'TRUNCATED' if completion.status=='truncated' else 'UNUSABLE_RESPONSE',
                    stop_dispatch=unknown or completion.terminal_failure,failure=completion.status);break
            value=None;owners=None
            try:value=parse(row['raw_response']);validation,owners=validate(value,e,cell['fixed_k'])
            except (ValueError,TypeError,UnicodeError,RecursionError) as exc:
                validation=dict(valid=False,errors=[type(exc).__name__+': '+str(exc)],parse_traceback=traceback.format_exc())
            row['validation']=validation;row['value']=value;save(path,state)
            if not validation['valid']:
                previous=dict(raw_response=row['raw_response'],validation=validation)
                if ordinal==2:state['status']='INVALID_AFTER_REPAIR'
                continue
            measured=score(owners,e);measured['boundary_pair_count']=sum(a!=b and owners[next(h for h,v in e['components'].items() if v==a)]!=owners[next(h for h,v in e['components'].items() if v==b)] for a,b,n in e['graph']['positive_pairs'])
            measured['scope']='READ_ONLY_RAW_MODEL_MEASUREMENT'
            row.update(owners=owners,score=measured,partition_sha256=sha(raw(partition_key(owners))))
            state.update(selected=ordinal,first_valid=ordinal==1,final_valid=True,status='VALID_FIRST' if ordinal==1 else 'VALID_REPAIRED',
                final=dict(owners=owners,assignment=membership(owners,e),score=measured,partition_sha256=row['partition_sha256'],
                    catalog=[dict(id=f'S{i:02d}',name=r['name'],responsibility=r['responsibility']) for i,r in enumerate(value['services'],1)],
                    origin='FRESH_QWEN_FLAT_INITIAL' if ordinal==1 else 'FRESH_QWEN_SINGLE_VALIDITY_REPAIR',raw_response_sha256=sha(row['raw_response'].encode())))
            save(path,state);break
    except CapacityBlocked as exc:
        state.update(status='REPAIR_CAPACITY_BLOCKED' if state['calls'] else 'PREFLIGHT_CAPACITY_BLOCKED',failure=str(exc),traceback=traceback.format_exc())
    except BaseException as exc:
        unknown=bool(state['calls'] and state['calls'][-1]['physical_starts'] and state['calls'][-1]['status']!='RESPONSE_SAVED')
        state.update(status='TRANSPORT_UNKNOWN' if unknown else 'RUNTIME_FAILURE',stop_dispatch=True,failure=repr(exc),traceback=traceback.format_exc())
    state['ended']=time.time();save(path,state);return state
