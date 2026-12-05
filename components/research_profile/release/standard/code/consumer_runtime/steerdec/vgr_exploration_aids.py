"""Bounded optional relation observations; no operations, destinations or scores."""
from .v3_turbomq import fingerprint
from .weighted_representation import require

PROFILE = 'veriarch-coverage-directed-evidence-v2'
RULE = 'one-anchor-per-owner:least-distinct-focus-tables,most-crossing-weight,canonical-id-v2'
NOTICE = ('Optional unscored structural observations, not proposals or predicted gains. '
          'You may choose any currently legal focus, including familiar members, one-member changes, '
          'new combinations of familiar members, isolated components and components outside these aids. '
          'Overlap and the unchanged Graph reference remain allowed; no novelty or agreement is required.')


def build(public, known):
    """Use only mandatory parent graph/ownership and validated coverage participation."""
    ids=public['canonical_ids']; components={c:(members,owner) for c,members,owner in public['components']}
    observed=known['component_participation']; rows={r[0]:r for r in observed['rows']}
    require(set(rows)==set(components), 'aid_participation_universe')
    entity_component={}
    for c,(members,owner) in components.items():
        for e in members:
            require(e not in entity_component, 'aid_atomic_membership')
            entity_component[e]=c
    pairs={};edge_sources={};seen={};crossing={c:0 for c in components}
    for index,(a,b,weight) in enumerate(public['weighted_edges']):
        key=tuple(sorted((a,b)))
        require(a!=b and type(weight) is int and weight>0 and
                (key not in seen or seen[key]==weight), 'aid_observed_edge')
        if key in seen:continue
        seen[key]=weight
        x,y=entity_component[a],entity_component[b]
        if x==y or components[x][1]==components[y][1]:continue
        pair=tuple(sorted((x,y),key=lambda c:ids[c]))
        pairs[pair]=pairs.get(pair,0)+weight
        edge_sources.setdefault(pair,[]).append(index)
        crossing[x]+=weight;crossing[y]+=weight
    neighbors={c:{} for c in components}
    for (x,y),weight in pairs.items():neighbors[x][y]=weight;neighbors[y][x]=weight
    selected={}
    for service in sorted(public['services']):
        eligible=[c for c,(_,owner) in components.items() if owner==service and crossing[c]>0]
        if not eligible:continue
        anchor=min(eligible,key=lambda c:(rows[c][1],-crossing[c],ids[c]))
        neighbor=min(neighbors[anchor],key=lambda c:(-neighbors[anchor][c],ids[c]))
        pair=tuple(sorted((anchor,neighbor),key=lambda c:ids[c]))
        selected.setdefault(pair,[]).append(dict(service_id=service,anchor_component_id=ids[anchor]))
    relations=[];provenance={}
    for pair,services in sorted(selected.items(),key=lambda item:tuple(ids[c] for c in item[0])):
        ref='R'+str(len(relations)+1)
        endpoints=[]
        for c in pair:
            owner=components[c][1]
            endpoints.append(dict(component_id=ids[c],component_index=c,label=str(c)+':'+ids[c].rsplit('.',1)[-1],
                owner_service=owner,member_count=len(components[c][0]),
                observed_crossing_weight=crossing[c],distinct_complete_focus_tables=rows[c][1],
                distinct_operation_participation=dict(zip(observed['columns'][2:],rows[c][2:])),
                parent_service_operands_reference=dict(table='parent.service_operands',service_id=owner)))
        relations.append(dict(ref=ref,endpoints=endpoints,observed_relation_weight=pairs[pair],selected_for_services=services))
        provenance[ref]=dict(parent_edge_indices=edge_sources[pair],component_indices=list(pair))
    brief=dict(status='AVAILABLE' if relations else 'EMPTY_NO_OBSERVED_CROSSING_EDGE',display_rule=RULE,
               context_id=known['evaluation_context_id'],coverage_completeness=known['completeness'],
               count_meaning='Counts concern available complete tables; zero is not never explored when membership is partial.',
               relations=relations,instruction=NOTICE)
    audit=dict(brief_sha256=fingerprint(brief),parent_graph_sha256=fingerprint(public['weighted_edges']),
               complete_table_hashes=known['complete_table_hashes'],participation_sha256=fingerprint(observed),
               relation_sources=provenance,efficacy='UNMEASURED',scorer_calls=0)
    return brief,audit
