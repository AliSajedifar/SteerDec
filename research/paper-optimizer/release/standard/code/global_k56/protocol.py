"""One scalar K, exactly-K catalog and explicit TYPE-keyed ownership; no retries."""
from pathlib import Path
import json
from global_k54.protocol import bounds,template
from global_k55.protocol import dispatch
from .common import *
from .prompts import *
from .projection import encode,decode,LEGEND,catalog_profile,local_view,render_local

def payload(profile,stage,k=None,targets=None):
 handles=[r[0] for r in profile['inventory']['types']] if stage!='ownership' else None
 if stage=='K':
  schema=dict(type='object',required=['k'],additionalProperties=False,properties=dict(k=dict(type='integer',enum=profile['domain']['allowed_K'])))
  view=profile;system,prefix,reserve=K_SYSTEM,K_PREFIX,128
 elif stage=='catalog':
  require(type(k) is int,'FIXED_K_REQUIRED');view=catalog_profile(profile,k)
  schema=dict(type='object',required=['services'],additionalProperties=False,properties=dict(services=dict(type='array',minItems=k,maxItems=k,items=dict(type='object',required=['name','scope','anchor'],additionalProperties=False,properties=dict(name=dict(type='string'),scope=dict(type='string'),anchor=dict(type='string',enum=handles))))))
  system,prefix,reserve=CATALOG_SYSTEM,CATALOG_PREFIX,3072
 else:
  require(stage=='ownership' and targets and k==profile['chosen_K'],'LOCAL_STAGE_ARGUMENTS')
  service_ids=[s['service_id'] for s in profile['fixed_service_catalog']]
  slot=lambda:dict(type='object',required=['basis','service_id'],additionalProperties=False,properties=dict(basis=dict(type='string'),service_id=dict(type='string',enum=service_ids)))
  schema=dict(type='object',required=targets,additionalProperties=False,properties={h:slot() for h in targets})
  system,prefix,reserve=OWNERSHIP_SYSTEM,OWNERSHIP_PREFIX,2048
 if stage=='ownership':text=render_local(profile)
 else:
  wire=encode(view);require(decode(wire)==view,'EXACT_GLOBAL_PROJECTION_ROUND_TRIP');text=LEGEND+'\n'+wire
 return dict(model='qwen2.5:14b',system=system,prompt=prefix+text,format=schema,stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(num_ctx=32768,num_predict=reserve,temperature=0.0,seed=1730))

def capacity(request,accounting,stage):
 require(accounting.verified,'AUTHENTICATED_TOKENIZER_REQUIRED');framed=template(request)
 count=len(accounting.tokenizer.encode(framed));size=len(framed.encode());reserve=request['options']['num_predict'];limit=8192 if stage=='ownership' else 32768
 return dict(stage=stage,input_tokens=count,input_bytes=size,output_reserve=reserve,input_token_limit=limit,num_ctx=32768,transport_byte_limit=131072,framed_sha256=sha(framed.encode()),fits=count<=limit and count+reserve<=32768 and size<=131072)

class Parsed(dict):
 def __init__(self,pairs):
  super().__init__(pairs);seen=set();self.duplicate_keys=set()
  for key,value in pairs:
   if key in seen:self.duplicate_keys.add(key)
   seen.add(key)
def duplicates(obj):
 if isinstance(obj,Parsed):return bool(obj.duplicate_keys) or any(duplicates(v) for v in obj.values())
 return any(duplicates(v) for v in obj) if isinstance(obj,list) else False
def parse(response):
 try:return json.loads(response.get('response',''),object_pairs_hook=Parsed),None
 except (ValueError,TypeError) as exc:return None,str(exc)
def complete(response):return response.get('done') is True and response.get('done_reason')=='stop' and response.get('eval_count',0)>0

def k_result(response,domain):
 obj,error=parse(response)
 try:
  require(complete(response),'INCOMPLETE_OR_TRUNCATED_K');require(isinstance(obj,Parsed) and not duplicates(obj) and set(obj)=={'k'},'EXACT_UNAMBIGUOUS_K_OBJECT')
  require(type(obj['k']) is int and obj['k'] in domain['allowed_K'],'PERMITTED_INTEGER_K');error=None
 except ValueError as exc:error=str(exc)
 return dict(valid=error is None,chosen_K=obj['k'] if error is None else domain['fallback_k'],origin='QWEN_K' if error is None else 'HOST_K_FALLBACK',reason=error,domain=domain)

