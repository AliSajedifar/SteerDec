"""Small exact completion readers; no provider, generation or constructor calls."""
from pathlib import Path
import json,os,subprocess,sys
import pre_maker_runtime as rt
import pre_maker_spec as sm
from global_k54.common import read,save,exact,digest,sha
from steerdec.user_intent import require,check_constraints

def code_hashes():
    return {p.relative_to(rt.RELEASE).as_posix():sha(p.read_bytes()) for p in sorted((rt.RELEASE/'implementation').glob('*.py'))}

def record(value):return dict(value,record_hash=digest(value))

def checked(path,schema):
    import user_intent_adapter as bridge
    value=read(path)
    require(value['schema']==schema and value['record_hash']==digest({k:v for k,v in value.items() if k!='record_hash'}),
            'BINDING_ERROR','Completion record identity')
    require(value['feature_code']==code_hashes() and value['standard_producer_sha256']==rt.PINS['standard_manifest_sha256'],
            'BINDING_ERROR','Completion executable identity')
    for ref in value['artifacts'].values():bridge.checked_reference(ref,path)
    return value

def old_receipt(path):
    """Run the pinned feature and its own standard producer in a clean interpreter."""
    import user_intent_adapter as bridge
    receipt = read(path)
    name = 'v1' if receipt.get('version') == 'STEERDEC_PRE_MAKER_INTENT_V1' else 'v11'
    spec = rt.PINS['historical_features'][name]
    prior = (rt.RELEASE/spec['release']).resolve()
    manifest = prior/'metadata/FEATURE_IDENTITIES.json'
    require(sha(manifest.read_bytes()) == spec['sha256'], 'BINDING_ERROR', 'Historical feature changed')
    for member, want in read(manifest)['files'].items():
        require(sha((prior/member).read_bytes()) == want, 'BINDING_ERROR', 'Historical code changed: ' + member)
    subprocess.run([sys.executable, '-B', str(prior/'implementation/pre_maker_intent.py'),
                    'verify', '--out', str(Path(path).resolve().parent)], check=True,
                   env=dict(os.environ, PYTHONPATH=str(prior/'implementation')), capture_output=True, text=True)
    ref = receipt.get('legacy_parent') or receipt['artifacts']['standard_root']
    return bridge.load_parent(bridge.checked_reference(ref, path))


def directories(out):
    yield out/'translation'
    yield out/'maker/K'
    yield from sorted((out/'maker/concern').glob('page_*'))


def acceptances(out):
    """Count only translation, planned concern pages and K under this operation."""
    calls = [out/'translation']
    for root in (out/'maker', out/'legacy/current_monolith'):
        if (root/'PAGE_PLAN.json').is_file():
            plan = read(root/'PAGE_PLAN.json')
            calls.extend(root/'concern'/f'page_{i:03d}' for i in range(1, len(plan['pages'])+1))
        if root.name == 'current_monolith' or (
                (out/'K_POLICY.json').is_file() and read(out/'K_POLICY.json')['chosen_K'] is None):
            calls.append(root/'K')
    return {(p, sha(p.read_bytes())) for p in (d/'ACCEPTED.json' for d in calls) if p.is_file()}


def check_pending(out):
    """Rule out uncertainty and drift before any provider setup on recovery."""
    from global_k55.protocol import accepted_call
    for directory in directories(out):
        if not any((directory/name).exists() for name in ('INTENT.json', 'RESPONSE.json', 'ACCEPTED.json',
                'OPERATIONAL_FAILURE.json', 'TRANSPORTED_REQUEST.json', 'VALIDATION.json')):
            continue
        required = ('INTENT.json', 'REQUEST.json', 'CAPACITY.json', 'RESPONSE.json', 'ACCEPTED.json')
        require(not (directory/'OPERATIONAL_FAILURE.json').exists() and
                all((directory/name).is_file() for name in required) and (out/'MODEL_IDENTITY.json').is_file(),
                'UNKNOWN_NOT_REISSUED', 'Unresolved prior call: ' + str(directory))
        model = read(out/'MODEL_IDENTITY.json')['identity']['identity']
        source_hash = (read(out/'CATALOG.json')['catalog_id'] if directory == out/'translation'
                       else digest(read(out/'maker/SOURCE_FEATURES.json')))
        accepted_call(directory, read(directory/'REQUEST.json'), read(directory/'CAPACITY.json'),
                      source_hash, model)


