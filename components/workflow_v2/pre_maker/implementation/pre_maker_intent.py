"""Opt-in pre-Maker facade. One K, one baseline, standard admission, no Optimizer episode."""
import os
for _n in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[_n]='1'
from pathlib import Path
import argparse,json,time,traceback
from submission import add_inputs, submission as parse_submission
import pre_maker_runtime as runtime
from global_k54.common import read,save,exact,digest,sha,now
from steerdec.user_intent import require,empty_rules,check_constraints
import pre_maker_spec as specmod
import pre_maker_recovery as recovery

import workflow_publication as publication

VERSION = publication.VERSION

def ordinary(a, request, descriptor_sha256=None):
    from baseline_maker_v1.run import execute
    require(a.cache is not None, 'UNSUPPORTED_REQUEST', 'Explicit provider cache required for new Maker work')
    row = dict(run_id='current_monolith', descriptor=str(a.descriptor), **{'pass': 'primary'})
    if descriptor_sha256 is not None:
        row['descriptor_sha256'] = descriptor_sha256
    return execute(a, [row], submission=request)


def verify_receipt(path):
    """Exact production receipt is separate from the standard producer label."""
    import user_intent_adapter as bridge
    import optimizer_partition as partition
    runtime.verify();path=Path(path).resolve();receipt=read(path)
    if receipt.get('version') in ('STEERDEC_PRE_MAKER_INTENT_V1', 'STEERDEC_PRE_MAKER_INTENT_V1_1'):
        return recovery.old_receipt(path)
    require(receipt.get('version') == VERSION and receipt.get('frozen_pins') == runtime.PINS and
            receipt.get('feature_code') == recovery.code_hashes(), 'BINDING_ERROR', 'Feature producer mismatch')
    require(receipt['schema']=='steerdec-constrained-maker-receipt-v2' and receipt['record_hash']==digest({k:v for k,v in receipt.items() if k!='record_hash'}),
            'BINDING_ERROR','Constrained Maker receipt identity')
    require(receipt['standard_producer_sha256']==runtime.PINS['standard_manifest_sha256'],'BINDING_ERROR','Pinned bridge producer')
    for name,ref in receipt['artifacts'].items():bridge.checked_reference(ref,path)
    for name,want in receipt['feature_code'].items():
        require(sha((runtime.RELEASE/name).read_bytes())==want,'BINDING_ERROR','Feature code changed: '+name)
    final=bridge.checked_reference(receipt['artifacts']['final_partition'],path)
    descriptor=bridge.checked_reference(receipt['artifacts']['descriptor'],path)
    parent=partition.validate(descriptor,final)['parent']
    require(parent is not None and parent['revision_id']==receipt['native_revision_id'] and
            digest(parent['assignment'])==receipt['ownership_sha256'] and digest(parent['rules'])==receipt['rules_sha256'] and
            digest(parent['catalog'])==receipt['catalog_sha256'],'BINDING_ERROR','Production output/bridge mismatch')
    require(not check_constraints(parent['assignment'],parent['rules']),'BINDING_ERROR','Receipt rules failed')
    cat = specmod.catalog(parent['auth'])
    require(cat == read(path.parent/'CATALOG.json'), 'BINDING_ERROR', 'Sealed catalog changed')
    _, policy, decision, public, seal = recovery.verify_sealed(
        parent['auth'], cat, path.parent, read(runtime.STANDARD/'metadata/METHOD_CONFIG.json'))
    partition.payload_agrees(partition.normalize(public, parent['auth']), parent)
    require(receipt['status'] in ('SUCCESS', 'COMPLETED_OFFLINE', 'COMPLETED_AFTER_RETRY') and receipt['rules_satisfied'] is True and
            receipt['unique_baselines'] == seal['unique_baselines'] == 1 and
            receipt['constructor_executions'] == seal['constructor_executions'] and
            receipt['alternative_baselines'] == receipt['optimizer_episodes'] == 0 and
            receipt['K'] == decision['chosen_K'] == len(parent['catalog']) and
            receipt['K_origin'] == decision['origin'] and receipt['allowed_K'] == policy['allowed_K'] and
            receipt['Q_exact'] == parent['Q_exact'] and
            bridge.checked_reference(receipt['artifacts']['standard_root'], path) == parent['path'] and
            bridge.checked_reference(receipt['artifacts']['seal'], path) ==
            (path.parent/'maker/CONSTRAINED_SEAL.json').resolve(),
            'BINDING_ERROR', 'Constrained completion and selected parent disagree')
    return parent

