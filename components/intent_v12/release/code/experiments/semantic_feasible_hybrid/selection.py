"""Immutable pool; ordinal totals and controls never reach the selector."""
from .contract import identity, require, index
from .solver import immutable

def pool(plan, candidates, seed=2718):
    for c in candidates:immutable(c)
    legal=[c for c in candidates if c['hard_valid']]
    supported=[c for c in legal if c['model_supported']]
    eligible=[c['candidate_id'] for c in supported or legal]
    order=sorted(legal,key=lambda c:identity(dict(project=plan['project'],seed=seed,id=c['candidate_id'])))
    aliases=index(plan)['aliases'];views=[]
    for c in order:
        groups=[]
        for service in c['catalog']['response']['services']:
            members=[a for a,k in aliases.items() if c['mapping'][k]==service['service_id']]
            groups.append(dict(**service,members=members,entity_mass=sum(len(plan['components'][aliases[a]]['entity_ids']) for a in members)))
        views.append(dict(candidate_id=c['candidate_id'],service_count=c['catalog']['service_count'],
            services=groups,hard_valid=True,model_supported=c['model_supported'],
            unsupported_columns=['component_alias','destination','listed_owners'],
            unsupported_assignments=[[r['alias'],r['destination'],r['listed_owners']] for r in c['support']['unsupported']],
            limitations=c['catalog']['authored_catalog']['limitations'],
            eligibility=c['candidate_id'] in eligible,
            independent_semantic_review='NOT_RUN'))
    return dict(eligible=eligible,views=views,display_order=[c['candidate_id'] for c in order],
        proposal_order=[c['candidate_id'] for c in candidates],
        candidate_identities={c['candidate_id']:c['immutable_identity'] for c in candidates})

def select(candidates, selection_pool, validation=None, *, failure=None):
    for c in candidates:immutable(c)
    require(selection_pool['candidate_identities']=={c['candidate_id']:c['immutable_identity'] for c in candidates},'SELECTOR_POOL_CHANGED')
    eligible=selection_pool['eligible'];choice=None;by_model=False;complete=False
    if len(eligible)==1 and validation is None and failure is None:
        choice=eligible[0];status='SINGLE_ELIGIBLE_CANDIDATE';author='HOST_DETERMINISTIC_SINGLE_CANDIDATE'
    elif validation and validation['status']=='VALID':
        value=validation['response'];complete=True
        require(value['candidate_id'] in eligible+['ABSTAIN'],'SELECTOR_ENUM')
        if value['candidate_id']!='ABSTAIN':
            choice=value['candidate_id'];status='MODEL_SELECTED';author='MODEL_IMMUTABLE_CHOICE';by_model=True
    if choice is None:
        choice=eligible[0] if eligible else None
        status='UNRESOLVED' if eligible else 'NO_HARD_VALID_CANDIDATE'
        author='HOST_PREDECLARED_RETENTION' if eligible else 'NONE'
    candidate=next((c for c in candidates if c['candidate_id']==choice),None)
    return dict(selection_status=status,selection_author=author,candidate_id=choice,
        candidate_identity=candidate['immutable_identity'] if candidate else None,
        selected_count=candidate['catalog']['service_count'] if candidate else None,
        hard_valid=bool(candidate and candidate['hard_valid']),model_supported=bool(candidate and candidate['model_supported']),
        selected_by_model=by_model,selector_complete=complete,independent_semantic_review='NOT_RUN',
        supported_success=bool(candidate and candidate['model_supported'] and status!='UNRESOLVED'),
        selected_status=candidate['status'] if candidate else 'UNDELIVERED',
        selector_validation=validation,selector_failure=failure,r2_authority=False)
