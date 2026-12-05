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

def catalog(auth):
    from optimizer_partition import project_identity
    data=dict(schema_version=VERSION,project=project_identity(auth),entities=auth['entities'])
    return dict(data,catalog_id=digest(data),services=[],ownership={})

def resolvers(declared,cat):
    declarations=deepcopy(declared); names=[s['name'] for s in declarations]; ids=[s['id'] for s in declarations]
    require(len(set(ids))==len(ids) and len(set(names))==len(names) and all(n.strip() for n in names),
            'AMBIGUOUS_REFERENCE','Service declarations require distinct exact IDs and names')
    services=[dict(id=('UI_'+digest([cat['catalog_id'],s['id'],s['name']])[:16] if s['id'].startswith('new:') else s['id']),name=s['name']) for s in declarations]
    for old,new in zip(declarations,services): old['handle']=old['id'];old['id']=new['id']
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

def forced_units(axis,spec):
    r=spec['rules'];same={}
    for e,s in r['pins'].items():same.setdefault(s,[]).append(e)
    units=groups(axis,r['together']+[v for v in same.values() if len(v)>1])
    cap=len(axis)//2
    for u in units:
        us=set(u);pins={r['pins'][e] for e in u if e in r['pins']}
        require(len(u)<=cap,'CONSTRAINT_CONFLICT',dict(reason='Forced unit exceeds original TYPE cap',unit=u,cap=cap))
        require(len(pins)<=1,'CONSTRAINT_CONFLICT',dict(reason='Incompatible pins',unit=u))
        require(not any(a in us and b in us for a,b in r['separate']),'CONSTRAINT_CONFLICT',dict(reason='Separation inside forced unit',unit=u))
        # None is an internal abstract generated destination, never a legal string ID.
        if not domain(u,[s['id'] for s in spec['services']]+[None],r):
            fail('CONSTRAINT_CONFLICT',dict(reason='Empty forced-unit domain',unit=u))
    return units

def service_catalog(spec,k):
    rows=deepcopy(spec['services']);occupied={s['id'] for s in rows};names={s['name'] for s in rows};i=1
    while len(rows)<k:
        sid=f'S{i:02d}';i+=1
        if sid not in occupied:
            base=f'Service {sid}';name=base;suffix=2
            while name in names:name=f'{base} ({suffix})';suffix+=1
            rows.append(dict(id=sid,name=name));occupied.add(sid);names.add(name)
    return sorted(rows,key=lambda s:s['id'])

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

def policy(n,clauses,required=0,units=None,allowed_support=None):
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
    s=[k for k in numeric if k>=required and k<=(n if units is None else units) and (allowed_support is None or k in allowed_support)]
    require(bool(s),'CONSTRAINT_CONFLICT',dict(reason='Necessary ownership bounds exclude all K',numeric=numeric,required=required,units=units))
    interval=[.5*math.sqrt(n),1.5*math.sqrt(n)];c=[k for k in s if interval[0]<=k<=interval[1]]
    if exact:allowed=[exact[0]];origin='USER_EXACT'
    elif len(c)==1:allowed=c;origin='SINGLETON'
    elif c:allowed=c;origin='ONE_K_CALL'
    else:allowed=[min(s,key=lambda k:(max(0,interval[0]-k,k-interval[1]),k))];origin='NEAREST_PRIOR'
    return dict(N=n,technical_D0=d0,numeric_domain=numeric,necessary_domain=s,raw_prior=interval,
        allowed_K=allowed,lo=min(allowed),hi=max(allowed),origin=origin,
        chosen_K=allowed[0] if len(allowed)==1 else None,fallback_k=min(allowed,key=lambda k:(abs(k-math.sqrt(n)),k)),
        necessary_checks_are_complete_feasibility_proof=False)

def choose_policy(axis,spec):
    units=forced_units(axis,spec);r=spec['rules'];support=[]
    for k in range(max(3,len(spec['services'])),min(30,len(axis),len(units))+1):
        services=[s['id'] for s in service_catalog(spec,k)];domains=[domain(u,services,r) for u in units]
        # Each service needs a different occupied unit; a singleton domain's forced mass fits.
        coverage=matching([[i for i,d in enumerate(domains) if s in d] for s in services])
        forced={s:sum(len(u) for u,d in zip(units,domains) if d==[s]) for s in services}
        if all(domains) and coverage is not None and max(forced.values(),default=0)<=len(axis)//2:support.append(k)
    return policy(len(axis),spec['k_clauses'],len(spec['services']),len(units),support)
