"""Service-count dimension over the existing sealed manifest and R2 arm schema."""
from copy import deepcopy
from itertools import product
from steerdec.v3_turbomq import fingerprint
from steerdec.weighted_representation import require
from experiments.focus_k import spec as fixed
from experiments.focus_k.projects import PreparedProject
from .projects import rebind
from . import SCHEMA, RECIPE

SPEC_SCHEMA='steerdec-service-count-study-spec-v1'

def fixed_spec(spec):
    s=deepcopy(spec)
    require(s.pop('schema')==SPEC_SCHEMA,'SERVICE_COUNT_SPEC_SCHEMA')
    counts=s.pop('service_counts')
    require(counts and all(type(n) is int and n>=2 for n in counts) and len(set(counts))==len(counts),'SERVICE_COUNTS')
    require(s.pop('P0_recipe')==RECIPE,'FIXED_OUTCOME_BLIND_RECIPE_REQUIRED')
    require(len(s['focus_k_values'])==1,'SERVICE_COUNT_STUDY_HAS_ONE_FIXED_FOCUS_WIDTH')
    require(s['arm_order']=='project-block-pair-service','ASCENDING_MANIFEST_SERVICE_ORDER')
    s.update(schema=fixed.SPEC_SCHEMA,arm_order='project-block-pair-k')
    return fixed.StudySpec.from_dict(s).value

def variant_key(project,count):return project+'.s'+str(count)

def matrix(plan):
    spec=plan['spec'];base=fixed_spec(spec);out=[]
    for name,bid,pair,count in product([p['id'] for p in base['projects']],[b['id'] for b in base['blocks']],base['pairs'],spec['service_counts']):
        key=variant_key(name,count);p=PreparedProject.from_dict(plan['variants'][key]);d=p.value
        local=deepcopy(base);local.update(projects=[dict(id=name,prepared=next(x['prepared'] for x in base['projects'] if x['id']==name),
            original_P0_id=d['original_P0_id'],metric_view_id=d['metric_view']['evaluation_view_id'],formula_profile=d['metric_view']['formula_profile'])],
            blocks=[b for b in base['blocks'] if b['id']==bid],pairs=[pair])
        arm=fixed.matrix(local,{name:d},{bid:plan['blocks'][bid]})[0]
        arm.update(id=f"{name}.{bid}.s{count}.f{arm['focus_k']}.seed{pair['seed']}.rep{pair['replicate']}",
            variant_key=key,P0_recipe=RECIPE)
        require(arm['service_count']==count,'SERVICE_COUNT_CONFIG_BINDING')
        out.append(arm)
    require(len({a['id'].casefold() for a in out})==len(out),'ARM_NAMESPACE_COLLISION')
    return out

def prepare(spec,base):
    resolved=fixed.prepare(fixed_spec(spec),base)
    variants={variant_key(n,c):rebind(d,c).value for n,d in resolved['projects'].items() for c in spec['service_counts']}
    sealed=deepcopy(spec)
    # The base preparer fills actual reference hashes; retain those exact bytes.
    sealed['projects']=resolved['spec']['projects'];sealed['blocks']=resolved['spec']['blocks']
    plan=dict(schema=SCHEMA,study='steerdec-service-count-response-surface-v1',spec=sealed,
        projects=resolved['projects'],variants=variants,blocks=resolved['blocks'],
        source_binding=resolved['source_binding'],execution=resolved['execution'])
    plan['arms']=matrix(plan);plan['totals']=fixed.totals(sealed,plan['arms'])
    from steerdec.focus_spec import maximum_rows
    plan['totals']['maximum_raw_rows']=sum(maximum_rows(a['focus_k'],a['service_count'])*sealed['limits']['max_focus_scan_entries'] for a in plan['arms'])
    return {**plan,'run_id':fingerprint(plan)}

def validate_plan(plan,*,actual_source=True):
    require(plan.get('schema')==SCHEMA and fingerprint({k:v for k,v in plan.items() if k!='run_id'})==plan['run_id'],'SERVICE_PLAN_IDENTITY')
    fixed_spec(plan['spec'])
    if actual_source:require(plan['source_binding']==fixed.code_binding(),'ACTUAL_SOURCE_BINDING_CHANGED')
    require(plan['arms']==matrix(plan),'SERVICE_COUNT_MATRIX_CHANGED')
    expected={variant_key(n,c) for n in plan['projects'] for c in plan['spec']['service_counts']}
    require(set(plan['variants'])==expected,'SERVICE_VARIANT_ROSTER')
    for key,d in plan['variants'].items():
        count=len(d['snapshot']['input']['original']['context']['configuration']['service_ids'])
        require(rebind(plan['projects'][d['id']],count).value==d,'P0_RECIPE_OR_INPUT_BINDING_CHANGED')
    expected_totals=fixed.totals(plan['spec'],plan['arms'])
    from steerdec.focus_spec import maximum_rows
    expected_totals['maximum_raw_rows']=sum(maximum_rows(a['focus_k'],a['service_count'])*plan['spec']['limits']['max_focus_scan_entries'] for a in plan['arms'])
    require(plan['totals']==expected_totals,'SERVICE_TOTALS_CHANGED')
    return plan

def arm_bundle(plan,arm):
    require(arm in plan['arms'],'UNPLANNED_ARM')
    projected={**plan,'projects':{arm['project']:plan['variants'][arm['variant_key']]}}
    return fixed.arm_bundle(projected,arm)
