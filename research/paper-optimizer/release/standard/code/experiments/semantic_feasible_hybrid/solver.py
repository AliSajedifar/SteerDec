"""Original hard constraints with explicit lexicographic elastic semantic costs."""
from copy import deepcopy
import time, importlib.metadata
from .contract import require, identity, raw, sha, support, frozen
from . import reviewed
from experiments.single_map_patch import contract as original

PIN='9.14.6206'
TIMEOUT=300.0
SEED=2718

def dependency_receipt():
    actual=importlib.metadata.version('ortools')
    require(actual==PIN,'EXACT_CP_SAT_VERSION')
    return dict(ortools=actual,worker_count=1,seed=SEED,total_candidate_seconds=TIMEOUT,
                objective_order=['U','U_E','R'],tie_policy='Canonical creation order; mechanical, no semantic endorsement')

def semantic_solve(spec, preferences, cp, *, timeout=TIMEOUT, solver_factory=None):
    started=time.perf_counter()
    keys=sorted(spec['components']);groups=sorted(spec['occupancy_by_service']);masses=spec['component_entity_masses']
    model=cp.CpModel()
    x={(k,g):model.new_bool_var(f'x_{i}_{j}') for i,k in enumerate(keys) for j,g in enumerate(groups)}
    for k in keys:model.add(sum(x[k,g] for g in groups)==1)
    for g in groups:
        mass=sum(masses[k]*x[k,g] for k in keys);bounds=spec['occupancy_by_service'][g]
        model.add(mass>=bounds['min']);model.add(mass<=bounds['max'])
    entity_atom={e:k for k,c in spec['components'].items() for e in c['entity_ids']}
    for rule in sorted(spec['typed_constraints'],key=raw):
        if rule['type']=='must_separate':
            a,b=entity_atom[rule['entity_a']],entity_atom[rule['entity_b']]
            for g in groups:model.add(x[a,g]+x[b,g]<=1)
        else:
            atoms=sorted({entity_atom[e] for e in rule['entity_ids']})
            for k in atoms[1:]:
                for g in groups:model.add(x[atoms[0],g]==x[k,g])
    U=sum(x[k,g] for k in keys for g in groups if g not in preferences[k])
    UE=sum(masses[k]*x[k,g] for k in keys for g in groups if g not in preferences[k])
    R=sum(rank*x[k,g] for k in keys for rank,g in enumerate(preferences[k]))
    phases=[];best=None;locked={}
    for name,objective in [('U',U),('U_E',UE),('R',R)]:
        remaining=timeout-(time.perf_counter()-started)
        if remaining<=0:break
        model.minimize(objective)
        solver=(solver_factory or cp.CpSolver)()
        solver.parameters.max_time_in_seconds=remaining
        solver.parameters.num_search_workers=1;solver.parameters.random_seed=SEED
        solver.parameters.log_search_progress=False;solver.parameters.enumerate_all_solutions=False
        cpu=time.process_time();status=solver.solve(model);cpu=time.process_time()-cpu
        feasible=status in (cp.OPTIMAL,cp.FEASIBLE)
        phase=dict(objective=name,status=solver.status_name(status),
            objective_value=int(round(solver.objective_value)) if feasible else None,
            best_bound=solver.best_objective_bound,wall_seconds=solver.wall_time,process_cpu_seconds=cpu,
            deterministic_time=solver.response_proto.deterministic_time,branches=solver.num_branches,
            conflicts=solver.num_conflicts,remaining_seconds=remaining,settings=str(solver.parameters),
            model_sha256=sha(model.proto.SerializeToString(deterministic=True)))
        phases.append(phase)
        if feasible:best={k:next(g for g in groups if solver.value(x[k,g])) for k in keys}
        if status!=cp.OPTIMAL:break  # FEASIBLE/UNKNOWN cannot lock an objective.
        locked[name]=phase['objective_value'];model.add(objective==phase['objective_value'])
    status='OPTIMAL' if len(locked)==3 else 'FEASIBLE' if best is not None else phases[-1]['status'] if phases else 'UNKNOWN'
    return best,dict(status=status,phases=phases,proved_optima=locked,
        objective_order=['U','U_E','R'],solver_calls=len(phases),
        solver_wall_seconds=sum(p['wall_seconds'] for p in phases),
        solver_cpu_seconds=sum(p['process_cpu_seconds'] for p in phases),
        total_elapsed_seconds=time.perf_counter()-started,total_safety_ceiling_seconds=timeout,
        unsupported_gap_proved=locked.get('U',0)>0,minimum_rank_proved='R' in locked)

