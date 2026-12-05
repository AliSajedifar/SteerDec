"""Catalog -> Map v1: only model choices are catalog and complete ownership."""
from copy import deepcopy
from collections import Counter
import re
from experiments.boundary_planner.contract import raw,sha,identity,decode,require,obj,text,arr
from steerdec.pilot_contracts import PilotConfig,PilotState
from steerdec.pilot_proposals import state_dict
from .prompts import SYSTEM,CATALOG_TASK,MAPPING_TASK,CORRECTION_TASK
from . import presentation

REVISION='catalog-map-end-to-end-v1'
STUDY_ID='acmeair-catalog-map-end-to-end-v1'
PURPOSE='Provisional responsibility ownership, complete atomic partition, no unique deployment or count certificate.'
LIMITS=dict(primary_starts=3,presentation_starts=3,corrections_per_pipeline=1,planner_starts=6,r2_starts=90,r2_scans=90,r2_movements=30,combined_starts=96)
ISSUES=['IDENTITY_ERROR','MISSING_ESSENTIAL_INPUT','CONSTRAINT_CONFLICT','NO_FEASIBLE_PARTITION']
INPUT_ISSUE=obj(dict(input_issue=obj(dict(code=dict(enum=ISSUES),detail=dict(type='string',minLength=1,maxLength=600)))))

def keys(plan,permuted=False):return list(plan['components']) # Output order never follows shuffled data.

def catalog_schema(plan,permuted=False):
    service=obj(dict(service_id=dict(type='string',pattern='^[a-z][a-z0-9_]{0,47}$'),responsibility=dict(type='string',minLength=1,maxLength=240),examples=dict(type='array',items=dict(enum=keys(plan)),minItems=1,maxItems=3)))
    return dict(oneOf=[obj(dict(services=dict(type='array',items=service,minItems=3,maxItems=9),uncertainty=text(600))),INPUT_ISSUE])

def assignment_schema(plan,catalog):
    labels=[s['service_id'] for s in catalog['response']['services']]
    return dict(oneOf=[obj(dict(assignment=obj({k:dict(enum=labels) for k in keys(plan)}))),INPUT_ISSUE])

def trusted(plan):
    return dict(service_count_range=[3,9],occupancy=plan['occupancy'],original_constraints=plan['configuration']['constraints'],
        identity_registry=[dict(key=k,component_id=c['component_id'],entities=c['entity_ids'],entity_mass=len(c['entity_ids'])) for k,c in plan['components'].items()],
        evidence_scope=plan['evidence']['scope'],limitations=plan['evidence']['limitations'],selection_rule=plan['evidence']['selection_rule'])

def prompt(plan,stage,*,catalog=None,permuted=False,repair=None):
    task=CATALOG_TASK if stage=='A' else MAPPING_TASK
    if stage=='B':require(catalog and catalog['status']=='VALID_CATALOG','SEALED_CATALOG_REQUIRED')
    values=dict(S_MIN=3,S_MAX=9,MIN_ENTITY_MASS=plan['occupancy']['min'],MAX_ENTITY_MASS=plan['occupancy']['max'],TRUSTED_BOUNDS_CONSTRAINTS_AND_REGISTRY=raw(trusted(plan)).decode(),
        COMPACT_SELECTED_FACTS=raw(presentation.compact(plan,permuted)).decode(),OWN_PIPELINE_ACCEPTED_CATALOG=raw(catalog['response']).decode() if catalog else '')
    for k,v in values.items():task=task.replace('{{'+k+'}}',str(v))
    task+='\nNARROW_INPUT_ISSUE: {"input_issue":{"code":"one of '+','.join(ISSUES)+'","detail":"specific witness, at most 600 characters"}}'
    task+='\nCatalog ID limit 48, responsibility limit 240, shared uncertainty limit 600 characters.' if stage=='A' else ''
    if repair is not None:task+='\n'+CORRECTION_TASK.replace('{{HOST_ERROR_LIST}}',repair['error']).replace('{{RAW_PREVIOUS_RESPONSE}}',repair['original_response'])
    return task

