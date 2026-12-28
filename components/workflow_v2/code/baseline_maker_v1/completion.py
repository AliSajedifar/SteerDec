"""Single source of Maker completion for publication, selection and readback."""
from collections import Counter
from pathlib import Path

from global_k54.common import read, digest, sha, require
from prepared_input import admit, check_features, pair
from release_view import maker_identity

SEALED = {
    'BASELINE.json': 'baseline_sha256',
    'BASELINE_EXPORT.json': 'export_sha256',
    'CONSUMER_HANDOFF.json': 'handoff_sha256',
    'EXPORT_VALIDATION.json': 'validation_sha256',
    'CONSTRUCTION_RECEIPT.json': 'construction_sha256',
    'SOURCE_FEATURES.json': 'source_features_sha256',
    'SOURCE_CALIBRATION.json': 'calibration_sha256',
    'K_DECISION.json': 'K_decision_sha256',
    'TERM_DECISIONS.json': 'term_decisions_sha256',
}


def concern_receipts(base, source, model):
    """The validated page sequence must reproduce every persisted term decision."""
    from global_k55.protocol import accepted_call
    from global_k57.protocol import payload, terms_result
    plan = read(base/'PAGE_PLAN.json')
    paths = {}
    decisions = read(base/'CONCERN_RESULTS.json')
    blocks = {b['TYPE']: b for b in read(base/'CAPSULES.json')['blocks']}
    targets = [key for key, block in blocks.items() if block['allowed_terms']]
    empty = [key for key, block in blocks.items() if not block['allowed_terms']]
    require(len(decisions) == len(plan['pages']) and
            plan['eligible_TYPEs'] == targets == [h for page in plan['pages'] for h in page['targets']] and
            plan['NO_SOURCE_TERMS'] == empty, 'CONCERN_PAGE_COVERAGE')
    terms = {h: dict(terms=[], status='NO_SOURCE_TERMS', reason='NO_ALLOWED_SOURCE_TERMS',
                     discarded_elements=[], duplicates_removed=[], truncated_valid_set=False) for h in empty}
    for index, (page, result) in enumerate(zip(plan['pages'], decisions), 1):
        directory = base/'concern'/f'page_{index:03d}'
        group = [blocks[h] for h in page['targets']]
        request = payload(group)
        require(page['capacity']['stage'] == 'concern' and page['request'] == request and page['request_sha256'] == digest(request) and
                page['blocks_sha256'] == digest(group), 'CONCERN_REQUEST_CHANGED')
        receipt = accepted_call(directory, request, page['capacity'], digest(source), model)
        validation = terms_result(receipt['response'], group)
        terms.update(validation['by_TYPE'])
        require(result == read(directory/'VALIDATION.json') == dict(
                page=index, targets=page['targets'], request_sha256=digest(request),
                response_sha256=digest(receipt['response']), validation=validation), 'PAGE_ACCEPTANCE_BINDING')
        paths[directory.relative_to(base).as_posix()] = digest(read(directory/'ACCEPTED.json'))
    require(terms == read(base/'TERM_DECISIONS.json'), 'CONCERN_DECISIONS_CHANGED')
    return paths


def accepted_pages(base, source, model):
    from global_k54.protocol import bounds
    from global_k55.protocol import accepted_call
    from global_k58.protocol import k_payload, k_result
    paths = concern_receipts(base, source, model)
    request = k_payload(read(base/'K_PROFILE.json'))
    cap = read(base/'K_CAPACITY.json')
    require(cap['stage'] == 'K', 'K_CAPACITY_STAGE')
    receipt = accepted_call(base/'K', request, cap, digest(source), model)
    decision = read(base/'K_DECISION.json')
    expected = k_result(receipt['response'], bounds(source['N']))
    require(all(decision[key] == value for key, value in expected.items()) and
            decision['request_sha256'] == digest(request) and
            decision['raw_response_sha256'] == digest(receipt['response']), 'K_ACCEPTANCE_BINDING')
    paths['K'] = digest(read(base/'K/ACCEPTED.json'))
    return paths


