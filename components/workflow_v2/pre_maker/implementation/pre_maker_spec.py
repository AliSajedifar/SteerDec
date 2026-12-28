"""Sparse pre-baseline request, separate from the unchanged post-baseline grammar."""
import math
from copy import deepcopy
from steerdec.user_intent import (IntentError, require, digest, empty_rules,
    normalize_rules, resolve, groups)

VERSION = 'steerdec-pre-maker-spec-v1'

def fail(status, detail):
    raise IntentError(status, detail)

def schema():
    ref = {'type':'string','minLength':1}
    refs = {'type':'array','items':ref,'minItems':1,'uniqueItems':True}
    rulemap = lambda value: {'type':'object','additionalProperties':value}
    rules = dict(type='object',additionalProperties=False,required=list(empty_rules()),properties={
        'pins':rulemap(ref), 'together':dict(refs,items=dict(refs,minItems=2),minItems=0),
        'separate':dict(refs,items=dict(refs,minItems=2,maxItems=2),minItems=0),
        'allowed':rulemap(refs),'forbidden':rulemap(refs)})
    return dict(type='object',additionalProperties=False,
        required=['schema_version','k_clauses','services','rules'],properties={
        'schema_version':{'const':VERSION},'catalog_id':ref,
        'k_clauses':dict(type='array',items=dict(type='object',additionalProperties=False,
            required=['op','value'],properties={'op':{'enum':['eq','lt','le','gt','ge']},'value':{'type':'integer'}})),
        'services':dict(type='array',items=dict(type='object',additionalProperties=False,required=['id','name'],
            properties={'id':ref,'name':dict(ref,maxLength=120)})), 'rules':rules})

def validate_shape(spec):
    import jsonschema
    try: jsonschema.validate(spec,schema())
    except jsonschema.ValidationError as exc: fail('UNSUPPORTED_REQUEST',exc.message)
    if any(type(c['value']) is not int for c in spec['k_clauses']):
        fail('UNSUPPORTED_REQUEST','K thresholds must be integers; no rounding is performed.')
    return spec

def empty(spec):
    validate_shape(spec)
    return not spec['k_clauses'] and not spec['services'] and not any(spec['rules'].values())

def delegates(intent, specification, cat=None):
    """One form decision for preview, direct execution and the report facade."""
    require(intent is None or specification is None, 'UNSUPPORTED_REQUEST', 'Choose text or structured input')
    if specification is None:
        return intent is None or not intent.strip()
    delegated = empty(specification)
    if not delegated or 'catalog_id' in specification:
        require(specification.get('catalog_id') == cat['catalog_id'], 'AMBIGUOUS_REFERENCE',
                'Specification must bind this exact catalog_id')
    return delegated


def ordinary_policy(auth, *, preview=False):
    """Ordinary Maker requests one K even when the prior admits just one."""
    from global_k54.protocol import bounds
    n = len(auth['type_order'])
    try:
        return dict(bounds(n), origin='ONE_K_CALL', chosen_K=None)
    except ValueError as exc:
        if str(exc) != 'INPUT_DOMAIN_CONFLICT':
            raise
        if not preview:
            fail('MAKER_DOMAIN_CONFLICT', 'Ordinary Maker has no admissible K')
        return dict(N=n, allowed_K=[], chosen_K=None, origin='MAKER_DOMAIN_CONFLICT')


def catalog(auth):
    from optimizer_partition import project_identity
    data=dict(schema_version=VERSION,project=project_identity(auth),entities=auth['entities'])
    return dict(data,catalog_id=digest(data),services=[],ownership={})

def service_aliases(rows):
    """IDs, original handles and display names must have one owner per spelling."""
    owners = {}
    for index, row in enumerate(rows):
        for alias in (row['id'], row['name'], row.get('handle', row['id'])):
            require(type(alias) is str and alias.strip(), 'AMBIGUOUS_REFERENCE',
                    'Service IDs, handles and names must be nonblank')
            require(owners.setdefault(alias, index) == index, 'AMBIGUOUS_REFERENCE',
                    'Multiple service declarations use ' + alias)
    return set(owners)


