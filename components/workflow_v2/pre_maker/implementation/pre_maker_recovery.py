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


def operation(out, submission):
    from global_k54.common import raw
    from workflow_operations import CallLedger, sync_directory
    prior = out/'SUBMISSION.json'
    marker = out/CallLedger.filename
    require(not prior.is_symlink(), 'UNKNOWN_NOT_REISSUED', 'Linked submission')
    if not prior.is_file():
        # save() writes an fsynced sibling before rename. No request may be
        # issued until both final records exist. Accept only the ordered
        # initialization prefix for this exact submission and empty ledger.
        initial = raw(CallLedger.initial(out, submission))
        names = {p.name for p in out.iterdir()}
        allowed = {'execution.lock'}
        if marker.is_file():
            require(not marker.is_symlink() and marker.read_bytes() == initial,
                    'UNKNOWN_NOT_REISSUED', 'Unbound or spent reservations')
            allowed.add(marker.name)
            part, expected = out/'SUBMISSION.json.part', raw(submission)
        else:
            part, expected = out/(marker.name + '.part'), initial
        if part.name in names:
            require(not part.is_symlink() and part.is_file() and expected.startswith(part.read_bytes()),
                    'UNKNOWN_NOT_REISSUED', 'Unidentified initialization fragment')
            allowed.add(part.name)
        require(names <= allowed, 'UNKNOWN_NOT_REISSUED', 'Unbound prior work')
    ledger = CallLedger(out, submission, create=not prior.is_file())
    exact(prior, submission)
    sync_directory(out)
    return ledger


def check_model(out, auth):
    from prepared_input import check_pair
    from workflow_calibration import load
    submission = read(out/'SUBMISSION.json')
    check_pair(auth, {k: submission[k] for k in ('descriptor_sha256', 'manifest_sha256')})
    require(submission['feature_code'] == code_hashes() and
            submission['standard_producer_sha256'] == rt.PINS['standard_manifest_sha256'] and
            submission['config_sha256'] == rt.PINS['method_config_sha256'] and
            submission['calibration'] == load(rt.STANDARD/'code', rt.STANDARD).binding,
            'BINDING_ERROR', 'Producer, source or calibration changed')
    if (out/'MODEL_IDENTITY.json').is_file():
        model = read(out/'MODEL_IDENTITY.json')
        require(model['calibration'] == submission['calibration'], 'BINDING_ERROR', 'Provider data changed')
        return model['identity']['identity']


def plan_binding(out):
    work = out/'maker'
    return dict(submission_sha256=digest(read(out/'SUBMISSION.json')),
                source_receipt_sha256=digest(read(work/'SOURCE_RECEIPT.json')),
                policy_sha256=digest(read(out/'K_POLICY.json')),
                specification_sha256=digest(read(out/'SPECIFICATION.json')),
                plan_sha256=digest(read(work/'PAGE_PLAN.json')))


def verified_translation(out, cat, *, repair=False):
    from pre_maker_translate import validate, payload
    from global_k55.protocol import accepted_call
    from workflow_operations import CallLedger
    submission = read(out/'SUBMISSION.json')
    directory = out/'translation'
    request = payload(submission['intent'], cat)
    CallLedger(out, submission).verify(directory, read(directory/'INTENT.json'))
    model = read(out/'MODEL_IDENTITY.json')['identity']['identity']
    cap = read(directory/'CAPACITY.json')
    require(cap['stage'] == 'translation', 'BINDING_ERROR', 'Translation capacity')
    response = accepted_call(directory, request, cap, cat['catalog_id'], model)
    return validate(directory, request, response, cat, publish=repair)


def check_unissued(directory, request, stage, capacity=None):
    # The dispatcher writes request and capacity before it reserves a call.
    # A surviving prefix must agree before the caller acquires a provider.
    from global_k55.protocol import check_capacity
    if (directory/'REQUEST.json').is_file():
        require(digest(read(directory/'REQUEST.json')) == digest(request),
                'BINDING_ERROR', 'Unissued request changed')
    if (directory/'CAPACITY.json').is_file():
        saved = read(directory/'CAPACITY.json')
        require(capacity is None or saved == capacity, 'BINDING_ERROR', 'Unissued capacity changed')
        capacity = saved
    if capacity is not None:
        require(capacity['stage'] == stage, 'BINDING_ERROR', 'Unexpected call stage')
        check_capacity(request, capacity)


