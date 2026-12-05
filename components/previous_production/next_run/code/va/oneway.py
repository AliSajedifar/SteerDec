"""A mechanical, initialization-only capacity proof and model selection language.

This module computes a domain, never a repair answer. The suffix DAG permits
every increasing d-subset without enumerating subsets or altering R2's format.
"""
from .common import raw,sha,require
from . import catalog_anchor
CONDITION='VA-INIT-ONEWAY-CAPACITY-1'
KIND='MODEL_ONEWAY_CAPACITY'
REVISION='unit-single-overload-increasing-moves-v1'

def prove(base,evidence,catalog):
    """Return a sufficient occupancy proof, or None for the general branch."""
    from .initializer import complete_base
    try:
        if not complete_base(base,evidence,catalog):return None
        if catalog_anchor.bind({'catalog':catalog['raw_rows']},evidence)!=catalog:return None
        keys=set(evidence['components']);masses=evidence['masses'];bounds=evidence['constraints']
        if set(masses)!=keys or any(type(n) is not int or n!=1 for n in masses.values()):return None
        if bounds.get('additional'):return None
        lower,upper=bounds['min_mass'],bounds['max_mass']
        if type(lower) is not int or type(upper) is not int or not 0<=lower<=upper:return None
        owners=base['owners'];anchors=catalog['initialization_anchors']
        if any(owners[h]!=s for h,s in anchors.items()):return None
        services=[r['id'] for r in catalog['catalog']]
        sizes={s:sum(v==s for v in owners.values()) for s in services}
        if any(n<max(1,lower) for n in sizes.values()):return None
        overloaded=[s for s,n in sizes.items() if n>upper]
        if len(overloaded)!=1:return None
        donor=overloaded[0];d=sizes[donor]-upper
        eligible=sorted((h for h in keys if owners[h]==donor and h not in anchors),key=evidence['components'].__getitem__)
        destinations=[s for s in services if s!=donor]
        slack={s:upper-sizes[s] for s in destinations}
        if len(eligible)<d or not lower<=sizes[donor]-d<=upper or not destinations or any(n<d for n in slack.values()):return None
        return dict(revision=REVISION,base_sha256=sha(raw(base)),donor_service=donor,required_departures=d,
            eligible_members=eligible,destinations=destinations,destination_slack=slack,base_loads=sizes,
            donor_after=sizes[donor]-d,hard_lower=lower,hard_upper=upper,
            ordering='ascending canonical component ID; eligible_members gives that exact order',
            scope='INITIALIZATION_ONLY; narrower correction domain; released after P0 seal')
    except (ValueError,TypeError,KeyError):return None

def schema(proof):
    u=proof['eligible_members'];d=proof['required_departures'];dest=proof['destinations']
    require(type(d) is int and 0<d<=len(u) and len(set(u))==len(u),'ONEWAY_DOMAIN')
    require(dest and len(set(dest))==len(dest) and proof['donor_service'] not in dest,'ONEWAY_DESTINATIONS')
    definitions={}
    # Bottom-up suffix DAG. Each take consumes one node and strictly advances
    # the canonical index; skips leave every eligible subset available.
    for left in range(1,d+1):
        for i in range(len(u)-left,-1,-1):
            props={'id':{'const':u[i]},'to':{'type':'string','enum':dest}}
            if left>1:props['next']={'$ref':f'#/definitions/m{left-1}_{i+1}'}
            take={'type':'object','properties':props,'required':list(props),'additionalProperties':False}
            choices=[take]
            if i+1<=len(u)-left:choices.append({'$ref':f'#/definitions/m{left}_{i+1}'})
            definitions[f'm{left}_{i}']=take if len(choices)==1 else {'anyOf':choices}
    return {'$schema':'http://json-schema.org/draft-07/schema#','definitions':definitions,'type':'object',
        'properties':{'base_sha256':{'type':'string','const':proof['base_sha256']},'moves':{'$ref':f'#/definitions/m{d}_0'}},
        'required':['base_sha256','moves'],'additionalProperties':False}

def output_bound(proof):
    """Compact ASCII byte upper bound; constructs no donor/destination answer."""
    values=[*proof['eligible_members'],*proof['destinations'],proof['base_sha256']]
    require(all(type(v) is str and v.isascii() for v in values),'ONEWAY_ASCII_HANDLES')
    d=proof['required_departures']
    id_bytes=max(len(raw(v).rstrip(b'\n')) for v in proof['eligible_members'])
    dest_bytes=max(len(raw(v).rstrip(b'\n')) for v in proof['destinations'])
    return (len(b'{"base_sha256":')+len(raw(proof['base_sha256']).rstrip(b'\n'))+len(b',"moves":}')
        +d*(len(b'{"id":,"to":}')+id_bytes+dest_bytes)+(d-1)*len(b',"next":'))

def apply(value,base,evidence,catalog,proof):
    from .initializer import validate_map
    require(prove(base,evidence,catalog)==proof,'ONEWAY_PROOF_OR_BASE_CHANGED')
    require(type(value) is dict and set(value)=={'base_sha256','moves'},'ONEWAY_RESPONSE_FIELDS')
    require(value['base_sha256']==proof['base_sha256'],'ONEWAY_STALE_BASE')
    order={h:i for i,h in enumerate(proof['eligible_members'])};node=value['moves'];moves=[];previous=-1
    for i in range(proof['required_departures']):
        fields={'id','to'} if i==proof['required_departures']-1 else {'id','to','next'}
        require(type(node) is dict and set(node)==fields,'ONEWAY_EXACT_CARDINALITY_AND_FIELDS')
        h,s=node['id'],node['to']
        require(type(h) is str and h in order and order[h]>previous,'ONEWAY_DISTINCT_CANONICAL_DONORS')
        require(type(s) is str and s in proof['destinations'],'ONEWAY_LEGAL_OUTBOUND_DESTINATION')
        moves.append((h,s));previous=order[h];node=node.get('next')
    result={'owners':{**base['owners'],**dict(moves)}}
    require(not validate_map(result,evidence,catalog),'ONEWAY_FINAL_WHOLE_MAP_INVALID')
    return result

INSTRUCTIONS=('ONE MECHANICAL CORRECTION under '+CONDITION+': return only {base_sha256,moves}. '
    'moves is a chain of exactly required_departures nodes. Each node has id (an eligible member) '
    'and to (an allowed destination); every node except the last also has next. '
    'Select ALL members and destinations yourself from responsibilities/evidence. Follow the canonical '
    'order given by eligible_members, without repeats. Ordinals imply no preference. '
    'Every move leaves the one overloaded service; no anchor, inbound, unrelated, or unchanged-owner move '
    'is permitted. Unmentioned owners stay exactly as in your saved base. The unit-mass proof makes '
    'any such selection satisfy occupancy; it makes no claim about architecture quality. '
    'This is a narrower repair domain than general delta correction. No metric/quality feedback.\n')
