"""Only the challenge gets mechanical feedback. Preferences use the original prompt."""
from experiments.semantic_feasible_hybrid import prompts as base, profile
from experiments.semantic_feasible_hybrid.contract import raw, CATALOG
from experiments.catalog_bound_keyed_v5.evidence import render
from .protocol import CHALLENGE,feedback
from .adapter import inherited

TASK='''Reassess the frozen c01 catalog using the same complete static evidence and the mechanical feedback below. Return zero or one catalog (3..9 services), plus a short diagnostic_response grounded in exact source aliases/operations. Zero catalogs is explicit abstention: give a reason. One catalog may change count/responsibilities or deliberately reaffirm c01. Address missing responsibility versus insufficient evidence versus overly narrow/wide compatibility lists; explain any merge/split. No compulsory count change, desired service count, or claim of globally optimal S.
Do not optimize U by listing all services, merely rename a remainder, or widen every list. The later independent preference response will decide evidence-supported owners. A lower U means more model-list compliance, not architectural truth. For U=0 and legal top1, assess a defensible coarser/finer/different boundary without inventing a mechanical failure; abstention and no count contrast are valid.
No invented source facts, conditional refactoring, split or duplicated atoms, SHARED/NON_SERVICE exclusions, or difficult-component omissions. Support ownership alone does not justify a service; a real operational subsystem may justify one with explicit limitations. Arbitrary unsupported solver destinations are intentionally absent and are not suggested owners. Hash/card order has no architectural meaning.
Each service uses the inherited descriptive name, responsibility, one/two existing alias anchors, boundary_kind and boundary_rationale. Anchors are explanatory, not constraints. Host binds the supplied catalog as c02 and allocates s01..s09 in returned order. Disclose static-evidence limitations.''' 

def make(records):
    module=inherited('model')
    def prompt(plan,stage,tx,selected=()):
        if stage!=CHALLENGE:return base.prompt(plan,stage,tx,selected)
        lines=[TASK,'FROZEN C01 MECHANICAL FEEDBACK',raw(feedback(plan,records[plan['project']])).decode().strip(),render(plan,selected=selected)]
        if tx.get('correction'):
            lines += ['ONE SHARED CONTRACT CORRECTION. Same stage, complete response; no quality retry. Exact contract error:',tx['correction']['error']]
        lines += ['OUTPUT CONTRACT',raw(tx['schema']).decode().strip()]
        return '\n'.join(lines)
    module.prompt=prompt
    module.payload=lambda system,prompt,schema,stage:profile.payload(system,prompt,schema,CATALOG if stage==CHALLENGE else stage)
    return module
