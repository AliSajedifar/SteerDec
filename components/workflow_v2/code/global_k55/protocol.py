"""One immutable catalog and stateless pages; no semantic redispatch."""
from pathlib import Path
import json, os, time, traceback
from global_k54.protocol import bounds,template
from .common import *
from .prompts import *
from .projection import encode,decode,LEGEND,ownership_view

def payload(view,kind,k=None,targets=None):
 b=view['domain'];handles=[r[0] for r in view['inventory']['types']]
 if kind=='catalog':
  schema=dict(type='object',required=['services'],additionalProperties=False,properties=dict(services=dict(type='array',minItems=b['lo'],maxItems=b['hi'],items=dict(type='object',required=['name','scope','anchor'],additionalProperties=False,properties=dict(name=dict(type='string'),scope=dict(type='string'),anchor=dict(type='string',enum=handles))))))
  system,prefix,reserve=CATALOG_SYSTEM,CATALOG_PREFIX,3072
 else:
  require(kind=='ownership' and k>=3 and targets,'OWNERSHIP_ARGUMENTS')
  schema=dict(type='object',required=['owners'],additionalProperties=False,properties=dict(owners=dict(type='array',minItems=len(targets),maxItems=len(targets),items=dict(type='integer',enum=list(range(1,k+1))))))
  system,prefix,reserve=OWNERSHIP_SYSTEM,OWNERSHIP_PREFIX,512
 wire=encode(view);require(decode(wire)==view,'EXACT_PROJECTED_WIRE_ROUND_TRIP')
 return dict(model='qwen2.5:14b',system=system,prompt=prefix+LEGEND+'\n'+wire,format=schema,stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(num_ctx=32768,num_predict=reserve,temperature=0.0,seed=1730))

def capacity(request,accounting):
 framed=template(request);n=len(accounting.tokenizer.encode(framed));size=len(framed.encode());reserve=request['options']['num_predict']
 require(accounting.verified,'AUTHENTICATED_TOKENIZER_REQUIRED')
 return dict(stage="K55",input_token_limit=32768,input_tokens=n,input_bytes=size,output_reserve=reserve,num_ctx=32768,transport_byte_limit=131072,framed_sha256=sha(framed.encode()),fits=n+reserve<=32768 and size<=131072)

def check_capacity(request, cap):
    """Check persisted framing and limits without acquiring the provider."""
    frame = template(request).encode()
    limit = 8192 if cap['stage'] in ('ownership', 'concern') else 32768
    require(cap['stage'] in ('K55', 'K', 'ownership', 'catalog', 'concern', 'translation') and
            cap['input_token_limit'] == limit and cap['num_ctx'] == 32768 and
            cap['transport_byte_limit'] == 131072 and type(cap['input_tokens']) is int and
            cap.get('fits') is True and cap['framed_sha256'] == sha(frame) and
            cap['input_bytes'] == len(frame) <= cap['transport_byte_limit'] and
            cap['output_reserve'] == request['options']['num_predict'] and
            cap['num_ctx'] == request['options']['num_ctx'] and
            0 <= cap['input_tokens'] <= cap['input_token_limit'] and
            cap['input_tokens'] + cap['output_reserve'] <= cap['num_ctx'],
            'CAPACITY_BLOCKED_NO_DISPATCH')


def _binding(request, cap, source_hash, model):
    from b6_q25_rc1.guard import identity
    identity(model, 'ACCEPTED_CALL_MODEL')
    check_capacity(request, cap)
    require(request['model'] == model['target_model'], 'REQUEST_MODEL_BINDING')
    return dict(request_sha256=digest(request), source_features_sha256=source_hash,
                capacity_sha256=digest(cap), model_identity=model)


def _acceptance(intent, receipt, after):
    require(intent['model_identity']['identity'] == after['identity'], 'POST_CALL_MODEL_CHANGED')
    response = receipt['response']
    require(isinstance(response, dict) and response.get('done') is True,
            'NO_COMPLETED_RESPONSE_NO_FORMAT_FALLBACK')
    require(receipt['fresh_generation'] is True and receipt['completed_UTC'] >= intent['started_UTC'] and
            receipt['request_sha256'] == intent['request_sha256'] and
            receipt['dispatch_namespace'] == intent['dispatch_namespace'], 'RESPONSE_BINDING')
    return dict(schema='steerdec-maker-acceptance-v2', status='ACCEPTED', done=True,
                intent_sha256=digest(intent), response_sha256=digest(receipt),
                post_call_identity=after, binding=intent['binding'])


