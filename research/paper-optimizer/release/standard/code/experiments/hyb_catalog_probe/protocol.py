"""Challenge-only contract and deterministic feedback. No target architecture."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
from experiments.semantic_feasible_hybrid import contract as c, reviewed, solver
from experiments.single_map_patch import contract as original
from experiments.catalog_bound_keyed_v5.contract import obj, _check

CHALLENGE = 'CATALOG_CHALLENGE'
DIAGNOSTIC_LIMIT = 960

def validate_frozen(record, plan, prepared):
    c.require(record['record_kind']=='FROZEN_DIAGNOSTIC_BASELINE', 'FROZEN_RECORD_KIND')
    c.require(record['project']==plan['project'], 'FROZEN_PROJECT')
    source=record['source_records']
    expected=dict(prepared_sha256=c.sha(prepared),preparation_id=plan['preparation_id'],
        plan_identity=c.identity(plan),evidence_identity=plan['joint_evidence']['identity'],
        alias_map=c.index(plan),registry=plan['components'],
        original_configuration=plan['configuration'],occupancy=plan['occupancy'])
    c.require(source==expected and source['prepared_sha256']==plan['prepared_sha256'], 'FROZEN_INPUT_BINDING')
    data=c.decode(prepared)
    c.require(data['source_identity']==plan['source_identity'], 'FROZEN_SOURCE')
    guard=data['snapshot']['input']['original']['contract']
    c.require(guard['guard_policy']=='absolute_state_entity_occupancy_only' and guard['guard_min_lexical_s'] is None, 'FROZEN_GUARD')
    c.require((guard['guard_min_service_size'],guard['guard_max_service_size'])==(plan['occupancy']['min'],plan['occupancy']['max']), 'FROZEN_CAPACITIES')
    c.require(data['snapshot']['input']['original']['context']['configuration']==plan['configuration'], 'FROZEN_ENTITIES')
    cat=record['catalog'];candidate=record['candidate'];c.frozen(cat,plan);solver.immutable(candidate)
    c.require(candidate['candidate_id']=='c01' and candidate['catalog']==cat and candidate['immutable_identity']==record['original_candidate_identity'], 'FROZEN_C01_IDENTITY')
    replies=record['raw_responses'];c.require([r['stage'] for r in replies]==[c.CATALOG,c.PREFERENCES], 'FROZEN_REPLY_ROSTER')
    cv=c.validate(replies[0]['raw_completion'],plan,c.CATALOG)
    pv=c.validate(replies[1]['raw_completion'],plan,c.PREFERENCES,cat)
    c.require(cv['status']=='VALID' and cv['catalogs']==[cat] and c.decode(c.raw(pv))==record['preferences'], 'FROZEN_RAW_CONTRACT')
    c.require(candidate['preferences']==pv['preferences'], 'FROZEN_PREFERENCES')
    for reply in replies:c.require(reply['binding']['plan_identity']==c.identity(plan), 'FROZEN_REPLY_PLAN')
    receipt=reviewed.validation(original,plan,cat,candidate['mapping'])
    c.require(receipt['mechanically_valid'] and receipt==candidate['validation'], 'FROZEN_ORIGINAL_VALIDATOR')
    c.require(c.support(plan,candidate['preferences'],candidate['mapping'])==candidate['support'], 'FROZEN_SUPPORT_ARITHMETIC')
    return dict(project=plan['project'],status='PASS',original_candidate_identity=candidate['immutable_identity'],
        original_validator_receipt_identity=c.identity(receipt),prepared_sha256=c.sha(prepared),
        real_project_solves=0,real_project_scores=0)

def feedback(plan, record):
    cat=record['catalog'];prefs=record['preferences']['response']['owners'];ix=c.index(plan)['aliases']
    cards={v['key']:v for v in plan['joint_evidence']['view']['cards']}
    ids=[s['service_id'] for s in cat['response']['services']]
    masses={a:len(plan['components'][k]['entity_ids']) for a,k in ix.items()}
    empty=[dict(alias=a,mass=masses[a],simple_names=cards[k]['simple_names'],
        operations=cards[k]['operations'],properties=cards[k]['properties'],lifecycle=cards[k]['lifecycle'])
        for a,k in ix.items() if not prefs[a]]
    minimal=[]
    for size in range(1,len(ids)+1):
        for group in combinations(ids,size):
            chosen=set(group)
            if any(set(v['service_subset'])<=chosen for v in minimal):continue
            aliases=[a for a,v in prefs.items() if v and set(v)<=chosen]
            mass=sum(masses[a] for a in aliases);capacity=sum(plan['occupancy']['max'] for _ in group)
            if mass>capacity:minimal.append(dict(service_subset=list(group),restricted_aliases=aliases,
                component_count=len(aliases),entity_mass=mass,maximum_capacity=capacity,excess_mass=mass-capacity))
    candidate=record['candidate'];top=candidate['top1']
    return dict(old_catalog=dict(**cat['response'],count_rationale=cat['authored_catalog']['count_rationale'],
        limitations=cat['authored_catalog']['limitations']),exact_keyed_ordinal_preferences=prefs,
        empty_list_components=empty,empty_list_count=len(empty),empty_list_mass=sum(v['mass'] for v in empty),
        first_choice_component_counts=dict(Counter(v[0] for v in prefs.values() if v)),
        first_choice_entity_mass={g:sum(masses[a] for a,v in prefs.items() if v and v[0]==g) for g in ids},
        first_choice_destination_count=len({v[0] for v in prefs.values() if v}),
        full_domain_list_count=sum(len(v)==len(ids) for v in prefs.values()),
        list_length_counts=dict(Counter(map(len,prefs.values()))),candidate_counts=[cat['service_count']],
        inclusion_minimal_capacity_obstructions=minimal,subsets_considered=(1<<len(ids))-1,
        obstruction_scope='Sufficient mass bounds only. Empty lists excluded and separately reported. Not a complete generalized Hall theorem for indivisible/separation constraints; absence does not prove feasibility.',
        original_hard_bounds=dict(occupancy=plan['occupancy'],service_count=[3,9],typed_constraints=plan['configuration']['constraints']),
        original_validation=dict(mechanically_valid=candidate['validation']['mechanically_valid'],
            receipt_identity=c.identity(candidate['validation']),top1_available=top['mapping'] is not None,
            top1_legal=bool(top['validation'] and top['validation']['mechanically_valid'])),
        c01_proof=dict(U=candidate['support']['U'],U_E=candidate['support']['U_E'],
            status=candidate['solver']['status'],proved_optima={k:v for k,v in candidate['solver']['proved_optima'].items() if k in ('U','U_E')}),
        interpretation='Model-list support and hard validity are not independent architectural quality.')

def schema(plan,stage,catalog=None,eligible=()):
    if stage!=CHALLENGE:return c.schema(plan,stage,catalog,eligible)
    value=deepcopy(c.schema(plan,c.CATALOG));value['properties']['catalogs'].update(minItems=0,maxItems=1)
    value['properties']['diagnostic_response']=dict(type='string',minLength=1,maxLength=DIAGNOSTIC_LIMIT)
    value['required'].append('diagnostic_response');return value

def validate(body,plan,stage,catalog=None,eligible=()):
    if stage!=CHALLENGE:return c.validate(body,plan,stage,catalog,eligible)
    try:
        c.require(type(body) is str and len(body.encode())<=131072,'RESPONSE_BYTE_LIMIT')
        value=c.decode(body);_check(value,schema(plan,stage))
        if not value['catalogs']:
            return dict(status='VALID',response=value,catalogs=[],outcome='EXPLICIT_ABSTENTION')
        checked=c.validate(c.raw(dict(catalogs=value['catalogs'])).decode(),plan,c.CATALOG)
        c.require(checked['status']=='VALID',checked.get('error','CATALOG_CONTRACT'))
        cat=c.bind_catalog(value['catalogs'][0],plan,2,c.sha(body.encode()))
        return dict(status='VALID',response=value,catalogs=[cat],outcome='ONE_CATALOG_SUPPLIED')
    except (ValueError,TypeError,KeyError) as exc:
        return dict(status='INVALID_CONTRACT',error=str(exc),correction_eligible=True)

def service_translation(old,new):
    """Exact substantive service fields modulo local IDs/order, never fuzzy interpretation."""
    def key(s):return c.identity({k:v for k,v in s.items() if k!='service_id'})
    before={key(s):s['service_id'] for s in old['response']['services']}
    after={key(s):s['service_id'] for s in new['response']['services']}
    if len(before)!=old['service_count'] or len(after)!=new['service_count'] or before.keys()!=after.keys():return None
    return {after[k]:before[k] for k in before}

def repeated(record,cat,prefs):
    translation=service_translation(record['catalog'],cat)
    return translation if translation and {k:[translation[g] for g in v] for k,v in prefs.items()}==record['candidate']['preferences'] else None