def verified_translation(out, cat):
    from pre_maker_translate import compile_response, payload
    from global_k55.protocol import accepted_call
    submission = read(out/'SUBMISSION.json')
    directory = out/'translation'
    request = payload(submission['intent'], cat)
    require(read(directory/'TRANSPORTED_REQUEST.json') == request, 'BINDING_ERROR', 'Translation wire mismatch')
    model = read(out/'MODEL_IDENTITY.json')['identity']['identity']
    response = accepted_call(directory, request, read(directory/'CAPACITY.json'), cat['catalog_id'], model)
    spec = compile_response(response['response'], cat)
    validation = read(directory/'VALIDATION.json')
    require(validation['status'] == 'VALID' and validation['catalog_id'] == cat['catalog_id'] and
            validation['request_sha256'] == digest(request) and
            validation['response_sha256'] == digest(response['response']) and
            validation['specification_sha256'] == digest(spec) and
            validation['actual_wire_sha256'] == sha((directory/'TRANSPORTED_REQUEST.json').read_bytes()),
            'BINDING_ERROR', 'Translation validation changed')
    return spec


def verified_empty_translation(out, cat):
    spec = verified_translation(out, cat)
    require(sm.empty(spec), 'BINDING_ERROR', 'Delegation requires a completed empty specification')
    return spec


def verify_calls(out, cat, source, spec, policy, decision):
    from global_k55.protocol import accepted_call
    from baseline_maker_v1.completion import concern_receipts
    work = out/'maker'
    model = read(out/'MODEL_IDENTITY.json')['identity']['identity']
    submission = read(out/'SUBMISSION.json')
    if submission['intent'] is not None:
        require(verified_translation(out, cat) == spec, 'BINDING_ERROR', 'Translation/specification mismatch')
    else:
        require(sm.compile_spec(submission['structured'], cat) == spec, 'BINDING_ERROR', 'Submitted specification')
    pages = concern_receipts(work, source, model)
    expected = {work/name for name in pages}
    if submission['intent'] is not None:
        expected.add(out/'translation')
    if policy['chosen_K'] is None:
        expected.add(work/'K')
    require(expected == {d for d in directories(out) if (d/'ACCEPTED.json').exists()},
            'BINDING_ERROR', 'Unplanned or missing accepted calls')
    if policy['chosen_K'] is None:
        request = rt.k_payload(read(work/'K_PROFILE.json'))
        call = accepted_call(work/'K', request, read(work/'K_CAPACITY.json'), digest(source), model)
        require(decision['request_sha256'] == digest(request) and
                decision['response_sha256'] == digest(call['response']) and
                all(decision[k] == v for k,v in rt.k_result(call['response'], policy).items()),
                'BINDING_ERROR', 'Constrained K response changed')
    else:
        require(decision['chosen_K'] == policy['chosen_K'] and decision['origin'] == policy['origin'] and
                decision['domain'] == policy and decision['valid'] is True, 'BINDING_ERROR', 'Fixed K changed')


def finish_delegated(auth,cat,out):
    import optimizer_partition as partition
    import user_intent_adapter as bridge
    verified_empty_translation(out,cat)
    from baseline_maker_v1.completion import authenticate
    authenticate(auth['descriptor'],out/'legacy/current_monolith','current_monolith')
    barrier=read(out/'legacy/ALL_OUTPUTS_SEALED.json')
    require(barrier['status']=='COMPLETE' and barrier['final_baselines']==barrier['run_count']==1,
            'INCOMPLETE_DELEGATED_RUN','Legacy child is not complete; no automatic redispatch')
    parent_path=out/'DELEGATED_MAKER_PARENT.json'
    if not parent_path.exists():bridge.make_maker_manifest(auth['descriptor'],out/'legacy/current_monolith',parent_path)
    parent=bridge.load_parent(parent_path)
    require(parent['entities'] and {r['id'] for r in parent['entities']}==set(auth['type_order']),
            'BINDING_ERROR','Delegated source coverage')
    marker=out/'DELEGATED_COMPLETION.json'
    paths=[out/'SUBMISSION.json',out/'CATALOG.json',out/'MODEL_IDENTITY.json',parent_path,out/'legacy/ALL_OUTPUTS_SEALED.json',
           out/'legacy/METHOD_FREEZE.json',out/'legacy/MODEL_IDENTITY.json']
    paths += [p for p in sorted((out/'legacy/current_monolith').rglob('*')) if p.is_file() and p.suffix in ('.json','.npy')]
    paths += [out/'translation'/n for n in ('INTENT.json','CAPACITY.json','REQUEST.json','RESPONSE.json','ACCEPTED.json','TRANSPORTED_REQUEST.json','VALIDATION.json')]
    value=dict(schema='steerdec-delegated-maker-completion-v2',status='SUCCESS_DELEGATED',
        project=partition.project_identity(auth),catalog_id=cat['catalog_id'],feature_code=code_hashes(),
        standard_producer_sha256=rt.PINS['standard_manifest_sha256'],native_revision_id=parent['revision_id'],
        legacy_parent=bridge.reference(parent_path,marker),unique_baselines=1,
        artifacts={str(p.relative_to(out)):bridge.reference(p,marker) for p in paths})
    exact(marker,record(value));return verify_delegated(auth,cat,out)

