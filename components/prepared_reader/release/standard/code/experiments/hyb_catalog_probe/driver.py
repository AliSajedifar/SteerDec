"""Seed old evidence, then run the inherited hash-chain stage engine once."""
from copy import deepcopy
from pathlib import Path
from experiments.semantic_feasible_hybrid import contract as c,solver,selection,reviewed
from experiments.single_map_patch import contract as original
from experiments.boundary_planner.ledger import exact,put,read,writer_lock,JournalWriter
from . import protocol,requests
from .adapter import inherited
from .study import LIMITS

def reuse_candidate(record,plan,cat,prefs,translation):
    old=record['candidate'];solver.immutable(old)
    inverse={v:k for k,v in translation.items()}
    def translated(value):
        if isinstance(value,dict):return {inverse.get(k,k):translated(v) for k,v in value.items()}
        if isinstance(value,list):return [translated(v) for v in value]
        return inverse.get(value,value) if isinstance(value,str) else value
    result=translated(deepcopy(old));result.pop('immutable_identity')
    result.update(candidate_id='c02',catalog=cat,preferences=deepcopy(prefs),status='REPEATED_CANDIDATE')
    result['validation']=reviewed.validation(original,plan,cat,result['mapping'])
    result['constraint_identity']=c.identity(result['specification'])
    for role in ('top1','control'):
        if result[role]['mapping'] is not None:
            result[role]['validation']=reviewed.validation(original,plan,cat,result[role]['mapping'])
    result['reused_solver_evidence']=dict(original_candidate_identity=old['immutable_identity'],
        original_solver_identity=c.identity(old['solver']),original_control_identity=c.identity(old['control']),
        new_to_old_service_ids=translation,fresh_primary_or_control_solves=0,
        rationale='Exact substantive service descriptors and ranked lists modulo local IDs; original c01 remains intact.')
    result['immutable_identity']=c.identity(result);return result

def engine(records):
    module=inherited('runner');model=requests.make(records)
    module.CATALOG=protocol.CHALLENGE;module.schema=protocol.schema;module.validate=protocol.validate
    module.LIMITS=LIMITS;module.request=model.request;module.fit_request=model.fit_request
    def construct(plan,cat,prefs,**kwargs):
        translation=protocol.repeated(records[plan['project']],cat,prefs)
        if translation:return reuse_candidate(records[plan['project']],plan,cat,prefs,translation)
        return solver.construct(plan,cat,prefs,**kwargs)
    def pool(plan,candidates):
        distinct=[v for v in candidates if not v.get('reused_solver_evidence')]
        value=selection.pool(plan,distinct)
        value['candidate_identities']={v['candidate_id']:v['immutable_identity'] for v in candidates}
        value['proposal_order']=[v['candidate_id'] for v in candidates]
        value['excluded_repeated_candidates']=[v['candidate_id'] for v in candidates if v.get('reused_solver_evidence')]
        return value
    module.construct=construct;module.pool=pool
    return module

def run(study,prepared,authorization,root,*,resources,source_identity,records,point=None):
    module=engine(records);root=Path(root);root.mkdir(parents=True,exist_ok=True)
    if point is not None:module._point=point
    claim=dict(study_identity=c.identity(study),authorization=authorization,source_identity=source_identity)
    exact(root/'claim.json',c.raw(claim));path=root/'planning.jsonl'
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state is None:
            projects={}
            for name in study['project_order']:
                baseline=records[name];candidate=baseline['candidate'];solver.immutable(candidate)
                projects[name]=dict(sealed=False,records={'c01':dict(catalog=put(root,baseline['catalog']),
                    preferences=put(root,baseline['preferences']),candidate=put(root,candidate),
                    status='FROZEN_C01_REUSED',historical_reuse=True,frozen_record=put(root,baseline))},
                    catalogs=None,selection=None,correction_used=False,correction_route=None,failure=None)
            state=dict(claim=c.identity(claim),sealed=False,steps={},shared_integrity_failure=None,
                created_at=module.now(),projects=projects)
            with JournalWriter(path,recovered=recovered) as writer:writer.append('checkpoint',state)
    return module.plan_or_resume(study,prepared,authorization,root,resources=resources,source_identity=source_identity)
