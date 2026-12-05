"""Initial-state display evaluation only, callable only after global sealing."""
from copy import deepcopy
from collections import Counter
from fractions import Fraction
import math
from .contract import require, identity

def evaluate_initial(plan,prepared,validation,*,all_sealed):
    require(all_sealed is True and validation['status']=='VALID','SEALED_VALID_INITIAL_ONLY')
    from steerdec.pilot_contracts import PilotConfig,PilotState
    from steerdec.weighted_representation import WeightedGraph,measure_weighted
    from steerdec.postrun_evaluation import EvaluationView,evaluate
    from steerdec.v3_turbomq import canonical_json
    config=PilotConfig.from_dict(validation['configuration'])
    state=PilotState.from_candidate(plan['preparation_id'],validation['state']['assignments'],config)
    require(state.state_id==validation['state']['state_id'],'INITIAL_STATE_IDENTITY')
    manifest=deepcopy(prepared['snapshot']['input']['weighted_graph']);manifest['configuration']=config.to_dict()
    graph=WeightedGraph(config,plan['preparation_id'],tuple((r['a'],r['b'],r['weight']) for r in manifest['edges']),canonical_json(manifest))
    view=prepared['metric_view'];calls=view['calls'];calls=None if calls is None else tuple(tuple(x) for x in calls)
    frozen=EvaluationView(plan['preparation_id'],canonical_json(config.to_dict()),calls,
        canonical_json(dict(parent_view=view['evaluation_view_id'],source_binding=view['source_binding'],
            formula_profile=view['formula_profile'],derivation='configuration count/catalog only; original entity/call universe unchanged')),
        canonical_json(view['coverage']))
    q=measure_weighted(graph,state)['q'];metrics=evaluate(frozen,validation['state'])
    owners={a.entity_id:a.service_id for a in state.assignments};sizes=Counter(owners.values())
    incident={e for a,b,_ in graph.weighted_edges for e in (a,b)}
    interfaces=None if calls is None else {(owners[config.entity_ids[j]],j) for i,j in calls if owners[config.entity_ids[i]]!=owners[config.entity_ids[j]]}
    return dict(status='AVAILABLE',authority='display_only',state_id=state.state_id,Q=str(q),Q_per_service=str(q/config.k),
        metrics=metrics,IFN_numerator=None if interfaces is None else len(interfaces),
        NED_out_of_band_mass=sum(n for n in sizes.values() if not 5<=n<=20),service_sizes=dict(sizes),
        weighted_isolate_owners={e:owners[e] for e in config.entity_ids if e not in incident},
        source_calls='existing frozen directed call-site multiplicity; not inferred from weighted edges',
        evaluation_charge=1,selection_authority=False)

def distance(left,right):
    """Component-level pair disagreement and variation of information, label invariant."""
    require(set(left)==set(right),'DISTANCE_UNIVERSE');keys=sorted(left);n=len(keys)
    disagreement=sum((left[a]==left[b])!=(right[a]==right[b]) for i,a in enumerate(keys) for b in keys[i+1:])
    ca=Counter(left.values());cb=Counter(right.values());joint=Counter((left[k],right[k]) for k in keys)
    entropy=lambda c:-sum(v/n*math.log2(v/n) for v in c.values())
    mutual=sum(v/n*math.log2(v*n/(ca[a]*cb[b])) for (a,b),v in joint.items())
    return dict(pair_disagreements=disagreement,total_pairs=n*(n-1)//2,
        pair_disagreement_rate=disagreement/(n*(n-1)/2) if n>1 else 0,
        variation_information_bits=max(0.,entropy(ca)+entropy(cb)-2*mutual),identical=disagreement==0,
        interpretation='descriptive ordering sensitivity; never a selector')

def worksheet(validation):
    claims=validation.get('response',{}).get('pivotal_claims',[])
    return dict(status='PENDING_HUMAN',mechanical_validity=validation.get('status'),
        claims=[dict(**c,citation_existence='checked' if validation.get('status')=='VALID' else 'not_validated',
            factual_support=None,target_purpose_relevance=None,boundary_necessity=None) for c in claims],
        review_fields={k:None for k in ('scope_and_omissions','tools_and_variants','unsupported_data_ownership',
            'layer_fragmentation','atomic_component_issues','uncertain_placements','requirements_needed','responsibility_coherence')},
        rule='Native and host validity do not certify architecture semantics; no model judge.')