def build_and_seal(auth, cat, spec, policy, items, resources, guard, accounting, out, cfg, ledger):
    from global_k58.run import prepare_plan
    from global_k58.protocol import dispatch, capacity, terms_result
    from global_k55.protocol import accepted_call
    from global_k57.features import calibrate
    from pre_maker_construct import construct
    import optimizer_partition as partition
    source, projection, pool, vocabulary, capsules, calibration = items
    work = out/'maker'
    if accounting is not None:
        prepare_plan(items, accounting, work)
    exact(out/'DISPATCH_PLAN.json', recovery.plan_binding(out))
    plan = read(work/'PAGE_PLAN.json')
    blocks = {b['TYPE']:b for b in capsules['blocks']}
    model = recovery.check_model(out, auth)

    def call(request, cap, directory):
        if ledger.key(directory) in ledger.slots:
            ledger.verify(directory, read(directory/'INTENT.json'))
            return accepted_call(directory, request, cap, digest(source), model)
        require(resources is not None, 'UNKNOWN_NOT_REISSUED', 'Unissued call during offline completion')
        return dispatch(request, cap, directory, resources, guard, digest(source), ledger=ledger)

    terms={h:dict(terms=[],status='NO_SOURCE_TERMS',reason='NO_ALLOWED_SOURCE_TERMS',discarded_elements=[],duplicates_removed=[],truncated_valid_set=False) for h in plan['NO_SOURCE_TERMS']}
    results=[]
    for i,page in enumerate(plan['pages']):
        d=work/'concern'/f'page_{i+1:03d}';ret=call(page['request'],page['capacity'],d)
        validation=terms_result(ret['response'],[blocks[h] for h in page['targets']]);terms.update(validation['by_TYPE'])
        row=dict(page=i+1,targets=page['targets'],request_sha256=page['request_sha256'],response_sha256=digest(ret['response']),validation=validation)
        exact(d/'VALIDATION.json',row);results.append(row)
        print('PRE_MAKER_CONCERN_COMPLETE',i+1,len(page['targets']),flush=True)
    require(set(terms)==set(vocabulary['TYPE_order']),'BINDING_ERROR','Complete concern TYPE coverage')
    exact(work/'TERM_DECISIONS.json',terms);exact(work/'CONCERN_RESULTS.json',results)
    a, profile = recovery.prepared_profile(work, items, terms, policy, spec)
    if policy['chosen_K'] is None:
        req = runtime.k_payload(profile)
        cap = capacity(req, accounting, 'K') if accounting is not None else read(work/'K_CAPACITY.json')
        exact(work/'K_CAPACITY.json', cap)
        ret = call(req, cap, work/'K')
        decision = runtime.k_result(ret['response'], policy)
        decision.update(request_sha256=digest(req),response_sha256=digest(ret['response']))
    else:decision=dict(valid=True,chosen_K=policy['chosen_K'],origin=policy['origin'],reason=None,domain=policy)
    decision.update(A_sha256=sha(a.tobytes()),profile_sha256=digest(profile),specification_sha256=digest(spec))
    exact(work/'K_DECISION.json',decision)
    _,l0,recovered=calibrate(source,vocabulary)
    require(recovered==calibration and sha(l0.tobytes())==calibration['L_source']['sha256'],'BINDING_ERROR','Original L0 calibration')
    packages=[r['package'] if isinstance(r['package'],str) and r['package'] else None for r in source['semantic']]
    require([r['type_id'] for r in source['semantic']]==source['type_ids'],'BINDING_ERROR','Original source order')
    recovery.retain_array(work/'L0.npy', l0)
    invocation=recovery.begin_construction(out,dict(source=digest(source),specification=digest(spec),
        decision=digest(decision),A=sha(a.tobytes()),L0=sha(l0.tobytes()),constructor=sha((runtime.RELEASE/'implementation/pre_maker_construct.py').read_bytes())))
    try:owners,services,trace=construct(a,decision['chosen_K'],l0,packages,source['type_ids'],spec,policy)
    except BaseException:
        save(invocation,dict(read(invocation),status='FAILED'));raise
    save(invocation,dict(read(invocation),status='RETURNED',construction_sha256=digest(trace)))
    exact(work/'CONSTRUCTION_RECEIPT.json',trace)
    public=dict(schema_version=partition.VERSION,project=partition.project_identity(auth),
        services=[dict(s,entities=[e for e in source['type_ids'] if owners[e]==s['id']]) for s in services],constraints=spec['rules'],
        producer=dict(name='SteerDec constrained Maker',version=VERSION))
    exact(out/'CONSTRUCTED_PARTITION.json',publication.draft(out, public))
    # Validate before sealing; descriptive producer text never substitutes for this receipt.
    partition.normalize(public,auth)
    recovery.seal_construction(auth,cat,spec,policy,out,cfg,trace,public,decision)


