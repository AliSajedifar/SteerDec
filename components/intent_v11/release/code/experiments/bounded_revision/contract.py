"""Bounded catalog revision and full ownership; no evaluator or host allocator."""
from copy import deepcopy
from experiments.count_first import contract as base
from experiments.count_first.contract import (raw,sha,identity,decode,require,obj,text,arr,
    fields,bounded,reply,issue,input_check,keys,PilotConfig,PilotState,state_dict,presentation)
from .prompts import SYSTEM,CATALOG_TASK,MAPPING_TASK,CORRECTION_TASK

REVISION='catalog-map-bounded-revision-v1'
STUDY_ID='acmeair-catalog-map-bounded-revision-v1'
MODES=('FLEX','KEEP_ONLY')
LIMITS=dict(planner_starts=4,corrections_per_pipeline=1,r2_starts=90,r2_scans=90,r2_movements=30,combined_starts=94)
PURPOSE='One optional catalog revision and explicit support stewardship; complete provisional atomic ownership, no deployment/count certificate.'

def validate_catalog(body,plan):
    v=base.validate_catalog(body,plan)
    if v.get('status')=='VALID_CATALOG':v['raw_response']=body;v['raw_response_sha256']=sha(body.encode())
    return v

def labels(catalog):return [s['service_id'] for s in catalog['response']['services']]

def new_id(catalog):
    ll=labels(catalog)
    if len(ll)>=9:return None
    for i in range(10):
        name='late_owner'+('_'+str(i) if i else '')
        if name not in ll:return name
    raise ValueError('NEW_ID_EXHAUSTED')

def actions(catalog,mode):
    require(mode in MODES,'MODE')
    return ['KEEP'] if mode=='KEEP_ONLY' else ['KEEP']+(['ADD_ONE'] if len(labels(catalog))<9 else [])+(['MERGE_TWO'] if len(labels(catalog))>3 else [])

def assignment_schema(plan,catalog,mode):
    ll=labels(catalog);pool=ll+([new_id(catalog)] if new_id(catalog) else [])
    decision=obj(dict(action=dict(enum=actions(catalog,mode)),retain_id=dict(enum=[*ll,None]),remove_id=dict(enum=[*ll,None]),
        added_responsibility=text(240),merged_responsibility=text(240),reason=dict(type='string',minLength=1,maxLength=320)))
    note=obj(dict(service_id=dict(enum=pool),components=dict(type='array',items=dict(enum=keys(plan)),minItems=1,maxItems=len(keys(plan))),basis=dict(type='string',minLength=1,maxLength=240)))
    return dict(oneOf=[obj(dict(catalog_decision=decision,support_ownership=arr(note,9),assignment=obj({k:dict(enum=pool) for k in keys(plan)}))),base.INPUT_ISSUE])

def prompt(plan,stage,*,catalog=None,mode='FLEX',repair=None):
    if stage=='A':return base.prompt(plan['base_plan'],'A',repair=repair)
    require(stage=='B' and catalog and catalog['status']=='VALID_CATALOG','IMMUTABLE_A_REQUIRED')
    require(identity(catalog['response'])==catalog['catalog_identity'] and decode(catalog['raw_response'])==catalog['response'],'A_IDENTITY')
    values=dict(MODE=mode,S_MIN=3,S_MAX=9,MIN_MASS=plan['occupancy']['min'],MAX_MASS=plan['occupancy']['max'],NEW_ID_OR_NONE=new_id(catalog) or 'NONE',
        EXACT_ACCEPTED_A_RESPONSE=catalog['raw_response'],UNCHANGED_TRUSTED_REGISTRY_AND_CONSTRAINTS=raw(base.trusted(plan)).decode(),
        UNCHANGED_SELECTED_COMPACT_FACTS=raw(presentation.compact(plan)).decode())
    task=MAPPING_TASK
    for key,value in values.items():task=task.replace('{{'+key+'}}',str(value))
    if repair:task+='\n'+CORRECTION_TASK.replace('{{HOST_ERROR_LIST}}',repair['error']).replace('{{RAW_PREVIOUS_RESPONSE}}',repair['original_response'])
    return task

