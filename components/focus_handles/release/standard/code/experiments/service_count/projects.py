"""Outcome-blind P0 and honest configuration rebinding; no candidate scorer."""
from copy import deepcopy
from steerdec.pilot_contracts import PilotConfig, PilotState, validate_pilot_candidate
from steerdec.pilot_proposals import state_dict
from steerdec.v3_contract import context_from_record, V3Contract, _SPEC_FIELDS
from steerdec.v3_journal import implementation_record
from steerdec.v3_turbomq import fingerprint, canonical_json
from steerdec.weighted_episode_protocol import load_input
from steerdec.weighted_representation import require
from steerdec.postrun_evaluation import EvaluationView
from experiments.focus_k.projects import PreparedProject
from . import RECIPE

def initialize(config, preparation_id, minimum, maximum):
    """Numeric service order; same canonical component order as the reference."""
    require(type(config) is PilotConfig, 'DECLARED_CONFIG_REQUIRED')
    services=tuple('service_'+str(i) for i in range(1,config.k+1))
    require(set(services)==set(config.service_ids), 'CANONICAL_SERVICE_CATALOG_REQUIRED')
    parts=tuple(sorted(config.components,key=lambda c:c.component_id))
    require(len(parts)>=config.k, 'FIXED_RECIPE_INSUFFICIENT_COMPONENTS')
    quotient,remainder=divmod(len(parts),config.k)
    owners={};blocks=[];offset=0
    for index,service in enumerate(services):
        block=parts[offset:offset+quotient+int(index<remainder)];offset+=len(block)
        for c in block:
            for entity in c.entity_ids:owners[entity]=service
        size=sum(len(c.entity_ids) for c in block)
        blocks.append(dict(service=service,component_ids=[c.component_id for c in block],component_count=len(block),entity_count=size))
    validation=validate_pilot_candidate([dict(entity_id=e,service_id=s) for e,s in sorted(owners.items())],config)
    require(validation.valid, 'INVALID_FIXED_RECIPE:'+','.join(d.code for d in validation.diagnostics))
    require(all(minimum<=b['entity_count']<=maximum for b in blocks),'FIXED_RECIPE_OCCUPANCY_FAILURE; no repair or infeasibility claim')
    return PilotState.from_candidate(preparation_id,owners,config),dict(version=RECIPE,
        rule='canonical component ID order; contiguous quotient/remainder; extras in earlier numeric services',
        initializers_considered=1,scorer_or_provider_access=False,blocks=blocks)

def rebind(prepared, service_count):
    require(type(service_count) is int and service_count>=2,'INVALID_SERVICE_COUNT')
    source=PreparedProject.from_dict(prepared).value;d=deepcopy(source)
    snap=d['snapshot'];orig=snap['input']['original'];old=deepcopy(orig['context'])
    config_data=deepcopy(old['configuration'])
    config_data.update(service_ids=['service_'+str(i) for i in range(1,service_count+1)],num_services=service_count)
    config=PilotConfig.from_dict(config_data)
    p0,provenance=initialize(config,old['preparation_id'],orig['contract']['guard_min_service_size'],orig['contract']['guard_max_service_size'])
    ctx=deepcopy(old);ctx['configuration']=config.to_dict()
    # context_id is explicitly archived vector provenance in this frozen format.
    # evidence_sha256 authenticates the new replayable configuration and pairs.
    ctx['evidence_sha256']=fingerprint({k:v for k,v in ctx.items() if k!='evidence_sha256'})
    base=V3Contract(context_from_record(ctx),**{k:orig['contract'][k] for k in _SPEC_FIELDS})
    orig.update(context=ctx,contract=base.to_dict(),source_implementation=implementation_record(base),
        parent=state_dict(p0),seen_state_ids=[p0.state_id],edits_used=0)
    source_binding=dict(recipe=RECIPE,source_prepared_identity=fingerprint(source),service_count=service_count,
        original_configuration=old['configuration'],configuration=config.to_dict(),assignment_identity=fingerprint(state_dict(p0)['assignments']))
    orig['source_provenance']={**orig.get('source_provenance',{}),'service_count_rebinding':source_binding}
    graph=snap['input']['weighted_graph'];graph.update(configuration=config.to_dict(),old_evidence_sha256=ctx['evidence_sha256'])
    c,p0=load_input(snap['input'])
    snap['own_records']=[];snap['assignments']={p0.state_id:state_dict(p0)}
    snap['start'].update(inherited_movements=0,inherited_recorded_attempts=0,inherited_confirmed_state_ids=[p0.state_id],
        parent_state_id=p0.state_id,parent_Q=str(c.progress_order(p0)),remaining_movement_allowance=c.edit_budget,
        original_arm_binding=dict(P0_state_id=p0.state_id,contract_hash=c.contract_hash,input_hash=fingerprint(snap['input']),
            preparation_id=p0.preparation_id,weighted_context_id=c.graph.context_id))
    d['original_P0_id']=p0.state_id
    data=d['metric_view'];data['configuration']=config.to_dict()
    data['binding']={**data['binding'],'service_count_rebinding':source_binding,'original_view_id':source['metric_view']['evaluation_view_id']}
    view=EvaluationView(data['preparation_id'],canonical_json(data['configuration']),
        None if data['calls'] is None else tuple(map(tuple,data['calls'])),canonical_json(data['binding']),canonical_json(data['coverage']['enriched']))
    data.update(evaluation_view_id=view.identity,initializer=RECIPE,initialization_binding=orig['source_provenance'])
    d['source_identity']={**source_binding,'upstream':source['source_identity'],'P0_provenance':provenance,
        'context_id_policy':'Retained original vector provenance; configuration-bound evidence/contract/graph/view/state identities recomputed by constructors.'}
    return PreparedProject.from_dict(d)