def check_pending(out, auth, cat, ledger):
    """Only an unreserved suffix of the bound operation may still be issued."""
    from global_k55.protocol import accepted_call
    from global_k57.protocol import payload, terms_result
    from workflow_inputs import source_objects
    work = out/'maker'
    model = check_model(out, auth)
    submission = read(out/'SUBMISSION.json')
    import workflow_publication as publication
    for name in publication.failure_history(out):
        failure = read(out/'failures'/name)
        require(not failure['scientific_seal'] and failure['reserved_calls'] <= len(ledger.slots) and
                (not failure['delegation_reserved'] or (out/'DELEGATION.json').is_file()) and
                (not failure['delegated_barrier_present'] or (out/'legacy/ALL_OUTPUTS_SEALED.json').is_file()),
                'UNKNOWN_NOT_REISSUED', 'Earlier failure identifies missing work')
    if ledger.slots:
        publication.provider_history(out)
    reserved = {out/key for key in ledger.slots}
    traces = ('INTENT.json', 'RESPONSE.json', 'ACCEPTED.json', 'OPERATIONAL_FAILURE.json',
              'TRANSPORTED_REQUEST.json', 'VALIDATION.json')
    spent = {d for d in directories(out) if any((d/name).exists() for name in traces)}
    require(reserved == spent and (not reserved or model is not None),
            'UNKNOWN_NOT_REISSUED', 'Reserved calls differ from surviving dispatch evidence')
    for d in reserved:
        require(all((d/name).is_file() for name in ('INTENT.json', 'RESPONSE.json', 'ACCEPTED.json',
                'REQUEST.json', 'CAPACITY.json')) and not (d/'OPERATIONAL_FAILURE.json').exists(),
                'UNKNOWN_NOT_REISSUED', 'Incomplete reserved call at ' + str(d))
    ledger.reconcile(reserved)
    prepared = {d for d in directories(out) if d not in reserved and
                any((d/name).is_file() for name in ('REQUEST.json', 'CAPACITY.json'))}
    delegated = any((out/name).exists() for name in
                    ('legacy', 'DELEGATION.json', 'DELEGATED_COMPLETION.json', 'DELEGATED_MAKER_PARENT.json'))
    constructed = any((out/name).exists() for name in
                      ('constructor_attempts', 'CONSTRUCTED_PARTITION.json', 'standard', 'standard.staging',
                       'FINAL_PARTITION.json', 'PRODUCTION_RECEIPT.json', 'TERMINAL_STATUS.json'))
    started = constructed or any((out/name).exists() for name in
                    ('SPECIFICATION.json', 'K_POLICY.json', 'DISPATCH_PLAN.json', 'maker'))
    translated = out/'translation' in reserved
    if submission['intent'] is not None:
        require(translated or not (started or delegated or reserved), 'UNKNOWN_NOT_REISSUED',
                'Downstream evidence requires the original translation')
        if not translated:
            sm.constrained_domain(auth)
            from pre_maker_translate import payload as translation_payload
            require(prepared <= {out/'translation'}, 'UNKNOWN_NOT_REISSUED', 'Unbound pending call')
            check_unissued(out/'translation', translation_payload(submission['intent'], cat), 'translation')
            return None, None, False
        spec = verified_translation(out, cat, repair=not (work/'CONSTRAINED_SEAL.json').exists()
                                    and not delegated)
        reserved.remove(out/'translation')
    else:
        require(not translated and out/'translation' not in prepared, 'BINDING_ERROR', 'Unexpected translation')
        spec = sm.compile_spec(submission['structured'], cat)
    if sm.delegates(None, spec, cat):
        sm.ordinary_policy(auth)
        require(translated and not (started or reserved or prepared), 'BINDING_ERROR', 'Conflicting delegation')
        if delegated:
            require((out/'DELEGATION.json').is_file() and (out/'legacy').is_dir(),
                    'UNKNOWN_NOT_REISSUED', 'Delegation evidence survived without its reservation or child')
            verify_delegation(auth, out, spec)
        return spec, None, False
    require(not delegated, 'BINDING_ERROR', 'Unexpected delegated operation')
    policy = sm.choose_policy(auth, spec)
    for name, value in (('SPECIFICATION.json', spec), ('K_POLICY.json', policy)):
        if (out/name).exists():
            require(read(out/name) == value, 'BINDING_ERROR', 'Request changed: ' + name)
    later = constructed or any((work/name).exists() for name in
            ('K_DECISION.json', 'L0.npy', 'CONSTRUCTION_RECEIPT.json', 'CONSTRAINED_SEAL.json'))
    after_pages = later or (work/'K').exists() or any((work/name).exists() for name in
            ('TERM_DECISIONS.json', 'CONCERN_RESULTS.json', 'PREPARED_A.npy', 'PREPARED_A.json',
             'K_PROFILE.json', 'K_PROFILE_RECEIPT.json', 'K_CAPACITY.json'))
    if not (out/'DISPATCH_PLAN.json').exists():
        require(not (reserved or prepared or after_pages), 'UNKNOWN_NOT_REISSUED', 'Missing bound page plan')
        return spec, policy, False
    require(read(out/'DISPATCH_PLAN.json') == plan_binding(out), 'BINDING_ERROR', 'Page plan changed')
    require(model is not None, 'UNKNOWN_NOT_REISSUED', 'Bound plan without model evidence')
    source = auth['f']
    objects = source_objects(work, source)
    plan = read(work/'PAGE_PLAN.json')
    blocks = {b['TYPE']: b for b in objects['CAPSULES']['blocks']}
    require(plan['eligible_TYPEs'] == [h for h,b in blocks.items() if b['allowed_terms']] ==
            [h for page in plan['pages'] for h in page['targets']] and
            plan['NO_SOURCE_TERMS'] == [h for h,b in blocks.items() if not b['allowed_terms']],
            'BINDING_ERROR', 'Page plan coverage changed')
    pending = False
    results = []
    terms = {h: dict(terms=[], status='NO_SOURCE_TERMS', reason='NO_ALLOWED_SOURCE_TERMS',
                     discarded_elements=[], duplicates_removed=[], truncated_valid_set=False)
             for h in plan['NO_SOURCE_TERMS']}
    for index, page in enumerate(plan['pages'], 1):
        directory = work/'concern'/f'page_{index:03d}'
        group = [blocks[h] for h in page['targets']]
        request = payload(group)
        require(page['request'] == request and page['request_sha256'] == digest(request) and
                page['blocks_sha256'] == digest(group) and page['capacity']['stage'] == 'concern',
                'BINDING_ERROR', 'Planned concern request changed')
        if directory not in reserved:
            check_unissued(directory, request, 'concern', page['capacity'])
            prepared.discard(directory)
            pending = True
            continue
        require(not pending, 'UNKNOWN_NOT_REISSUED', 'Gap before a spent page')
        reserved.remove(directory)
        reply = accepted_call(directory, request, page['capacity'], digest(source), model)
        validation = terms_result(reply['response'], group)
        terms.update(validation['by_TYPE'])
        row = dict(page=index, targets=page['targets'], request_sha256=digest(request),
                   response_sha256=digest(reply['response']), validation=validation)
        if (directory/'VALIDATION.json').is_file():
            require(read(directory/'VALIDATION.json') == row, 'BINDING_ERROR', 'Concern validation changed')
        results.append(row)
    require(not pending or not after_pages, 'UNKNOWN_NOT_REISSUED', 'Missing completed concern pages')
    for name, value in (('TERM_DECISIONS.json', terms), ('CONCERN_RESULTS.json', results)):
        if (work/name).exists():
            require(read(work/name) == value, 'BINDING_ERROR', 'Retained concern results changed')
    model_k = policy['chosen_K'] is None
    require(not prepared or (model_k and prepared == {work/'K'}), 'UNKNOWN_NOT_REISSUED',
            'Pending call outside the page plan or K policy')
    require(model_k or not ((work/'K').exists() or (work/'K_CAPACITY.json').exists()),
            'BINDING_ERROR', 'Model dispatch evidence for fixed K')
    require(not reserved or (model_k and reserved == {work/'K'}), 'UNKNOWN_NOT_REISSUED',
            'Unplanned calls or model K outside the policy')
    require(not later or not model_k or reserved, 'UNKNOWN_NOT_REISSUED', 'Missing model K acceptance')
    if after_pages:
        # Inspect or repair retained pairs while still offline. A valid pair
        # bypasses both affinity construction and the eigensolver on resume.
        from workflow_inputs import OBJECTS
        items = [objects[key] for key in OBJECTS]
        a, profile = prepared_profile(work, items, terms, policy, spec)
        if model_k and not reserved:
            capacity = read(work/'K_CAPACITY.json') if (work/'K_CAPACITY.json').is_file() else None
            check_unissued(work/'K', rt.k_payload(profile), 'K', capacity)
    if reserved:
        request = rt.k_payload(profile)
        cap = read(work/'K_CAPACITY.json')
        require(cap['stage'] == 'K', 'BINDING_ERROR', 'K capacity changed')
        reply = accepted_call(work/'K', request, cap, digest(source), model)
        decision = rt.k_result(reply['response'], policy)
        decision.update(request_sha256=digest(request), response_sha256=digest(reply['response']))
    elif not model_k:
        decision = dict(valid=True, chosen_K=policy['chosen_K'], origin=policy['origin'], reason=None, domain=policy)
    if (work/'K_DECISION.json').exists():
        saved = read(work/'K_DECISION.json')
        require(all(saved[k] == v for k,v in decision.items()) and
                saved['A_sha256'] == sha(a.tobytes()) and saved['profile_sha256'] == digest(profile) and
                saved['specification_sha256'] == digest(spec), 'BINDING_ERROR', 'K decision changed')
    return spec, policy, not pending and (not model_k or bool(reserved))


