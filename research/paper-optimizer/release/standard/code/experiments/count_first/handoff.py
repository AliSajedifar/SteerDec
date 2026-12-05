"""Post-seal S/P0 adapter into the unchanged ordinary R2 manifest runner."""
from copy import deepcopy
from .contract import require,identity,validate_assignment,raw
from steerdec.pilot_contracts import PilotConfig,PilotState
from steerdec.pilot_proposals import state_dict
from steerdec.v3_contract import context_from_record,V3Contract,_SPEC_FIELDS
from steerdec.v3_journal import implementation_record
from steerdec.v3_turbomq import fingerprint,canonical_json
from steerdec.weighted_episode_protocol import load_input
from steerdec.postrun_evaluation import EvaluationView
from experiments.service_count.projects import initialize
from experiments.focus_k.projects import PreparedProject
from experiments.focus_k import spec as fixed
from experiments.focus_k import DEFAULT_LIMITS,ALGORITHM,SOURCE,STUDY
from experiments.focus_k.model import seeded,registered_profile,runtime_profile

def rebind(prepared,count,assignments=None):
    """Owner after seal (or tiny synthetic tests). This validates/measures P0 only.

    No planner charter/core lock/dossier enters the ordinary R2 source policy.
    Historic caches, seen states, counters and assignments are discarded.
    """
    require(type(count) is int and 3<=count<=9,'SERVICE_COUNT_SCOPE')
    source=deepcopy(prepared);d=deepcopy(source);snap=d['snapshot'];orig=snap['input']['original'];old=deepcopy(orig['context'])
    cfg=deepcopy(old['configuration']);cfg.update(service_ids=['service_'+str(i+1) for i in range(count)],num_services=count);config=PilotConfig.from_dict(cfg)
    if assignments is None:p0,_=initialize(config,old['preparation_id'],orig['contract']['guard_min_service_size'],orig['contract']['guard_max_service_size'])
    else:p0=PilotState.from_candidate(old['preparation_id'],assignments,config)
    ctx=deepcopy(old);ctx['configuration']=config.to_dict();ctx['evidence_sha256']=fingerprint({k:v for k,v in ctx.items() if k!='evidence_sha256'})
    base=V3Contract(context_from_record(ctx),**{k:orig['contract'][k] for k in _SPEC_FIELDS})
    require(base.hard_valid(p0) and base.guard(p0),'R2_ORIGINAL_GATES')
    provenance=dict(adapter='count-first-S-P0-only-v1',source_prepared_identity=fingerprint(source),service_count=count,
        assignment_identity=fingerprint(state_dict(p0)['assignments']),semantic_locks=False)
    orig.update(context=ctx,contract=base.to_dict(),source_implementation=implementation_record(base),parent=state_dict(p0),
        seen_state_ids=[p0.state_id],edits_used=0,source_provenance=provenance)
    graph=snap['input']['weighted_graph'];graph.update(configuration=config.to_dict(),old_evidence_sha256=ctx['evidence_sha256'])
    c,p0=load_input(snap['input']);snap['own_records']=[];snap['assignments']={p0.state_id:state_dict(p0)}
    snap['start'].update(inherited_movements=0,inherited_recorded_attempts=0,inherited_confirmed_state_ids=[p0.state_id],
        parent_state_id=p0.state_id,parent_Q=str(c.progress_order(p0)),remaining_movement_allowance=15,
        original_arm_binding=dict(P0_state_id=p0.state_id,contract_hash=c.contract_hash,input_hash=fingerprint(snap['input']),preparation_id=p0.preparation_id,weighted_context_id=c.graph.context_id))
    d['original_P0_id']=p0.state_id;data=d['metric_view'];data['configuration']=config.to_dict()
    data['binding']={**data['binding'],'count_first_S_P0_binding':provenance,'original_view_id':source['metric_view']['evaluation_view_id']}
    view=EvaluationView(data['preparation_id'],canonical_json(data['configuration']),None if data['calls'] is None else tuple(map(tuple,data['calls'])),
        canonical_json(data['binding']),canonical_json(data['coverage']['enriched']))
    data.update(evaluation_view_id=view.identity,initializer='sealed-exact-S-P0',initialization_binding=provenance)
    d['source_identity']=dict(**provenance,upstream=source['source_identity']);return PreparedProject.from_dict(d).value

def initial_catalog(plan,prepared,initializer):
    """Pure complete starts, durably sealed by the host BEFORE any evaluator."""
    require(initializer['status']=='VALID_INITIALIZER','VALID_PRIMARY_REQUIRED')
    original=prepared['snapshot']['input']['original'];count=initializer['service_count'];result={}
    for role,s in [('JOINT',count),('SAME_S_FQN',count)]:
        cfg=deepcopy(original['context']['configuration']);cfg.update(service_ids=['service_'+str(i+1) for i in range(s)],num_services=s);config=PilotConfig.from_dict(cfg)
        if role=='JOINT':state=PilotState.from_candidate(plan['preparation_id'],initializer['state']['assignments'],config)
        else:state,_=initialize(config,plan['preparation_id'],plan['occupancy']['min'],plan['occupancy']['max'])
        result[role]=dict(service_count=s,configuration=config.to_dict(),state=state_dict(state))
    return result

