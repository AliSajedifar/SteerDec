"""Same pinned planner profile; only the successor task and patch language vary."""
from experiments.count_first.model import profile,accounting,PlannerClient,Request,wire,ROOT,registered_profile
from .contract import *

def request(plan,stage,acc,*,catalog=None,repair=None,transaction=None):
    p=profile();require(plan['model_profile']==p.value,'UNCHANGED_PLANNER_PROFILE')
    if stage=='DELTA':require(transaction is not None,'DELTA_TRANSACTION_REQUIRED')
    schema=catalog_schema(plan) if stage=='A' else patch_schema(plan,catalog,transaction['base_mapping']) if stage=='DELTA' else assignment_schema(plan,catalog)
    payload=p.build_request(SYSTEM,prompt(plan,stage,catalog=catalog,repair=repair,transaction=transaction),schema)
    if stage=='DELTA':
        from .repair import verify
        verify(plan,catalog,transaction,request_binding=identity(payload))
    return Request(p,payload,acc)

from .native import NativeGate
