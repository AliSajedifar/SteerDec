"""Strict single ownership authority, independent hard checks and literal loads."""
from copy import deepcopy
from collections import Counter
from experiments.count_first import contract as base
from experiments.initializer_repair.contract import validate_catalog
from experiments.count_first.contract import raw,decode,sha,identity,require,obj,keys,PilotConfig,PilotState,state_dict,input_check
from .errors import Errors,fields,path
from .prompts import SYSTEM,CATALOG_TASK,B_TASK,DELTA_TASK,FULL_TASK
REVISION='initializer-single-map-patch-v1'
catalog_schema=base.catalog_schema
assignment_schema=base.assignment_schema
sample_assignment=base.sample_assignment

def labels(catalog):return [s['service_id'] for s in catalog['response']['services']]
def frozen(catalog):require(catalog['status']=='VALID_CATALOG' and identity(catalog['response'])==catalog['catalog_identity'],'SINGLE_MAP_FROZEN_CATALOG_IDENTITY')

def load_view(plan,catalog,mapping):
    """Literal facts and size-only bounds; never propose a member/destination."""
    ids=labels(catalog);low,high=plan['occupancy']['min'],plan['occupancy']['max'];members={g:[] for g in ids}
    for k,g in mapping.items():members.setdefault(g,[]).append(k)
    groups=[]
    for g,kk in members.items():
        masses=[len(plan['components'][k]['entity_ids']) for k in kk];mass=sum(masses);excess=max(0,mass-high);removed=0;minimum=0
        for amount in sorted(masses,reverse=True):
            if removed>=excess:break
            removed+=amount;minimum+=1
        groups.append(dict(service_id=g,catalog_owner=g in ids,entity_mass=mass,component_count=len(kk),minimum=low,maximum=high,
            excess=excess,deficit=max(0,low-mass),receiving_capacity=max(0,high-mass),minimum_components_leaving_for_excess=minimum))
    return dict(groups=groups,component_entity_masses={k:len(c['entity_ids']) for k,c in plan['components'].items()},
        minimum_components_leaving_overfull_owners=sum(g['minimum_components_leaving_for_excess'] for g in groups),
        lower_bound_scope='Size-only necessary excess removal; ignores destinations, separation and other constraints; not feasibility, optimum, selected moves or R2 debits')

def membership(plan,catalog,mapping):
    return dict(service_count=len(labels(catalog)),services=[dict(service_id=g,components=[k for k in plan['components'] if mapping[k]==g],
        entities=[x for k,c in plan['components'].items() if mapping[k]==g for x in c['entity_ids']],
        entity_mass=sum(len(c['entity_ids']) for k,c in plan['components'].items() if mapping[k]==g)) for g in labels(catalog)])

def _inspect(body,plan,catalog):
    frozen(catalog);e=Errors();v=e.decode(body);facts=dict(has_unique_complete_base=False,base_mapping=None,load_view=None,
        explanation_status='NOT_REQUESTED',semantic_support='UNASSESSED')
    if v is None:
        if not e.items:e.add('TYPE','$','Assignment object','null')
        return e,v,facts,None
    if not e.items:
        try:
            terminal=base.issue(v,plan)
            if terminal:
                if terminal.get('repairable'):e.add('TASK_NONCOMPLIANCE','$.input_issue','Concrete original input defect or complete assignment',terminal.get('reason'))
                terminal.update(facts,errors=e.items,not_checked=e.skipped,feedback=e.feedback());return e,v,facts,terminal
        except (ValueError,TypeError,KeyError) as exc:e.add('INPUT_ISSUE','$','Original narrow input-issue contract',str(exc))
    root_ok=fields(v,['assignment'],'$',e)
    if type(v) is not dict:return e,v,facts,None
    duplicate_paths={x['path'] for x in e.items if x['code']=='DUPLICATE_OBJECT_KEY'};m=v.get('assignment')
    if '$.assignment' in duplicate_paths:
        e.skip('all_assignment_checks',['Duplicate root assignment; no occurrence selected']);return e,v,facts,None
    if type(m) is not dict:e.add('TYPE','$.assignment','object',type(m).__name__);return e,v,facts,None
    covered=set(m)==set(plan['components']);literal=True;owners={};mass=Counter();known={}
    for k in plan['components']:
        if k not in m:e.add('MISSING_COMPONENT',path('$.assignment',k),'Exactly one original owner','MISSING')
    for k,g in m.items():
        p=path('$.assignment',k)
        if p in duplicate_paths:literal=False;continue
        if k not in plan['components']:e.add('UNKNOWN_COMPONENT',p,'Original component key',k);continue
        if type(g) is not str or not g.strip():literal=False;e.add('OWNER_TYPE',p,'Nonblank literal owner ID',g);continue
        known[k]=g;mass[g]+=len(plan['components'][k]['entity_ids']);owners.update({x:g for x in plan['components'][k]['entity_ids']})
        if g not in labels(catalog):e.add('UNKNOWN_OWNER',p,labels(catalog),g)
    trustworthy=root_ok and covered and literal and not duplicate_paths
    if trustworthy:
        facts.update(has_unique_complete_base=True,base_mapping=deepcopy(m),load_view=load_view(plan,catalog,m))
    else:e.skip('trustworthy_complete_base',['Framing, duplicate keys, coverage or literal owner types do not establish a unique complete base'])
    for g,n in mass.items():
        if n>plan['occupancy']['max'] or trustworthy and n<plan['occupancy']['min']:
            e.add('OCCUPANCY','$.assignment',dict(min_entity_mass=plan['occupancy']['min'],max_entity_mass=plan['occupancy']['max']),dict(owner=g,entity_mass=n),
                component_keys=[k for k in known if known[k]==g],mass_basis='Unambiguous original whole entities')
    if trustworthy:
        for g in labels(catalog):
            if g not in mass:e.add('EMPTY_SERVICE','$.assignment','Nonempty accepted service',dict(owner=g,entity_mass=0))
    for i,c in enumerate(plan['configuration']['constraints']):
        if c['type']=='must_separate':
            a,b=c['entity_a'],c['entity_b']
            if a in owners and b in owners and owners[a]==owners[b]:e.add('MUST_SEPARATE','$.assignment','Different owners',dict(entity_a=a,entity_b=b,owner=owners[a]),constraint_index=i)
        elif c['type']=='must_co_locate':
            gg={owners[x] for x in c['entity_ids'] if x in owners}
            if len(gg)>1:e.add('MUST_CO_LOCATE','$.assignment','Same owner',dict(entities=c['entity_ids'],owners=sorted(gg)),constraint_index=i)
    facts['raw_owner_entity_mass']=dict(mass)
    return e,v,facts,None

