"""Bind roster claims as non-objective metadata through the unchanged CF adapter."""
from copy import deepcopy
from experiments.semantic_feasible_hybrid import contract as c
from .mapping import catalog_adapter as inherited_adapter,preferences
from .composition_requests import frozen_roster

def catalog_adapter(plan,composition,case,roster):
    frozen_roster(roster,case)
    names={s['name']:s['responsibility'] for s in roster['response']['services']}
    c.require(set(composition['concern_homes'].values())<=set(names),'ROSTER_ENUM_BINDING')
    author=c.identity(dict(roster=roster['identity'],composition=composition,case=c.identity(case)))
    cat,adapter=inherited_adapter(plan,composition,case['registry'],1,author)
    authored=deepcopy(cat['authored_catalog'])
    for service in authored['services']:
        service['model_roster_responsibility']=names[service['name']]
        service['roster_claim_status']='MODEL_CLAIM_NOT_PROOF'
    cat=c.bind_catalog(authored,plan,1,author)
    adapter.update(services=cat['response']['services'],roster_identity=roster['identity'],
        unused_proposals=[s for s in roster['response']['services'] if s['name'] not in adapter['label_to_constructor']])
    adapter['identity']=c.identity({k:v for k,v in adapter.items() if k!='identity'})
    return cat,adapter