def fields(v,names):require(type(v) is dict and set(v)==set(names),'EXACT_FIELDS:'+','.join(names))
def bounded(v,n,nonempty=False):require(type(v) is str and len(v)<=n and (not nonempty or bool(v.strip())),'BOUNDED_NONEMPTY_STRING' if nonempty else 'BOUNDED_STRING')
def reply(body):require(type(body) is str and len(body.encode())<=65536,'REPLY_BYTE_BOUND');return decode(body)

def input_check(plan):
    try:
        config=PilotConfig.from_dict(plan['configuration']);require(len(plan['components'])>=3,'TOO_FEW_ATOMS')
        require(all(len(c['entity_ids'])<=plan['occupancy']['max'] for c in plan['components'].values()),'ATOM_EXCEEDS_MAX');n=len(config.entity_ids)
        require(any(s<=len(config.components) and s*plan['occupancy']['min']<=n<=s*plan['occupancy']['max'] for s in range(3,10)),'NO_AGGREGATE_FEASIBLE_COUNT')
        return dict(status='ADEQUATE_FOR_PROVISIONAL_TASK',full_feasibility_proved=False)
    except (ValueError,TypeError,KeyError) as exc:return dict(status='CONFIRMED_INPUT_DEFECT',reason=str(exc))

def issue(v,plan):
    if type(v) is dict and v.get('status') in ('ABSTAIN','NEED_PREFERENCE','OUT_OF_SCOPE'):return dict(status='TASK_NONCOMPLIANCE',repairable=True,mechanically_valid=False,response=v,reason='Generic nonproposal is not the new best-effort contract')
    if type(v) is not dict or 'input_issue' not in v:return None
    fields(v,['input_issue']);q=v['input_issue'];fields(q,['code','detail']);require(q['code'] in ISSUES,'INPUT_ISSUE_CODE');bounded(q['detail'],600,True);checked=input_check(plan)
    if checked['status']=='CONFIRMED_INPUT_DEFECT':return dict(status='CONFIRMED_INPUT_DEFECT',mechanically_valid=False,repairable=False,response=v,host_check=checked)
    generic=bool(re.search(r'uniqu(?:e|ely)|optimal|complexity|too complex|ordinary uncertainty|deployment certainty',q['detail'],re.I))
    specific=any(k in q['detail'] or c['component_id'] in q['detail'] for k,c in plan['components'].items())
    if generic and not specific:return dict(status='TASK_NONCOMPLIANCE',mechanically_valid=False,repairable=True,response=v,reason='Ordinary uncertainty/unique-optimum demand is not a concrete input defect')
    return dict(status='INPUT_ISSUE_UNRESOLVED',mechanically_valid=False,repairable=False,response=v,host_check=checked,limitation='Model witness preserved; host cannot certify this semantic or general feasibility assertion')

def validate_catalog(body,plan):
    v=reply(body);terminal=issue(v,plan)
    if terminal:return terminal
    fields(v,['services','uncertainty']);ss=v['services'];require(type(ss) is list and 3<=len(ss)<=9,'CATALOG_COUNT_3_TO_9');labels=[]
    for s in ss:
        fields(s,['service_id','responsibility','examples']);label=s['service_id'];require(type(label) is str and re.fullmatch('[a-z][a-z0-9_]{0,47}',label),'SERVICE_ID');require(label not in labels,'DUPLICATE_SERVICE_ID');labels.append(label)
        bounded(s['responsibility'],240,True);ex=s['examples'];require(type(ex) is list and 1<=len(ex)<=3 and all(type(k) is str and k in plan['components'] for k in ex) and len(set(ex))==len(ex),'EXAMPLES')
    bounded(v['uncertainty'],600);n=len(plan['configuration']['entity_ids']);count=len(ss)
    require(count<=len(plan['components']) and count*plan['occupancy']['min']<=n<=count*plan['occupancy']['max'],'NECESSARY_COUNT_SIZE_FEASIBILITY')
    return dict(status='VALID_CATALOG',mechanically_valid=True,repairable=False,service_count=count,response=v,catalog_identity=identity(v),semantic_support='UNASSESSED',examples_advisory=True,feasibility='necessary aggregate bounds only')

