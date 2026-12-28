"""Pinned imports and isolated bindings: never mutate the frozen module globals."""
from pathlib import Path
import hashlib,json,sys,types

RELEASE=Path(__file__).resolve().parents[1]
PINS=json.loads((RELEASE/'metadata/PINS.json').read_bytes())
from release_view import view, COMPONENTS
STANDARD = view(PINS['standard_component'])
sys.path[:0]=[str(STANDARD/'implementation'),str(STANDARD/'code')]

def verify():
    from baseline_maker_v1.run import verify_frozen
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    for name,key in [('RELEASE_IDENTITIES.json','standard_manifest_sha256'),('METHOD_CONFIG.json','method_config_sha256'),('RESTORATION_RECEIPT.json','restoration_receipt_sha256')]:
        if sha(STANDARD/'metadata'/name)!=PINS[key]:raise ValueError('PINNED_RELEASE_DRIFT:'+name)
    if sha(COMPONENTS/'CURRENT_RELEASE.json') != PINS['production_pointer_sha256']:
        raise ValueError('PINNED_SELECTOR_DRIFT')
    if len(json.loads((STANDARD/'metadata/RELEASE_IDENTITIES.json').read_bytes())['files']) != PINS['frozen_member_count']:
        raise ValueError('PINNED_MEMBER_COUNT')
    for row in PINS['maker_sources']:
        root = STANDARD if row['root'] == 'standard' else COMPONENTS
        if sha(root / row['path']) != row['sha256']:
            raise ValueError('PINNED_MAKER_DRIFT:' + row['path'])
    return verify_frozen(STANDARD/'metadata/METHOD_CONFIG.json')

def isolated(fn,**bindings):
    """Reuse verified code objects with an invocation-local dependency dictionary."""
    result=types.FunctionType(fn.__code__,dict(fn.__globals__,**bindings),fn.__name__,fn.__defaults__,fn.__closure__)
    result.__kwdefaults__=fn.__kwdefaults__
    return result

def domain_view(policy):
    return {k:policy[k] for k in ('N','lo','hi','allowed_K')}

def prepare(descriptor,directory,policy,source_root=None):
    from prepared_input import admit, check_features
    bundle = admit(descriptor)
    from global_k55.projection import project
    from global_k58.run import prepare_run
    from global_k54.common import read
    from steerdec.user_intent import require
    project_with_domain=isolated(project,bounds=lambda n:dict(domain_view(policy),fallback_k=policy['fallback_k']))
    result=isolated(prepare_run,project=project_with_domain)(descriptor,directory,source_root)
    check_features(bundle, result[0], read(directory/'SOURCE_RECEIPT.json'))
    require(result[1]['domain']==domain_view(policy),'BINDING_ERROR','Persisted early K domain mismatch')
    return result

def profile(source,pool,capsules,terms,a,features,policy,spec):
    from global_k58.profile import make_profile,spectrum
    from global_k54.common import digest
    def permitted_spectrum(a,domain):
        view,receipt=spectrum(a,domain)
        for r in view['gap_rows']:r['allowed_count']=r['j'] in policy['allowed_K']
        return view,receipt
    out,receipt=isolated(make_profile,bounds=lambda n:dict(domain_view(policy),fallback_k=policy['fallback_k']),
                         spectrum=permitted_spectrum)(source,pool,capsules,terms,a,features)
    from steerdec.user_intent import require
    rules=spec['rules'];refs=set(rules['pins'])|set(rules['allowed'])|set(rules['forbidden'])
    refs.update(e for field in ('together','separate') for group in rules[field] for e in group)
    axis=source['type_ids'];require(len(axis)==len(set(axis)) and refs<=set(axis),'BINDING_ERROR','K restriction source axis')
    mapping=[dict(canonical_id=e,row_index=i) for i,e in enumerate(axis) if e in refs]
    require(all(out['TYPE_rows'][row['row_index']][0]==row['row_index'] and
                receipt['report_only_mapping'][row['row_index']]['source_id']==row['canonical_id'] for row in mapping),
            'BINDING_ERROR','K restriction mapping differs from actual visible rows')
    out['header']['user_restrictions']=dict(k_clauses=spec['k_clauses'],required_services=spec['services'],rules=rules,
        constrained_TYPE_mapping=mapping,canonical_source_order_sha256=digest(axis),
        specification_sha256=digest(spec),policy_origin=policy['origin'],raw_preferred_interval=policy['raw_prior'],
        hard_restrictions_outrank_prior=True)
    receipt['profile_sha256']=digest(out);receipt['effective_allowed_K']=policy['allowed_K']
    receipt['constrained_TYPE_mapping']=mapping
    return out,receipt

def k_payload(profile):
    from global_k58.protocol import k_payload as original
    req=original(profile)
    req['system']+=' On this opt-in route the exact allowed_K set is authoritative. User restrictions outrank the square-root preference. Select only an enumerated count; do not propose a partition.'
    return req

def k_result(response,policy):
    from global_k56.protocol import k_result as original
    from steerdec.user_intent import require
    require(type(response) is dict and response.get('done') is True,'UNKNOWN_NOT_REISSUED','No completed K response')
    result=original(response,policy)
    if not result['valid']:result['origin']='CONSTRAINED_MALFORMED_FALLBACK'
    return result
