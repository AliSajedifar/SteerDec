"""Bounded architectural observations with strict schema and local references."""
import re
from .contract import obj,index,Errors,fields,string,identity,require

def arr(item,maximum,minimum=0):return dict(type='array',items=item,minItems=minimum,maxItems=maximum)
def text(n):return dict(type='string',minLength=1,maxLength=n)
def schema(plan,stage):
    idx=dict(type='integer',enum=list(range(len(index(plan)['keys']))));slots=dict(type='integer',enum=list(range(9)))
    identifier=dict(type='string',pattern='^[a-z][a-z0-9_]{0,47}$');count=dict(type='integer',enum=list(range(3,10)))
    if stage=='BOUNDARY_HYPOTHESES':
        return obj(dict(capabilities=arr(obj(dict(capability_id=identifier,responsibility=text(160),anchor_indices=arr(idx,4,1),boundary_risks=arr(text(120),2))),9,1),
            supporting_subsystems=arr(obj(dict(name=identifier,purpose=text(160),anchor_indices=arr(idx,4,1))),5),
            count_options=arr(obj(dict(service_count=count,tradeoff=text(200))),3,1),preferred_service_count=count,
            cross_cutting_components=arr(obj(dict(component_index=idx,candidate_capabilities=arr(identifier,3,1),single_owner_guidance=text(160))),6)))
    require(stage=='PLAN_REVIEW','ADVISORY_STAGE')
    return obj(dict(assessment=text(240),recommended_service_count=count,
        issues=arr(obj(dict(type=dict(enum=['count','layer_boundary','catch_all','thin_service','responsibility_mismatch','cross_cutting_owner','coupling_boundary','hard_constraint']),
            severity=dict(enum=['high','medium','low']),service_slots=arr(slots,9),component_indices=arr(idx,6),evidence=text(160),directive=text(160))),9),
        preserve=arr(obj(dict(service_slots=arr(slots,9,1),reason=text(160))),5)))

def validate(body,plan,stage,draft=None):
    e=Errors();v=e.decode(body)
    def walk(x,s,p):
        if 'enum' in s and not any(type(x) is type(y) and x==y for y in s['enum']):e.add('ENUM',p,s['enum'],x)
        kind=s.get('type')
        if kind=='object':
            fields(x,list(s['properties']),p,e)
            if type(x) is dict:
                for k,sub in s['properties'].items():walk(x.get(k),sub,p+'.'+k)
        elif kind=='array':
            if type(x) is not list:e.add('ARRAY',p,'array',type(x).__name__);return
            if not s['minItems']<=len(x)<=s['maxItems']:e.add('LENGTH',p,[s['minItems'],s['maxItems']],len(x))
            for i,y in enumerate(x):walk(y,s['items'],p+f'[{i}]')
        elif kind=='string':
            string(x,p,e,s.get('maxLength',48))
            if 'pattern' in s and (type(x) is not str or re.fullmatch(s['pattern'],x) is None):e.add('PATTERN',p,s['pattern'],x)
        elif kind=='integer' and type(x) is not int:e.add('INTEGER',p,'integer',x)
    walk(v,schema(plan,stage),'$')
    if not e.items and stage=='BOUNDARY_HYPOTHESES':
        ids=[c['capability_id'] for c in v['capabilities']]
        if len(ids)!=len(set(ids)):e.add('DUPLICATE_CAPABILITY','$.capabilities','unique IDs',ids)
        for i,c in enumerate(v['cross_cutting_components']):
            if not set(c['candidate_capabilities'])<=set(ids):e.add('UNKNOWN_CAPABILITY',f'$.cross_cutting_components[{i}]','declared capability',c['candidate_capabilities'])
    if not e.items and stage=='PLAN_REVIEW' and type(draft) is dict and type(draft.get('services')) is list:
        for field in ('issues','preserve'):
            for i,x in enumerate(v[field]):
                if any(s>=len(draft['services']) for s in x['service_slots']):e.add('STALE_DRAFT_SLOT',f'$.{field}[{i}]','existing draft slot',x['service_slots'])
    return dict(status='ADVISORY_UNAVAILABLE' if e.items else 'VALID_ADVISORY',available=not e.items,
        mechanically_valid=False,repairable=False,response=v,errors=e.items,not_checked=e.skipped)

def fixture(plan,stage,long=False):
    if stage=='BOUNDARY_HYPOTHESES':
        return dict(capabilities=[dict(capability_id='capability_'+str(i),responsibility='x'*160 if long else 'Synthetic capability',anchor_indices=[i],boundary_risks=['x'*120]*2 if long else []) for i in range(9 if long else 3)],
            supporting_subsystems=[dict(name='support_'+str(i),purpose='x'*160,anchor_indices=[i]) for i in range(5)] if long else [],
            count_options=[dict(service_count=i,tradeoff='x'*200 if long else 'Synthetic alternative') for i in (3,4,5)],preferred_service_count=3,
            cross_cutting_components=[dict(component_index=i,candidate_capabilities=['capability_0','capability_1'],single_owner_guidance='x'*160) for i in range(6)] if long else [])
    return dict(assessment='x'*240 if long else 'Synthetic architecture review',recommended_service_count=3,
        issues=[dict(type='coupling_boundary',severity='medium',service_slots=[0,1,2],component_indices=list(range(6)),evidence='x'*160,directive='x'*160) for _ in range(9)] if long else [],
        preserve=[dict(service_slots=[0,1,2],reason='x'*160) for _ in range(5)] if long else [])