def construct(plan, catalog, preferences, *, timeout=TIMEOUT, checkpoint=None):
    dependency=dependency_receipt();frozen(catalog,plan)
    ids=[s['service_id'] for s in catalog['response']['services']]
    require(set(preferences)==set(plan['components']),'PREFERENCE_COVERAGE')
    require(all(type(v) is list and len(v)==len(set(v)) and all(g in ids for g in v) for v in preferences.values()),'PREFERENCE_DOMAINS')
    # Normalization requires a total domain-valid syntax map. It is not an authored
    # map, objective or witness and never supplies defaults for empty lists.
    spec=reviewed.normalize(plan,catalog,{k:ids[0] for k in preferences},original)
    spec.update(domain_is_unranked=False,semantic_layer='EXPLICIT_ELASTIC_LIST_SUPPORT',
                anchors_are_constraints=False,hard_constraints_softened=False)
    top1={k:v[0] for k,v in preferences.items()} if all(preferences.values()) else None
    before=reviewed.validation(original,plan,catalog,top1) if top1 is not None else None
    from ortools.sat.python import cp_model as cp
    if before and before['mechanically_valid']:
        mapping=deepcopy(top1)
        solve=dict(status='FIXED_POINT_PROVED',phases=[],proved_optima=dict(U=0,U_E=0,R=0),
            objective_order=['U','U_E','R'],solver_calls=0,solver_wall_seconds=0,solver_cpu_seconds=0,
            unsupported_gap_proved=False,minimum_rank_proved=True,proof='Valid top1 attains all nonnegative lower bounds zero.')
    else:mapping,solve=semantic_solve(spec,preferences,cp,timeout=timeout)
    checked=reviewed.validation(original,plan,catalog,mapping) if mapping is not None else None
    require(mapping is None or checked['mechanically_valid'],'SOLVER_WITNESS_FAILED_ORIGINAL_VALIDATOR')
    info=support(plan,preferences,mapping)
    # A durable semantic checkpoint survives an interrupted control solve.
    partial=dict(candidate_id=catalog['catalog_id'],catalog=catalog,preferences=deepcopy(preferences),
        specification=spec,constraint_identity=identity(spec),dependency=dependency,
        top1=dict(mapping=top1,validation=before,status='AVAILABLE' if top1 else 'UNAVAILABLE_NO_COMPLETE_TOP1'),
        mapping=mapping,solver=solve,validation=checked,
        control=dict(status='INTERRUPTED_OR_NOT_STARTED',mapping=None,validation=None,solver=None),support=info,
        hard_valid=bool(checked and checked['mechanically_valid']),model_supported=bool(checked and info['model_supported']),
        ownership_author='HOST_FROM_MODEL_PREFERENCES',independent_semantic_review='NOT_RUN',r2_authority=False,
        status='LEGAL_MODEL_SUPPORTED' if checked and info['model_supported'] else
               'LEGAL_WITH_UNSUPPORTED_ASSIGNMENTS' if checked else 'NO_HARD_VALID_WITNESS')
    partial['immutable_identity']=identity(partial)
    if checkpoint:checkpoint(partial)
    if top1 is None:
        control=dict(status='UNAVAILABLE_NO_COMPLETE_TOP1',mapping=None,validation=None,solver=None)
    else:
        cm,cs=reviewed.solve(spec,top1,before['mechanically_valid'],cp,timeout,SEED)
        cv=reviewed.validation(original,plan,catalog,cm) if cm is not None else None
        require(cm is None or cv['mechanically_valid'],'CONTROL_FAILED_ORIGINAL_VALIDATOR')
        control=dict(status=cs['status'],mapping=cm,solver=cs,validation=cv,
                     ownership_author='HOST_MIN_CHANGE',support=support(plan,preferences,cm),selector_eligible=False)
    result={k:v for k,v in partial.items() if k!='immutable_identity'}
    result['control']=control
    result['immutable_identity']=identity(result)
    return result

def immutable(candidate):
    require(candidate['immutable_identity']==identity({k:v for k,v in candidate.items() if k!='immutable_identity'}),'IMMUTABLE_CANDIDATE_CHANGED')
