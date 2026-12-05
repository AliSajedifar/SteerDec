"""Immutable one-policy, four-project, planner-only authority."""
from experiments.count_first.contract import raw,decode,sha,identity,require,validate_plan

REVISION='initializer-capability-evidence-four-project-v2'
STUDY_ID=REVISION
PROJECTS=('AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader')
LIMITS=dict(nominal_planner_starts=8,planner_starts=12,planner_starts_per_project=3,
    shared_corrections_per_project=1,r2_starts=0,r2_scans=0,r2_commits=0,r2_movements=0,
    distinct_postseal_observations=12)

def build(plans,protocol):
    value=dict(schema=REVISION,revision=REVISION,study_id=STUDY_ID,project_order=list(PROJECTS),
        projects=plans,method='CAPABILITY_EVIDENCE_V2',planner_seed=2718,limits=LIMITS,
        optimizer_authorized=False,protocol=protocol,protocol_identity=identity(protocol))
    return validate(value)

def validate(study):
    require(study['schema']==study['revision']==REVISION,'STUDY_REVISION')
    require(study['project_order']==list(PROJECTS) and set(study['projects'])==set(PROJECTS),'EXACT_FOUR_PROJECTS')
    require(study['method']=='CAPABILITY_EVIDENCE_V2' and study['planner_seed']==2718,'ONE_FIXED_METHOD')
    require(study['limits']==LIMITS and study['optimizer_authorized'] is False,'PLANNER_ONLY_AUTHORITY')
    require(study['protocol_identity']==identity(study['protocol']),'IMMUTABLE_PROTOCOL')
    for name in study['project_order']:
        plan=study['projects'][name];validate_plan(plan);require(plan['project']==name,'PROJECT_PLAN_NAME')
        from experiments.capability_evidence_v2.evidence import verify
        verify(plan)
    require(len({identity(p['model_profile']) for p in study['projects'].values()})==1,'COMMON_PINNED_MODEL')
    require(len({identity(p['runtime_profile']) for p in study['projects'].values()})==1,'COMMON_PINNED_RUNTIME')
    return study

def expected_authorization(study):
    return dict(study_id=study['study_id'],study_identity=identity(study),enabled=True,limits=LIMITS,
        optimizer_authorized=False,condition='one A/B pipeline per project, one shared correction, all four sealed before accepted-only diagnostics',
        return_to='CURRENT ChatGPT conversation',owner_execution_only=True)