def verify_delegated(auth,cat,out):
    import optimizer_partition as partition
    import user_intent_adapter as bridge
    marker=out/'DELEGATED_COMPLETION.json';value=checked(marker,'steerdec-delegated-maker-completion-v2')
    require(value['status'] == 'SUCCESS_DELEGATED' and value['unique_baselines'] == 1 and
            bridge.checked_reference(value['legacy_parent'], marker) == (out/'DELEGATED_MAKER_PARENT.json').resolve() and
            value['project'] == partition.project_identity(auth) and value['catalog_id'] == cat['catalog_id'] and
            read(out/'CATALOG.json') == cat, 'BINDING_ERROR', 'Delegated source identity')
    spec = verified_empty_translation(out, cat)
    parent=bridge.load_parent(bridge.checked_reference(value['legacy_parent'],marker))
    require(parent['auth']['base'] == (out/'legacy/current_monolith').resolve() and
            parent['auth']['descriptor'] == auth['descriptor'] and
            parent['auth']['method']['request'] == dict(form='translated_empty',
                submission_sha256=digest(read(out/'SUBMISSION.json')),
                specification_sha256=digest(spec)),
            'BINDING_ERROR', 'Delegated child does not belong to this request')
    require(parent['revision_id']==value['native_revision_id'],'BINDING_ERROR','Delegated legacy endpoint changed')
    return value

def begin_construction(out,binding):
    folder=out/'constructor_attempts';folder.mkdir(exist_ok=True)
    paths=sorted(folder.glob('*.json'))
    for p in paths:require(read(p)['input_binding']==binding,'BINDING_ERROR','Constructor retry inputs changed')
    path=folder/f'{len(paths)+1:03d}.json'
    exact(path,dict(invocation=len(paths)+1,status='STARTED',input_binding=binding))
    return path

def seal_construction(auth,cat,spec,policy,out,cfg,trace,public,decision):
    import user_intent_adapter as bridge
    import optimizer_partition as partition
    work=out/'maker';marker=work/'CONSTRAINED_SEAL.json'
    names=['PAGE_PLAN.json','CAPSULES.json','CONCERN_RESULTS.json','SOURCE_FEATURES.json','SOURCE_RECEIPT.json','TERM_DECISIONS.json','PREPARED_A.json','PREPARED_A.npy',
           'L0.npy','SOURCE_CALIBRATION.json','K_PROFILE.json','K_PROFILE_RECEIPT.json','K_DECISION.json','CONSTRUCTION_RECEIPT.json']
    paths={n:work/n for n in names}
    paths.update({n:out/n for n in ('SUBMISSION.json','CATALOG.json','SPECIFICATION.json','K_POLICY.json','MODEL_IDENTITY.json','CONSTRUCTED_PARTITION.json')})
    for p in sorted((out/'constructor_attempts').glob('*.json')):paths['invocation/'+p.name]=p
    for directory in directories(out):
        p = directory/'RESPONSE.json'
        if not p.exists():
            continue
        paths[p.relative_to(out).as_posix()]=p
        for name in ('INTENT.json','ACCEPTED.json','CAPACITY.json','REQUEST.json','TRANSPORTED_REQUEST.json','VALIDATION.json'):
            q=p.parent/name
            if q.exists():paths[q.relative_to(out).as_posix()]=q
    value=dict(schema='steerdec-constrained-maker-seal-v2',status='SEALED_BEFORE_EVALUATION',
        project=partition.project_identity(auth),catalog_id=cat['catalog_id'],canonical_source_order_sha256=digest(auth['type_order']),
        specification_sha256=digest(spec),K_decision_sha256=digest(decision),policy_sha256=digest(policy),
        construction_sha256=digest(trace),partition_sha256=digest(public),rules_sha256=digest(spec['rules']),
        config_sha256=digest(cfg),feature_code=code_hashes(),standard_producer_sha256=rt.PINS['standard_manifest_sha256'],
        constructor_executions=len(list((out/'constructor_attempts').glob('*.json'))),unique_baselines=1,
        artifacts={n:bridge.reference(p,marker) for n,p in paths.items()},official_metrics_computed=False)
    exact(marker,record(value))

