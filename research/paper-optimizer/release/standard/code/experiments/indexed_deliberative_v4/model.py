"""Unchanged pinned model/runtime/template/tokenizer and zero transport retries."""
from experiments.count_first.model import profile,accounting,PlannerClient,Request,wire,ROOT,registered_profile
from .contract import require,schema
from .prompts import SYSTEM,prompt

def request(plan,stage,acc,*,transaction=None):
    p=profile();require(plan['model_profile']==p.value,'UNCHANGED_PLANNER_PROFILE')
    return Request(p,p.build_request(SYSTEM,prompt(plan,stage,transaction),schema(plan,stage)),acc)

from .native import NativeGate