def allocation_pattern(plan,mapping,permuted=False):
    order=[r[0] for r in presentation.compact(plan,permuted)['components']];values=[mapping[k] for k in order]
    periods=[p for p in range(2,min(10,len(values)//2+1)) if all(values[i]==values[i%p] for i in range(len(values)))]
    return dict(cyclic=bool(periods),smallest_period=min(periods) if periods else None,component_counts=dict(Counter(values)),hard_gate=False)

def validate_assignment(body,plan,catalog):
    require(catalog['status']=='VALID_CATALOG' and identity(catalog['response'])==catalog['catalog_identity'],'FROZEN_CATALOG_IDENTITY');v=reply(body);terminal=issue(v,plan)
    if terminal:return terminal
    fields(v,['assignment']);mapping=v['assignment'];labels={s['service_id'] for s in catalog['response']['services']}
    require(type(mapping) is dict and set(mapping)==set(plan['components']),'EXACT_COMPONENT_KEY_COVERAGE');require(all(type(g) is str and g in labels for g in mapping.values()),'OWNERS_ONLY_SELECTED_SERVICES');require(set(mapping.values())==labels,'SELECTED_NONEMPTY_GROUPS')
    blocks=sorted((tuple(sorted(k for k,g in mapping.items() if g==label)),label) for label in labels);relabel={label:'service_'+str(i+1) for i,(_,label) in enumerate(blocks)};canonical={k:relabel[g] for k,g in mapping.items()}
    cfg=deepcopy(plan['configuration']);cfg.update(service_ids=['service_'+str(i+1) for i in range(len(labels))],num_services=len(labels));config=PilotConfig.from_dict(cfg)
    owners={e:canonical[k] for k,c in plan['components'].items() for e in c['entity_ids']};state=PilotState.from_candidate(plan['preparation_id'],owners,config);mass=Counter(owners.values())
    require(all(plan['occupancy']['min']<=n<=plan['occupancy']['max'] for n in mass.values()),'ENTITY_OCCUPANCY:'+str(dict(mass)))
    return dict(status='VALID_INITIALIZER',mechanically_valid=True,repairable=False,service_count=len(labels),catalog_identity=catalog['catalog_identity'],response=v,configuration=config.to_dict(),state=state_dict(state),canonical_assignment=canonical,label_bijection=relabel,entity_sizes=dict(mass),patterns=dict(canonical=allocation_pattern(plan,mapping),presentation=allocation_pattern(plan,mapping,True)),semantic_support='UNASSESSED',semantic_locks=False)

def validate_plan(p):
    require(p['revision']==REVISION and p['limits']==LIMITS,'FROZEN_STUDY_POLICY');config=PilotConfig.from_dict(p['configuration']);components=list(p['components'].values())
    require([(c['component_id'],c['entity_ids']) for c in components]==[(c.component_id,list(c.entity_ids)) for c in config.components],'EXACT_ATOMIC_UNIVERSE');require(list(p['components'])==list(p['dossier']),'DOSSIER_COMPLETE_ORDER')
    for k,row in p['dossier'].items():require(row['key']==k and row['component_id']==p['components'][k]['component_id'] and row['entities']==p['components'][k]['entity_ids'],'ADJACENT_IDENTITY')
    require(p['evidence_identity']==identity(dict(evidence=p['evidence'],dossier=p['dossier'])) and p['purpose_identity']==identity(dict(purpose=PURPOSE,system=SYSTEM,A=CATALOG_TASK,B=MAPPING_TASK,correction=CORRECTION_TASK)),'DOSSIER_PURPOSE_BINDING')
    presentation.verify(p);return config

def sample_catalog(plan,count=6):
    kk=keys(plan);return dict(services=[dict(service_id='unit_'+str(i+1),responsibility='Synthetic contract fixture, not architectural evidence.',examples=[kk[i%len(kk)]]) for i in range(count)],uncertainty='Synthetic fixture, not model efficacy')
def sample_assignment(plan,catalog):
    labels=[s['service_id'] for s in catalog['response']['services']];return dict(assignment={k:labels[i%len(labels)] for i,k in enumerate(keys(plan))})
