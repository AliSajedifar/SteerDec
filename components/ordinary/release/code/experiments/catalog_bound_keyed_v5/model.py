"""Exact provider requests and separate visible/thinking accounting; no retries."""
import json,time,urllib.request,urllib.error,http.client
from .contract import require,identity,schema,MAP_STAGES
from .profile import PROFILE,payload,template
from .prompts import SYSTEM,prompt

class TransportUnknown(Exception):pass

def request(plan,stage,tx,selected=()):
    require(plan['model_profile']==PROFILE,'PINNED_V5_PROFILE')
    return payload(SYSTEM,prompt(plan,stage,tx,selected),schema(plan,stage,tx['catalog'],latest_state(tx)))

def latest_state(tx):return tx.get('base_validation')

def fit_request(plan,stage,tx,gate):
    from .evidence import optional_items,coverage
    items=optional_items(plan);all_ids=[r['id'] for r in items]
    def measure(ids):
        req=request(plan,stage,tx,ids)
        try:return req,gate.measure(req)
        except ValueError as exc:
            if str(exc) not in ('INPUT_TOKEN_CAPACITY','INPUT_BYTE_CAPACITY'):raise
            return req,None
    req,facts=measure(all_ids);selected=all_ids
    if facts is None:
        selected=[];req,facts=measure(selected)
        require(facts is not None,'MANDATORY_INPUT_CAPACITY')
        for item in items:
            trial,measured=measure(selected+[item['id']])
            if measured is not None:selected.append(item['id']);req,facts=trial,measured
    # Recount the exact final native request, including coverage summary/template.
    facts=gate.measure(req)
    return req,dict(**coverage(plan,selected),native_input=facts)

class Client:
    def __init__(self,base='http://127.0.0.1:11435',tokenizer=None):self.base=base;self.tokenizer=tokenizer
    def get(self,path):
        with urllib.request.urlopen(self.base+path,timeout=30) as r:return json.load(r)
    def post(self,path,value,timeout=900):
        data=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
        req=urllib.request.Request(self.base+path,data=data,headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=timeout) as r:return json.load(r)
    def complete(self,req,sid):
        tick=time.perf_counter()
        try:response=self.post('/api/generate',req)
        except (OSError,urllib.error.URLError,http.client.HTTPException,json.JSONDecodeError) as exc:
            raise TransportUnknown(type(exc).__name__+': '+str(exc)) from exc
        if type(response) is not dict:raise TransportUnknown('Non-object HTTP response')
        content=response.get('response','');thinking=None
        acknowledged=response.get('done') is True
        correct=acknowledged and response.get('done_reason')=='stop' and type(content) is str and bool(content.strip())
        thinking_ok=True  # The pinned qwen2.5 profile has no thinking output contract.
        expected=len(self.tokenizer.encode(template(req)))
        ids=self.tokenizer.encode(template(req))
        count_ok=type(response.get('prompt_eval_count')) is int and response['prompt_eval_count']==expected
        full=self.tokenizer.encode(template(req)+content) if type(content) is str else None
        context_ok=full is not None and response.get('context')==full and full[:len(ids)]==ids
        generated=response.get('eval_count');cached=response.get('prompt_eval_cached_count')
        count_ok=count_ok and type(generated) is int and 0<generated<=PROFILE['options']['num_predict']
        count_ok=count_ok and (cached is None or type(cached) is int and 0<=cached<=expected)
        identity_ok=response.get('model')==PROFILE['model'] and count_ok and context_ok and not response.get('truncated')
        scope='GLOBAL' if not identity_ok or not acknowledged else 'NONE' if correct and thinking_ok else 'PROJECT'
        status='IDENTITY_OR_ACCOUNTING_FAILURE' if not identity_ok else 'UNKNOWN_HTTP_OUTCOME' if not acknowledged else 'ACKNOWLEDGED_NONSTOP' if response.get('done_reason')!='stop' else 'complete' if correct and thinking_ok else 'ACKNOWLEDGED_UNUSABLE_VISIBLE'
        return dict(text=content if type(content) is str else '',thinking=thinking,status=status,
            usable=correct and thinking_ok and identity_ok,integrity_failure=scope=='GLOBAL',failure_scope=scope,
            details=dict(raw_provider_response=response,request_id=sid,elapsed_generation_transport_seconds=time.perf_counter()-tick,
                timeout_seconds=900,timeout_class='NONE' if acknowledged else 'UNKNOWN_HTTP_OUTCOME',runtime_restart_reverification=False,
                provider_durations_ns={k:response.get(k) for k in ('total_duration','load_duration','prompt_eval_duration','eval_duration')},
                usage=dict(prompt_eval_count=response.get('prompt_eval_count'),eval_count=response.get('eval_count'),
                    input_tokens=response.get('prompt_eval_count'),output_tokens=response.get('eval_count'),
                    thinking_tokens_provider=response.get('thinking_eval_count'),visible_tokens_provider=response.get('content_eval_count'),
                    thinking_text_tokens_measured=len(self.tokenizer.encode(thinking)) if type(thinking) is str else None,
                    visible_text_tokens_measured=len(self.tokenizer.encode(content)) if type(content) is str else None,
                    count_scope='Provider eval_count total; separate re-tokenized text counts are not provider generation counts. Missing provider splits stay null.')))
