"""Outcome-blind initial references; at most four cold AcmeAir R2-UF6 roles."""
from copy import deepcopy
from .contract import raw,decode,identity,require,PilotConfig,PilotState,state_dict
from .study import MODES,ROLE_ORDER,WIRE_PROFILE
from experiments.count_first.handoff import rebind
from experiments.service_count.projects import initialize
from experiments.focus_k.projects import PreparedProject
from experiments.focus_k import spec as fixed
from experiments.focus_k import DEFAULT_LIMITS,ALGORITHM,SOURCE,STUDY
from experiments.focus_k.model import seeded,registered_profile
from steerdec.v3_turbomq import fingerprint

def initial_catalog(study,prepared,initializers):
    """Construct and validate complete P0s without any numerical scoring."""
    result={}
    for name in study['project_order']:
        plan=study['projects'][name];rows={};base=prepared[name]['snapshot']['input']['original']
        def start(count,assignments=None):
            cfg=deepcopy(base['context']['configuration']);cfg.update(service_ids=['service_'+str(i+1) for i in range(count)],num_services=count)
            config=PilotConfig.from_dict(cfg)
            state=PilotState.from_candidate(plan['preparation_id'],assignments,config) if assignments is not None else initialize(config,plan['preparation_id'],plan['occupancy']['min'],plan['occupancy']['max'])[0]
            return dict(status='VALID_START',service_count=count,focus_k=6,configuration=config.to_dict(),state=state_dict(state))
        for mode in MODES:
            initializer=initializers[name].get(mode)
            if initializer:
                require(initializer['status']=='VALID_INITIALIZER','OWN_VALID_BRANCH_ONLY')
                rows[mode]=start(initializer['service_count'],initializer['state']['assignments'])
        counts=sorted({6}|{r['service_count'] for r in rows.values()})
        for count in counts:
            role='FQN_S'+str(count)
            try:
                rows[role]=start(count)
                if count==6:
                    require(rows[role]['state']['assignments']==base['parent']['assignments'],'ORIGINAL_FQN_S6_P0_MATCH')
                    rows[role]['registered_baseline_verified']=True
            except Exception as exc:
                if 'ORIGINAL_FQN_S6_P0_MATCH' in str(exc):raise
                rows[role]=dict(status='REFERENCE_UNAVAILABLE',service_count=count,focus_k=6,reason=type(exc).__name__+': '+str(exc))
        result[name]=rows
    return result

def signature(prepared,model,runtime,source):
    return fingerprint(dict(input=prepared['snapshot']['input'],P0=prepared['snapshot']['input']['original']['parent'],seed=2718,
        model=model.value,runtime=runtime,limits=DEFAULT_LIMITS,algorithm=ALGORITHM,source_policy=SOURCE,
        generation_profile=WIRE_PROFILE,whole_source=source,metric_view=prepared['metric_view']))

