from va.main_seed import repetition_seed
"""Exact inherited scalar K; independent TYPE-keyed source concern requests."""
import json
from global_k56.protocol import payload as inherited_payload,k_result,capacity as inherited_capacity,dispatch,parse,Parsed,complete
from .common import *
from .prompts import CONCERN_SYSTEM,CONCERN_PREFIX

def k_payload(profile):return inherited_payload(profile,'K')
def payload(blocks):
 require(blocks and all(b['allowed_terms'] for b in blocks),'ELIGIBLE_TYPE_BLOCKS_REQUIRED')
 schema=dict(type='object',required=[b['TYPE'] for b in blocks],additionalProperties=False,properties={b['TYPE']:dict(type='array',minItems=0,maxItems=5,uniqueItems=True,items=dict(type='string',enum=b['allowed_terms'])) for b in blocks})
 return dict(model='qwen2.5:14b',system=CONCERN_SYSTEM,prompt=CONCERN_PREFIX+'\n'.join(json.dumps(b,sort_keys=True,ensure_ascii=False,separators=(',',':')) for b in blocks)+'\n',format=schema,stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(num_ctx=32768,num_predict=2048,temperature=0.0,seed=repetition_seed()))
def capacity(request,accounting,kind):
 out=inherited_capacity(request,accounting,'K' if kind=='K' else 'ownership');out['stage']=kind;return out
def terms_result(response,blocks):
 obj,error=parse(response);usable=complete(response) and isinstance(obj,Parsed);out={}
 for b in blocks:
  h=b['TYPE'];slot=obj.get(h) if usable else None;reason=None;discarded=[];duplicates=[];truncated=False
  if not usable:reason=error or 'UNUSABLE_OR_TRUNCATED_WHOLE_RESPONSE'
  elif h in obj.duplicate_keys:reason='DUPLICATE_AMBIGUOUS_TYPE_KEY'
  elif h not in obj:reason='MISSING_TYPE_KEY'
  elif not isinstance(slot,list):reason='WRONG_SLOT_TYPE'
  if reason:retained=[];status='INVALID_OR_MISSING'
  else:
   valid=[t for t in slot if type(t) is str and t in b['allowed_terms']];discarded=[t for t in slot if type(t) is not str or t not in b['allowed_terms']];duplicates=sorted({t for t in valid if valid.count(t)>1});retained=sorted(set(valid));truncated=len(retained)>5;retained=retained[:5]
   status='TRUNCATED_VALID_SET' if truncated else 'PARTIAL_FILTERED' if discarded else 'VALID_NONEMPTY' if retained else 'VALID_EMPTY'
  out[h]=dict(terms=retained,status=status,reason=reason,discarded_elements=discarded,duplicates_removed=duplicates,truncated_valid_set=truncated)
 return dict(by_TYPE=out,whole_response_usable=usable,parse_error=error,extra_TYPE_keys=sorted(set(obj)-{b['TYPE'] for b in blocks}) if usable else [],duplicate_TYPE_keys=sorted(obj.duplicate_keys) if usable else [])
def page_plan(capsules,accounting):
 eligible=[b for b in capsules['blocks'] if b['allowed_terms']];pages=[];splits=[]
 def add(blocks,origin):
  req=payload(blocks);cap=capacity(req,accounting,'concern');targets=[b['TYPE'] for b in blocks]
  if not cap['fits']:
   require(len(blocks)>1,'SINGLE_TYPE_CONCERN_CAPACITY_BLOCKER:'+json.dumps(cap));half=len(blocks)//2;splits.append(dict(targets=targets,capacity=cap));add(blocks[:half],origin+'L');add(blocks[half:],origin+'R');return
  pages.append(dict(targets=targets,request=req,request_sha256=digest(req),capacity=cap,blocks_sha256=digest(blocks),split_origin=origin))
 for i in range(0,len(eligible),16):add(eligible[i:i+16],str(i//16+1))
 require([h for p in pages for h in p['targets']]==[b['TYPE'] for b in eligible],'EXACT_ELIGIBLE_TYPE_ONCE')
 return dict(pages=pages,capacity_splits=splits,eligible_TYPEs=[b['TYPE'] for b in eligible],NO_SOURCE_TERMS=[b['TYPE'] for b in capsules['blocks'] if not b['allowed_terms']],created_UTC=now(),K_in_concern_request=False,independent_pages=True)