def validate_assignment(body,plan,catalog,mode):
    require(catalog['status']=='VALID_CATALOG' and identity(catalog['response'])==catalog['catalog_identity'],'IMMUTABLE_A_IDENTITY')
    value=reply(body);terminal=issue(value,plan)
    if terminal:return terminal
    fields(value,['catalog_decision','support_ownership','assignment']);d=value['catalog_decision']
    fields(d,['action','retain_id','remove_id','added_responsibility','merged_responsibility','reason'])
    ll=labels(catalog);action=d['action'];require(action in actions(catalog,mode),'ACTION_PERMISSION')
    require(d['retain_id'] in [*ll,None] and d['remove_id'] in [*ll,None],'ORIGINAL_EDIT_IDS')
    bounded(d['added_responsibility'],240);bounded(d['merged_responsibility'],240);bounded(d['reason'],320,True)
    final=deepcopy(catalog['response']);services=final['services']
    if action=='KEEP':
        require(d['retain_id'] is None and d['remove_id'] is None and d['added_responsibility']==d['merged_responsibility']=='','KEEP_FIELDS')
    elif action=='ADD_ONE':
        require(new_id(catalog) is not None and d['retain_id'] is None and d['remove_id'] is None and d['added_responsibility'].strip() and d['merged_responsibility']=='','ADD_FIELDS')
        services.append(dict(service_id=new_id(catalog),responsibility=d['added_responsibility']))
    else:
        require(d['retain_id'] in ll and d['remove_id'] in ll and d['retain_id']!=d['remove_id'] and d['merged_responsibility'].strip() and d['added_responsibility']=='','MERGE_FIELDS')
        final['services']=[s for s in services if s['service_id']!=d['remove_id']]
        next(s for s in final['services'] if s['service_id']==d['retain_id'])['responsibility']=d['merged_responsibility']
    final_ids=[s['service_id'] for s in final['services']]
    require(3<=len(final_ids)<=9 and abs(len(final_ids)-len(ll))<=1,'FINAL_COUNT')
    # Reuse the existing complete membership factory, never its A interpretation.
    bridge=dict(status='VALID_CATALOG',response=final,catalog_identity=identity(final))
    validated=base.validate_assignment(raw(dict(assignment=value['assignment'])).decode(),plan,bridge)
    notes=value['support_ownership'];require(type(notes) is list and len(notes)<=len(final_ids),'NOTES_BOUND')
    seen_services=set();seen_keys=set();provenance=[]
    for note in notes:
        fields(note,['service_id','components','basis']);owner=note['service_id'];kk=note['components'];bounded(note['basis'],240,True)
        require(type(owner) is str and owner in final_ids and owner not in seen_services,'NOTE_OWNER_DISTINCT')
        require(type(kk) is list and 1<=len(kk)<=len(plan['components']),'NOTE_COMPONENT_BOUND')
        for k in kk:
            require(type(k) is str and k in plan['components'] and k not in seen_keys,'NOTE_COMPONENT_ID_OR_DUPLICATE')
            require(value['assignment'][k]==owner,'NOTE_MAP_AGREEMENT');seen_keys.add(k)
            provenance.append(dict(component=k,component_id=plan['components'][k]['component_id'],owner=owner,
                evidence=[dict(entity=o['entity'],evidence_id=o['evidence_id']) for o in plan['dossier'][k]['observations']]))
        seen_services.add(owner)
    validated.update(response=value,original_catalog_identity=catalog['catalog_identity'],final_catalog=final,final_catalog_identity=identity(final),
        count_before=len(ll),catalog_decision=d,support_provenance=provenance,support_semantics='UNASSESSED; references and note/map agreement only; completeness not certified',
        actor_attribution=dict(catalog_decision='MODEL',assignment='MODEL',reserved_id='HOST_BOOKKEEPING',canonicalization='HOST_LABELS_ONLY',provenance='HOST_SOURCE_BINDING'),mode=mode)
    return validated

def validate_plan(plan):
    require(plan['revision']==REVISION and plan['limits']==LIMITS,'VARIANT_POLICY')
    original=plan['base_plan'];base.validate_plan(original)
    inherited=set(original)-{'revision','study_id','limits','purpose_identity'}
    require(all(plan[k]==original[k] for k in inherited),'UNCHANGED_BASE_INPUT_OR_PROFILE')
    require(plan['purpose_identity']==identity(dict(purpose=PURPOSE,system=SYSTEM,A=CATALOG_TASK,B=MAPPING_TASK,correction=CORRECTION_TASK)),'VARIANT_PROMPT_BINDING')
    require(plan['execution_mode'] in ('FROZEN_A_PAIR','FRESH_AB'),'EXECUTION_MODE')
    if plan['execution_mode']=='FROZEN_A_PAIR':
        cat=validate_catalog(plan['common_A']['raw_response'],plan)
        require(cat['status']=='VALID_CATALOG' and sha(plan['common_A']['raw_response'].encode())==plan['common_A']['raw_sha256'],'BOUND_COMMON_A')
        require(plan['mode_order']==list(MODES),'EXPERIMENT_MODE_ORDER')
    else:require(plan['mode_order']==['FLEX'] and plan.get('common_A') is None,'FRESH_ONE_PIPELINE')
    return PilotConfig.from_dict(plan['configuration'])

def sample_assignment(plan,catalog,mode='FLEX',action='KEEP'):
    """Mechanical synthetic fixture only, never an initializer fallback."""
    ll=labels(catalog);d=dict(action=action,retain_id=None,remove_id=None,added_responsibility='',merged_responsibility='',reason='Synthetic contract fixture, not architecture.')
    if action=='ADD_ONE':ll=ll+[new_id(catalog)];d['added_responsibility']='Synthetic added responsibility.'
    elif action=='MERGE_TWO':d.update(retain_id=ll[0],remove_id=ll[-1],merged_responsibility='Synthetic combined responsibility.');ll=ll[:-1]
    return dict(catalog_decision=d,support_ownership=[],assignment={k:ll[i%len(ll)] for i,k in enumerate(keys(plan))})
