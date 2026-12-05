"""Self-contained compatible same-record request references, including transport events."""
import json
from copy import deepcopy
from fractions import Fraction
from .common import sha,decode
VERSION='b4-detached-calls-v4'
TAG='$b4_request_ref'
JSON_TAG='$b4_json_text'
def wire(v):
    if type(v) is Fraction:return dict(type='steerdec-exact-rational-v1',numerator=v.numerator,denominator=v.denominator)
    if isinstance(v,dict):return {k:wire(x) for k,x in v.items()}
    if isinstance(v,(tuple,list)):return [wire(x) for x in v]
    return v
def encoded(v):return json.dumps(wire(v),sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def contains(v):
    if isinstance(v,dict):return TAG in v or JSON_TAG in v or any(contains(x) for x in v.values())
    if isinstance(v,list):return any(contains(x) for x in v)
    return False
def encode_call(record,record_id):
    if contains(record):raise ValueError('Reserved reference tag in original')
    out=deepcopy(record);request=record.get('request')
    if not isinstance(request,dict) or 'unavailable' in request:return out
    body=encoded(request);ref={TAG:dict(version=VERSION,record_id=record_id,pointer='/request',sha256=sha(body),bytes=len(body),format='canonical_json/utf8')}
    def replace(v):
        if isinstance(v,dict):return deepcopy(ref) if encoded(v)==body else {k:replace(x) for k,x in v.items()}
        if isinstance(v,list):return [replace(x) for x in v]
        return v
    for key in ('completion','events','provider_events'):
        if key not in out:continue
        value=out[key]
        if key=='completion' and isinstance(value,str):
            try:parsed=decode(value)
            except (ValueError,TypeError):parsed=None
            if isinstance(parsed,dict):
                require_text=encoded(parsed).decode()
                suffix=value[len(require_text):] if value.startswith(require_text) else None
                if suffix in ('','\n'):
                    if contains(parsed):raise ValueError('Reserved reference tag in completion JSON')
                    out[key]={JSON_TAG:dict(version=VERSION,value=replace(parsed),suffix=suffix)}
                    continue
        out[key]=replace(value)
    if encoded(decode_call(out,VERSION,record_id))!=encoded(record):raise ValueError('Codec round-trip mismatch')
    return out
def decode_call(record,version=None,record_id=None):
    if version in (None,'b4-detached-calls-v1'):
        if contains(record):raise ValueError('Reference in unversioned record')
        return deepcopy(record)
    if version not in ('b4-detached-calls-v2','b4-detached-calls-v3',VERSION):raise ValueError('Unsupported CALLS version')
    request=record.get('request')
    if contains(request):raise ValueError('Recursive canonical request')
    body=encoded(request) if isinstance(request,dict) and 'unavailable' not in request else None
    def restore(v,allowed):
        if isinstance(v,dict):
            if JSON_TAG in v:
                content=v[JSON_TAG]
                if version!=VERSION or not allowed or set(v)!={JSON_TAG} or type(content) is not dict or set(content)!={'version','value','suffix'} or content['version']!=VERSION or content['suffix'] not in ('','\n'):
                    raise ValueError('Unsupported or corrupt JSON-text reference')
                return encoded(restore(content['value'],allowed)).decode()+content['suffix']
            if TAG in v:
                expected=dict(version=version,record_id=record_id,pointer='/request',sha256=sha(body) if body else None,bytes=len(body) if body else None,format='canonical_json/utf8')
                if not allowed or set(v)!={TAG} or body is None or v[TAG]!=expected:raise ValueError('Foreign, dangling or corrupt request reference')
                return deepcopy(request)
            return {k:restore(x,allowed) for k,x in v.items()}
        if isinstance(v,list):return [restore(x,allowed) for x in v]
        return v
    allowed={'completion'} if version=='b4-detached-calls-v2' else {'completion','events','provider_events'}
    return {k:restore(v,k in allowed) for k,v in record.items()}
def read_calls(body,audit):return [decode_call(decode(line),audit.get('calls_format'),i) for i,line in enumerate(body.splitlines())]
def read_outer(body):
    values=[]
    for line in body.splitlines():
        row=decode(line)
        if row.get('codec')!='va-outer-calls-v1':raise ValueError('Unsupported outer CALLS version')
        values.append(dict(row,record=decode_call(row['record'],row['inner_codec'],row['record_id'])))
    return values
