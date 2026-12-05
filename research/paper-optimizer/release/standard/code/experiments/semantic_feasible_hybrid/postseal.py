"""Detached valid-only observations; no metric is available to model selection."""
from pathlib import Path
from copy import deepcopy
from time import perf_counter
from .contract import raw, decode, identity, require, sha
from .solver import immutable
from experiments.boundary_planner.ledger import exact, get, put

def evaluate_one(prepared, checked, root):
    """Unchanged weighted and four-metric functions, with exact count rebinding."""
    require(checked['mechanically_valid'],'INVALID_STATE_NEVER_SCORED')
    from steerdec.weighted_representation import WeightedGraph, measure_weighted
    from steerdec.postrun_evaluation import EvaluationView, evaluate
    from steerdec.pilot_contracts import PilotConfig, PilotState
    from steerdec.v3_turbomq import canonical_json
    from .profile import ROOT
    sources={n:sha((ROOT/n).read_bytes()) for n in ['steerdec/weighted_representation.py','steerdec/postrun_evaluation.py','steerdec/pilot_contracts.py']}
    config=PilotConfig.from_dict(checked['configuration']);state=checked['state']
    graph_data=deepcopy(prepared['snapshot']['input']['weighted_graph']);graph_data['configuration']=config.to_dict()
    data=prepared['metric_view']
    original=EvaluationView(data['preparation_id'],canonical_json(data['configuration']),
        None if data['calls'] is None else tuple(map(tuple,data['calls'])),canonical_json(data['binding']),canonical_json(data['coverage']['enriched']))
    require(original.identity==data['evaluation_view_id'],'ORIGINAL_METRIC_VIEW_IDENTITY')
    view=EvaluationView(data['preparation_id'],canonical_json(config.to_dict()),original.calls,
        canonical_json(dict(original_view_id=original.identity,original_binding=data['binding'],fixed_S=config.k,scope='HYB_POSTSEAL_ONLY')),original.coverage_json)
    context=identity(dict(graph=graph_data,view=view.identity,evaluators=sources))
    key=identity(dict(context=context,state=state));directory=Path(root)/'postseal-observations';directory.mkdir(exist_ok=True)
    target=directory/(key+'.json');reserved=directory/(key+'.reserved.json')
    if target.exists():return decode(target.read_bytes()),True
    if reserved.exists():
        value=dict(status='UNAVAILABLE_INTERRUPTED_CHARGED',observation_id=key,context_identity=context)
    else:
        exact(reserved,raw(dict(observation_id=key,context_identity=context,state=state,charge=1)))
        tick=perf_counter()
        try:
            graph=WeightedGraph(config,state['preparation_id'],tuple((e['a'],e['b'],e['weight']) for e in graph_data['edges']),canonical_json(graph_data))
            checked_state=PilotState.from_candidate(state['preparation_id'],state['assignments'],config)
            weighted=measure_weighted(graph,checked_state);metrics=evaluate(view,state)
            require(metrics['validity']=='valid','POSTSEAL_METRIC_VALIDITY')
            value=dict(status='AVAILABLE',observation_id=key,context_identity=context,state_id=state['state_id'],
                service_count=config.k,Q_exact=str(weighted['q']),metrics=metrics,graph_identity=graph.context_id,
                view_identity=view.identity,source_view_identity=original.identity,evaluator_sources=sources)
        except Exception as exc:
            value=dict(status='UNAVAILABLE_EVALUATOR_FAILURE',observation_id=key,context_identity=context,error=type(exc).__name__+': '+str(exc))
        value['seconds']=perf_counter()-tick
    exact(target,raw(value));return value,False

def assess(study, prepared, state, root):
    require(state['sealed'] and all(p['sealed'] for p in state['projects'].values()),'GLOBAL_SEAL_REQUIRED')
    require(state['preseal_identity']==identity({k:v for k,v in state.items() if k!='preseal_identity'}),'PRESEAL_CHANGED')
    from .runner import now
    from steerdec.pilot_contracts import PilotConfig
    from steerdec.pilot_proposals import state_dict
    from experiments.service_count.projects import initialize
    from . import reviewed
    from experiments.single_map_patch import contract as original_validator
    rows=[];proot=Path(root)/'planning'
    for name in study['project_order']:
        plan=study['projects'][name];p=state['projects'][name];counts=set()
        def observe(role,checked):
            if not checked or not checked.get('mechanically_valid'):
                rows.append(dict(project=name,role=role,observation=dict(status='NOT_SCORED_INVALID_OR_UNAVAILABLE')));return
            obs,alias=evaluate_one(prepared[name],checked,root)
            rows.append(dict(project=name,role=role,observation=obs,exact_same_context_alias=alias))
        for cid,record in p['records'].items():
            if not record.get('candidate'):continue
            candidate=get(proot,record['candidate']);immutable(candidate)
            counts.add(candidate['catalog']['service_count'])
            for role,mapping in [('SEMANTIC',candidate['mapping']),('TOP1',candidate['top1']['mapping']),('CONTROL',candidate['control']['mapping'])]:
                checked=reviewed.validation(original_validator,plan,candidate['catalog'],mapping) if mapping is not None else None
                observe(cid+'/'+role,checked)
        for count in sorted(counts|{6}):
            role='FQN_S'+str(count)
            try:
                cfg=deepcopy(plan['configuration']);cfg.update(service_ids=['service_'+str(i+1) for i in range(count)],num_services=count)
                config=PilotConfig.from_dict(cfg)
                baseline,_=initialize(config,plan['preparation_id'],plan['occupancy']['min'],plan['occupancy']['max'])
                baseline=state_dict(baseline)
                if count==6:require(baseline['assignments']==prepared[name]['snapshot']['input']['original']['parent']['assignments'],'ORIGINAL_FQN_S6_P0_MATCH')
                observe(role,dict(mechanically_valid=True,configuration=config.to_dict(),state=baseline))
            except Exception as exc:
                rows.append(dict(project=name,role=role,observation=dict(status='REFERENCE_UNAVAILABLE',error=type(exc).__name__+': '+str(exc))))
    return dict(sealed_identity=state['preseal_identity'],started_after_seal=True,completed_at=now(),rows=rows,
        policy='Unchanged Q/SM/ICP/IFN/NED; compare only same S. No count winner or aggregate quality score.',
        physical_observations=len(list((Path(root)/'postseal-observations').glob('*.reserved.json'))),r2_scans=0)
