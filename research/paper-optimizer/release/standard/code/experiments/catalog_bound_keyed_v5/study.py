"""Separate immutable V5 authority: 3 normal calls plus two shared corrections, at most 20; R2 always zero."""
from experiments.count_first.contract import validate_plan, raw, decode, sha, identity, require
from experiments.joint_plan_v3.evidence import verify
from . import VERSION

REVISION=STUDY_ID=VERSION
PROJECTS=('AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader')
LIMITS=dict(accept_path=3,edit_path=3,shared_mechanical_corrections=2,planner_starts=20,planner_starts_per_project=5,
            infrastructure_preflight_calls=2,transport_retries=0,r2_starts=0,r2_scans=0,r2_commits=0,r2_movements=0,distinct_postseal_observations=12)

def build(plans,protocol):
    from .profile import PROFILE
    seed=PROFILE['options']['seed']
    return validate(dict(schema=REVISION,revision=REVISION,study_id=STUDY_ID+'-single14b-l4-seed'+str(seed)+'-executable-repair',project_order=list(PROJECTS),
        projects=plans,method='CATALOG_BOUND_KEYED_V5',planner_seed=seed,limits=LIMITS,
        optimizer_authorized=False,protocol=protocol,protocol_identity=identity(protocol)))

def validate(study):
    from .profile import PROFILE
    require(study['schema']==study['revision']==REVISION,'V5_STUDY_REVISION')
    require(study['project_order']==list(PROJECTS) and set(study['projects'])==set(PROJECTS),'EXACT_PROJECTS')
    require(study['method']=='CATALOG_BOUND_KEYED_V5' and study['planner_seed']==PROFILE['options']['seed'] and study['planner_seed']==2718,'FIXED_METHOD')
    require(study['study_id']==STUDY_ID+'-single14b-l4-seed'+str(study['planner_seed'])+'-executable-repair','SEED_STUDY_IDENTITY')
    require(study['limits']==LIMITS and study['optimizer_authorized'] is False,'ZERO_OPTIMIZER_AUTHORITY')
    require(study['protocol_identity']==identity(study['protocol']),'IMMUTABLE_PROTOCOL')
    for name,p in study['projects'].items():
        validate_plan(p);verify(p);require(p['project']==name,'PROJECT_NAME');require(p['model_profile']==PROFILE,'V5_PINNED_PROFILE')
    return study

def expected_authorization(study):
    return dict(study_id=study['study_id'],study_identity=identity(study),enabled=True,limits=LIMITS,
                optimizer_authorized=False,owner_execution_only=True,condition='Exact two-call infrastructure preflight, three semantic stages and two shared mechanical corrections, global seal before valid-only observations')
