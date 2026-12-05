"""Small model-authored ownership transactions. No ownership optimization."""
import collections,copy,itertools,json,os,time,traceback
from pathlib import Path
from .binding import HERE,BASE,read,raw,sha,require
from va import direct_initializer as direct
from va.initializer import template,CapacityBlocked
from . import guard as guard24

REVISION='VA_B6_Q25_STABILITY_24_V1'
def compact(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def supported(e):
    c=e['constraints'];N=len(e['components'])
    require(3<=N<=536 and len(set(e['components'].values()))==N,'UNSUPPORTED_POPULATION')
    require(set(e['masses'])==set(e['components']) and all(type(v) is int and v==1 for v in e['masses'].values()),'UNSUPPORTED_NONUNIT_MASS')
    require(c['k_min']==3 and c['k_max']==12 and c['min_mass']==1 and c['max_mass']==N//2 and not c.get('additional'),'UNSUPPORTED_CONSTRAINTS')
    require(set(c)<= {'k_min','k_max','min_mass','max_mass','maximum_mass_denominator','total_entity_mass','additional'},'UNKNOWN_CONSTRAINT_FIELD')
    if 'total_entity_mass' in c:require(c['total_entity_mass']==N,'TOTAL_MASS')
    if 'maximum_mass_denominator' in c:require(c['maximum_mass_denominator']==2,'CAP_DENOMINATOR')

def partial(value,e):
    supported(e)
    require(type(value) is dict and set(value)=={'services'},'INVALID_STRUCTURE')
    rows=value['services'];require(type(rows) is list and 3<=len(rows)<=12,'INVALID_K_OR_SERVICES')
    occurrences=collections.defaultdict(list);catalog=[]
    for i,r in enumerate(rows,1):
        sid=f'S{i:02d}'
        require(type(r) is dict and set(r)=={'name','responsibility','members'},'INVALID_SERVICE_STRUCTURE')
        require(type(r['name']) is str and type(r['responsibility']) is str and type(r['members']) is list,'INVALID_SERVICE_FIELD_TYPE')
        catalog.append(dict(id=sid,name=r['name'],responsibility=r['responsibility']))
        for j,h in enumerate(r['members']):
            require(type(h) is str and h in e['components'],'UNKNOWN_OR_INVALID_TYPE')
            occurrences[h].append(dict(service=sid,position=j))
    owners={h:occurrences[h][0]['service'] for h in sorted(e['components']) if len(occurrences[h])==1}
    return dict(catalog=catalog,owners=owners,unresolved=sorted(set(e['components'])-set(owners)),
        original_occurrences={h:occurrences[h] for h in sorted(e['components'])},released=[],version=0)
def loads(p):return {r['id']:sum(v==r['id'] for v in p['owners'].values()) for r in p['catalog']}
def validate_partial(p,e):
    supported(e)
    require(set(p['owners']).isdisjoint(p['unresolved']) and set(p['owners'])|set(p['unresolved'])==set(e['components']),'PARTIAL_EXACT_COVER')
    require(len(p['unresolved'])==len(set(p['unresolved'])) and p['unresolved']==sorted(p['unresolved']),'UNRESOLVED_CANONICAL')
    require(set(p['owners'].values())<=set(loads(p)),'PARTIAL_OWNER_DOMAIN')
    initial={h:v[0]['service'] for h,v in p['original_occurrences'].items() if len(v)==1}
    require(all(p['owners'].get(h)==s for h,s in initial.items() if h not in p['released']),'UNCONTESTED_OWNER_CHANGED')

def next_question(p,e):
    validate_partial(p,e);ls=loads(p);cap=e['constraints']['max_mass']
    over=next((s for s,n in ls.items() if n>cap),None)
    if over:
        choices=[{'release':h} for h,s in sorted(p['owners'].items()) if s==over]
        return dict(kind='overload_release',handles=[],group=over,choices=choices)
    if len(p['unresolved'])<sum(n==0 for n in ls.values()):
        choices=[{'release':h} for h,s in sorted(p['owners'].items()) if ls[s]>1]
        return dict(kind='empty_release',handles=[],choices=choices)
    if not p['unresolved']:return None
    hs=p['unresolved'][:2];choices=[]
    for dest in itertools.product(ls,repeat=len(hs)):
        hypothetical=ls.copy()
        for s in dest:hypothetical[s]+=1
        u=len(p['unresolved'])-len(hs)
        if all(v<=cap for v in hypothetical.values()) and sum(v==0 for v in hypothetical.values())<=u<=sum(cap-v for v in hypothetical.values()):
            choices.append({'owners':dict(zip(hs,dest))})
    require(0<len(choices)<=144,'NO_FEASIBLE_ASSIGNMENT_OR_NATIVE_BOUND')
    return dict(kind='assignment',handles=hs,choices=choices)

def host_action(action,p,e,q):
    """Independent action validation, without taking a fallback alternative."""
    require(type(action) is dict,'ACTION_OBJECT')
    ls=loads(p);cap=e['constraints']['max_mass']
    if q['kind']=='assignment':
        require(set(action)=={'owners'} and type(action['owners']) is dict and set(action['owners'])==set(q['handles']),'ACTION_EXACT_HANDLES')
        for h,s in action['owners'].items():
            require(h in p['unresolved'] and type(s) is str and s in ls,'ACTION_DOMAIN');ls[s]+=1
        remaining=len(p['unresolved'])-len(action['owners'])
        require(max(ls.values())<=cap and sum(v==0 for v in ls.values())<=remaining<=sum(cap-v for v in ls.values()),'ACTION_NOT_COMPLETABLE')
    else:
        require(set(action)=={'release'} and type(action['release']) is str and action['release'] in p['owners'],'RELEASE_DOMAIN')
        sid=p['owners'][action['release']]
        if q['kind']=='overload_release':require(sid==q['group'] and ls[sid]>cap,'RELEASE_OVERLOAD')
        else:require(q['kind']=='empty_release' and ls[sid]>1 and len(p['unresolved'])<sum(v==0 for v in ls.values()),'RELEASE_EMPTY')
    require(action in q['choices'],'ACTION_NOT_IN_LANGUAGE')
    return action

def apply(p,e,q,action,parent_sha):
    require(sha(raw(p))==parent_sha,'STALE_PARENT')
    host_action(action,p,e,q)
    n=copy.deepcopy(p)
    if q['kind']=='assignment':
        n['owners'].update(action['owners'])
        n['unresolved']=sorted(set(n['unresolved'])-set(action['owners']))
    else:
        h=action['release'];del n['owners'][h]
        n['unresolved']=sorted(n['unresolved']+[h]);n['released'].append(h)
    n['version']+=1;validate_partial(n,e)
    return n
def full_value(p):
    return dict(services=[dict(name=r['name'],responsibility=r['responsibility'],
        members=sorted(h for h,s in p['owners'].items() if s==r['id'])) for r in p['catalog']])

def initial_payload(e,cell):
    p=direct.request(e,dict(cell,arm='AUTO_K',fixed_k=None),read(HERE/'PROMPT_PARTS.json'))
    p['options']['num_predict']=8192
    p['prompt']+='\nIf necessary, the host will request isolated ownership clarifications while preserving unaffected owners and these service meanings.'
    guard24.request(p,'initial')
    return p
def repair_payload(e,cell,p,q):
    require(len(q['choices'])<=(144 if q['kind']=='assignment' else 536),'NATIVE_CHOICE_BOUND')
    roles=p['catalog'];selected=q['handles'] if q['kind']=='assignment' else [v['release'] for v in q['choices']]
    # Full D_eval and bounded source evidence remain intact in e.text.
    body={'kind':q['kind'],'service_roles':roles,'loads':loads(p),'stable_owners':p['owners'],
        'unresolved':p['unresolved'],'selected_handles':selected,'original_occurrences':p['original_occurrences'],
        'feasible_choices':q['choices'],'parent_state_sha256':sha(raw(p))}
    prompt=('Choose exactly one of the feasible JSON records below. Preserve the service meanings and every other owner. '
        'A release detaches exactly one TYPE; it does not choose a destination. For owners, decide only the listed one or two TYPEs. '
        'Use the evidence and service responsibilities. Feasible alternatives are ordered canonically without a recommendation. '
        'Do not calculate metric values. Return only the chosen JSON record.\n'+compact(body)+'\nFULL AUTHENTICATED EVIDENCE:\n'+e['text'])
    payload=dict(model='qwen2.5:14b',system=read(HERE/'PROMPT_PARTS.json')['system'],prompt=prompt,
        format={'enum':q['choices']},stream=False,truncate=False,shift=False,keep_alive='30m',
        options=dict(num_ctx=32768,num_predict=256,temperature=.2,seed=cell['seed']))
    guard24.request(payload,q['kind'])
    return payload

class NativeChoices:
    def __init__(self,accounting,converter):
        self.accounting=accounting;self.converter=converter
    def compile(self,choices):
        from steerdec.negative_native import compile_schema,NativeGrammar
        grammar,seconds,identity=compile_schema(self.converter,{'enum':choices})
        native=NativeGrammar(self.accounting.tokenizer,grammar)
        try:
            for c in choices:require(native.accepts(compact(c))[0],'COMPILED_LANGUAGE_REJECTED_ALLOWED')
        finally:native.close()
        return grammar,dict(identity,converter_seconds=seconds,alternatives=len(choices),converter_sha256=sha(Path(self.converter).read_bytes()))
    def accepts(self,grammar,text):
        if not text:return False
        from steerdec.negative_native import NativeGrammar
        native=NativeGrammar(self.accounting.tokenizer,grammar)
        try:return native.accepts(text)[0]
        finally:native.close()

class Request:
    def __init__(self,payload,kind,accounting,native=None,choices=None):
        self.payload=payload;self.kind=kind;self.accounting=accounting;self.binding=sha(raw(payload));self.grammar=None
        self.ids=accounting.tokenizer.encode(template(payload));cap=8192 if kind=='initial' else 256
        # Preserve the historical input safety ceiling as well as the larger output reserve.
        limit=min(28672,32768-cap)
        self.receipt=dict(route=REVISION,input_tokens=len(self.ids),input_limit=limit,output_reserve=cap,
            request_sha256=self.binding,tokenizer_identity=accounting.identity,initial_unconstrained=kind=='initial')
        require(accounting.verified,'PINNED_TOKENIZER_REQUIRED')
        if not 0<len(self.ids)<=limit or len((payload['system']+payload['prompt']).encode())>131072:
            raise CapacityBlocked('PROMPT_CAPACITY:'+str(self.receipt))
        if choices is not None:
            self.grammar,self.receipt['native']=native.compile(choices)
            self.receipt['max_choice_tokens']=max(len(accounting.tokenizer.encode(compact(c))) for c in choices)
            require(self.receipt['max_choice_tokens']<256,'CHOICE_OUTPUT_CAPACITY')
        self.verify('qwen2.5:14b')
    def verify(self,model):
        guard24.request(self.payload,self.kind,model)
        require(sha(raw(self.payload))==self.binding,'REQUEST_CHANGED')
        return self.receipt
    def reconcile(self,p):
        require(p.get('prompt_eval_count')==len(self.ids),'PROMPT_COUNT_MISMATCH')
        require(not p.get('truncated') and type(p.get('response')) is str,'INPUT_TRUNCATION_OR_RESPONSE')
        expected=self.accounting.tokenizer.encode(template(self.payload)+p['response'])
        require(p.get('context')==expected and expected[:len(self.ids)]==self.ids,'CONTEXT_TOKEN_MISMATCH')
        return dict(status='MATCHED',input_tokens=len(self.ids),output_reserve=self.receipt['output_reserve'],terminal_reason=p.get('done_reason'))

class Store:
    """Task-local create-once receipts and atomic checkpoints, optionally mirrored."""
    def __init__(self,root,durable=None):self.root=Path(root);self.durable=None if durable is None else Path(durable)
    def put(self,name,value,once=False):
        b=raw(value);self.bytes(name,b,once)
    def bytes(self,name,b,once=False):
        for root in [self.root]+([] if self.durable is None else [self.durable]):
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
            if once and p.exists():
                require(p.read_bytes()==b,'CREATE_ONCE_RECEIPT_CHANGED:'+name);continue
            if once:
                with p.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
                require(p.read_bytes()==b,'CREATE_ONCE_READBACK')
                continue
            part=p.with_name(p.name+'.part')
            with part.open('wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
            os.replace(part,p);require(p.read_bytes()==b,'DURABLE_READBACK')
    def get(self,name):return read(self.root/name)
    def exists(self,name):return (self.root/name).exists()

def replay_commit(store,label,p,e,q,received,model_identity,request_sha,native,grammar):
    guard24.identity(model_identity,'REPLAY_CURRENT_IDENTITY')
    require(received['model_identity']==model_identity and received['request_sha256']==request_sha and received['parent_sha256']==sha(raw(p)),'RECEIPT_AUTHENTICATION')
    require(received['usable'],'UNUSABLE_DECISION')
    text=received['content'];require(native.accepts(grammar,text),'NATIVE_RESPONSE_REJECTION')
    action=direct.parse(text);host_action(action,p,e,q)
    n=apply(p,e,q,action,received['parent_sha256'])
    receipt=dict(parent_sha256=sha(raw(p)),child_sha256=sha(raw(n)),request_sha256=request_sha,
        received_sha256=sha(raw(received)),action=action,kind=q['kind'],forced_singleton=len(q['choices'])==1)
    store.put(label+'/COMMIT.json',receipt,once=True)
    store.put('CHECKPOINT.json',n)
    return n