def retain_array(path, array):
    """Preserve existing bytes. Incomplete temporary writes never become inputs."""
    from tempfile import NamedTemporaryFile
    import numpy as np
    from workflow_inputs import matrix
    from workflow_operations import sync_directory
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', delete=False) as stream:
            np.save(stream, array, allow_pickle=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name, path)
        sync_directory(path.parent)
    info = dict(sha256=sha(array.tobytes()), shape=list(array.shape), dtype=str(array.dtype))
    matrix(path, len(array), info)


def prepared_profile(work, items, terms, policy, spec):
    """Repair a split write only from checked inputs, without inventing timing."""
    from global_k57.features import combine
    from workflow_inputs import OBJECTS, prepared_pair
    import time
    source, _, pool, vocabulary, capsules, calibration = items
    path = work/'PREPARED_A.npy'
    meta = work/'PREPARED_A.json'
    profile_path, receipt_path = work/'K_PROFILE.json', work/'K_PROFILE_RECEIPT.json'
    objects = dict(zip(OBJECTS, items))
    if all(p.is_file() for p in (path, meta, profile_path, receipt_path)):
        a, _, profile, receipt = prepared_pair(work, source, objects, terms)
        check_restrictions(profile, receipt, spec, policy)
        return a, profile
    tick = time.perf_counter()
    a, _, features = combine(source, vocabulary, {h:t['terms'] for h,t in terms.items()}, calibration)
    prepared = dict(features=features, source_features_sha256=digest(source),
                    term_decisions_sha256=digest(terms), canonical_source_order_sha256=digest(source['type_ids']),
                    K_independent=True, seconds=None if path.exists() else time.perf_counter()-tick)
    if meta.exists():
        prepared['seconds'] = read(meta)['seconds']
    retain_array(path, a)
    exact(meta, prepared)
    profile, receipt = rt.profile(source, pool, capsules, terms, a, features, policy, spec)
    if receipt_path.exists() or profile_path.exists():
        old = read(receipt_path) if receipt_path.exists() else {}
        for key in ('created_UTC', 'profile_seconds', 'profile_cpu_seconds'):
            receipt[key] = old.get(key)
        for key in ('seconds', 'cpu_seconds'):
            receipt['spectrum'][key] = old.get('spectrum', {}).get(key)
    exact(profile_path, profile)
    exact(receipt_path, receipt)
    prepared_pair(work, source, objects, terms)
    check_restrictions(profile, receipt, spec, policy)
    return a, profile