def resolvers(declared, cat):
    declarations = []
    services = []
    for row in declared:
        handle, name = row['id'], row['name']
        sid = ('UI_' + digest([cat['catalog_id'], handle, name])[:16]
               if handle.startswith('new:') else handle)
        services.append(dict(id=sid, name=name))
        declarations.append(dict(id=sid, handle=handle, name=name))
    service_aliases(declarations)

    def resolved(ref, rows, kind):
        try:return resolve(ref,rows,kind)
        except IntentError as exc:fail('AMBIGUOUS_REFERENCE',exc.detail)
    entity=lambda ref:resolved(ref,cat['entities'],'TYPE')
    service=lambda ref:resolved(ref,declarations,'declared service')
    return services,entity,service

def merge_rule(r,field,e,value):
    if field=='pins':
        require(e not in r[field] or r[field][e]==value,'CONSTRAINT_CONFLICT','Different canonical pins for '+e)
        r[field][e]=value
    else:
        values=set(value)
        if e in r[field]:values=(values & set(r[field][e])) if field=='allowed' else (values | set(r[field][e]))
        require(bool(values),'CONSTRAINT_CONFLICT','Empty canonical '+field+' intersection for '+e)
        r[field][e]=sorted(values)

def compile_spec(spec, cat):
    validate_shape(spec)
    require(spec.get('catalog_id')==cat['catalog_id'],'AMBIGUOUS_REFERENCE','Specification must bind this exact catalog_id')
    services,entity,service=resolvers(spec['services'],cat)
    r=empty_rules()
    for field in ('pins','allowed','forbidden'):
        for ref,value in spec['rules'][field].items():
            e=entity(ref)
            merge_rule(r,field,e,service(value) if field=='pins' else [service(s) for s in value])
    for field in ('together','separate'):r[field]=[[entity(e) for e in g] for g in spec['rules'][field]]
    try:r=normalize_rules(r,[e['id'] for e in cat['entities']],None)
    except IntentError as exc:fail('CONSTRAINT_CONFLICT',exc.detail)
    # Unknown destinations have already been rejected; generated services remain possible.
    out=dict(schema_version=VERSION,catalog_id=cat['catalog_id'],k_clauses=sorted(spec['k_clauses'],key=lambda c:(c['op'],c['value'])),
             services=sorted(services,key=lambda s:s['id']),rules=r)
    forced_units([e['id'] for e in cat['entities']],out)
    return out

def forced_units(axis, spec, *, cap=None):
    r=spec['rules'];same={}
    for e,s in r['pins'].items():same.setdefault(s,[]).append(e)
    units=groups(axis,r['together']+[v for v in same.values() if len(v)>1])
    if cap is None:
        cap = len(axis) // 2
    for u in units:
        us=set(u);pins={r['pins'][e] for e in u if e in r['pins']}
        require(len(u)<=cap,'CONSTRAINT_CONFLICT',dict(reason='Forced unit exceeds original TYPE cap',unit=u,cap=cap))
        require(len(pins)<=1,'CONSTRAINT_CONFLICT',dict(reason='Incompatible pins',unit=u))
        require(not any(a in us and b in us for a,b in r['separate']),'CONSTRAINT_CONFLICT',dict(reason='Separation inside forced unit',unit=u))
        # None is an internal abstract generated destination, never a legal string ID.
        if not domain(u,[s['id'] for s in spec['services']]+[None],r):
            fail('CONSTRAINT_CONFLICT',dict(reason='Empty forced-unit domain',unit=u))
    return units

def service_catalog(spec, k):
    rows = deepcopy(spec['services'])
    used = service_aliases(rows)
    i = 1
    while len(rows) < k:
        sid = f'S{i:02d}'
        i += 1
        if sid in used:
            continue
        base = name = f'Service {sid}'
        suffix = 2
        while name in used:
            name = f'{base} ({suffix})'
            suffix += 1
        rows.append(dict(id=sid, name=name))
        used.update((sid, name))
    service_aliases(rows)
    return sorted(rows, key=lambda row: row['id'])


