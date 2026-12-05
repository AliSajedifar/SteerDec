"""Small exact completion readers; no provider, generation or constructor calls."""
from pathlib import Path
import json,subprocess,sys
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
    """Use the exact retained V1 verifier in an isolated Python module namespace."""
    import user_intent_adapter as bridge
    prior=(rt.RELEASE/rt.PINS['prior_feature_release']).resolve()
    manifest=prior/'metadata/FEATURE_IDENTITIES.json'
    require(sha(manifest.read_bytes())==rt.PINS['prior_feature_manifest_sha256'],'BINDING_ERROR','V1 feature manifest changed')
    for name,want in read(manifest)['files'].items():
        require(sha((prior/name).read_bytes())==want,'BINDING_ERROR','Retained V1 code changed: '+name)
    subprocess.run([sys.executable,str(prior/'implementation/pre_maker_intent.py'),'verify','--out',str(Path(path).resolve().parent)],check=True,capture_output=True,text=True)
    receipt=read(path)
    return bridge.load_parent(bridge.checked_reference(receipt['artifacts']['standard_root'],path))

def verified_empty_translation(out,cat):
    from pre_maker_translate import compile_response,payload
    submission=read(out/'SUBMISSION.json');directory=out/'translation';request=read(directory/'REQUEST.json')
    require(request==payload(submission['intent'],cat) and read(directory/'TRANSPORTED_REQUEST.json')==request,
            'BINDING_ERROR','Delegated translation request/catalog binding')
    response=read(directory/'RESPONSE.json')
    require(response['request_sha256']==digest(request),'BINDING_ERROR','Delegated response request binding')
    spec=compile_response(response['response'],cat)
    require(sm.empty(spec),'BINDING_ERROR','Delegation requires a completed empty specification')
    return spec

def finish_delegated(auth,cat,out):
    import optimizer_partition as partition
    import user_intent_adapter as bridge
    verified_empty_translation(out,cat)
    barrier=read(out/'legacy/ALL_OUTPUTS_SEALED.json')
    require(barrier['status']=='COMPLETE' and barrier['final_baselines']==barrier['run_count']==1,
            'INCOMPLETE_DELEGATED_RUN','Legacy child is not complete; no automatic redispatch')
    parent_path=out/'DELEGATED_MAKER_PARENT.json'
    if not parent_path.exists():bridge.make_maker_manifest(auth['descriptor'],out/'legacy/current_monolith',parent_path)
    parent=bridge.load_parent(parent_path)
    require(parent['entities'] and {r['id'] for r in parent['entities']}==set(auth['type_order']),
            'BINDING_ERROR','Delegated source coverage')
    marker=out/'DELEGATED_COMPLETION.json'
    paths=[out/'SUBMISSION.json',out/'CATALOG.json',parent_path,out/'legacy/ALL_OUTPUTS_SEALED.json',
           out/'legacy/METHOD_FREEZE.json',out/'legacy/MODEL_IDENTITY.json']
    paths += [p for p in sorted((out/'legacy/current_monolith').rglob('*')) if p.is_file() and p.suffix in ('.json','.npy')]
    paths += [out/'translation'/n for n in ('REQUEST.json','RESPONSE.json','TRANSPORTED_REQUEST.json','VALIDATION.json')]
    value=dict(schema='steerdec-delegated-maker-completion-v1.1',status='SUCCESS_DELEGATED',
        project=partition.project_identity(auth),catalog_id=cat['catalog_id'],feature_code=code_hashes(),
        standard_producer_sha256=rt.PINS['standard_manifest_sha256'],native_revision_id=parent['revision_id'],
        legacy_parent=bridge.reference(parent_path,marker),unique_baselines=1,
        artifacts={str(p.relative_to(out)):bridge.reference(p,marker) for p in paths})
    exact(marker,record(value));return verify_delegated(auth,cat,out)

def verify_delegated(auth,cat,out):
    import optimizer_partition as partition
    import user_intent_adapter as bridge
    marker=out/'DELEGATED_COMPLETION.json';value=checked(marker,'steerdec-delegated-maker-completion-v1.1')
    require(value['project']==partition.project_identity(auth) and value['catalog_id']==cat['catalog_id'],'BINDING_ERROR','Delegated source identity')
    verified_empty_translation(out,cat)
    parent=bridge.load_parent(bridge.checked_reference(value['legacy_parent'],marker))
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
    names=['SOURCE_FEATURES.json','SOURCE_RECEIPT.json','TERM_DECISIONS.json','PREPARED_A.json','PREPARED_A.npy',
           'L0.npy','SOURCE_CALIBRATION.json','K_PROFILE.json','K_PROFILE_RECEIPT.json','K_DECISION.json','CONSTRUCTION_RECEIPT.json']
    paths={n:work/n for n in names}
    paths.update({n:out/n for n in ('SUBMISSION.json','CATALOG.json','SPECIFICATION.json','K_POLICY.json','MODEL_IDENTITY.json','CONSTRUCTED_PARTITION.json')})
    for p in sorted((out/'constructor_attempts').glob('*.json')):paths['invocation/'+p.name]=p
    for p in sorted(out.rglob('RESPONSE.json')):
        paths[p.relative_to(out).as_posix()]=p
        for name in ('REQUEST.json','TRANSPORTED_REQUEST.json','VALIDATION.json'):
            q=p.parent/name
            if q.exists():paths[q.relative_to(out).as_posix()]=q
    value=dict(schema='steerdec-constrained-maker-seal-v1.1',status='SEALED_BEFORE_EVALUATION',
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
    work=out/'maker';seal=checked(work/'CONSTRAINED_SEAL.json','steerdec-constrained-maker-seal-v1.1')
    spec=read(out/'SPECIFICATION.json');policy=read(out/'K_POLICY.json');decision=read(work/'K_DECISION.json')
    trace=read(work/'CONSTRUCTION_RECEIPT.json');public=read(out/'CONSTRUCTED_PARTITION.json');source=read(work/'SOURCE_FEATURES.json')
    require(seal['project']==partition.project_identity(auth) and seal['catalog_id']==cat['catalog_id'] and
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
    normalized=partition.normalize(public,auth)
    require(normalized['rules']==spec['rules'] and len(normalized['catalog'])==decision['chosen_K']==trace['committed_K'] and
        {auth['type_order'][i]:trace['final_service_mapping'][str(j)] for j,core in enumerate(trace['final_cores']) for i in core}==normalized['assignment'] and
        not check_constraints(normalized['assignment'],spec['rules']),'BINDING_ERROR','Sealed ownership/constraints changed')
    attempts=sorted((out/'constructor_attempts').glob('*.json'))
    require(len(attempts)==seal['constructor_executions'] and len(attempts)>=1,'BINDING_ERROR','Constructor accounting changed')
    return spec,policy,decision,public,seal
