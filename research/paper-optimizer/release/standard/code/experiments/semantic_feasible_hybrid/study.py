"""New hybrid authority; prepared project plans remain authenticated originals."""
from . import VERSION
from .contract import require, identity
from .profile import PROFILE, INHERITED
from experiments.count_first.contract import validate_plan
from experiments.joint_plan_v3.evidence import verify

PROJECTS=('AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader')
LIMITS=dict(max_catalogs=3,shared_contract_corrections=1,planner_starts_per_project=6,
    planner_starts=24,infrastructure_preflight_calls=2,transport_retries=0,
    solver_seconds_per_candidate=300,solver_seconds_per_control=300,
    r2_starts=0,r2_scans=0,r2_commits=0,r2_movements=0)

def build(plans,protocol):
    return validate(dict(schema=VERSION,study_id=VERSION,project_order=list(PROJECTS),projects=plans,
        method='HYB-SF1',planner_seed=2718,profile=PROFILE,limits=LIMITS,protocol=protocol,
        protocol_identity=identity(protocol),ownership_authority='HOST_FROM_MODEL_PREFERENCES',
        optimizer_authorized=False,independent_semantic_review='NOT_RUN'))

def validate(study):
    require(study['schema']==study['study_id']==VERSION and study['method']=='HYB-SF1','HYB_STUDY')
    require(study['project_order']==list(PROJECTS) and set(study['projects'])==set(PROJECTS),'EXACT_PROJECTS')
    require(study['planner_seed']==2718 and study['profile']==PROFILE and study['limits']==LIMITS,'HYB_PROFILE_LIMITS')
    require(study['protocol_identity']==identity(study['protocol']),'IMMUTABLE_PROTOCOL')
    require(study['optimizer_authorized'] is False and study['ownership_authority']=='HOST_FROM_MODEL_PREFERENCES','HYB_ONLY_AUTHORITY')
    for name,p in study['projects'].items():
        validate_plan(p);verify(p)
        require(p['project']==name and p['model_profile']==INHERITED,'INHERITED_PREPARED_IDENTITY')
    return study

def authorization(study):
    return dict(study_id=study['study_id'],study_identity=identity(study),enabled=True,
        limits=LIMITS,ownership_authority='HOST_FROM_MODEL_PREFERENCES',owner_execution_only=True,
        optimizer_authorized=False,condition='Admitted inherited single 14B/L4; all choices seal before metrics; no R2')