def subject(descriptor, base, run_id):
    """Check all sealed outputs, including exports and post-seal work, before success."""
    bundle = admit(descriptor)
    descriptor, d, base = bundle['descriptor'], bundle['d'], Path(base).resolve()
    require(base.name == run_id and run_id not in ('', '.', '..'), 'SUBJECT_DIRECTORY_MISMATCH')
    seal = read(base/'FINAL_SEAL.json')
    require(seal['status'] == 'SEALED_BEFORE_EVALUATION', 'SEALED_BASELINE_REQUIRED')
    values = {name: read(base/name) for name in SEALED}
    for name, field in SEALED.items():
        require(digest(values[name]) == seal[field], 'SEALED_OUTPUT_DRIFT:' + name)
    b,h,f=values['BASELINE.json'],values['CONSUMER_HANDOFF.json'],values['SOURCE_FEATURES.json']
    require(b['descriptor_sha256']==f['descriptor_sha256']==sha(descriptor.read_bytes()),'DESCRIPTOR_BASELINE_MISMATCH')
    require(b['source_binding']==f['source_binding']==d['scientific_binding']==h['provenance']['source_binding'],'SOURCE_BINDING')
    require(b['source_preparation_id']==f['input_id']==d['preparation_id'],'PREPARATION_ID')
    require(b['type_order']==f['type_ids']==h['configuration']['entity_ids'],'EXACT_TYPE_ORDER')
    require(b['type_order_sha256']==digest(b['type_order']) and b['source_features_sha256']==digest(f),'TYPE_FEATURE_BINDING')
    n,k=b['N'],b['chosen_K'];services=h['configuration']['service_ids'];owners=h['assignment']
    require(n==f['N']==h['N']==len(b['type_order']) and len(set(b['type_order']))==n,'TYPE_COVERAGE')
    require(type(k) is int and 3 <= k <= min(30,n), 'MAKER_K_DOMAIN')
    require(k==b['occupied_K']==h['chosen_K']==h['occupied_K']==h['configuration']['num_services']==len(services),'OCCUPIED_K')
    require(services==[f'S{i:02d}' for i in range(1,k+1)],'MAKER_LABELS')
    require(len(owners)==n and [r['entity_id'] for r in owners]==b['type_order'],'LABELLED_TYPE_AXIS')
    require([services.index(r['service_id']) for r in owners]==b['canonical_assignment'],'LOSSLESS_LABELLED_ROUNDTRIP')
    require(digest(b['canonical_assignment'])==b['canonical_partition_hash']==h['canonical_partition_hash']==seal['canonical_partition_hash'],'PARTITION_BINDING')
    counts=Counter(r['service_id'] for r in owners)
    require(set(counts)==set(services) and min(counts.values())>0 and max(counts.values())<=n//2,'NATIVE_MASS_BOUNDS')
    require([counts[s] for s in services]==b['sizes_in_service_order'],'SERVICE_COUNTS')
    producer=base.parent;model=read(producer/'MODEL_IDENTITY.json');dispatch=read(producer/'DISPATCH_FREEZE.json')
    require(b['model_identity_sha256']==digest(model)==dispatch['model_identity_sha256'],'ACTUAL_MAKER_MODEL_BINDING')
    require(dispatch['all_dispatch_namespaces_initially_empty'] and not dispatch['historical_results_opened'],'MAKER_DISPATCH_PROVENANCE')
    receipt = read(base/'SOURCE_RECEIPT.json')
    check_features(bundle, f, receipt)
    exported = values['BASELINE_EXPORT.json']
    require(all(b[key] == exported[key] == value for key, value in h['provenance'].items()) and
            h['configuration']['constraints'] == [] and
            exported['services'] == [dict(id=s, name='Service ' + s[1:], TYPE_count=counts[s]) for s in services] and
            exported['type_order'] == b['type_order'] and exported['N'] == n and
            exported['source_preparation_id'] == d['preparation_id'] and
            exported['descriptor_sha256'] == b['descriptor_sha256'] and
            exported['source_features_sha256'] == b['source_features_sha256'] and
            exported['assignment'] == owners and exported['configuration'] == h['configuration'] and
            exported['source_binding'] == d['scientific_binding'] and
            exported['canonical_partition_hash'] == seal['canonical_partition_hash'] and
            exported['chosen_K'] == exported['occupied_K'] == k and
            exported['service_counts'] == h['service_counts'] == dict(counts) and
            exported['validation_status'] == b['export_status'] == h['validation_status'] ==
            values['EXPORT_VALIDATION.json']['status'] == 'SCHEMA_AND_ASSIGNMENT_VALIDATED', 'EXPORT_BINDING')
    timing = read(base/'RUN_TIMING.json')
    require(timing['sealed_UTC'] == seal['sealed_UTC'] and
            timing['started_UTC'] <= timing['sealed_UTC'] and
            0 <= timing['concern_dispatch_and_validation_seconds'] <= timing['concerns_to_seal_seconds'],
            'POST_SEAL_TIMING_MISMATCH')
    method = read(producer/'METHOD_FREEZE.json')
    require(dispatch['method_freeze_sha256'] == digest(method) and method['runs'] == dispatch['runs'] and
            method['source_inputs'][run_id]['source_features_sha256'] == digest(f) and
            dispatch['page_plan_hashes'][run_id] == digest(read(base/'PAGE_PLAN.json')) and
            method['config_sha256'] == b['method_config_sha256'], 'MAKER_METHOD_BINDING')
    identity = maker_identity(method)
    require(b['construction_receipt_sha256'] == seal['construction_sha256'] and
            b['code_sha256'] == seal['code_sha256'] == values['CONSTRUCTION_RECEIPT.json']['code_sha256'] and
            b['K_decision_sha256'] == seal['K_decision_sha256'] and
            b['term_decisions_sha256'] == seal['term_decisions_sha256'] and
            b['calibration_sha256'] == seal['calibration_sha256'] and
            k == values['K_DECISION.json']['chosen_K'], 'MAKER_CONSTRUCTION_BINDING')
    from workflow_inputs import retained
    inputs = retained(base, f, values['K_DECISION.json'], baseline=b, seal=seal,
                      provenance=method['source_inputs'][run_id])
    evidence = dict(seal_sha256=digest(seal), timing_sha256=digest(timing),
                    method_sha256=digest(method), dispatch_sha256=digest(dispatch),
                    source_receipt_sha256=digest(receipt), producer_sha256=identity)
    if 'producer_sha256' in method:
        from workflow_calibration import verify_binding, load
        verify_binding(method['calibration'], method['code_hashes'])
        # Supported Maker profiles share the exact tokenizer evidence. Check
        # the full request set, including when a standard reader imports Maker.
        require(method['calibration'] == load(Path(__file__).resolve().parents[1]).binding,
                'MAKER_CALIBRATION_INVENTORY_CHANGED')
        provenance = method['source_inputs'][run_id]
        require(provenance['source'] == pair(bundle) and model['calibration'] == method['calibration'],
                'MAKER_INPUT_OR_CALIBRATION_CHANGED')
        if 'prepared_input' in method['request']:
            request = method['request']['prepared_input']
            require(request['source'] == pair(bundle) and request['scientific_binding'] == d['scientific_binding'],
                    'ACCEPTED_MAKER_INPUT_CHANGED')
        require(provenance['capsules_sha256'] == digest(read(base/'CAPSULES.json')) and
                provenance['calibration_sha256'] == b['calibration_sha256'] and
                provenance['vocabulary_sha256'] == b['vocabulary_sha256'] and
                b['code_sha256'] == {name.split('/')[-1]: value for name, value in method['code_hashes'].items()
                                     if name.startswith('baseline_maker_v1/') and name.endswith('.py')
                                     and name.count('/') == 1} and
                method['code_hashes']['global_k62/construct.py'] == b['constructor_sha256'],
                'MAKER_IMPLEMENTATION_OR_FEATURES_CHANGED')
        from workflow_operations import CallLedger
        pages = accepted_pages(base, f, model['identity']['identity'])
        ledger = CallLedger(producer, method)
        evidence['reservations'] = ledger.reconcile([base/name for name in pages], under=base)
        evidence['accepted_pages'] = pages
        evidence['retained'] = inputs
    return dict(bundle, base=base, b=b, h=h, f=f, seal=seal,
                dispatch=dispatch, method=method, evidence=evidence)


def dispatch_counts(root, keys):
    """Reservations without a returned request cannot prove a physical count."""
    counts = {}
    from workflow_operations import CallLedger
    reserved_paths = set()
    if (root/'METHOD_FREEZE.json').is_file():
        ledger = CallLedger(root, read(root/'METHOD_FREEZE.json'))
        reserved_paths = {root/key for key in ledger.slots}
    for kind in ('K', 'concern'):
        folders = [root/key/'K' for key in keys] if kind == 'K' else [
            page for key in keys for page in (root/key/'concern').glob('page_*')]
        reserved = {p for p in folders if (p/'INTENT.json').is_file()}
        reserved.update(p for p in reserved_paths if (p.name == 'K') == (kind == 'K'))
        returned = {p for p in folders if (p/'RESPONSE.json').is_file()}
        accepted = {p for p in folders if (p/'ACCEPTED.json').is_file()}
        counts['reserved_' + kind + '_calls'] = len(reserved)
        counts['returned_' + kind + '_responses'] = len(returned)
        counts['accepted_' + kind + '_responses'] = len(accepted)
        counts['actual_' + kind + '_calls'] = len(returned) if reserved == returned else None
    return counts


def authenticate(descriptor, base, run_id, *, barrier=None, single=True):
    """The prospective barrier and its persisted form must satisfy the same rule."""
    base = Path(base).resolve()
    if barrier is None:
        barrier = read(base.parent/'ALL_OUTPUTS_SEALED.json')
    terminal = read(base/'TERMINAL_STATUS.json')
    require(terminal.get('status') == 'SEALED' and not terminal.get('cause') and
            not terminal.get('traceback') and barrier.get('status') == 'COMPLETE',
            'MAKER_INVOCATION_NOT_COMPLETE')
    auth = subject(descriptor, base, run_id)
    seal, dispatch = auth['seal'], auth['dispatch']
    keys = [row['run_id'] for row in dispatch['runs']]
    require(len(keys) == len(set(keys)) and run_id in keys and (not single or keys == [run_id]) and
            type(barrier['run_count']) is int and type(barrier['final_baselines']) is int and
            barrier['run_count'] == barrier['final_baselines'] == len(keys) and
            set(barrier['terminals']) == set(barrier['seals']) == set(keys), 'MAKER_BARRIER_SUBJECTS')
    require(barrier['terminals'][run_id] == terminal and barrier['seals'][run_id] == seal and
            terminal['seal_sha256'] == digest(seal), 'TERMINAL_BARRIER_SEAL_MISMATCH')
    require(not barrier.get('failures') and set(dispatch['page_plan_hashes']) == set(keys) and
            set(auth['method']['source_inputs']) == set(keys), 'MAKER_INVOCATION_CONFLICT')
    expected = dict(K=len(keys), concern=sum(len(read(base.parent/key/'PAGE_PLAN.json')['pages']) for key in keys))
    for kind, count in expected.items():
        field = 'actual_' + kind + '_calls'
        require(type(barrier[field]) is int and barrier[field] == count, 'MAKER_CALL_COUNT:' + kind)
    if 'producer_sha256' in auth['method']:
        from workflow_operations import CallLedger
        ledger = CallLedger(base.parent, auth['method'])
        planned = [base.parent/key/'K' for key in keys]
        for key in keys:
            pages = read(base.parent/key/'PAGE_PLAN.json')['pages']
            planned.extend(base.parent/key/'concern'/f'page_{i+1:03d}' for i in range(len(pages)))
        ledger.reconcile(planned)
        counts = dispatch_counts(base.parent, keys)
        require(barrier['failures'] == [] and all(barrier[k] == v for k,v in counts.items()) and
                all(counts['accepted_' + kind + '_responses'] == n for kind,n in expected.items()),
                'MAKER_COMPLETION_COUNTS')
        require(terminal['run_id'] == run_id and terminal['evidence'] == auth['evidence'] and
                barrier['producer_sha256'] == auth['method']['producer_sha256'], 'SUBJECT_EVIDENCE_CHANGED')
    require(dispatch['created_UTC'] <= seal['sealed_UTC'] <= terminal['completed_UTC'] <= barrier['completed_UTC'],
            'PRODUCER_TIME_CHAIN')
    completion = dict(producer_sha256=auth['evidence']['producer_sha256'], barrier_sha256=digest(barrier),
                      terminal_sha256=digest(terminal), evidence=auth['evidence'])
    return dict(auth, barrier=barrier, terminal=terminal, completion=completion)
