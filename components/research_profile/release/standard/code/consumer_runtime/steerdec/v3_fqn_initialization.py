"""Outcome-blind FQN-contiguous initializer, equivalent to the archived PKG rule.

This module has no graph, scorer, provider or candidate-search input. It assigns
complete components in canonical ID order, quotient/remainder blocks, with extra
components in earlier services. Invalid construction is reported, never repaired.
"""
from .pilot_contracts import PilotConfig, PilotState, validate_pilot_candidate

VERSION='deterministic-fqn-contiguous-components-p0-v1'


def initialize(config, preparation_id):
    if type(config) is not PilotConfig or config.k!=6:
        raise ValueError('DETERMINISTIC_FQN_P0 requires the declared six-service config')
    parts=tuple(sorted(config.components,key=lambda c:c.component_id))
    if len(parts)<6:raise ValueError('Fewer than six assignable components')
    quotient,remainder=divmod(len(parts),len(config.service_ids))
    assignments={};offset=0;blocks=[]
    for index,service in enumerate(config.service_ids):
        block=parts[offset:offset+quotient+int(index<remainder)]
        offset+=len(block)
        for component in block:
            for entity in component.entity_ids:assignments[entity]=service
        blocks.append({'service':service,'component_ids':[c.component_id for c in block],
                       'component_count':len(block),'entity_count':sum(len(c.entity_ids) for c in block)})
    candidate=[{'entity_id':e,'service_id':s} for e,s in sorted(assignments.items())]
    validation=validate_pilot_candidate(candidate,config)
    if not validation.valid:raise ValueError('Invalid fixed FQN initializer: '+','.join(d.code for d in validation.diagnostics))
    sizes=[b['entity_count'] for b in blocks]
    if min(sizes)<1 or max(sizes)>len(config.entity_ids)//2:
        raise ValueError('Fixed FQN initializer violates declared entity occupancy 1..floor(N/2)')
    state=PilotState.from_candidate(preparation_id,assignments,config)
    return state,{'version':VERSION,'provenance':'DETERMINISTIC_FQN_P0',
        'rule':'sort complete components by canonical ID; quotient/remainder contiguous blocks; extra components in earlier services',
        'source':'same construction as archived FlowChat PKG p0_pkg; pure validated extraction',
        'scorer_or_provider_access':False,'initializers_considered':1,'blocks':blocks}
