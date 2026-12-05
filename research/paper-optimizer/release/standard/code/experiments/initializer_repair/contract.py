"""Discriminated actions plus independent safe multi-error validation."""
from copy import deepcopy
from collections import Counter
from experiments.count_first import contract as base
from experiments.bounded_revision import contract as legacy
from experiments.count_first.contract import raw,sha,identity,decode,require,obj,text,arr,keys,PilotConfig,PilotState,state_dict,presentation
from .errors import Errors,fields,string,path
from .prompts import SYSTEM,CATALOG_TASK,MAPPING_TASK,CORRECTION_TASK
REVISION='initializer-contract-repair-v1'
MODES=('BASE_V1','KEEP_FIXED','FLEX_FIXED')
new_id=legacy.new_id
labels=legacy.labels
input_check=base.input_check

def actions(catalog,mode):
    require(mode in MODES,'MODE')
    n=len(labels(catalog))
    return ['KEEP']+(['ADD_ONE'] if mode=='FLEX_FIXED' and n<9 else [])+(['MERGE_TWO'] if mode=='FLEX_FIXED' and n>3 else [])

def assignment_schema(plan,catalog,mode):
    if mode=='BASE_V1':return base.assignment_schema(plan,catalog)
    ll=labels(catalog);pool=ll+([new_id(catalog)] if mode=='FLEX_FIXED' and new_id(catalog) else [])
    decision=[]
    for action in actions(catalog,mode):
        f=dict(action=dict(const=action))
        if action=='MERGE_TWO':f.update(retain_id=dict(enum=ll),remove_id=dict(enum=ll))
        if action!='KEEP':f['responsibility']=dict(type='string',minLength=1,maxLength=240)
        f['reason']=dict(type='string',minLength=1,maxLength=320);decision.append(obj(f))
    note=obj(dict(service_id=dict(enum=pool),components=dict(type='array',items=dict(enum=keys(plan)),minItems=1,maxItems=len(keys(plan))),basis=dict(type='string',minLength=1,maxLength=240)))
    return dict(oneOf=[obj(dict(catalog_decision=dict(oneOf=decision),support_ownership=arr(note,9),assignment=obj({k:dict(enum=pool) for k in keys(plan)}))),base.INPUT_ISSUE])
schema=assignment_schema
catalog_schema=base.catalog_schema

def prompt(plan,stage,*,catalog=None,mode='BASE_V1',repair=None):
    if stage=='A' or mode=='BASE_V1':
        r=repair
        if r and 'error' not in r:r={**r,'error':r['validation'].get('legacy_reason',r['validation'].get('reason','Contract failure'))}
        return base.prompt(plan,stage,catalog=catalog,repair=r)
    require(catalog and catalog['status']=='VALID_CATALOG','IMMUTABLE_A_REQUIRED')
    values=dict(MODE=mode,S_MIN=3,S_MAX=9,MIN_MASS=plan['occupancy']['min'],MAX_MASS=plan['occupancy']['max'],
        NEW_ID_OR_NONE=new_id(catalog) or 'NONE',EXACT_ACCEPTED_A_RESPONSE=raw(catalog['response']).decode(),
        UNCHANGED_TRUSTED_REGISTRY_AND_CONSTRAINTS=raw(base.trusted(plan)).decode(),UNCHANGED_SELECTED_COMPACT_FACTS=raw(presentation.compact(plan)).decode())
    task=MAPPING_TASK
    for k,v in values.items():task=task.replace('{{'+k+'}}',str(v))
    if repair:
        view=repair['validation']['feedback']
        task+='\n'+CORRECTION_TASK.replace('{{STRUCTURED_FEEDBACK}}',raw(view).decode()).replace('{{RAW_PREVIOUS_RESPONSE}}',repair['original_response'])
    return task

def _baseline(fn,body,*args):
    try:
        result=fn(body,*args)
        if result.get('status')=='VALID_CATALOG':result.update(raw_response=body,raw_response_sha256=sha(body.encode()))
        return result
    except (ValueError,TypeError,KeyError,RecursionError,UnicodeError) as exc:
        e=Errors();e.add('BASELINE_CONTRACT','$','Unchanged v1 contract',str(exc));return e.result(legacy_reason=str(exc))
def validate_catalog(body,plan):return _baseline(base.validate_catalog,body,plan)