def domain(core,services,rules):
    result=set(services)
    for e in core:
        if e in rules['pins']:result.intersection_update([rules['pins'][e]])
        if e in rules['allowed']:result.intersection_update(rules['allowed'][e])
        result.difference_update(rules['forbidden'].get(e,[]))
    return sorted(result,key=lambda s:(s is not None,'' if s is None else s))

def matching(domains, targets=None):
    """Deterministic augmenting-path matching; no search over partitions."""
    owner={}
    def assign(i,seen):
        for s in sorted(domains[i]):
            if targets is not None and s not in targets:continue
            if s in seen:continue
            seen.add(s)
            if s not in owner or assign(owner[s],seen):owner[s]=i;return True
        return False
    for i in sorted(range(len(domains)),key=lambda j:(len(domains[j]),j)):
        if not assign(i,set()):return None
    return {i:s for s,i in owner.items()}

def policy(n, clauses, required, units, allowed_support, limits):
    require(type(n) is int and n>=3,'UNSUPPORTED_REQUEST','Maker requires at least three TYPEs')
    lo,hi=-math.inf,None;exact=[]
    for c in clauses:
        op,v=c['op'],c['value']
        require(op in ('eq','lt','le','gt','ge') and type(v) is int,'UNSUPPORTED_REQUEST','Integer K clause required')
        if op=='eq':exact.append(v);lo=max(lo,v);hi=v if hi is None else min(hi,v)
        elif op in ('gt','ge'):lo=max(lo,v+(op=='gt'))
        else:hi=v-(op=='lt') if hi is None else min(hi,v-(op=='lt'))
    require(hi is None or lo<=hi,'CONSTRAINT_CONFLICT','Contradictory numeric K clauses')
    d0=list(range(3,min(30,n)+1));numeric=[k for k in d0 if k>=lo and (hi is None or k<=hi)]
    require(bool(numeric),'UNSUPPORTED_REQUEST',dict(reason='K restriction outside supported occupied count',D0=d0,clauses=clauses))
    s = [k for k in numeric if k in allowed_support]
    require(bool(s),'CONSTRAINT_CONFLICT',dict(reason='Necessary mass or ownership bounds exclude all K', numeric=numeric,
        required=required, units=units, mass_limits=limits))
    interval=[.5*math.sqrt(n),1.5*math.sqrt(n)];c=[k for k in s if interval[0]<=k<=interval[1]]
    if exact:allowed=[exact[0]];origin='USER_EXACT'
    elif len(c)==1:allowed=c;origin='SINGLETON'
    elif c:allowed=c;origin='ONE_K_CALL'
    else:allowed=[min(s,key=lambda k:(max(0,interval[0]-k,k-interval[1]),k))];origin='NEAREST_PRIOR'
    return dict(N=n,mass_limits=limits,technical_D0=d0,numeric_domain=numeric,necessary_domain=s,raw_prior=interval,
        allowed_K=allowed,lo=min(allowed),hi=max(allowed),origin=origin,
        chosen_K=allowed[0] if len(allowed)==1 else None,fallback_k=min(allowed,key=lambda k:(abs(k-math.sqrt(n)),k)),
        necessary_checks_are_complete_feasibility_proof=False)

