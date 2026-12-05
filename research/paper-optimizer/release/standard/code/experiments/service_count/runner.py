"""Reuse independent claims, durable R2 recovery and profile adapters."""
from experiments.focus_k.runner import run_or_resume as run_fixed
from . import spec

def global_failure(state,failure):
    if failure:return True # unknown/setup/identity errors cannot prove shared integrity
    if not state or not state.get('stop'):return False
    stop=state['stop']
    if stop=='NATIVE_ENFORCEMENT_FAILURE':
        details=[r.get('failure','') for p in state['projects'].values() for r in p['rounds']]
        nonempty=[x for x in details if x]
        return not nonempty or not all(x.startswith(('context_memory_exclusion_horizon_exceeded','NATIVE_SCOPE_LIMIT','TRANSPORT_GRAMMAR_JSON_CAP_BEFORE_RESERVATION:')) for x in nonempty)
    return stop not in ('RECOVERED_NO_REDISPATCH',)

def run_or_resume(plan,root,output,**kwargs):
    from .report import report
    return run_fixed(plan,root,output,adapter=spec,reporter=report,global_failure=global_failure,**kwargs)
