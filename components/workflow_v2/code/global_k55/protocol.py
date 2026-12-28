"""One immutable catalog and stateless pages; no semantic redispatch."""
from pathlib import Path
import json,time,traceback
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
 return dict(input_tokens=n,input_bytes=size,output_reserve=reserve,num_ctx=32768,transport_byte_limit=131072,framed_sha256=sha(framed.encode()),fits=n+reserve<=32768 and size<=131072)

def dispatch(request,cap,directory,resources,guard,source_hash):
 directory=Path(directory);require(cap['fits'],'CAPACITY_BLOCKED_NO_DISPATCH');directory.mkdir(parents=True,exist_ok=True)
 exact(directory/'REQUEST.json',request);exact(directory/'CAPACITY.json',cap)
 intent=directory/'INTENT.json';returned=directory/'RESPONSE.json'
 if returned.exists():
  receipt=read(returned);require(receipt['request_sha256']==digest(request),'RESPONSE_BINDING');return receipt
 require(not intent.exists(),'AMBIGUOUS_DISPATCH_NO_RETRY')
 identity=guard.live();render=resources.client.post('/api/generate',dict(request,_debug_render_only=True))
 require(render.get('_debug_info',{}).get('rendered_template')==template(request) and not render.get('response'),'PROVIDER_FRAMED_TEMPLATE_IDENTITY')
 save(intent,dict(request_sha256=digest(request),source_features_sha256=source_hash,model_identity=identity,capacity=cap,dispatch_namespace=str(directory),started_UTC=now()))
 tick=time.perf_counter()
 try:response=resources.client.post('/api/generate',request,timeout=1800)
 except Exception:
  save(directory/'OPERATIONAL_FAILURE.json',dict(ambiguous_completion=True,error=traceback.format_exc(),seconds=time.perf_counter()-tick));raise
 receipt=dict(request_sha256=digest(request),response=response,wall_seconds=time.perf_counter()-tick,completed_UTC=now(),dispatch_namespace=str(directory),fresh_generation=True)
 save(returned,receipt);guard.live();require(type(response) is dict and response.get('done') is True,'NO_COMPLETED_RESPONSE_NO_FORMAT_FALLBACK')
 return receipt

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