def constrained_domain(auth):
    """Check all input-only bounds even when the text still needs translation."""
    from prepared_input import native_limits
    n = len(auth['type_order'])
    require(n >= 3, 'UNSUPPORTED_REQUEST', 'Constrained Maker requires at least three TYPEs')
    minimum, native_max = native_limits(auth['d']['future_profile'], n)
    cap = min(n // 2, native_max)
    limits = dict(minimum=minimum, maximum=cap, native_maximum=native_max)
    counts = [k for k in range(3, min(30, n) + 1) if k * minimum <= n <= k * cap]
    require(counts, 'CONSTRAINT_CONFLICT',
            dict(reason='No occupied count fits the native and constructor limits', N=n, mass_limits=limits))
    return counts, limits


def mass_support(units, domains, services, minimum, cap):
    """Necessary lower and upper bounds. Each singleton domain is mandatory."""
    forced = dict.fromkeys(services, 0)
    possible = dict.fromkeys(services, 0)
    for unit, destinations in zip(units, domains):
        if not destinations or len(unit) > cap:
            return False
        if len(destinations) == 1:
            forced[destinations[0]] += len(unit)
        for sid in destinations:
            possible[sid] += len(unit)
    n = sum(map(len, units))
    return (all(forced[s] <= cap and possible[s] >= minimum for s in services)
            and sum(max(minimum, forced[s]) for s in services) <= n
            and sum(min(cap, possible[s]) for s in services) >= n)


def shared_capacity(units, domains, k, minimum, cap):
    """Check declared pools of destinations and their complements, without enumerating subsets."""
    restricted = {}
    for unit, destinations in zip(units, domains):
        if len(destinations) < k:
            pool = frozenset(destinations)
            restricted[pool] = restricted.get(pool, 0) + len(unit)
    n = sum(map(len, units))
    for pool in restricted:
        inside, outside = len(pool), k - len(pool)
        # Mass confined to either side has to fit and leave enough for the other.
        confined = sum(m for choices, m in restricted.items() if choices <= pool)
        excluded = sum(m for choices, m in restricted.items() if choices.isdisjoint(pool))
        if (confined > min(inside * cap, n - outside * minimum) or
                excluded > min(outside * cap, n - inside * minimum)):
            return False
    return True


def unit_capacity(n, k, limits):
    # Even a single indivisible unit must leave enough for every other service.
    return min(limits['maximum'], n - (k - 1) * limits['minimum'])


def supports_count(units, spec, k, limits, n):
    services = [s['id'] for s in service_catalog(spec, k)]
    domains = [domain(u, services, spec['rules']) for u in units]
    minimum = limits['minimum']
    cap = unit_capacity(n, k, limits)
    # Remove destinations already ruled out by mandatory mass or separation.
    # Only a newly forced unit warrants another pass. Never choose a placement.
    while True:
        if not all(domains):
            return False
        fixed = {e: d[0] for u, d in zip(units, domains) if len(d) == 1 for e in u}
        room = dict.fromkeys(services, cap)
        for sid in fixed.values():
            room[sid] -= 1
        if min(room.values()) < 0:
            return False
        excluded = {}
        for a, b in spec['rules']['separate']:
            if a in fixed:
                excluded.setdefault(b, set()).add(fixed[a])
            if b in fixed:
                excluded.setdefault(a, set()).add(fixed[b])
        forced = False
        for unit, destinations in zip(units, domains):
            blocked = {sid for e in unit for sid in excluded.get(e, ())}
            if len(destinations) == 1:
                if destinations[0] in blocked:
                    return False
                continue
            destinations[:] = [sid for sid in destinations if sid not in blocked and room[sid] >= len(unit)]
            if not destinations:
                return False
            forced |= len(destinations) == 1
        if not forced:
            break
    if not mass_support(units, domains, services, minimum, cap):
        return False
    if not shared_capacity(units, domains, k, minimum, cap):
        return False
    # Match distinct units to occupied services. Additional mass may be
    # needed even when each service has a candidate of its own.
    candidates = [[i for i, d in enumerate(domains) if s in d] for s in services]
    if matching(candidates) is None:
        return False
    if minimum > 1:
        needed = 0
        for indices in candidates:
            remaining = minimum
            for size in sorted((len(units[i]) for i in indices), reverse=True):
                needed += 1
                remaining -= size
                if remaining <= 0:
                    break
        if needed > len(units):
            return False
    return True


def choose_policy(auth, spec):
    require(not empty(spec), 'BINDING_ERROR', 'Empty requests use ordinary Maker')
    axis = auth['type_order']
    counts, limits = constrained_domain(auth)
    units = forced_units(axis, spec, cap=limits['maximum'])
    required = len(spec['services'])
    support = [k for k in counts if required <= k <= len(units)
               and supports_count(units, spec, k, limits, len(axis))]
    return policy(len(axis), spec['k_clauses'], required, len(units), support, limits)
