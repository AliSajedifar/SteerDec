"""Two durable non-project capability calls, never retried or tuned."""
from .contract import raw,decode,identity,require,obj,Errors,_check
from .profile import PROFILE,payload
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter

def requests():
    advisory=obj(dict(decision=dict(type='string',enum=['ACCEPT']),evidence=dict(type='string',minLength=1,maxLength=96)))
    assignment=obj(dict(assignment=obj({k:dict(type='string',enum=['alpha','beta','gamma']) for k in ('k000','k001','k002')})))
    return [payload('Reason about this tiny infrastructure check, then return the requested JSON.',
        'The evidence is that 2+3=5. Return decision ACCEPT and a short factual evidence sentence.',advisory),
        payload('Reason about this tiny infrastructure check, then return only its complete keyed JSON.',
        'k000: alpha owns this test component. k001: beta owns this test component. k002: gamma owns this test component. Return that exact three-key assignment.',assignment)]

def run(resources,study,root,source):
    path=root/'profile-preflight.jsonl';claim=identity(dict(profile=PROFILE,study=identity(study),source=source))
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state:
            require(state['claim']==claim,'PREFLIGHT_SOURCE_BINDING')
            for s in state['steps']:
                for k in ('request','native','completion'):
                    if s.get(k):get(root,s[k])
            if state['status']=='PASS':return state
            require(state['status']=='RUNNING' and not any(s['reserved'] and not s.get('completion') for s in state['steps']), 'PREFLIGHT_FAILED_OR_AMBIGUOUS_NO_RETRY')
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:state=dict(status='RUNNING',claim=claim,profile=PROFILE,calls=0,steps=[],project_starts=0)
            def save():writer.append('checkpoint',state)
            save()
            try:
                resources.ensure()
                resources.load_and_verify()
                state['runtime']=resources.runtime;save()
                for i,req in enumerate(requests()):
                    if i<len(state['steps']):step=state['steps'][i]
                    else:
                        receipt,grammar=resources.gate.check(None,'PREFLIGHT_'+str(i+1),req,None)
                        step=dict(request=put(root,req),native=put(root,receipt),reserved=True,completion=None)
                        state['steps'].append(step);state['calls']+=1;save()
                    if not step['completion']:
                        step['completion']=put(root,resources.complete(req,'INFRASTRUCTURE_PREFLIGHT_'+str(i+1)));save()
                    completion=get(root,step['completion']);require(completion['usable'],'STRUCTURED_SINGLE14B_PREFLIGHT_FAILED')
                    errors=Errors();v=errors.decode(completion['text']);require(not errors.items,'PREFLIGHT_STRICT_JSON');_check(v,req['format'])
                    if i==1:require(v==dict(assignment=dict(k000='alpha',k001='beta',k002='gamma')),'TINY_KEYED_SEMANTICS')
                    resources.verify_loaded();state['loaded_runtime']=resources.loaded;state['placement']=resources.placement;step['valid']=True;save()
                state['status']='PASS';save();return state
            except BaseException as exc:
                state['status']='BLOCKED';state['reason']=type(exc).__name__+': '+str(exc);save();raise