def validate_assignment(body,plan,catalog):
    e,v,facts,terminal=_inspect(body,plan,catalog)
    if terminal:return terminal
    if e.items:return e.result(v,**facts)
    try:out=base.validate_assignment(raw(v).decode(),plan,catalog)
    except (ValueError,TypeError,KeyError) as exc:
        e.add('ORIGINAL_PARTITION_CONTRACT','$.assignment','Complete original typed partition contract',str(exc));return e.result(v,**facts)
    out.update(facts,errors=[],not_checked=[],feedback=e.feedback(),final_catalog=deepcopy(catalog['response']),
        final_catalog_identity=catalog['catalog_identity'],host_membership=membership(plan,catalog,v['assignment']),map_identity=identity(v['assignment']),
        annotation_status='NOT_REQUESTED',repair_kind=None,initializer_changed_components=0,initializer_changed_entities=0,future_R2_movements_debited=0)
    return out

def historical_annotation_projection(body,plan,catalog,*,historical_status):
    """Diagnostic-only supported annotation view. Never produce a state/handoff."""
    e=Errors();v=e.decode(body)
    if e.items or type(v) is not dict or type(v.get('assignment')) is not dict:
        return dict(status='HISTORICAL_DIAGNOSTIC_ONLY',historical_status=historical_status,hard_assignment_status='UNAVAILABLE_AMBIGUOUS',errors=e.items,accepted_as_new=False,scored=False)
    hard,_,facts,_=_inspect(raw(dict(assignment=v['assignment'])).decode(),plan,catalog);warnings=[]
    for i,note in enumerate(v.get('support_ownership',[]) if type(v.get('support_ownership')) is list else []):
        if type(note) is not dict:continue
        for j,k in enumerate(note.get('components',[]) if type(note.get('components')) is list else []):
            if type(k) is str and k in v['assignment'] and v['assignment'][k]!=note.get('service_id'):
                warnings.append(dict(code='ANNOTATION_MEMBERSHIP_MISMATCH',path=f'$.support_ownership[{i}].components[{j}]',component=k,map_owner=v['assignment'][k],note_owner=note.get('service_id')))
    return dict(status='HISTORICAL_DIAGNOSTIC_ONLY',historical_status=historical_status,hard_assignment_status='FAIL' if hard.items else 'HARD_RULES_PASS',
        hard_errors=hard.items,load_view=facts.get('load_view'),explanation_status='INCONSISTENT' if warnings else 'UNASSESSED',warnings=warnings,
        accepted_as_new=False,scored=False,limitation='No historical acceptance, P0 creation, scoring or semantic certification')

def patch_schema(plan,catalog,base_mapping):
    frozen(catalog);require(type(base_mapping) is dict and set(base_mapping)==set(keys(plan)),'DELTA_COMPLETE_BASE_REQUIRED')
    return obj(dict(reassign=dict(type='object',properties={k:dict(enum=[g for g in labels(catalog) if g!=base_mapping[k]]) for k in keys(plan)},additionalProperties=False)))

def prompt(plan,stage,*,catalog=None,repair=None,transaction=None):
    """Explicit V2 hook in this newly bound source; hard/DELTA contracts unchanged."""
    from experiments.capability_evidence_v2.prompts import prompt as capability_prompt
    return capability_prompt(plan,stage,catalog=catalog,repair=repair,transaction=transaction)