def finish_admission(auth,cat,out,cfg,*,offline):
    import optimizer_partition as partition
    import user_intent_adapter as bridge
    spec,policy,decision,public,seal=recovery.verify_sealed(auth,cat,out,cfg);work=out/'maker'
    parent = partition.admit_constrained(auth, public, out)
    partition.payload_agrees(partition.normalize(public,auth),parent)
    final = out/'FINAL_PARTITION.json'
    payload = partition.public_content(parent)
    payload['native_state'] = dict(bridge.reference(parent['path'], final), revision_id=parent['revision_id'])
    exact(final, payload)
    partition.payload_agrees(partition.normalize(read(final), auth), parent)
    marker = out/'PRODUCTION_RECEIPT.json'
    terminal = publication.terminal(out)
    exact(out/'TERMINAL_STATUS.json', terminal)
    failures = publication.failure_history(out)
    status = ('COMPLETED_OFFLINE' if offline else
              'COMPLETED_AFTER_RETRY' if failures or terminal['cleanup'] != ['COMPLETE'] else 'SUCCESS')
    paths=dict(descriptor=auth['descriptor'],catalog=out/'CATALOG.json',submission=out/'SUBMISSION.json',specification=out/'SPECIFICATION.json',
        policy=out/'K_POLICY.json',K_decision=work/'K_DECISION.json',A=work/'PREPARED_A.npy',L0=work/'L0.npy',
        source_receipt=work/'SOURCE_RECEIPT.json',terms=work/'TERM_DECISIONS.json',construction=work/'CONSTRUCTION_RECEIPT.json',
        K_profile=work/'K_PROFILE.json',K_profile_receipt=work/'K_PROFILE_RECEIPT.json',
        seal=work/'CONSTRAINED_SEAL.json',constructed_partition=out/'CONSTRUCTED_PARTITION.json',
        final_partition=final,standard_root=parent['path'],model_identity=out/'MODEL_IDENTITY.json')
    paths.update(terminal=out/'TERMINAL_STATUS.json', timing=out/'TIMING.json')
    for name in ('INTENT.json','REQUEST.json','CAPACITY.json','RESPONSE.json','ACCEPTED.json','TRANSPORTED_REQUEST.json','VALIDATION.json'):
        p=out/'translation'/name
        if p.exists():paths['translation_'+name]=p
    for p in sorted((out/'constructor_attempts').glob('*.json')):paths['constructor_invocation_'+p.stem]=p
    receipt=dict(schema='steerdec-constrained-maker-receipt-v2',version=VERSION,status=status,
        cleanup=terminal['cleanup'],failures=failures,publication_model_calls=0,
        standard_producer_sha256=runtime.PINS['standard_manifest_sha256'],frozen_pins=runtime.PINS,
        feature_code={p.relative_to(runtime.RELEASE).as_posix():sha(p.read_bytes()) for p in sorted((runtime.RELEASE/'implementation').glob('*.py'))},
        artifacts={name:bridge.reference(p,marker) for name,p in paths.items()},native_revision_id=parent['revision_id'],
        ownership_sha256=digest(parent['assignment']),rules_sha256=digest(parent['rules']),catalog_sha256=digest(parent['catalog']),
        K=decision['chosen_K'],K_origin=decision['origin'],allowed_K=policy['allowed_K'],rules_satisfied=True,
        Q_exact=parent['Q_exact'],optimizer_episodes=0,alternative_baselines=0,
        unique_baselines=1,constructor_executions=seal['constructor_executions'])
    receipt['record_hash'] = digest(receipt)
    publication.check(parent, prospective=receipt)
    # This is the only commit point. All provider, timing and export work precedes it.
    exact(marker, receipt)
    return receipt

