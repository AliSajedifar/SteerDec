"""Separate invocation observations from immutable logical preparation evidence."""
from copy import deepcopy

def persist(engine,root,name,value,*,context,round_id,stage,request=None):
    # Only this declared diagnostic field is invocation-dependent. All other
    # bytes (including request, parent, view, native identities) remain exact.
    logical=deepcopy(value)
    if name.startswith('projection/'):
        logical.pop('timing_spans',None)
    elif name.startswith('native-receipt/'):
        logical.pop('converter_seconds',None)
    binding=dict(revision='b4-pre-reservation-v1',context=context,round_id=round_id,
                 stage=stage,request=request,logical=logical)
    engine.put(root,'pre-reservation/'+name,binding)
    body=engine.raw_json(value)
    # Every invocation remains inspectable; no old observation is overwritten.
    return engine._put_encoded(root,'pre-reservation-observations/'+engine.sha(body)+'.json',body)