def check_restrictions(profile, receipt, spec, policy):
    restrictions = profile['header']['user_restrictions']
    require(profile['header']['domain'] == rt.domain_view(policy) and
            receipt['effective_allowed_K'] == policy['allowed_K'] and
            receipt['constrained_TYPE_mapping'] == restrictions['constrained_TYPE_mapping'] and
            restrictions['specification_sha256'] == digest(spec) and
            restrictions['k_clauses'] == spec['k_clauses'] and
            restrictions['required_services'] == spec['services'] and restrictions['rules'] == spec['rules'],
            'BINDING_ERROR', 'Constrained K profile')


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
    from workflow_operations import CallLedger
    require(read(out/'DISPATCH_PLAN.json') == plan_binding(out), 'BINDING_ERROR', 'Dispatch plan changed')
    pages = concern_receipts(work, source, model)
    expected = {work/name for name in pages}
    if submission['intent'] is not None:
        expected.add(out/'translation')
    if policy['chosen_K'] is None:
        expected.add(work/'K')
    CallLedger(out, submission).reconcile(expected)
    require(expected == {d for d in directories(out) if (d/'ACCEPTED.json').exists()},
            'BINDING_ERROR', 'Unplanned or missing accepted calls')
    if policy['chosen_K'] is None:
        request = rt.k_payload(read(work/'K_PROFILE.json'))
        cap = read(work/'K_CAPACITY.json')
        require(cap['stage'] == 'K', 'BINDING_ERROR', 'K capacity stage')
        call = accepted_call(work/'K', request, cap, digest(source), model)
        require(decision['request_sha256'] == digest(request) and
                decision['response_sha256'] == digest(call['response']) and
                all(decision[k] == v for k,v in rt.k_result(call['response'], policy).items()),
                'BINDING_ERROR', 'Constrained K response changed')
    else:
        require(not (work/'K').exists() and decision['chosen_K'] == policy['chosen_K'] and decision['origin'] == policy['origin'] and
                decision['domain'] == policy and decision['valid'] is True, 'BINDING_ERROR', 'Fixed K changed')