def preview(auth, cat, specification):
    delegated = specmod.delegates(None, specification, cat)
    if delegated:
        policy = specmod.ordinary_policy(auth, preview=True)
    else:
        specification = specmod.compile_spec(specification, cat)
        policy = specmod.choose_policy(auth, specification)
    blocked = not policy['allowed_K']
    return dict(status='MAKER_DOMAIN_CONFLICT' if blocked else 'PLANNED',
                delegated=delegated, producer='baseline_maker_v1.run' if delegated else VERSION,
                standard_producer_sha256=runtime.PINS['standard_manifest_sha256'],
                specification=specification, K_policy=policy,
                planned_calls=dict(translation=0, K=int(not blocked and policy['chosen_K'] is None),
                                   concern=0 if blocked else 'ONE_PER_PLANNED_PAGE'))


def execute(a, *, intent=None, specification=None, accept_translation=None, delegate=ordinary):
    cfg, _ = runtime.verify()
    from release_view import method_config
    config_bytes = method_config(runtime.STANDARD, a.config)
    require(sha(config_bytes) == runtime.PINS['method_config_sha256'], 'BINDING_ERROR', 'Exact Maker config')
    a.config = runtime.STANDARD/'metadata/METHOD_CONFIG.json'
    from prepared_input import admit
    from workflow_calibration import load
    bundle = cat = None
    if specification is not None:
        import optimizer_partition as partition
        bundle = partition.authenticate_source(a.descriptor)
        cat = specmod.catalog(bundle)
        request = dict(form='specification', specification_sha256=digest(specification))
    else:
        request = dict(form='omitted' if intent is None else 'text',
                       intent_sha256=None if intent is None else sha(intent.encode()))
    if specmod.delegates(intent, specification, cat):
        return delegate(a, request, bundle['descriptor_sha256'] if bundle is not None else None)

    if bundle is None:
        bundle = admit(a.descriptor)
        specmod.constrained_domain(bundle)
    else:
        specmod.choose_policy(bundle, specmod.compile_spec(specification, cat))
    a.calibration = load(a.provider_data, runtime.STANDARD)
    if a.source_root:
        from global_k54.source import source_root_adapter
        source_root_adapter(a.source_root, bundle['descriptor'])
    out = Path(a.out).resolve()
    from steerdec.v3_journal import writer_lock
    out.mkdir(parents=True, exist_ok=True)
    with writer_lock(out/'execution'):
        before = recovery.acceptances(out)
        result = constrained(a, intent, specification, accept_translation, bundle, cfg)
        after = recovery.acceptances(out)
        require(before <= after, 'BINDING_ERROR', 'Accepted calls were replaced or removed')
        return dict(result, request=request, reused=bool(before) or bool(result.get('reused')),
                    new_model_calls=len(after - before), reused_model_responses=len(before))


