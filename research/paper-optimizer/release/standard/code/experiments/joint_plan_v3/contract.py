"""One authoritative model-authored partition; host only derives and validates."""
import re
from copy import deepcopy
from collections import Counter
from experiments.count_first.contract import raw,decode,sha,identity,require,obj,keys,input_check,PilotConfig,PilotState,state_dict
from experiments.single_map_patch.errors import Errors,fields,string
from experiments.single_map_patch.contract import validate_assignment

def schema(plan):
    # uniqueItems is deliberately absent: the pinned converter ignores it.
    service=obj(dict(service_id=dict(type='string',pattern='^[a-z][a-z0-9_]{0,47}$'),
        responsibility=dict(type='string',minLength=1,maxLength=240),
        members=dict(type='array',items=dict(enum=keys(plan)),minItems=1,maxItems=plan['occupancy']['max'])))
    return obj(dict(services=dict(type='array',items=service,minItems=3,maxItems=9)))

def catalog(value):
    response=dict(services=[{k:s[k] for k in ('service_id','responsibility')} for s in value['services']])
    return dict(status='VALID_CATALOG',service_count=len(response['services']),response=response,catalog_identity=identity(response))

def validate_joint(body,plan):
    e=Errors();v=e.decode(body);loads=[];seen=Counter();mapping={};ids=[]
    fields(v,['services'],'$',e)
    services=v.get('services') if type(v) is dict else None
    if type(services) is not list:e.add('SERVICES_TYPE','$.services','array',type(services).__name__);services=[]
    if not 3<=len(services)<=9:e.add('SERVICE_COUNT','$.services','3..9',len(services))
    for i,s in enumerate(services):
        path=f'$.services[{i}]';fields(s,['service_id','responsibility','members'],path,e)
        if type(s) is not dict:continue
        sid=s.get('service_id');sid_ok=type(sid) is str and re.fullmatch('[a-z][a-z0-9_]{0,47}',sid)
        if not sid_ok:e.add('SERVICE_ID',path+'.service_id','lowercase identifier, <=48 characters',sid)
        elif sid in ids:e.add('DUPLICATE_SERVICE_ID',path+'.service_id','unique ID',sid)
        if sid_ok:ids.append(sid)
        string(s.get('responsibility'),path+'.responsibility',e,240)
        members=s.get('members')
        if type(members) is not list:e.add('MEMBERS_TYPE',path+'.members','array',type(members).__name__);continue
        if not members:e.add('EMPTY_SERVICE',path+'.members','nonempty',[])
        if len(members)>plan['occupancy']['max']:e.add('MEMBER_COUNT_CAP',path+'.members',plan['occupancy']['max'],len(members))
        mass=0;local=Counter()
        for j,key in enumerate(members):
            where=path+f'.members[{j}]'
            if type(key) is not str or key not in plan['components']:e.add('UNKNOWN_COMPONENT',where,'exact original component key',key);continue
            local[key]+=1;seen[key]+=1
            if local[key]>1:e.add('DUPLICATE_WITHIN_SERVICE',where,'one occurrence',key)
            elif seen[key]>1:e.add('DUPLICATE_ACROSS_SERVICES',where,'one owner',key)
            mass+=len(plan['components'][key]['entity_ids'])
            if sid_ok:mapping[key]=sid
        low,high=plan['occupancy']['min'],plan['occupancy']['max']
        loads.append(dict(service_index=i,service_id=sid,component_count=len(members),entity_mass=mass,
            minimum=low,maximum=high,excess=max(0,mass-high),deficit=max(0,low-mass)))
        if not low<=mass<=high:e.add('OCCUPANCY',path,dict(minimum=low,maximum=high),mass)
    missing=[k for k in plan['components'] if not seen[k]]
    if missing:e.add('MISSING_COMPONENTS','$.services','all original keys exactly once',missing)
    facts=dict(load_view=dict(groups=loads),missing=missing,duplicates={k:n for k,n in seen.items() if n>1},
        joint_response=v,derived_assignment=mapping,semantic_support='UNASSESSED',explanation_status='MODEL_RESPONSIBILITIES_UNVERIFIED')
    # Preserve exact original entity constraints even in incomplete diagnostics.
    owners={x:mapping[k] for k,c in plan['components'].items() if k in mapping and seen[k]==1 for x in c['entity_ids']}
    for i,c in enumerate(plan['configuration']['constraints']):
        if c['type']=='must_separate':
            a,b=c['entity_a'],c['entity_b']
            if a in owners and b in owners and owners[a]==owners[b]:e.add('MUST_SEPARATE','$.services','different owners',c,constraint_index=i)
        elif c['type']=='must_co_locate':
            if len({owners[x] for x in c['entity_ids'] if x in owners})>1:e.add('MUST_CO_LOCATE','$.services','same owner',c,constraint_index=i)
    if e.items:return e.result(v,**facts)
    cat=catalog(v)
    # This unchanged validator constructs the canonical state; it never chooses owners.
    result=validate_assignment(raw(dict(assignment=mapping)).decode(),plan,cat)
    result.update(facts)
    return result

def fixture(plan,count=3,long=False):
    """Explicit sizing/test fixture only; never a runtime proposal or fallback."""
    services=[dict(service_id=('fixture_'+str(i)).ljust(48,'x') if long else 'fixture_'+str(i),
        responsibility=('Capacity fixture only. '*12)[:240] if long else 'Synthetic contract fixture.',members=[]) for i in range(count)]
    for i,k in enumerate(keys(plan)):services[i%count]['members'].append(k)
    return dict(services=services)