def delegation(auth, out, spec):
    import workflow_publication as publication
    return dict(form='translated_empty', submission_sha256=digest(read(out/'SUBMISSION.json')),
                specification_sha256=digest(spec), destination=str(out/'legacy'),
                K_policy=sm.ordinary_policy(auth),
                provider_history=publication.provider_history(out),
                earlier_failures=publication.failure_history(out))


def verify_delegation(auth, out, spec):
    from workflow_operations import CallLedger
    CallLedger(out, read(out/'SUBMISSION.json')).reconcile([out/'translation'])
    saved = read(out/'DELEGATION.json')
    expected = delegation(auth, out, spec)
    failures = expected['earlier_failures']
    prior = saved['earlier_failures']
    # A failure during child delivery can follow the immutable reservation.
    require(isinstance(prior, dict) and prior == dict(list(failures.items())[:len(prior)]) and
            saved == dict(expected, earlier_failures=prior) and not (out/'legacy').is_symlink(),
            'BINDING_ERROR', 'Delegation or parent history changed')


def child_request(auth, out, spec):
    from prepared_input import check_pair
    verify_delegation(auth, out, spec)
    return dict(form='translated_empty', submission_sha256=digest(read(out/'SUBMISSION.json')),
                specification_sha256=digest(spec), delegation_sha256=sha((out/'DELEGATION.json').read_bytes()),
                prepared_input=dict(source=check_pair(auth), scientific_binding=auth['d']['scientific_binding']))


DELEGATED_SCHEMA = 'steerdec-delegated-maker-completion-v2.3'


