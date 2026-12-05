"""Every independently valid mode enters ordinary cold R2 with S/P0 only."""
from copy import deepcopy
from .contract import *
from experiments.count_first.handoff import rebind
from experiments.focus_k.projects import PreparedProject
from experiments.focus_k import spec as fixed
from experiments.focus_k import DEFAULT_LIMITS,ALGORITHM,SOURCE,STUDY
from experiments.focus_k.model import seeded,registered_profile
from steerdec.v3_turbomq import fingerprint

def initial_catalog(plan,prepared,initializers):
    result={}
    require(initializers and set(initializers)<=set(plan['mode_order']),'VALID_MODE_ROSTER')
    original=prepared['snapshot']['input']['original']
    for mode in plan['mode_order']:
        if mode not in initializers:continue
        initializer=initializers[mode];require(initializer['status']=='VALID_INITIALIZER','VALID_BRANCH_REQUIRED')
        count=initializer['service_count'];cfg=deepcopy(original['context']['configuration'])
        cfg.update(service_ids=['service_'+str(i+1) for i in range(count)],num_services=count);config=PilotConfig.from_dict(cfg)
        state=PilotState.from_candidate(plan['preparation_id'],initializer['state']['assignments'],config)
        result[mode]=dict(service_count=count,configuration=config.to_dict(),state=state_dict(state))
    return result

def register(plan,prepared,initializers,*,sealed,starts):
    require(sealed is True and starts==initial_catalog(plan,prepared,initializers),'ALL_PLANNING_SEALED_COMPLETE_STARTS')
    logical={};variants={};seen={};arms=[];block=deepcopy(plan['r2_block'])
    require(block['algorithm']==ALGORITHM and block['source_semantics']==SOURCE,'ORDINARY_R2_ONLY')
    model=seeded(registered_profile(),2718)
    for role,start in starts.items():
        count=start['service_count'];d=rebind(prepared,count,start['state']['assignments'])
        signature=fingerprint(dict(input=d['snapshot']['input'],P0=d['snapshot']['input']['original']['parent'],seed=2718,
            model=model.value,runtime=plan['runtime_profile'],limits=DEFAULT_LIMITS,algorithm=ALGORITHM,source_policy=SOURCE))
        if signature in seen:logical[role]=dict(physical=seen[signature],alias=True,signature=signature);continue
        aid='bounded-revision.'+role.lower()+'.s'+str(count)+'.f6.seed2718';seen[signature]=aid;variants[aid]=d
        p=PreparedProject.from_dict(d);fs=p.focus(6);require(fs.effective_row_allowance==max(fs.inherited_row_allowance,41*(count-1)),'COMPLETE_DOMAIN_CAP')
        arms.append(dict(id=aid,project=d['id'],block='r2-current',focus_k=6,seed=2718,replicate=0,role=role,variant_key=aid,
            **p.dimensions(),focus_spec=fs.to_dict(),project_identity=p.identity,model_profile_identity=model.identity,dispatch_qualification='QUALIFIED_TECHNICAL_FACTORS_ONLY'))
        logical[role]=dict(physical=aid,alias=False,signature=signature)
    result=dict(schema='bounded-revision-r2-registry-v1',study=STUDY,spec=dict(study_id=plan['study_id']+'.r2',limits=DEFAULT_LIMITS),
        blocks={'r2-current':block},variants=variants,arms=arms,logical_arms=logical,valid_mode_order=list(starts),source_binding=fixed.code_binding())
    result['totals']=fixed.totals(result['spec'],arms);require(result['totals']['model_starts']<=90 and 1<=len(arms)<=2,'R2_CEILINGS')
    result['run_id']=fingerprint(result);return result

def validate_plan(plan):
    require(plan['schema']=='bounded-revision-r2-registry-v1' and plan['run_id']==fingerprint({k:v for k,v in plan.items() if k!='run_id'}),'R2_REGISTRY_IDENTITY')
    require(plan['source_binding']==fixed.code_binding() and plan['spec']['limits']==DEFAULT_LIMITS,'R2_SOURCE_OR_LIMITS')
    require(plan['totals']==fixed.totals(plan['spec'],plan['arms']) and 1<=len(plan['arms'])<=2,'R2_TOTALS')
    require(plan['valid_mode_order']==[m for m in MODES if m in plan['logical_arms']] and plan['valid_mode_order'],'LOGICAL_MODE_ROSTER')
    for a in plan['arms']:
        p=PreparedProject.from_dict(plan['variants'][a['variant_key']])
        require(p.identity==a['project_identity'] and p.dimensions()['service_count']==a['service_count'] and p.focus(6).to_dict()==a['focus_spec'] and a['seed']==2718 and a['focus_k']==6,'R2_ARM_BINDING')
    physical=[r['physical'] for r in plan['logical_arms'].values() if not r['alias']]
    require(physical==[a['id'] for a in plan['arms']],'PHYSICAL_ORDER')
    require(all(r['physical'] in physical for r in plan['logical_arms'].values()),'EXACT_ALIASES')
    for role,ref in plan['logical_arms'].items():
        arm=next(a for a in plan['arms'] if a['id']==ref['physical']);d=plan['variants'][arm['variant_key']]
        signature=fingerprint(dict(input=d['snapshot']['input'],P0=d['snapshot']['input']['original']['parent'],seed=2718,
            model=seeded(registered_profile(),2718).value,runtime=plan['blocks'][arm['block']]['runtime_profile'],limits=DEFAULT_LIMITS,algorithm=ALGORITHM,source_policy=SOURCE))
        require(signature==ref['signature'],'WHOLE_SIGNATURE_ALIAS')
    return plan

def arm_bundle(plan,arm):
    require(arm in plan['arms'],'REGISTERED_ARM_ONLY')
    return fixed.arm_bundle({**plan,'projects':{arm['project']:plan['variants'][arm['variant_key']]}},arm)

def authorization(registry):
    return dict(schema='steerdec-owner-study-authorization-v1',run_id=registry['run_id'],source_identity=registry['source_binding']['identity'],
        ceilings=registry['totals'],owner_record='Bounded revision: independently valid FLEX/KEEP_ONLY ordinary R2 roles after global planning seal',scope='new independent study only; no legacy allowance reuse')