def accepted_call(directory, request, cap, source_hash, model):
    """Only an acceptance written after the original live guard is replayable."""
    directory = Path(directory)
    require(not (directory/'OPERATIONAL_FAILURE.json').exists() and
            (directory/'ACCEPTED.json').is_file(), 'AMBIGUOUS_DISPATCH_NO_RETRY')
    intent = read(directory/'INTENT.json')
    receipt = read(directory/'RESPONSE.json')
    accepted = read(directory/'ACCEPTED.json')
    expected = _binding(request, cap, source_hash, model)
    require(intent['binding'] == expected and intent['model_identity']['identity'] == model and
            intent['request_sha256'] == expected['request_sha256'] and
            intent['source_features_sha256'] == source_hash and
            intent['capacity'] == cap == read(directory/'CAPACITY.json') and
            digest(read(directory/'REQUEST.json')) == expected['request_sha256'] and
            intent['dispatch_namespace'] == str(directory.resolve()), 'DISPATCH_BINDING')
    require(accepted == _acceptance(intent, receipt, accepted['post_call_identity']),
            'ORIGINAL_ACCEPTANCE_DRIFT')
    return receipt


def dispatch(request, cap, directory, resources, guard, source_hash, *, ledger=None):
    directory = Path(directory)
    require(cap['fits'] is True, 'CAPACITY_BLOCKED_NO_DISPATCH')
    directory.mkdir(parents=True, exist_ok=True)
    intent = directory/'INTENT.json'
    returned = directory/'RESPONSE.json'
    accepted = directory/'ACCEPTED.json'
    failure = directory/'OPERATIONAL_FAILURE.json'
    if any(p.exists() for p in (intent, returned, accepted, failure,
                                directory/'VALIDATION.json', directory/'TRANSPORTED_REQUEST.json')):
        require(accepted.is_file(), 'AMBIGUOUS_DISPATCH_NO_RETRY')
        if ledger is not None:
            ledger.verify(directory, read(intent))
        return accepted_call(directory, request, cap, source_hash, guard.live()['identity'])
    if ledger is not None:
        require(ledger.key(directory) not in ledger.slots, 'UNKNOWN_NOT_REISSUED: lost call evidence')

    exact(directory/'REQUEST.json', request)
    exact(directory/'CAPACITY.json', cap)
    identity = guard.live()
    binding = _binding(request, cap, source_hash, identity['identity'])
    render = resources.client.post('/api/generate', dict(request, _debug_render_only=True))
    require(render.get('_debug_info', {}).get('rendered_template') == template(request)
            and not render.get('response'), 'PROVIDER_FRAMED_TEMPLATE_IDENTITY')
    reservation = dict(request_sha256=digest(request), source_features_sha256=source_hash,
                       model_identity=identity, capacity=cap, binding=binding,
                       dispatch_namespace=str(directory.resolve()), started_UTC=now())
    if ledger is not None:
        ledger.reserve(directory, reservation)
    # Exclusive even if two processes observed the same empty namespace.
    with intent.open('xb') as stream:
        stream.write(raw(reservation))
        stream.flush()
        os.fsync(stream.fileno())
    tick = time.perf_counter()
    try:
        response = resources.client.post('/api/generate', request, timeout=1800)
        receipt = dict(request_sha256=digest(request), response=response,
                       wall_seconds=time.perf_counter()-tick, completed_UTC=now(),
                       dispatch_namespace=reservation['dispatch_namespace'], fresh_generation=True)
        exact(returned, receipt)
        acceptance = _acceptance(reservation, receipt, guard.live())
    except Exception:
        save(failure, dict(ambiguous_completion=True, error=traceback.format_exc(),
                           seconds=time.perf_counter()-tick))
        raise
    exact(accepted, acceptance)
    return accepted_call(directory, request, cap, source_hash, identity['identity'])


class Parsed(dict):
 def __init__(self,pairs):
  super().__init__(pairs);self.duplicates=len(pairs)!=len(self);self.any_duplicates=self.duplicates or any(dupes(v) for k,v in pairs)