def constrained(a, intent, specification, accept_translation, bundle, cfg):
    import optimizer_partition as partition
    from prepared_input import check_pair, pair
    out = Path(a.out).resolve()
    started = time.perf_counter()
    submission = dict(version=VERSION, descriptor_sha256=bundle['descriptor_sha256'],
                      manifest_sha256=bundle['manifest_sha256'],
                      standard_producer_sha256=runtime.PINS['standard_manifest_sha256'],
                      feature_code=recovery.code_hashes(), intent=intent, structured=specification,
                      calibration=a.calibration.binding, config_sha256=sha(Path(a.config).read_bytes()),
                      max_translation_calls=1, max_K_calls=1, max_baselines=1)
    ledger = recovery.operation(out, submission)
    auth = partition.authenticate_source(a.descriptor)
    check_pair(auth, pair(bundle))
    cat = specmod.catalog(auth)
    exact(out/'CATALOG.json', cat)
    receipt = out/'PRODUCTION_RECEIPT.json'
    if receipt.exists():
        verify_receipt(receipt)
        return dict(read(receipt), reused=True)
    if (out/'DELEGATED_COMPLETION.json').exists():
        return recovery.verify_delegated(auth, cat, out)
    try:
        # A scientific seal authorizes publication only, never provider acquisition.
        sealed = (out/'maker/CONSTRAINED_SEAL.json').is_file()
        if sealed:
            recovery.verify_sealed(auth, cat, out, cfg)
            offline = True
        else:
            require(not any((out/name).exists() for name in
                    ('standard', 'standard.staging', 'FINAL_PARTITION.json', 'TIMING.json', 'TERMINAL_STATUS.json')),
                    'UNKNOWN_NOT_REISSUED', 'Missing scientific seal after admission')
            spec, policy, offline = recovery.check_pending(out, auth, cat, ledger)
            if (out/'DELEGATION.json').exists() or (out/'legacy').exists():
                require((out/'legacy/ALL_OUTPUTS_SEALED.json').exists(), 'INCOMPLETE_DELEGATED_RUN',
                        'Delegation reserved and child missing or incomplete. No automatic redispatch.')
                return recovery.finish_delegated(auth, cat, out)
            spec, delegate_empty = build_submission(a, auth, cat, spec, policy, intent, accept_translation,
                                               cfg, out, ledger, offline)
            if delegate_empty:
                # Spend the child allowance outside the child tree before entering it.
                from copy import copy
                from workflow_operations import sync_directory
                require(a.cache is not None, 'UNSUPPORTED_REQUEST', 'Provider cache required for new Maker work')
                exact(out/'DELEGATION.json', recovery.delegation(auth, out, spec))
                sync_directory(out)
                delegated = copy(a)
                delegated.out = out/'legacy'
                ordinary(delegated, recovery.child_request(auth, out, spec))
                return recovery.finish_delegated(auth, cat, out)
        # Timing covers this attempt through science and provider cleanup. It
        # deliberately excludes the final admission and receipt publication.
        if not (out/'TIMING.json').exists():
            exact(out/'TIMING.json', dict(mode='OFFLINE_RECOVERY' if offline else 'LIVE',
                  operation=publication.operation(out), seconds=time.perf_counter()-started,
                  scope='ATTEMPT_THROUGH_CLEANUP', completed_UTC=now()))
        return finish_admission(auth, cat, out, cfg, offline=offline)
    except BaseException as exc:
        # A conflicting retry must never modify an existing completion.
        if not receipt.exists() and not (out/'DELEGATED_COMPLETION.json').exists():
            failures = out/'failures'
            failures.mkdir(exist_ok=True)
            exact(failures/f'{len(list(failures.glob("*.json")))+1:06d}.json',
                  dict(status=getattr(exc,'status','FAILED'), detail=str(exc),
                       submission_sha256=sha((out/'SUBMISSION.json').read_bytes()), failed_UTC=now(),
                       delegation_reserved=(out/'DELEGATION.json').is_file(),
                       delegated_barrier_present=(out/'legacy/ALL_OUTPUTS_SEALED.json').is_file(),
                       traceback=traceback.format_exc(), elapsed_seconds=time.perf_counter()-started,
                       scientific_seal=(out/'maker/CONSTRAINED_SEAL.json').is_file(),
                       reserved_calls=len(ledger.slots), new_generation_retry=False))
        raise


