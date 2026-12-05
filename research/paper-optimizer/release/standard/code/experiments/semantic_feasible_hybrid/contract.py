"""Strict advisory contracts. IDs allocate syntax, never responsibilities."""
from copy import deepcopy
from collections import Counter
from .reviewed import raw, decode, sha, identity, require
from experiments.catalog_bound_keyed_v5.contract import index, obj, _check

CATALOG = 'CATALOG_HYPOTHESES'
PREFERENCES = 'OWNER_PREFERENCES'
SELECT = 'SELECT_CANDIDATE'
TEXT_LIMITS = dict(name=64, responsibility=240, boundary_rationale=200,
                   count_rationale=480, limitations=640, reason=960, concerns=960)

def text(field):
    return dict(type='string', minLength=1, maxLength=TEXT_LIMITS[field])

def array(item, low, high):
    return dict(type='array', items=item, minItems=low, maxItems=high)

def schema(plan, stage, catalog=None, eligible=()):
    aliases = list(index(plan)['aliases'])
    if stage == CATALOG:
        service = obj(dict(name=text('name'), responsibility=text('responsibility'),
            anchors=array(dict(type='string', enum=aliases), 1, 2),
            boundary_kind=dict(type='string', enum=['BUSINESS_CAPABILITY', 'OPERATIONAL_CAPABILITY']),
            boundary_rationale=text('boundary_rationale')))
        cat = obj(dict(services=array(service, 3, 9), count_rationale=text('count_rationale'),
                       limitations=text('limitations')))
        return obj(dict(catalogs=array(cat, 1, 3)))
    if stage == PREFERENCES:
        frozen(catalog, plan)
        ids = [s['service_id'] for s in catalog['response']['services']]
        # Native exact enums/required keys; duplicate list entries are a host check.
        return obj(dict(owners=obj({a:array(dict(type='string', enum=ids), 0, len(ids)) for a in aliases})))
    require(stage == SELECT and eligible, 'SELECT_ELIGIBLE_REQUIRED')
    return obj(dict(candidate_id=dict(type='string', enum=list(eligible)+['ABSTAIN']),
                    reason=text('reason'), concerns=text('concerns')))

def bind_catalog(value, plan, ordinal, author):
    response = dict(services=[dict(service_id=f's{i+1:02d}', **deepcopy(s))
                             for i, s in enumerate(value['services'])])
    result = dict(status='VALID_CATALOG', catalog_id=f'c{ordinal:02d}',
        response=response, catalog_identity=identity(response), service_count=len(response['services']),
        authored_catalog=deepcopy(value), alias_identity=index(plan)['identity'],
        plan_identity=identity(plan), author_identity=author, anchors_are_constraints=False)
    result['binding_identity'] = identity(result)
    return result

def frozen(catalog, plan):
    require(catalog == bind_catalog(catalog['authored_catalog'], plan,
        int(catalog['catalog_id'][1:]), catalog['author_identity']), 'CATALOG_BINDING_CHANGED')

def validate(body, plan, stage, catalog=None, eligible=()):
    try:
        require(type(body) is str and len(body.encode()) <= 131072, 'RESPONSE_BYTE_LIMIT')
        value = decode(body)
        _check(value, schema(plan, stage, catalog, eligible))
        if stage == CATALOG:
            for c in value['catalogs']:
                for s in c['services']:
                    require(len(set(s['anchors'])) == len(s['anchors']), 'DUPLICATE_ANCHOR')
                    require(s['name'] not in index(plan)['aliases'], 'ALIAS_AS_SERVICE_NAME')
            catalogs = [bind_catalog(v, plan, i+1, sha(body.encode())) for i,v in enumerate(value['catalogs'])]
            seen = {}
            for c in catalogs:
                content = identity(c['authored_catalog'])
                c_alias = seen.get(content)
                # Receipt outside immutable catalog binding; never erase the proposal.
                seen.setdefault(content, c['catalog_id'])
            return dict(status='VALID', response=value, catalogs=catalogs)
        if stage == PREFERENCES:
            for a, owners in value['owners'].items():
                require(len(owners) == len(set(owners)), 'DUPLICATE_OWNER:'+a)
            aliases = index(plan)['aliases']
            prefs = {aliases[a]: owners for a,owners in value['owners'].items()}
            lengths = Counter(map(len, prefs.values()))
            return dict(status='VALID', response=value, preferences=prefs,
                diagnostics=dict(list_length_distribution=dict(lengths),
                    empty_aliases=[a for a,v in value['owners'].items() if not v],
                    all_service_list_fraction=sum(len(v)==catalog['service_count'] for v in prefs.values())/len(prefs),
                    quality_gate=False))
        return dict(status='VALID', response=value)
    except (ValueError, TypeError, KeyError) as exc:
        return dict(status='INVALID_CONTRACT', error=str(exc), correction_eligible=True)

def support(plan, preferences, mapping):
    if mapping is None:
        return dict(U=None, U_E=None, R=None, model_supported=False, unsupported=[], chosen_ranks=None,
                    changed_top1=None, rank_distribution=None)
    aliases = {k:a for a,k in index(plan)['aliases'].items()}
    unsupported=[]; ranks={}; changed=[]
    for k,g in mapping.items():
        choices=preferences[k]
        ranks[aliases[k]]=choices.index(g) if g in choices else None
        if g not in choices:
            unsupported.append(dict(component=k, alias=aliases[k], destination=g,
                entity_mass=len(plan['components'][k]['entity_ids']), listed_owners=choices))
        if choices and g != choices[0]:
            changed.append(dict(component=k, alias=aliases[k], top1=choices[0], destination=g))
    return dict(U=len(unsupported), U_E=sum(r['entity_mass'] for r in unsupported),
        R=sum(r for r in ranks.values() if r is not None), model_supported=not unsupported,
        unsupported=unsupported, chosen_ranks=ranks, changed_top1=changed,
        rank_distribution=dict(Counter(str(r) if r is not None else 'UNSUPPORTED' for r in ranks.values())))