def verify_sealed(auth,cat,out,cfg):
    import numpy as np
    import optimizer_partition as partition
    from pre_maker_construct import VERSION
    work=out/'maker';seal=checked(work/'CONSTRAINED_SEAL.json','steerdec-constrained-maker-seal-v2')
    spec=read(out/'SPECIFICATION.json');policy=read(out/'K_POLICY.json');decision=read(work/'K_DECISION.json')
    trace=read(work/'CONSTRUCTION_RECEIPT.json');public=read(out/'CONSTRUCTED_PARTITION.json');source=read(work/'SOURCE_FEATURES.json')
    require(seal['status'] == 'SEALED_BEFORE_EVALUATION' and seal['unique_baselines'] == 1 and
        seal['project']==partition.project_identity(auth) and seal['catalog_id']==cat['catalog_id'] and
        seal['canonical_source_order_sha256']==digest(auth['type_order']) and source['type_ids']==auth['type_order'] and
        source['source_binding']==auth['f']['source_binding'] and seal['config_sha256']==digest(cfg),'BINDING_ERROR','Sealed source/configuration changed')
    require(spec==sm.compile_spec(spec,cat) and policy==sm.choose_policy(auth['type_order'],spec) and
        seal['specification_sha256']==digest(spec) and seal['policy_sha256']==digest(policy) and
        seal['K_decision_sha256']==digest(decision) and decision['chosen_K'] in policy['allowed_K'],
        'BINDING_ERROR','Sealed request/K binding')
    require(seal['construction_sha256']==digest(trace) and trace['version']==VERSION and
        seal['partition_sha256']==digest(public) and seal['rules_sha256']==digest(spec['rules']),
        'BINDING_ERROR','Sealed constructor/partition binding')
    a=np.load(work/'PREPARED_A.npy',allow_pickle=False);l0=np.load(work/'L0.npy',allow_pickle=False)
    require(sha(a.tobytes())==decision['A_sha256']==read(work/'PREPARED_A.json')['features']['A']['sha256'] and
        sha(l0.tobytes())==read(work/'SOURCE_CALIBRATION.json')['L_source']['sha256'] and
        trace['fixed_q_sha256']==sha(a.sum(axis=1).tobytes()),'BINDING_ERROR','Sealed scientific input binding')
    from prepared_input import check_features
    check_features(auth, source, read(work/'SOURCE_RECEIPT.json'))
    require(digest(auth['f']) == digest(source) and sm.catalog(auth) == cat,
            'BINDING_ERROR', 'Sealed source/catalog drift')
    verify_calls(out, cat, source, spec, policy, decision)
    normalized=partition.normalize(public,auth)
    require(normalized['rules']==spec['rules'] and len(normalized['catalog'])==decision['chosen_K']==trace['committed_K'] and
        {auth['type_order'][i]:trace['final_service_mapping'][str(j)] for j,core in enumerate(trace['final_cores']) for i in core}==normalized['assignment'] and
        not check_constraints(normalized['assignment'],spec['rules']),'BINDING_ERROR','Sealed ownership/constraints changed')
    attempts=sorted((out/'constructor_attempts').glob('*.json'))
    require(len(attempts) == seal['constructor_executions'] and len(attempts) >= 1 and
            read(attempts[-1])['status'] == 'RETURNED' and
            read(attempts[-1])['construction_sha256'] == digest(trace),
            'BINDING_ERROR', 'Constructor accounting changed')
    return spec,policy,decision,public,seal
