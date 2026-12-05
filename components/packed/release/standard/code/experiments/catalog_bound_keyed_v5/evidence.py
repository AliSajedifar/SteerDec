"""Lossless mandatory evidence and capacity-aware prepared optional details."""
from collections import Counter
from .contract import raw,index,identity
from experiments.joint_plan_v3.evidence import verify
def derived(plan,catalog,validation):
    ix=index(plan);mapping=validation.get('derived_assignment',{});reverse={k:a for a,k in ix['aliases'].items()}
    groups=[]
    for s in catalog['response']['services']:
        members=[a for a,k in ix['aliases'].items() if mapping.get(k)==s['service_id']]
        groups.append(dict(service_id=s['service_id'],members=members,component_count=len(members),
            entity_mass=sum(len(plan['components'][ix['aliases'][a]]['entity_ids']) for a in members)))
    edges=[[reverse[a],reverse[b],w,'unresolved' if a not in mapping or b not in mapping else 'internal' if mapping[a]==mapping[b] else 'crossing']
        for a,b,w in verify(plan)['view']['edges']]
    return dict(groups=groups,edges=edges,edge_columns=['alias_a','alias_b','exact_weight','classification'],
        hard_valid=validation['mechanically_valid'],errors=validation.get('errors',[]),
        unresolved_aliases=[a for a,k in ix['aliases'].items() if k not in mapping],owner_filling=False)
def optional_items(plan):
    """Existing source/category order within each component; round robin between components."""
    view=verify(plan)['view'];rows=[(c['key'],view['optional_details'].get(c['key'],[])) for c in view['cards']]
    return [dict(id=k+':'+str(i),component=k,source_index=i,**items[i])
        for i in range(max((len(items) for k,items in rows),default=0)) for k,items in rows if i<len(items)]

def coverage(plan,selected):
    view=verify(plan)['view'];items=optional_items(plan);chosen=set(selected)
    from .contract import require
    require(len(chosen)==len(selected) and chosen<={r['id'] for r in items},'OPTIONAL_SELECTION_IDENTITY')
    yes=[r for r in items if r['id'] in chosen];no=[r for r in items if r['id'] not in chosen]
    return dict(rule='All prepared optional facts if full native request fits; otherwise whole-fact round robin by component in existing category/source order.',
        prepared_view_totals=view['optional_totals'],available_prepared_details=len(items),actually_rendered=len(yes),omitted=len(no),
        selected_ids=[r['id'] for r in yes],omitted_ids=[r['id'] for r in no],
        rendered_by_category=dict(Counter(r['category'] for r in yes)),omitted_by_category=dict(Counter(r['category'] for r in no)),
        selected_provenance=yes,omitted_provenance=no,mandatory_cards=len(view['cards']),frozen_edges=len(view['edges']),mandatory_omissions=0)

def render(plan,*,include_edges=True,selected=()):
    ev=verify(plan);view=ev['view'];reverse={k:a for a,k in index(plan)['aliases'].items()};selection=coverage(plan,selected)
    lines=['AUTHENTICATED STATIC COMPONENT EVIDENCE. Alias lookup to original keys/entities is reversible and packaged.',
        'Card columns: semantic alias, entity mass, all simple names, exact operations [name,multiplicity], accessor properties, lifecycle.',
        'Accessor names reconstruct as prefix+suffix. Full source/member locators remain in the packaged audit.',
        'Hash/card order has no architectural meaning. Weights are static, not runtime frequencies.',
        'Bounds '+raw(dict(occupancy=view['occupancy'],service_count=[3,9],original_constraints=view['constraints'])).decode().strip(),'CARDS']
    for c in view['cards']:lines.append(raw([reverse[c['key']],c['mass'],c['simple_names'],c['operations'],c['properties'],c['lifecycle']]).decode().strip())
    if include_edges:
        lines.append('ALL FROZEN EDGES ONCE: [semantic_alias_a,semantic_alias_b,exact_weight]')
        for a,b,w in view['edges']:lines.append(raw([reverse[a],reverse[b],w]).decode().strip())
    else:lines.append('Every frozen edge appears once in the classified current_plan.edges below.')
    lines.append('PREPARED DETAILS [alias, category, exact text]')
    for r in selection['selected_provenance']:lines.append(raw([reverse[r['component']],r['category'],r['text']]).decode().strip())
    lines.append('ACTUAL STAGE COVERAGE '+raw({k:selection[k] for k in ('available_prepared_details','actually_rendered','omitted','rendered_by_category','omitted_by_category','mandatory_cards','frozen_edges','mandatory_omissions')}).decode().strip())
    return '\n'.join(lines)
