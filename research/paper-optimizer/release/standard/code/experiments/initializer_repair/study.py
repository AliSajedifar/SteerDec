"""Immutable four-project study policy; original per-project v1 plans stay intact."""
from experiments.count_first.contract import raw,decode,sha,identity,require,validate_plan as validate_project

REVISION='initializer-contract-repair-four-project-v1'
STUDY_ID=REVISION
PROJECTS=('AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader')
MODES=('BASE_V1','KEEP_FIXED','FLEX_FIXED')
ORDER={'AcmeAir':MODES,'JPetStore':('KEEP_FIXED','FLEX_FIXED','BASE_V1'),
       'PetClinic-SpringFramework':('FLEX_FIXED','BASE_V1','KEEP_FIXED'),'DayTrader':('BASE_V1','FLEX_FIXED','KEEP_FIXED')}
ROLE_ORDER=('FQN_S6',*MODES)
LIMITS=dict(nominal_planner_starts=16,planner_starts=28,planner_starts_per_project=7,
            r2_starts=180,r2_scans=180,r2_movements=60,combined_starts=208,corrections_per_standalone_AB=1)
WIRE_PROFILE='R2-UF6'

def build(plans,protocol):
    result=dict(schema='steerdec-initializer-repair-study-v1',revision=REVISION,study_id=STUDY_ID,
        project_order=list(PROJECTS),projects=plans,b_order={n:list(ORDER[n]) for n in PROJECTS},
        modes=list(MODES),role_order=list(ROLE_ORDER),downstream_project='AcmeAir',focus_wire_profile=WIRE_PROFILE,
        planner_seed=2718,downstream_seed=2718,limits=LIMITS,protocol=protocol,protocol_identity=identity(protocol))
    validate(result);return result

def validate(study):
    require(study['schema']=='steerdec-initializer-repair-study-v1' and study['revision']==REVISION,'STUDY_REVISION')
    require(study['project_order']==list(PROJECTS) and set(study['projects'])==set(PROJECTS),'EXACT_FOUR_PROJECTS')
    require(study['b_order']=={n:list(ORDER[n]) for n in PROJECTS} and study['modes']==list(MODES),'PREDECLARED_B_ORDER')
    require(study['role_order']==list(ROLE_ORDER) and study['downstream_project']=='AcmeAir','ACMEAIR_ONLY_FOUR_ROLES')
    require(study['limits']==LIMITS and study['focus_wire_profile']==WIRE_PROFILE,'FROZEN_LIMITS_AND_PROFILE')
    require(study['planner_seed']==study['downstream_seed']==2718,'ONE_SEED')
    require(study['protocol_identity']==identity(study['protocol']),'IMMUTABLE_PROTOCOL')
    for name,plan in study['projects'].items():
        validate_project(plan)
        require(plan.get('project',name)==name,'PROJECT_PLAN_NAME')
    require(len({identity(p['model_profile']) for p in study['projects'].values()})==1,'COMMON_PINNED_MODEL')
    require(len({identity(p['runtime_profile']) for p in study['projects'].values()})==1,'COMMON_PINNED_RUNTIME')
    return study

def expected_authorization(study):
    return dict(study_id=study['study_id'],study_identity=identity(study),enabled=True,limits=LIMITS,
        condition='all twelve initializer attempts sealed; valid AcmeAir roles and conditional fresh FQN S6 only; R2-UF6',
        return_to='CURRENT ChatGPT conversation',owner_execution_only=True)
