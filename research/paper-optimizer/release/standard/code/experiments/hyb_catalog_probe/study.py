from copy import deepcopy
from experiments.semantic_feasible_hybrid import study as base
from experiments.semantic_feasible_hybrid.contract import require,identity
from . import VERSION

LIMITS=dict(base.LIMITS,max_catalogs=1,planner_starts_per_project=4,planner_starts=16)

def build(plans,protocol):
    value=base.build(plans,protocol)
    value.update(schema=VERSION,study_id=VERSION,method='FROZEN_CATALOG_CHALLENGE',limits=LIMITS)
    return validate(value)

def validate(value):
    require(value['schema']==value['study_id']==VERSION and value['method']=='FROZEN_CATALOG_CHALLENGE','PROBE_STUDY')
    require(value['limits']==LIMITS,'PROBE_LIMITS')
    inherited=deepcopy(value)
    inherited.update(schema=base.VERSION,study_id=base.VERSION,method='HYB-SF1',limits=base.LIMITS)
    base.validate(inherited)
    return value

def authorization(value):
    return dict(study_id=VERSION,study_identity=identity(value),enabled=True,limits=LIMITS,
        ownership_authority='HOST_FROM_MODEL_PREFERENCES',owner_execution_only=True,
        optimizer_authorized=False,condition='Frozen c01 reuse; one challenge, independent preferences, immutable selection; shared correction once; all choices seal before observations; no R2')