def build_submission(a, auth, cat, spec, policy, intent, accept_translation, cfg, out, ledger, offline):
    """Validate retained work before acquiring a provider. Close before publication."""
    from global_k54.provider import provider
    from pre_maker_translate import translate
    resources = guard = accounting = attempt = None
    if spec is not None and policy is None:
        # A previously accepted empty translation has no constrained calls.
        if accept_translation is not None:
            accept_translation(cat, spec)
        return spec, True
    try:
        if not offline:
            require(a.cache is not None, 'UNSUPPORTED_REQUEST', 'Explicit provider cache required for live work')
            import numpy, scipy, sklearn, subprocess
            require((numpy.__version__, scipy.__version__, sklearn.__version__) == ('2.1.3','1.16.3','1.6.1'),
                    'UNSUPPORTED_REQUEST', 'Pinned numerical versions required')
            gpu = subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader'], text=True).strip()
            require(gpu == 'NVIDIA L4', 'UNSUPPORTED_REQUEST', 'One NVIDIA L4 required for live dispatch')
            folder = out/'provider_attempts'
            folder.mkdir(exist_ok=True)
            attempt = folder/f'{len(list(folder.glob("*.json")))+1:06d}.json'
            owner = sha((out/'SUBMISSION.json').read_bytes())
            exact(attempt, dict(submission_sha256=owner, cleanup='UNKNOWN', started_UTC=now()))
            setup = time.perf_counter()
            try:
                resources, guard, accounting, identity = provider(
                    a.cache, out/'provider'/attempt.stem, calibration=a.calibration)
            except BaseException as exc:
                outcome = getattr(exc, 'steerdec_cleanup', dict(cleanup='UNKNOWN'))
                save(attempt, dict(read(attempt), setup_failed=True, **outcome))
                raise
            model = dict(identity=identity, tokenizer=accounting.identity, calibration=accounting.workflow_binding,
                         runtime=resources.runtime)
            setup_record = out/'setup_attempts'/attempt.name
            exact(setup_record, dict(model=model, seconds=time.perf_counter()-setup,
                                     submission_sha256=owner, attempt=attempt.name))
            save(attempt, dict(read(attempt), setup_sha256=sha(setup_record.read_bytes())))
            if (out/'MODEL_IDENTITY.json').exists():
                prior = read(out/'MODEL_IDENTITY.json')
                require(prior['identity']['identity'] == identity['identity'] and prior['tokenizer'] == accounting.identity
                        and prior['calibration'] == accounting.workflow_binding, 'BINDING_ERROR', 'Provider identity changed')
            else:
                exact(out/'MODEL_IDENTITY.json', model)
        if spec is None:
            spec = translate(intent, cat, out/'translation', resources, guard, accounting, ledger)
            if specmod.delegates(None, spec, cat):
                specmod.ordinary_policy(auth)
                policy = None
            else:
                policy = specmod.choose_policy(auth, spec)
        if intent is not None and accept_translation is not None:
            accept_translation(cat, spec)
        if policy is None:
            return spec, True
        exact(out/'SPECIFICATION.json', spec)
        exact(out/'K_POLICY.json', policy)
        items = runtime.prepare(Path(a.descriptor), out/'maker', policy, a.source_root)
        require(digest(items[0]) == digest(auth['f']) and items[0]['type_ids'] == auth['type_order'],
                'BINDING_ERROR', 'Replayed source features or TYPE order changed')
        build_and_seal(auth, cat, spec, policy, items, resources, guard, accounting, out, cfg, ledger)
        return spec, False
    finally:
        if resources is not None:
            try:
                resources.close()
            except BaseException as exc:
                save(attempt, dict(read(attempt), cleanup='FAILED', cause=str(exc)))
                raise
            save(attempt, dict(read(attempt), cleanup='COMPLETE'))


def main():
    p=argparse.ArgumentParser(description=__doc__, allow_abbrev=False);p.add_argument('mode',choices=['catalog','preview','execute','verify'])
    p.add_argument('--descriptor',type=Path);p.add_argument('--out',type=Path,required=True)
    add_inputs(p);p.add_argument('--source-root',type=Path)
    p.add_argument('--config',type=Path,default=runtime.STANDARD/'metadata/METHOD_CONFIG.json')
    p.add_argument('--provider-data',type=Path,default=runtime.STANDARD/'code');p.add_argument('--cache',type=Path)
    a=p.parse_args()
    request=parse_submission(p,a,a.mode)
    if a.mode!='verify' and a.descriptor is None:p.error('--descriptor is required')
    if a.mode=='verify':
        if (a.out/'DELEGATED_COMPLETION.json').exists() and read(a.out/'DELEGATED_COMPLETION.json')['schema']=='steerdec-delegated-maker-completion-v1.1':
            recovery.old_receipt(a.out/'DELEGATED_COMPLETION.json')
        elif (a.out/'DELEGATED_COMPLETION.json').exists():
            import optimizer_partition as partition
            import user_intent_adapter as bridge
            marker=a.out/'DELEGATED_COMPLETION.json'
            parent = bridge.checked_reference(read(marker)['legacy_parent'], marker)
            require(parent == a.out.resolve()/'DELEGATED_MAKER_PARENT.json',
                    'BINDING_ERROR', 'Delegated parent location')
            descriptor=a.descriptor or bridge.checked_reference(read(parent)['descriptor'],parent)
            auth=partition.authenticate_source(descriptor)
            recovery.verify_delegated(auth,specmod.catalog(auth),a.out)
        else:verify_receipt(a.out/'PRODUCTION_RECEIPT.json')
        print('VERIFIED');return
    runtime.verify()
    if a.mode in ('catalog','preview'):
        import optimizer_partition as partition
        auth=partition.authenticate_source(a.descriptor);cat=specmod.catalog(auth)
        value = cat if a.mode == 'catalog' else preview(auth, cat, request['specification'])
        exact(a.out, value)
        if value.get('status') == 'MAKER_DOMAIN_CONFLICT':
            raise SystemExit('MAKER_DOMAIN_CONFLICT')
        return
    answer=execute(a,**request)
    print(json.dumps(answer,sort_keys=True,default=str),flush=True)

if __name__=='__main__':main()