def dupes(x):
 return x.any_duplicates if isinstance(x,Parsed) else any(dupes(v) for v in x) if isinstance(x,list) else False
def parse(response):
 try:return json.loads(response.get('response',''),object_pairs_hook=Parsed),None
 except (ValueError,TypeError) as e:return None,str(e)
def complete(response):return response.get('done') is True and response.get('done_reason')=='stop' and response.get('eval_count',0)>0

def catalog_result(response,domain,handles):
 obj,error=parse(response);services=obj.get('services') if isinstance(obj,Parsed) and not obj.duplicates else None
 count=len(services) if isinstance(services,list) else None
 preserved=count in domain['allowed_K'] if count is not None else False
 try:
  require(complete(response),'INCOMPLETE_OR_TRUNCATED_CATALOG');require(obj is not None and not dupes(obj),'INVALID_JSON_OR_DUPLICATE_KEYS')
  require(isinstance(obj,Parsed) and set(obj)=={'services'} and isinstance(services,list),'EXACT_CATALOG_SHAPE')
  require(preserved,'CATALOG_LENGTH_OUTSIDE_DOMAIN')
  for row in services:
   require(isinstance(row,Parsed) and set(row)=={'name','scope','anchor'},'EXACT_SERVICE_SHAPE')
   require(all(type(row[k]) is str and row[k].strip() for k in ('name','scope','anchor')),'NONEMPTY_SERVICE_FIELDS')
   require(row['anchor'] in handles,'CURRENT_SOURCE_ANCHOR_REQUIRED')
  require(len({r['anchor'] for r in services})==count,'DISTINCT_ANCHORS_REQUIRED');error=None
 except ValueError as e:error=str(e)
 valid=error is None
 return dict(valid=valid,services=[dict(s) for s in services] if valid else None,chosen_K=count if preserved else domain['fallback_k'],origin='QWEN_SERVICE_PLAN' if valid else 'HOST_CATALOG_FAILURE_PRESERVED_COUNT' if preserved else 'HOST_K_AND_CATALOG_FALLBACK',reason=error,domain=domain)

def owners_result(response,length,k):
 obj,error=parse(response);owners=obj.get('owners') if isinstance(obj,Parsed) else None
 aligned=complete(response) and isinstance(obj,Parsed) and not dupes(obj) and set(obj)=={'owners'} and isinstance(owners,list) and len(owners)==length
 if not aligned:return dict(owners=[None]*length,valid_slots=0,invalid_slots=list(range(length)),page_failure=True,reason=error or 'UNUSABLE_COMPLETION_SHAPE_OR_LENGTH')
 out=[v if type(v) is int and 1<=v<=k else None for v in owners]
 return dict(owners=out,valid_slots=sum(v is not None for v in out),invalid_slots=[i for i,v in enumerate(out) if v is None],page_failure=False,reason='INVALID_OWNER_SLOT' if None in out else None)

def page_plan(source,profile,services,accounting):
 anchors={s['anchor'] for s in services};targets=[r[0] for r in profile['inventory']['types'] if r[0] not in anchors];pages=[];splits=[]
 def add(ts,origin):
  view=ownership_view(source,profile,services,ts);req=payload(view,'ownership',len(services),ts);cap=capacity(req,accounting)
  if not cap['fits']:
   require(len(ts)>1,'OWNERSHIP_SINGLE_TYPE_CAPACITY_BLOCKER:'+json.dumps(cap))
   half=len(ts)//2;splits.append(dict(targets=ts,capacity=cap,children=[ts[:half],ts[half:]]));add(ts[:half],origin+'L');add(ts[half:],origin+'R');return
  pages.append(dict(targets=ts,request=req,request_sha256=digest(req),profile_sha256=digest(view),capacity=cap,split_origin=origin))
 for i in range(0,len(targets),48):add(targets[i:i+48],str(i//48+1))
 require([h for p in pages for h in p['targets']]==targets,'EXACT_TARGET_ONCE_IN_PAGE_PLAN')
 return dict(pages=pages,capacity_splits=splits,targets=targets,anchor_handles=sorted(anchors),created_UTC=now(),catalog_sha256=digest(services),independent_pages=True,prior_page_answers_in_requests=False)