def catalog_result(response,k,handles):
 obj,error=parse(response);raw_services=obj.get('services') if isinstance(obj,Parsed) else None
 try:
  require(complete(response),'INCOMPLETE_OR_TRUNCATED_CATALOG');require(isinstance(obj,Parsed) and not duplicates(obj) and set(obj)=={'services'},'EXACT_UNAMBIGUOUS_CATALOG')
  require(isinstance(raw_services,list) and len(raw_services)==k,'EXACT_IMMUTABLE_K_LENGTH')
  for row in raw_services:
   require(isinstance(row,Parsed) and set(row)=={'name','scope','anchor'},'EXACT_SERVICE_FIELDS')
   require(all(type(row[f]) is str and row[f].strip() for f in ('name','scope','anchor')),'USABLE_SERVICE_STRINGS')
   require(row['anchor'] in handles,'CURRENT_SOURCE_ANCHOR')
  require(len({r['anchor'] for r in raw_services})==k,'DISTINCT_ANCHORS');error=None
 except ValueError as exc:error=str(exc)
 valid=error is None;raw_services=[dict(s) for s in raw_services] if valid else None
 ordered=sorted(raw_services,key=lambda s:handles.index(s['anchor'])) if valid else None
 mapping=[dict(raw_index=i+1,canonical_service_id=f'S{ordered.index(row)+1:02d}',anchor=row['anchor']) for i,row in enumerate(raw_services)] if valid else []
 return dict(valid=valid,chosen_K=k,origin='QWEN_CATALOG' if valid else 'HOST_CATALOG_FAILURE_FIXED_K',reason=error,raw_services=raw_services,services=ordered,raw_to_canonical=mapping)

def owners_result(response,targets,service_ids):
 obj,error=parse(response);usable=complete(response) and isinstance(obj,Parsed);by_type={};issues=[]
 for h in targets:
  reason=None;basis=None;owner=None;basis_issue=None;slot=obj.get(h) if usable else None
  if not usable:reason=error or 'UNUSABLE_COMPLETION_OR_TOP_LEVEL_SHAPE'
  elif h in obj.duplicate_keys:reason='DUPLICATE_AMBIGUOUS_TYPE_KEY'
  elif h not in obj:reason='MISSING_TYPE_KEY'
  elif not isinstance(slot,Parsed):reason='TYPE_VALUE_NOT_OBJECT'
  elif 'service_id' in slot.duplicate_keys:reason='DUPLICATE_AMBIGUOUS_SERVICE_ID'
  elif type(slot.get('service_id')) is not str or slot['service_id'] not in service_ids:reason='MISSING_OR_UNKNOWN_SERVICE_ID'
  else:owner=slot['service_id']
  if isinstance(slot,Parsed):
   basis=slot.get('basis')
   if 'basis' in slot.duplicate_keys:basis_issue='DUPLICATE_BASIS'
   elif 'basis' not in slot:basis_issue='MISSING_BASIS'
   elif type(basis) is not str:basis_issue='NONSTRING_BASIS'
   elif not basis.strip():basis_issue='EMPTY_BASIS'
  else:basis_issue='NO_USABLE_BASIS_OBJECT'
  by_type[h]=dict(service_id=owner,basis=basis,owner_valid=owner is not None,reason=reason,basis_issue=basis_issue)
  if basis_issue:issues.append(dict(TYPE=h,issue=basis_issue))
 return dict(by_TYPE=by_type,valid_slots=sum(v['owner_valid'] for v in by_type.values()),invalid_TYPEs=[h for h,v in by_type.items() if not v['owner_valid']],page_failure=not usable,parse_error=error,basis_issues=issues,extra_TYPE_keys=sorted(set(obj)-set(targets)) if usable else [],duplicate_top_keys=sorted(obj.duplicate_keys) if usable else [])

def page_plan(source,profile,services,accounting):
 anchors={s['anchor'] for s in services};targets=[r[0] for r in profile['inventory']['types'] if r[0] not in anchors];pages=[];splits=[]
 def add(ts,origin):
  view=local_view(source,profile,services,ts);request=payload(view,'ownership',len(services),ts);cap=capacity(request,accounting,'ownership')
  if not cap['fits']:
   require(len(ts)>1,'OWNERSHIP_SINGLE_TYPE_CAPACITY_BLOCKER:'+json.dumps(cap))
   half=len(ts)//2;splits.append(dict(targets=ts,capacity=cap,children=[ts[:half],ts[half:]]));add(ts[:half],origin+'L');add(ts[half:],origin+'R');return
  pages.append(dict(targets=ts,request=request,request_sha256=digest(request),local_source_sha256=digest(view),capacity=cap,split_origin=origin))
 for i in range(0,len(targets),16):add(targets[i:i+16],str(i//16+1))
 require([h for p in pages for h in p['targets']]==targets,'EXACT_TARGET_ONCE')
 return dict(pages=pages,capacity_splits=splits,targets=targets,anchor_handles=sorted(anchors),catalog_sha256=digest(services),created_UTC=now(),independent_pages=True,prior_page_answers_in_requests=False,global_inventory_in_requests=False)