def register(plan,prepared,initializer,*,sealed,starts):
    require(sealed is True and initializer['status']=='VALID_INITIALIZER','SEALED_VALID_PRIMARY_REQUIRED')
    require(starts==initial_catalog(plan,prepared,initializer),'SEALED_INITIAL_CATALOG')
    logical={};variants={};seen={};arms=[];block=deepcopy(plan['r2_block'])
    require(block['algorithm']==ALGORITHM and block['source_semantics']==SOURCE,'ORDINARY_R2_ONLY')
    model=seeded(registered_profile(),2718)
    for role,start in starts.items():
        count=start['service_count'];mapping=start['state']['assignments']
        d=rebind(prepared,count,mapping)
        # All source input, profile and numerical semantics must match, not just S.
        signature=fingerprint(dict(input=d['snapshot']['input'],P0=d['snapshot']['input']['original']['parent'],seed=2718,
            model=model.value,runtime=plan['runtime_profile'],limits=DEFAULT_LIMITS,algorithm=ALGORITHM,source_policy=SOURCE))
        if signature in seen:logical[role]=dict(physical=seen[signature],alias=True,signature=signature);continue
        aid='catalog-map.'+role.lower()+'.s'+str(count)+'.f6.seed2718';seen[signature]=aid;variants[aid]=d
        p=PreparedProject.from_dict(d);fs=p.focus(6)
        require(fs.effective_row_allowance==max(fs.inherited_row_allowance,41*(count-1)),'COMPLETE_DOMAIN_CAP')
        arms.append(dict(id=aid,project=d['id'],block='r2-current',focus_k=6,seed=2718,replicate=0,role=role,variant_key=aid,
            **p.dimensions(),focus_spec=fs.to_dict(),project_identity=p.identity,model_profile_identity=model.identity,dispatch_qualification='QUALIFIED_TECHNICAL_FACTORS_ONLY'))
        logical[role]=dict(physical=aid,alias=False,signature=signature)
    result=dict(schema='catalog-map-r2-registry-v1',study=STUDY,spec=dict(study_id=plan['study_id']+'.r2',limits=DEFAULT_LIMITS),
        blocks={'r2-current':block},variants=variants,arms=arms,logical_arms=logical,source_binding=fixed.code_binding())
    result['totals']=fixed.totals(result['spec'],arms);require(result['totals']['model_starts']<=90 and len(arms)<=2,'R2_CEILINGS')
    result['run_id']=fingerprint(result);return result

def validate_plan(plan):
    require(plan['schema']=='catalog-map-r2-registry-v1' and plan['run_id']==fingerprint({k:v for k,v in plan.items() if k!='run_id'}),'R2_REGISTRY_IDENTITY')
    require(plan['source_binding']==fixed.code_binding() and plan['spec']['limits']==DEFAULT_LIMITS,'R2_SOURCE_OR_LIMITS')
    require(plan['totals']==fixed.totals(plan['spec'],plan['arms']) and 1<=len(plan['arms'])<=2,'R2_TOTALS')
    for a in plan['arms']:
        p=PreparedProject.from_dict(plan['variants'][a['variant_key']]);require(p.identity==a['project_identity'] and p.dimensions()['service_count']==a['service_count'] and p.focus(6).to_dict()==a['focus_spec'] and a['seed']==2718 and a['focus_k']==6,'R2_ARM_BINDING')
    require(set(plan['logical_arms'])=={'JOINT','SAME_S_FQN'} and all(r['physical'] in {a['id'] for a in plan['arms']} for r in plan['logical_arms'].values()),'LOGICAL_ARM_ALIASES')
    require([a['role'] for a in plan['arms']]==(['JOINT'] if len(plan['arms'])==1 else ['JOINT','SAME_S_FQN']),'PREDECLARED_ORDER')
    return plan

def arm_bundle(plan,arm):
    require(arm in plan['arms'],'REGISTERED_ARM_ONLY')
    return fixed.arm_bundle({**plan,'projects':{arm['project']:plan['variants'][arm['variant_key']]}},arm)
def authorization(registry):
    return dict(schema='steerdec-owner-study-authorization-v1',run_id=registry['run_id'],source_identity=registry['source_binding']['identity'],
        ceilings=registry['totals'],owner_record='Catalog Map task: two conditional ordinary R2 roles after valid sealed primary',scope='new independent study only; no legacy allowance reuse')