def delegated_record(auth, cat, out, *, publish_parent=False):
    """The writer and reader derive one receipt from the original parent and sealed child."""
    import optimizer_partition as partition
    import user_intent_adapter as bridge
    import workflow_publication as publication
    from baseline_maker_v1.completion import authenticate
    check_model(out, auth)
    submission = read(out/'SUBMISSION.json')
    require(submission['version'] == publication.VERSION and submission['structured'] is None and
            isinstance(submission['intent'], str) and submission['intent'].strip() and
            read(out/'CATALOG.json') == cat == sm.catalog(auth) and
            not any((out/name).exists() for name in ('maker', 'SPECIFICATION.json', 'K_POLICY.json',
                    'DISPATCH_PLAN.json', 'CONSTRUCTED_PARTITION.json', 'PRODUCTION_RECEIPT.json')),
            'BINDING_ERROR', 'Delegated source or conflicting constrained work')
    spec = verified_empty_translation(out, cat)
    request = child_request(auth, out, spec)
    child = out/'legacy'
    base = child/'current_monolith'
    marker = out/'DELEGATED_COMPLETION.json'
    parent_path = out/'DELEGATED_MAKER_PARENT.json'
    require(base.resolve() == base and not marker.is_symlink() and not parent_path.is_symlink(),
            'BINDING_ERROR', 'Delegated child or parent location')
    # Authenticate the request and its exact producing release before even
    # constructing the prospective parent, including on offline recovery.
    result = authenticate(auth['descriptor'], base, 'current_monolith')
    method = result['method']
    require(result['base'] == base and method['request'] == request and
            method['producer_sha256'] == rt.PINS['standard_manifest_sha256'] and
            method['calibration'] == submission['calibration'] and
            method['config_sha256'] == digest(read(rt.STANDARD/'metadata/METHOD_CONFIG.json')) and
            method['runs'] == [dict(run_id='current_monolith', pass_name='primary')],
            'BINDING_ERROR', 'Delegated Maker belongs to a different invocation')
    if publish_parent and not parent_path.exists():
        bridge.make_maker_manifest(auth['descriptor'], base, parent_path)
    parent = bridge.load_parent(parent_path)
    require(parent['path'] == parent_path and parent['kind'] == 'ORIGINAL_MAKER_BASELINE' and
            parent['auth']['base'] == base and parent['auth']['descriptor'] == auth['descriptor'] and
            parent['auth']['completion'] == result['completion'] and parent['auth']['method']['request'] == request and
            [r['id'] for r in parent['entities']] == auth['type_order'],
            'BINDING_ERROR', 'Delegated Maker parent does not identify this child')

    history = publication.provider_history(out)
    failures = publication.failure_history(out)
    paths = [out/name for name in ('DELEGATION.json', 'CALL_RESERVATIONS.json', 'SUBMISSION.json',
             'CATALOG.json', 'MODEL_IDENTITY.json', 'DELEGATED_MAKER_PARENT.json')]
    paths.extend(child/name for name in ('CALL_RESERVATIONS.json', 'ALL_OUTPUTS_SEALED.json',
                 'METHOD_FREEZE.json', 'MODEL_IDENTITY.json', 'DISPATCH_FREEZE.json', 'PREFLIGHT_CAPACITY.json'))
    paths.extend(p for p in sorted(base.rglob('*')) if p.is_file() and p.suffix in ('.json', '.npy'))
    paths.extend(out/'translation'/name for name in ('INTENT.json', 'CAPACITY.json', 'REQUEST.json',
                 'RESPONSE.json', 'ACCEPTED.json', 'TRANSPORTED_REQUEST.json', 'VALIDATION.json'))
    for folder in ('provider_attempts', 'setup_attempts', 'failures'):
        paths.extend(out/folder/name for name in (failures if folder == 'failures' else history[folder]))
    require(all(p.resolve() == p for p in paths), 'BINDING_ERROR', 'Redirected delegation evidence')
    status = ('SUCCESS_DELEGATED' if not failures and history['cleanup'] == ['COMPLETE']
              else 'COMPLETED_DELEGATED_WITH_HISTORY')
    return record(dict(schema=DELEGATED_SCHEMA, version=publication.VERSION, status=status,
        child_status='BASELINE_SEALED_SUCCESS', parent_provider=history, parent_failures=failures,
        project=partition.project_identity(auth), catalog_id=cat['catalog_id'], feature_code=code_hashes(),
        standard_producer_sha256=rt.PINS['standard_manifest_sha256'], native_revision_id=parent['revision_id'],
        legacy_parent=bridge.reference(parent_path, marker), unique_baselines=1,
        artifacts={p.relative_to(out).as_posix(): bridge.reference(p, marker) for p in paths}))


