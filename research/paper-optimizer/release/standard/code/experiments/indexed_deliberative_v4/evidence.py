"""Index the unchanged cached V3 evidence; derive facts without owner inference."""
from .contract import raw,identity,index,require
from experiments.joint_plan_v3.evidence import verify

def render(plan,derived=None):
    v=verify(plan);view=v['view'];ix=index(plan);positions={k:i for i,k in enumerate(ix['keys'])}
    lines=['AUTHENTICATED V3 EVIDENCE with zero-based stable hash-order component indices.',
        'Owner vector position i is card index i. Shared use does not change single ownership. Static weights are not runtime frequencies.',
        'Card columns: index, authoritative key, entity mass, simple names, exact operations [name,multiplicity], accessor properties {suffix:{prefix:multiplicity}}, lifecycle.',
        'Accessor names reconstruct by prefix+suffix. Every occurrence/overload retains source/member locators in the packaged audit; names do not prove ownership.',
        'Bounds '+raw(dict(occupancy=view['occupancy'],service_count=[3,9],original_constraints=view['constraints'])).decode().strip(),
        'Evidence '+v['identity']+' index '+ix['identity']+' audit '+view['audit_identity'],'CARDS']
    for i,c in enumerate(view['cards']):lines.append(raw([i,c['key'],c['mass'],c['simple_names'],c['operations'],c['properties'],c['lifecycle']]).decode().strip())
    lines.append('ALL FROZEN EDGES ONCE: [card_a,card_b,exact_weight'+(',classification] (unresolved means no trustworthy owner)' if derived is not None else ']'))
    classes=derived['edge_classes'] if derived is not None else None
    for j,(a,b,w) in enumerate(view['edges']):lines.append(raw([positions[a],positions[b],w]+([classes[j]] if classes is not None else [])).decode().strip())
    lines.append('OPTIONAL DETAILS: [card_index,category,exact_text]; full provenance in package')
    for key,items in view['optional_details'].items():
        for item in items:lines.append(raw([positions[key],item['category'],item['text']]).decode().strip())
    lines.append('Optional selected/omitted counts '+raw(view['optional_totals']).decode().strip())
    return '\n'.join(lines)+'\n'

def derived(plan,validation):
    ix=index(plan);value=validation.get('joint_response');mapping=validation.get('derived_assignment',{})
    groups=[]
    if type(value) is dict and type(value.get('services')) is list:
        for slot,s in enumerate(value['services']):
            sid=s.get('service_id') if type(s) is dict else None
            indices=[i for i,k in enumerate(ix['keys']) if k in mapping and mapping[k]==sid]
            groups.append(dict(slot=slot,service_id=sid,member_indices=indices,entity_mass=sum(len(plan['components'][ix['keys'][i]]['entity_ids']) for i in indices)))
    classes=['unresolved' if a not in mapping or b not in mapping else 'internal' if mapping[a]==mapping[b] else 'crossing' for a,b,w in verify(plan)['view']['edges']]
    return dict(index_identity=ix['identity'],validation_identity=identity(validation),groups=groups,edge_classes=classes,
        unresolved_indices=[i for i,k in enumerate(ix['keys']) if k not in mapping],owner_filling=False)