def validate_assignment(body,plan,catalog,mode):
    require(catalog['status']=='VALID_CATALOG' and identity(catalog['response'])==catalog['catalog_identity'],'IMMUTABLE_A_IDENTITY')
    if mode=='BASE_V1':return _baseline(base.validate_assignment,body,plan,catalog)
    require(mode in MODES,'MODE');e=Errors();v=e.decode(body)
    if v is None:return e.result()
    if not e.items:
        try:
            terminal=base.issue(v,plan)
            if terminal:
                if terminal.get('repairable'):
                    e.add('TASK_NONCOMPLIANCE','$.input_issue','An original supported input defect, otherwise complete assignment',terminal.get('reason',terminal))
                    terminal.update(errors=e.items,not_checked=e.skipped,feedback=e.feedback(),error_revision='initializer-structured-errors-v1')
                return terminal
        except (ValueError,TypeError,KeyError) as exc:e.add('INPUT_ISSUE','$','Original narrow input_issue contract',str(exc))
    fields(v,['catalog_decision','support_ownership','assignment'],'$',e)
    if type(v) is not dict:return e.result(v)
    d=v.get('catalog_decision');ll=labels(catalog);final=None;action_errors=len(e.items)
    if type(d) is not dict:e.add('TYPE','$.catalog_decision','object',d)
    else:
        action=d.get('action');allowed=actions(catalog,mode)
        if action not in allowed:e.add('ACTION_PERMISSION','$.catalog_decision.action',allowed,action)
        expected={'KEEP':['action','reason'],'ADD_ONE':['action','responsibility','reason'],'MERGE_TWO':['action','retain_id','remove_id','responsibility','reason']}.get(action if type(action) is str else '')
        if expected:
            fields(d,expected,'$.catalog_decision',e,'ACTION_FIELDS');string(d.get('reason'),'$.catalog_decision.reason',e,320)
            if action!='KEEP':string(d.get('responsibility'),'$.catalog_decision.responsibility',e,240)
            if action=='MERGE_TWO':
                for k in ('retain_id','remove_id'):
                    if type(d.get(k)) is not str or d[k] not in ll:e.add('ORIGINAL_EDIT_ID','$.catalog_decision.'+k,ll,d.get(k))
                if d.get('retain_id')==d.get('remove_id'):e.add('DISTINCT_EDIT_IDS','$.catalog_decision.remove_id','different from retain_id',d.get('remove_id'))
            if len(e.items)==action_errors and not any(x['code']=='DUPLICATE_OBJECT_KEY' and x['path'].startswith('$.catalog_decision') for x in e.items):
                final=deepcopy(catalog['response'])
                if action=='ADD_ONE':final['services'].append(dict(service_id=new_id(catalog),responsibility=d['responsibility']))
                elif action=='MERGE_TWO':
                    final['services']=[s for s in final['services'] if s['service_id']!=d['remove_id']]
                    next(s for s in final['services'] if s['service_id']==d['retain_id'])['responsibility']=d['responsibility']
    if final is None:e.skip('final_catalog_owners_nonempty_and_packing',['catalog_decision not safely interpretable; no action was repaired'])
    duplicate_paths={x['path'] for x in e.items if x['code']=='DUPLICATE_OBJECT_KEY'}
    mapping=v.get('assignment');ambiguous_map='$.assignment' in duplicate_paths
    if ambiguous_map:
        e.skip('assignment_coverage_mass_constraints_and_note_agreement',['duplicate root assignment; no occurrence selected as authoritative'])
        mapping=None
    valid_map=type(mapping) is dict;owners={};mass=Counter();components_by_owner={}
    if not valid_map:
        if not ambiguous_map:e.add('TYPE','$.assignment','object',type(mapping).__name__)
    else:
        if any(p.startswith('$.assignment') for p in duplicate_paths):valid_map=False;e.skip('complete_raw_owner_mass',['duplicate assignment key; only unambiguous entries counted'])
        for k in plan['components']:
            if k not in mapping:e.add('MISSING_COMPONENT',path('$.assignment',k),'exactly one owner','MISSING');valid_map=False
        for k,g in mapping.items():
            if path('$.assignment',k) in duplicate_paths:continue
            if k not in plan['components']:e.add('UNKNOWN_COMPONENT',path('$.assignment',k),'original component key',k);valid_map=False;continue
            if type(g) is not str or not g.strip():e.add('OWNER_TYPE',path('$.assignment',k),'nonblank literal owner ID',g);valid_map=False;continue
            c=plan['components'][k];mass[g]+=len(c['entity_ids']);components_by_owner.setdefault(g,[]).append(k)
            owners.update({entity:g for entity in c['entity_ids']})
        for g,n in sorted(mass.items()):
            # Upper-bound violation is decisive even if other keys are missing.
            if n>plan['occupancy']['max'] or valid_map and n<plan['occupancy']['min']:
                e.add('OCCUPANCY','$.assignment',dict(min_entity_mass=plan['occupancy']['min'],max_entity_mass=plan['occupancy']['max']),
                    dict(owner=g,entity_mass=n),component_keys=components_by_owner[g],mass_basis='known original whole entities')
        for i,c in enumerate(plan['configuration']['constraints']):
            kind=c.get('type')
            if kind=='must_separate':
                a,b=c['entity_a'],c['entity_b']
                if a in owners and b in owners and owners[a]==owners[b]:e.add('MUST_SEPARATE','$.assignment','different owners',dict(entity_a=a,entity_b=b,owner=owners[a]),constraint_index=i)
            elif kind=='must_co_locate':
                es=c['entity_ids'];gg={owners[x] for x in es if x in owners}
                if len(gg)>1:e.add('MUST_CO_LOCATE','$.assignment','same owner',dict(entities=es,owners=sorted(gg)),constraint_index=i)
        if final is not None:
            final_ids=[s['service_id'] for s in final['services']]
            for k,g in mapping.items():
                if path('$.assignment',k) not in duplicate_paths and type(g) is str and g not in final_ids:e.add('FINAL_OWNER',path('$.assignment',k),final_ids,g)
            for g in final_ids:
                if valid_map and g not in mass:e.add('EMPTY_SERVICE','$.assignment','positive entity mass for every final owner',dict(owner=g,entity_mass=0))
    if not valid_map:e.skip('complete_partition_factory',['assignment coverage or owner types invalid'])
    notes=v.get('support_ownership');seen_services=set();seen_keys={}
    ambiguous_notes='$.support_ownership' in duplicate_paths
    if ambiguous_notes:e.skip('support_note_consistency',['duplicate root support_ownership; no occurrence selected as authoritative'])
    elif type(notes) is not list:e.add('TYPE','$.support_ownership','array',type(notes).__name__)
    else:
        bound=len(final['services']) if final else 9
        if len(notes)>bound:e.add('NOTE_COUNT','$.support_ownership',dict(max_records=bound),len(notes))
        for i,note in enumerate(notes):
            p='$.support_ownership['+str(i)+']';fields(note,['service_id','components','basis'],p,e)
            if type(note) is not dict:continue
            if any(pp.startswith(p+'.') for pp in duplicate_paths):
                e.skip('support_note_consistency:'+p,['duplicate note field; other unambiguous notes remain checked']);continue
            g=note.get('service_id');string(g,p+'.service_id',e,48);string(note.get('basis'),p+'.basis',e,240)
            if type(g) is str:
                if g in seen_services:e.add('NOTE_DUPLICATE_OWNER',p+'.service_id','one record per owner',g)
                seen_services.add(g)
                if final and g not in [s['service_id'] for s in final['services']]:e.add('NOTE_FINAL_OWNER',p+'.service_id','a surviving final owner',g)
            kk=note.get('components')
            if type(kk) is not list:e.add('TYPE',p+'.components','array',type(kk).__name__);continue
            if not 1<=len(kk)<=len(plan['components']):e.add('NOTE_COMPONENT_COUNT',p+'.components',dict(min=1,max=len(plan['components'])),len(kk))
            for j,k in enumerate(kk):
                pp=p+'.components['+str(j)+']'
                if type(k) is not str or k not in plan['components']:e.add('NOTE_COMPONENT_ID',pp,'original component key',k);continue
                if k in seen_keys:e.add('NOTE_DUPLICATE_COMPONENT',pp,'one occurrence across all notes',k,first_path=seen_keys[k])
                else:seen_keys[k]=pp
                if type(mapping) is dict and k in mapping and path('$.assignment',k) not in duplicate_paths and mapping[k]!=g:e.add('NOTE_MAP_AGREEMENT',pp,dict(component=k,owner=mapping[k]),dict(component=k,note_owner=g))
    if e.items:return e.result(v,raw_owner_entity_mass=dict(mass))
    require(final is not None,'FINAL_CATALOG_REQUIRED')
    bridge=dict(status='VALID_CATALOG',response=final,catalog_identity=identity(final))
    try:out=base.validate_assignment(raw(dict(assignment=mapping)).decode(),plan,bridge)
    except (ValueError,TypeError,KeyError) as exc:
        e.add('ORIGINAL_PARTITION_CONTRACT','$.assignment','Original typed partition/occupancy contract',str(exc));return e.result(v,raw_owner_entity_mass=dict(mass))
    out.update(response=v,original_catalog_identity=catalog['catalog_identity'],final_catalog=final,final_catalog_identity=identity(final),count_before=len(ll),
        catalog_decision=d,mode=mode,errors=[],feedback=e.feedback(),error_revision='initializer-structured-errors-v1',
        support_provenance=[dict(component=k,owner=n['service_id'],evidence=[dict(entity=o['entity'],evidence_id=o['evidence_id']) for o in plan['dossier'][k]['observations']]) for n in notes for k in n['components']],
        support_semantics='UNASSESSED; map/provenance consistency only, not completeness or semantic truth',raw_owner_entity_mass=dict(mass))
    return out

def sample_assignment(plan,catalog,mode='FLEX_FIXED',action='KEEP'):
    if mode=='BASE_V1':return base.sample_assignment(plan,catalog)
    ll=labels(catalog);d=dict(action=action)
    if action=='ADD_ONE':ll=ll+[new_id(catalog)];d['responsibility']='Synthetic new responsibility.'
    if action=='MERGE_TWO':d.update(retain_id=ll[0],remove_id=ll[-1],responsibility='Synthetic combined responsibility.');ll=ll[:-1]
    d['reason']='Synthetic fixture, not an architectural recommendation.'
    return dict(catalog_decision=d,support_ownership=[],assignment={k:ll[i%len(ll)] for i,k in enumerate(keys(plan))})