def finish_delegated(auth, cat, out):
    out = Path(out).resolve()
    marker = out/'DELEGATED_COMPLETION.json'
    if not marker.exists():
        prospective = delegated_record(auth, cat, out, publish_parent=True)
        exact(marker, prospective)
    return verify_delegated(auth, cat, out)


def verify_delegated(auth, cat, out):
    out = Path(out).resolve()
    marker = out/'DELEGATED_COMPLETION.json'
    saved = checked(marker, DELEGATED_SCHEMA)
    require(digest(saved) == digest(delegated_record(auth, cat, out)),
            'BINDING_ERROR', 'Delegated receipt or parent history mismatch')
    return saved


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
    from workflow_inputs import retained
    work=out/'maker';marker=work/'CONSTRAINED_SEAL.json'
    verify_calls(out, cat, auth['f'], spec, policy, decision)
    retained(work, auth['f'], decision)
    names=['PAGE_PLAN.json','CAPSULES.json','CONCERN_RESULTS.json','SOURCE_FEATURES.json','SOURCE_RECEIPT.json','TERM_DECISIONS.json','PREPARED_A.json','PREPARED_A.npy',
           'L0.npy','SOURCE_CALIBRATION.json','K_PROFILE.json','K_PROFILE_RECEIPT.json','K_DECISION.json','CONSTRUCTION_RECEIPT.json']
    from workflow_inputs import OBJECTS
    paths={n:work/n for n in names}
    paths.update({key+'.json':work/(key+'.json') for key in OBJECTS})
    for name in ('DISPATCH_PLAN.json','CALL_RESERVATIONS.json'):
        paths[name] = out/name
    if policy['chosen_K'] is None:
        paths['K_CAPACITY.json'] = work/'K_CAPACITY.json'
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
    import optimizer_partition as partition
    from pre_maker_construct import VERSION
    work=out/'maker';seal=checked(work/'CONSTRAINED_SEAL.json','steerdec-constrained-maker-seal-v2')
    spec=read(out/'SPECIFICATION.json');policy=read(out/'K_POLICY.json');decision=read(work/'K_DECISION.json')
    from workflow_publication import draft
    trace=read(work/'CONSTRUCTION_RECEIPT.json')
    envelope=read(out/'CONSTRUCTED_PARTITION.json')
    public=envelope['payload']
    require(envelope == draft(out, public), 'BINDING_ERROR', 'Constrained draft identity')
    source=read(work/'SOURCE_FEATURES.json')
    require(seal['status'] == 'SEALED_BEFORE_EVALUATION' and seal['unique_baselines'] == 1 and
        seal['project']==partition.project_identity(auth) and seal['catalog_id']==cat['catalog_id'] and
        seal['canonical_source_order_sha256']==digest(auth['type_order']) and source['type_ids']==auth['type_order'] and
        source['source_binding']==auth['f']['source_binding'] and seal['config_sha256']==digest(cfg),'BINDING_ERROR','Sealed source/configuration changed')
    require(spec==sm.compile_spec(spec,cat) and digest(policy)==digest(sm.choose_policy(auth,spec)) and
        seal['specification_sha256']==digest(spec) and seal['policy_sha256']==digest(policy) and
        seal['K_decision_sha256']==digest(decision) and decision['chosen_K'] in policy['allowed_K'],
        'BINDING_ERROR','Sealed request/K binding')
    require(seal['construction_sha256']==digest(trace) and trace['version']==VERSION and
        trace['minimum']==policy['mass_limits']['minimum'] and trace['capacity']==policy['mass_limits']['maximum'] and
        all(trace['minimum'] <= len(core) <= trace['capacity'] for core in trace['final_cores']) and
        seal['partition_sha256']==digest(public) and seal['rules_sha256']==digest(spec['rules']),
        'BINDING_ERROR','Sealed constructor/partition binding')
    from workflow_inputs import retained
    check_model(out, auth)
    retained(work, source, decision)
    profile = read(work/'K_PROFILE.json')
    receipt = read(work/'K_PROFILE_RECEIPT.json')
    check_restrictions(profile, receipt, spec, policy)
    require(decision['specification_sha256'] == digest(spec), 'BINDING_ERROR', 'Constrained K spec')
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
