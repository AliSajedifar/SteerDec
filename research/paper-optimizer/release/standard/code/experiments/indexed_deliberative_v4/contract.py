"""Indexed wire contract. The only ownership conversion is positional lookup."""
import re
from experiments.count_first.contract import raw,decode,sha,identity,require,obj,keys,input_check,PilotConfig,PilotState,state_dict
from experiments.single_map_patch.errors import Errors,fields,string
from experiments.single_map_patch.contract import validate_assignment
from experiments.joint_plan_v3.contract import catalog
from experiments.joint_plan_v3.evidence import verify

STAGES=('BOUNDARY_HYPOTHESES','DRAFT_INDEXED_PLAN','PLAN_REVIEW','FINAL_INDEXED_PLAN','FINAL_MECHANICAL_REPAIR')
ADVISORY=(STAGES[0],STAGES[2])

def index(plan):
    evidence=verify(plan)
    kk=[c['key'] for c in evidence['view']['cards']]
    return dict(evidence_identity=evidence['identity'],keys=kk,identity=identity([evidence['identity'],kk]))

def schema(plan,stage='FINAL_INDEXED_PLAN'):
    if stage in ADVISORY:
        from .advisory import schema as advisory_schema
        return advisory_schema(plan,stage)
    require(stage in STAGES,'V4_STAGE')
    service=obj(dict(service_id=dict(type='string',pattern='^[a-z][a-z0-9_]{0,47}$'),
        responsibility=dict(type='string',minLength=1,maxLength=240)))
    n=len(index(plan)['keys'])
    return obj(dict(services=dict(type='array',items=service,minItems=3,maxItems=9),
        owners=dict(type='array',items=dict(type='integer',enum=list(range(9))),minItems=n,maxItems=n)))

def positional(value,plan):
    """No defaults, inferred values, coercion, padding, truncation or selection."""
    kk=index(plan)['keys'];owners=value['owners'];services=value['services']
    require(type(owners) is list and len(owners)==len(kk),'EXACT_OWNER_LENGTH')
    require(all(type(x) is int and 0<=x<len(services) and x<=8 for x in owners),'EXACT_OWNER_SLOTS')
    return {kk[i]:services[owners[i]]['service_id'] for i in range(len(kk))}

def validate_joint(body,plan):
    e=Errors();v=e.decode(body);mapping={};loads=[];ix=index(plan)
    fields(v,['services','owners'],'$',e)
    ss=v.get('services') if type(v) is dict else None
    oo=v.get('owners') if type(v) is dict else None
    if type(ss) is not list:e.add('SERVICES_TYPE','$.services','array',type(ss).__name__);ss=[]
    if not 3<=len(ss)<=9:e.add('SERVICE_COUNT','$.services','3..9',len(ss))
    ids=[]
    for i,s in enumerate(ss):
        path=f'$.services[{i}]';fields(s,['service_id','responsibility'],path,e)
        if type(s) is not dict:continue
        sid=s.get('service_id')
        if type(sid) is not str or not re.fullmatch('[a-z][a-z0-9_]{0,47}',sid):e.add('SERVICE_ID',path+'.service_id','lowercase identifier <=48',sid)
        elif sid in ids:e.add('DUPLICATE_SERVICE_ID',path+'.service_id','unique',sid)
        else:ids.append(sid)
        string(s.get('responsibility'),path+'.responsibility',e,240)
    if type(oo) is not list:e.add('OWNERS_TYPE','$.owners','array',type(oo).__name__)
    else:
        if len(oo)!=len(ix['keys']):e.add('OWNER_LENGTH','$.owners',len(ix['keys']),len(oo))
        for i,x in enumerate(oo):
            if type(x) is not int or not 0<=x<=8:e.add('OWNER_SLOT',f'$.owners[{i}]','integer 0..8',x)
            elif x>=len(ss):e.add('OWNER_OUTSIDE_SERVICES',f'$.owners[{i}]',f'less than {len(ss)}',x)
    # Ambiguous/invalid serialization has no selected interpretation or ownership.
    if not e.items:
        mapping=positional(v,plan)
        result=validate_assignment(raw(dict(assignment=mapping)).decode(),plan,catalog(v))
        loads=(result.get('load_view') or {}).get('groups',[])
    else:result=e.result(v)
    result.update(joint_response=v,derived_assignment=mapping,index_identity=ix['identity'],
        indexed_keys=ix['keys'],semantic_support='UNASSESSED',explanation_status='MODEL_RESPONSIBILITIES_UNVERIFIED')
    return result

def fixture(plan,count=3,long=False,stage='FINAL_INDEXED_PLAN'):
    """Explicit offline/schema witness only. Never an authored runtime plan."""
    if stage in ADVISORY:
        from .advisory import fixture as af
        return af(plan,stage,long)
    return dict(services=[dict(service_id=('fixture_'+str(i)).ljust(48,'x') if long else 'fixture_'+str(i),
        responsibility='x'*240 if long else 'Synthetic contract fixture.') for i in range(count)],
        owners=[i%count for i in range(len(index(plan)['keys']))])
