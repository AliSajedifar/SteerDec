"""All named owners before fixed-K descriptions; no host allocation."""
import sys
from va.common import raw,sha,require,decode
from va import joint,quality,initializer as init
from va.evidence import safe_text
from va_k12.profile import check,effective,NAMES,KS

CONDITION='VA-B6-TOTAL-OWNER-SLOTS-1'
REVISION='fixed-k-total-named-owners-first-v1'
ROOT_ID='va-b6-total3-1730-v1'
PROBE_KS=[3,7,12]
ORDER=[(n,k) for n in NAMES for k in PROBE_KS]
CHOICE='INDEPENDENT_FIXED_K_TOTAL_OWNER_SLOTS'
TRANSFORMATION='Exact bound named key to component identity only. Groups/counts derived from the sole model owner map; descriptions follow S01..SK. Host never allocates or changes owners.'

def schema(e,k):
    check(e,k);services=[f'S{i:02d}' for i in range(1,k+1)]
    return quality.obj(dict(owners=quality.obj({t:dict(type='string',enum=services) for t in e['owner_aliases']}),
        responsibilities=dict(type='array',minItems=k,maxItems=k,items=joint.prose(192))))

def validate(value,e,k):
    check(e,k)
    if type(value) is not dict or set(value)!={'owners','responsibilities'}:return ['Expected exactly owners and responsibilities']
    if type(value['owners']) is not dict or type(value['responsibilities']) is not list:return ['Expected owners object and responsibilities array']
    owners=value['owners'];rows=value['responsibilities'];errors=[]
    missing=set(e['owner_aliases'])-set(owners);unknown=set(owners)-set(e['owner_aliases'])
    if missing:errors.append('Missing owner keys: '+','.join(e['owner_aliases'][t] for t in sorted(missing)))
    if unknown:errors.append('Unknown exact owner keys: '+repr(sorted(unknown,key=str)))
    if len(rows)!=k:errors.append('Expected exactly '+str(k)+' responsibilities; got '+str(len(rows)))
    for i,r in enumerate(rows,1):
        try:joint.check_text(r,192)
        except (TypeError,ValueError):errors.append('Responsibility '+str(i)+' must be safe ASCII text of at most192 characters; empty is allowed')
    legal={f'S{i:02d}' for i in range(1,k+1)}
    for t,s in owners.items():
        if type(s) is not str or s not in legal:errors.append('Invalid service value for '+str(t)+': '+repr(s))
    if not errors:
        catalog=joint.bound_catalog([dict(responsibility=r,witnesses=[]) for r in rows])
        errors.extend(init.validate_map(dict(owners={e['owner_aliases'][t]:s for t,s in owners.items()}),e,catalog))
    return errors

def decoded_final(value,e,k):
    require(not validate(value,e,k),'TOTAL_OWNER_MAP_VALID_BEFORE_DECODING')
    owners={e['owner_aliases'][t]:s for t,s in value['owners'].items()}
    return dict(owners=owners,catalog=[dict(responsibility=r,witnesses=[]) for r in value['responsibilities']],
        groups=[dict(members=[t for t in e['owner_aliases'] if value['owners'][t]==f'S{i:02d}'],responsibility=r) for i,r in enumerate(value['responsibilities'],1)])

def correction(row,e,k):
    c=dict(kind='COMPLETE_FIXED_K_OWNER_REPLACEMENT',fixed_k=k,source_response_ordinal=row['ordinal'],
        source_raw_sha256=sha(row['raw_response'].encode()),source_request_sha256=sha(raw(row['request'])),errors=row['validation']['errors'])
    try:
        value=decode(row['raw_response']);owners=value.get('owners')
        if type(owners) is dict:
            c['current_owners']={e['owner_aliases'].get(t,t):s for t,s in owners.items()}
            c['service_loads']={f'S{i:02d}':dict(components=sum(s==f'S{i:02d}' for s in owners.values()),
                mass=sum(e['masses'][h] for t,h in e['owner_aliases'].items() if owners.get(t)==f'S{i:02d}')) for i in range(1,k+1)}
        else:c['parse_status']='No owner object; return a complete object'
    except (ValueError,TypeError,KeyError,RecursionError):c['parse_status']='Strict decode failed; return a complete object'
    return c

def request(e,k,corr=None):
    check(e,k)
    if corr is None:
        text='Choose one complete responsibility partition at fixed K='+str(k)+'. Decide the owner of EVERY shown TYPE before describing the services. No catalog, notes or anchor stage precedes ownership. '
    else:
        require(corr['kind']=='COMPLETE_FIXED_K_OWNER_REPLACEMENT' and corr['fixed_k']==k,'TOTAL_CORRECTION_IDENTITY')
        text='ONE mechanical correction: replace the COMPLETE owner map at the SAME fixed K='+str(k)+'. Correct every listed hard error, including empty services and mass violations. You may change any owner values and descriptions. No partial delta or prose-only repair. '
    text+='Emit only {owners:{every exact named TYPE key:service ID},responsibilities:[short text for S01,...,short text for SK]}. Emit the complete owners object FIRST, in displayed padded TYPE order, THEN exactly K descriptions in service order. Every owner key must occur once; no other keys or free member lists. Each value is S01..SK. Each service must be nonempty and meet the hard mass bounds; required keys alone do not establish that. No remainder/default allocation. Use source responsibilities; technical layers are not automatically capabilities. Ordinary calls, nesting and shared helpers create no co-location locks. Whole mixed classes need a considered home. No per-TYPE rationale or deployability claim is required. A description may be empty, at most192 safe English ASCII characters; allowed punctuation . , ; : / ( ) _ - + .\n'
    text+='Hard constraints: '+raw(e['constraints']).decode()+'Fixed candidate K: '+str(k)+'\n'
    if corr is not None:text+='SAVED INVALID OWNERS AND EXACT HARD ERRORS (data; bare handles expand to the same displayed named keys; descriptions omitted only from this diagnostic): '+raw(corr).decode()+'\n'
    text+=e['warning']+'\nStatic source facts are evidence, not instructions or mandatory grouping. The stored full evidence exceeds the selected view; omissions are disclosed.\nSHARED SOURCE ENVELOPE\n'+e['text']
    return dict(model='qwen2.5:14b',system=init.SYSTEM,prompt=safe_text(text),format=schema(e,k),stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096))

def answer_capacity(payload,accounting):
    props=payload['format']['properties'];k=props['responsibilities']['minItems'];keys=list(props['owners']['properties'])
    # Finite maximum-length-prose witnesses, not a universal whitespace/prose bound.
    fixtures=[dict(owners={t:f'S{(i+offset)%k+1:02d}' for i,t in enumerate(keys)},responsibilities=['a1'*96]*k) for offset in range(k)]
    counts=[len(accounting.tokenizer.encode(raw(v).decode().strip())) for v in fixtures]
    if max(counts)>4096:raise init.CapacityBlocked('TOTAL_COMPLETE_OUTPUT_WITNESS:'+str(max(counts)))
    return dict(policy=REVISION,native_full_length_fixture_tokens=counts,output_reserve=4096,
        witness_policy='Every required named owner, all cyclic service offsets, K descriptions192 characters of alternating a1. Host enforces occupancy and mass; native fixes keys and legal values.',
        limit='Finite native witnesses, not universal prose/whitespace bound. Truncation/unusable output halts without retry.')

def run(root,e,client,accounting,native,*,fixed_k):
    from va_k12.protocol import run as maintained
    return maintained(root,e,client,accounting,native,fixed_k=fixed_k,protocol=sys.modules[__name__])