def register(study,prepared,initializers,*,sealed,starts):
    require(sealed is True,'ALL_PROJECTS_PLANNING_BARRIER')
    name=study['downstream_project'];require(name=='AcmeAir','PRESELECTED_DOWNSTREAM_ONLY')
    require(initializers[name],'AT_LEAST_ONE_VALID_MODEL_ROLE')
    source=fixed.code_binding();model=seeded(registered_profile(),2718);plan=study['projects'][name];block=deepcopy(plan['r2_block'])
    require(block['algorithm']==ALGORITHM and block['source_semantics']==SOURCE,'ORDINARY_R2_NUMERICAL_POLICY')
    logical={};variants={};seen={};arms=[]
    eligible={m:starts[name][m] for m in MODES if m in initializers[name]}
    if starts[name]['FQN_S6']['status']=='VALID_START':eligible['FQN_S6']=starts[name]['FQN_S6']
    for role in ROLE_ORDER:
        if role not in eligible:continue
        start=eligible[role];count=start['service_count'];d=rebind(prepared[name],count,start['state']['assignments'])
        sig=signature(d,model,plan['runtime_profile'],source)
        if sig in seen:logical[role]=dict(physical=seen[sig],alias=True,signature=sig);continue
        aid='initializer-repair.'+role.lower()+'.s'+str(count)+'.f6.seed2718';seen[sig]=aid;variants[aid]=d
        p=PreparedProject.from_dict(d);fs=p.focus(6)
        require(fs.effective_row_allowance==max(fs.inherited_row_allowance,41*(count-1)),'COMPLETE_DOMAIN_CAP')
        arms.append(dict(id=aid,project=name,block='r2-current',focus_k=6,seed=2718,replicate=0,role=role,variant_key=aid,
            generation_profile=WIRE_PROFILE,**p.dimensions(),focus_spec=fs.to_dict(),project_identity=p.identity,
            model_profile_identity=model.identity,dispatch_qualification='QUALIFIED_TECHNICAL_FACTORS_ONLY'))
        logical[role]=dict(physical=aid,alias=False,signature=sig)
    result=dict(schema='initializer-repair-r2-registry-v1',study=STUDY,spec=dict(study_id=study['study_id']+'.r2',limits=DEFAULT_LIMITS),
        generation_profile=WIRE_PROFILE,blocks={'r2-current':block},variants=variants,arms=arms,logical_arms=logical,
        valid_mode_order=[r for r in ROLE_ORDER if r in logical],source_binding=source)
    result['totals']=fixed.totals(result['spec'],arms)
    require(1<=len(arms)<=4 and result['totals']['model_starts']<=180 and result['totals']['component_movements']<=60,'R2_CEILINGS')
    result['run_id']=fingerprint(result);return result

def validate_plan(plan):
    require(plan['schema']=='initializer-repair-r2-registry-v1' and plan['run_id']==fingerprint({k:v for k,v in plan.items() if k!='run_id'}),'R2_REGISTRY_IDENTITY')
    require(plan['source_binding']==fixed.code_binding() and plan['spec']['limits']==DEFAULT_LIMITS,'R2_SOURCE_OR_LIMITS')
    require(plan['generation_profile']==WIRE_PROFILE and 1<=len(plan['arms'])<=4,'R2_UF6_FOUR_ROLE_SCOPE')
    require(plan['totals']==fixed.totals(plan['spec'],plan['arms']),'R2_TOTALS')
    require(plan['valid_mode_order']==[r for r in ROLE_ORDER if r in plan['logical_arms']],'ROLE_ORDER')
    physical=[plan['logical_arms'][role]['physical'] for role in plan['valid_mode_order'] if not plan['logical_arms'][role]['alias']]
    require(physical==[a['id'] for a in plan['arms']],'PHYSICAL_ORDER')
    for arm in plan['arms']:
        p=PreparedProject.from_dict(plan['variants'][arm['variant_key']])
        require(arm['project']=='AcmeAir' and arm['role'] in ROLE_ORDER and arm['generation_profile']==WIRE_PROFILE,'ONLY_PREDECLARED_ROLES')
        require(p.identity==arm['project_identity'] and p.dimensions()['service_count']==arm['service_count'] and p.focus(6).to_dict()==arm['focus_spec'] and arm['seed']==2718 and arm['focus_k']==6,'R2_ARM_BINDING')
    for role,ref in plan['logical_arms'].items():
        require(ref['physical'] in physical,'ALIAS_TARGET')
        arm=next(a for a in plan['arms'] if a['id']==ref['physical']);d=plan['variants'][arm['variant_key']]
        require(ref['signature']==signature(d,seeded(registered_profile(),2718),plan['blocks'][arm['block']]['runtime_profile'],plan['source_binding']),'FULL_SIGNATURE_ALIAS')
    return plan

def arm_bundle(plan,arm):
    require(arm in plan['arms'],'REGISTERED_ARM_ONLY')
    return fixed.arm_bundle({**plan,'projects':{arm['project']:plan['variants'][arm['variant_key']]}},arm)

def authorization(registry):
    return dict(schema='steerdec-owner-study-authorization-v1',run_id=registry['run_id'],source_identity=registry['source_binding']['identity'],
        ceilings=registry['totals'],owner_record='Four-project repaired initializer study: sealed independent AcmeAir R2-UF6 roles only',scope='new independent study only; no legacy allowance reuse')
