"""Single-writer sidecar receipts and saved-only recovery, revision 2.

Hashes authenticate local content/bindings, not a hostile writer or filesystem.
The mathematical evaluator and immutable storage primitive are unchanged.
"""
import os
import sys
import time
import traceback
from pathlib import Path
from va.common import decode, read, raw, sha, require
from .storage import publish
from . import metric_contract

REVISION = 'VA-B6-SIDECAR-PERSISTENCE-2'
PRIMARY = ('SM', 'Static_ICP', 'IFN')


def digest(value):
    return sha(raw(value))


def signed(**value):
    return dict(value, record_sha256=digest(value))


def verify(value):
    require(isinstance(value, dict) and value.get('record_sha256') ==
            digest({k: v for k, v in value.items() if k != 'record_sha256'}), 'SIDECAR_RECORD_DIGEST')
    return value


def event(root, **value):
    # A torn line blocks the next reader. Never truncate or silently repair it.
    with (root / 'SIDECAR_EVENTS.jsonl').open('ab') as f:
        f.write(raw(signed(**value))); f.flush(); os.fsync(f.fileno())


def events(root, requests):
    path = root / 'SIDECAR_EVENTS.jsonl'
    body = path.read_bytes() if path.exists() else b''
    require(not body or body.endswith(b'\n'), 'SIDECAR_TORN_JOURNAL')
    result = {key: {} for key in requests}
    for line in body.splitlines():
        row = verify(decode(line)); key = row['key']; kind = row['kind']
        require(key in requests and row['request_sha256'] == digest(requests[key]), 'SIDECAR_JOURNAL_REQUEST')
        require(kind in ('START', 'FINISH') and kind not in result[key], 'SIDECAR_DUPLICATE_OR_UNKNOWN_EVENT')
        require(kind != 'FINISH' or 'START' in result[key], 'SIDECAR_FINISH_WITHOUT_START')
        result[key][kind] = row
    return result


def metric_valid(metric, request):
    # The cohort binds these expectations to its frozen method, saved cut and
    # original evidence before entering this boundary. Keep its version gates.
    context = metric_contract.expected(request['returned_binding'], request['item']['K'], request['input_identity']['N'])
    metric_contract.validate(metric, context)
    for k in request['item'].keys() & metric.keys():
        require(request['item'][k] == metric[k], 'SIDECAR_OVERLAPPING_IDENTITY:' + k)


def receipt_valid(receipt, request):
    verify(receipt)
    require(receipt['schema'] == REVISION and receipt['request_sha256'] == digest(request), 'SIDECAR_RAW_REQUEST')
    require(receipt['payload_sha256'] == digest(receipt['payload']), 'SIDECAR_RAW_PAYLOAD_DIGEST')
    return receipt


def result_valid(row, request, receipt):
    verify(row); receipt_valid(receipt, request); metric_valid(receipt['payload'], request)
    require(row['request_sha256'] == digest(request) and row['raw_receipt_sha256'] == digest(receipt), 'SIDECAR_RESULT_LINK')
    require(row['schema'] == REVISION and row['record_type'] == 'SENSITIVITY_ORIGINAL_GRAPH_EVALUATION', 'SIDECAR_RESULT_SCHEMA')
    for k, v in {**request['item'], **receipt['payload']}.items():
        require(row.get(k) == v, 'SIDECAR_RESULT_CONTENT:' + k)
    require(row['evaluation_cost'] == receipt['evaluation_cost'], 'SIDECAR_RESULT_COST')
    # Validate saved derived values on reuse; no evaluator or independent kernel.
    for k in PRIMARY:
        require(abs(row['primary_support'][k] - receipt['payload']['metrics'][k]['value']) <= 1e-12,
                'SIDECAR_RESULT_SUPPORT')
        require(row['delta_from_primary'][k] == receipt['payload']['metrics'][k]['value'] - request['baseline']['metrics'][k]['value'],
                'SIDECAR_RESULT_DELTA')
    reviewer_valid(receipt['payload'], request)
    return row


def reviewer_valid(metric, request):
    reviewer = request['reviewer']
    if request['item']['construction_scope'] == 'INHERITED':
        require(reviewer and reviewer['partition_identity'] == request['item']['partition_identity'] and
                all(abs(reviewer[k] - metric['metrics'][k]['value']) <= 1e-12 for k in PRIMARY), 'SUPPLIED_REVIEW_ARITHMETIC')


def assemble(receipt, request, independent):
    metric = receipt['payload']; metric_valid(metric, request)
    t = time.perf_counter(); cpu = time.process_time()
    support = independent()
    deltas = {k: metric['metrics'][k]['value'] - request['baseline']['metrics'][k]['value'] for k in PRIMARY}
    require(all(abs(metric['metrics'][k]['value'] - support[k]) <= 1e-12 for k in PRIMARY), 'SIDECAR_INDEPENDENT_ARITHMETIC')
    reviewer_valid(metric, request)
    # Reject collisions with wrapper fields as well as item identities.
    fields = dict(schema=REVISION, record_type='SENSITIVITY_ORIGINAL_GRAPH_EVALUATION',
                  request_sha256=digest(request), raw_receipt_sha256=digest(receipt),
                  primary_support=support, delta_from_primary=deltas,
                  scope='POST_SELECTION_ORIGINAL_GRAPH_DIAGNOSTIC_NO_RESELECTION',
                  independent_review_matches=bool(request['reviewer']), actual_evaluator_invocations=1,
                  evaluation_cost=receipt['evaluation_cost'],
                  processing_cost=dict(wall_seconds=time.perf_counter()-t, parent_process_cpu_seconds=time.process_time()-cpu))
    require(not ((set(fields) | {'record_sha256'}) & set(metric)), 'SIDECAR_RESERVED_METRIC_FIELD')
    return signed(**{**request['item'], **metric, **fields})


def diagnose(folder, request, stage, exc, entered, returned):
    primary = dict(stage=stage, exception_type=type(exc).__name__, message=str(exc), traceback=traceback.format_exc(),
                   evaluator_entered=entered, return_observed=returned)
    record = signed(schema=REVISION, request_sha256=digest(request), **primary)
    try:
        publish(folder / 'failures' / (digest(record) + '.json'), record)
    except Exception as secondary:
        # stderr remains available when both diagnostic filesystem writes fail.
        print(raw(dict(primary=primary, diagnostic_error=dict(type=type(secondary).__name__, message=str(secondary),
                  traceback=traceback.format_exc()))).decode(), file=sys.stderr, flush=True)
        exc.add_note('Diagnostic publication also failed: ' + repr(secondary))
    return record


def inspect_occurrence(root, key, request, journal):
    folder = root / 'sidecar-returns' / key
    paths = dict(request=folder/'request.json', raw=folder/'raw.json', result=root/'sensitivity-evaluations'/(key+'.json'))
    if paths['request'].exists():
        require(read(paths['request']) == request, 'SIDECAR_REQUEST_CHANGED')
    start = journal.get('START'); finish = journal.get('FINISH')
    require(not start or paths['request'].exists(), 'SIDECAR_START_WITHOUT_REQUEST')
    receipt = receipt_valid(read(paths['raw']), request) if paths['raw'].exists() else None
    row = read(paths['result']) if paths['result'].exists() else None
    if paths['result'].exists(): verify(row)
    failures = []
    for p in sorted((folder/'failures').glob('*.json')):
        failure = verify(read(p)); require(p.stem == digest(failure), 'SIDECAR_FAILURE_DIGEST_NAME')
        failures.append(failure)
    for f in failures:
        require(f['schema'] == REVISION and f['request_sha256'] == digest(request), 'SIDECAR_FAILURE_BINDING')
        require(start or not (f['evaluator_entered'] or f['return_observed']), 'SIDECAR_FAILURE_WITHOUT_START')
    require(start or (receipt is None and row is None and finish is None), 'SIDECAR_EVIDENCE_WITHOUT_START')
    require(not (receipt and any(f['stage'] == 'evaluate' for f in failures)), 'SIDECAR_CONTRADICTORY_OUTCOME')
    if row is not None:
        require(receipt is not None, 'SIDECAR_RESULT_WITHOUT_RAW'); result_valid(row, request, receipt)
    if finish:
        require(row is not None and finish['result_sha256'] == digest(row), 'SIDECAR_FINISH_CONFLICT')
    known_return = receipt is not None or any(f['return_observed'] for f in failures)
    known_call = known_return or any(f['evaluator_entered'] for f in failures)
    if row is not None: status = 'RESULT_PERSISTED'
    elif receipt: status = 'RETURN_PERSISTED_PROCESSING_FAILED' if failures else 'RETURN_PERSISTED_PENDING'
    elif start and known_call: status = 'RECORDED_FAILURE'
    elif start: status = 'UNKNOWN_OUTCOME'
    else: status = 'NOT_STARTED'
    return dict(key=key, status=status, charged=bool(start), known_return=known_return, known_call=known_call,
                raw_preserved=receipt is not None, accepted=row is not None, failures=failures,
                receipt=receipt, row=row, finish=finish, partial_files=[p.name for p in folder.glob('*.part')])


def summarize(states, calls=0, reprocessed=0, reused=0):
    count = lambda field: sum(bool(s[field]) for s in states)
    unknown = sum(s['charged'] and not s['known_call'] for s in states)
    ranges = {}
    for k in PRIMARY:
        values = [s['row']['delta_from_primary'][k] for s in states if s['accepted']]
        ranges[k] = [min(values), max(values)] if values else None
    return dict(schema=REVISION, status='COMPLETE' if all(s['accepted'] for s in states) else 'INCOMPLETE',
        records=[{k:v for k,v in s.items() if k not in ('receipt','row','finish')} for s in states], delta_ranges=ranges,
        accounting=dict(plan_items=len(states), charged_occurrences=count('charged'), known_returns=count('known_return'),
            raw_payloads_preserved=count('raw_preserved'), accepted_metric_results=count('accepted'),
            explicitly_recorded_failure_occurrences=sum(bool(s['failures']) for s in states), unresolved_outcomes=unknown,
            never_started=sum(not s['charged'] for s in states), actual_evaluator_invocations=None if unknown else count('known_call'),
            actual_invocation_bounds=[count('known_call'),count('charged')], session_evaluator_calls=calls,
            session_saved_reprocessing=reprocessed, session_saved_results_reused=reused, prior_unmeasured_cost=None))


def execute(root, requests, measure, independent, *, mode):
    require(mode in ('evaluate','recover','inspect'), 'SIDECAR_MODE')
    root = Path(root); journal = events(root, requests)
    # Authenticate every existing occurrence before any dispatch or recovery write.
    initial = {k: inspect_occurrence(root, k, r, journal[k]) for k,r in requests.items()}
    calls = reprocessed = reused = 0; errors = []
    for key, request in requests.items():
        s = initial[key]; folder = root/'sidecar-returns'/key; stage = 'request'; entered = returned = False
        if mode == 'inspect': continue
        try:
            receipt = s['receipt']; row = s['row']
            if row is not None: reused += 1
            elif receipt: reprocessed += 1
            elif s['charged'] or mode == 'recover': continue
            else:
                publish(folder/'request.json', request)
                stage = 'start'; event(root, kind='START', key=key, request_sha256=digest(request))
                stage = 'evaluate'; entered = True; calls += 1
                t = time.perf_counter(); cpu = time.process_time()
                payload = measure(key)
                returned = True; stage = 'capture'
                # No metric access, independent check or row assembly before capture.
                receipt = signed(schema=REVISION, request_sha256=digest(request), payload=payload, payload_sha256=digest(payload),
                    evaluation_cost=dict(wall_seconds=time.perf_counter()-t, parent_process_cpu_seconds=time.process_time()-cpu))
                publish(folder/'raw.json', receipt)
                receipt = receipt_valid(read(folder/'raw.json'), request)
            if row is None:
                stage = 'processing'; row = assemble(receipt, request, lambda: independent(key))
                stage = 'result'; publish(root/'sensitivity-evaluations'/(key+'.json'), row)
            stage = 'finish'
            if not s['finish']:
                event(root, kind='FINISH', key=key, request_sha256=digest(request), result_sha256=digest(row))
        except Exception as exc:
            diagnose(folder, request, stage, exc, entered, returned)
            errors.append(exc)
    try:
        journal = events(root, requests)
        out = summarize([inspect_occurrence(root,k,r,journal[k]) for k,r in requests.items()], calls, reprocessed, reused)
    except Exception as secondary:
        if errors:
            raise ExceptionGroup('Sidecar failures and subsequent evidence/summary failure', [*errors, secondary])
        raise
    if errors:
        try:
            print(raw(out).decode(), file=sys.stderr, flush=True)
        except Exception as secondary:
            errors.append(secondary)
        raise ExceptionGroup('Sidecar failures; saved evidence retained', errors)
    return out


# Exact closed cohort only. These are historical byte identities, not a code
# compatibility bypass. No writes, receipt fabrication or scientific loading.
LEGACY = {
    'METHOD.json': 'd19ca2f594836ff7f6c5c86e17b1d51c2d377f9c6954c24ca7d544da6efe53c0',
    'SENSITIVITY_PLAN.json': '9b862f3108d9db3ecadf95bffc3e08b7ff7b5a5a165d4378555888e1055f1fbd',
    'SENSITIVITY_EVALUATIONS.json': '737a6b9c197ec82a8509be937754332024af4ca27be3bb49df2a383a19cd524a',
    'SIDECAR_INTEGRATION_AMENDMENT.json': '81b0411ab3002194cd759dcdb53c031f5d39bc1854dfb5253716394c3526e3ae',
    'EVENTS.jsonl': 'a3903f1d69a9404d8ddb093fa6737af1c6ee9a5ed40d34991d0ec900a900a339',
}


def legacy_inspect(root):
    root = Path(root)
    for name, expected in LEGACY.items():
        require(sha((root/name).read_bytes()) == expected, 'SIDECAR_LEGACY_PROVENANCE:' + name)
    plan = read(root/'SENSITIVITY_PLAN.json'); out = read(root/'SENSITIVITY_EVALUATIONS.json')
    for item, row in zip(plan, out['records'], strict=True):
        require(all(row[k] == v for k,v in item.items()), 'SIDECAR_LEGACY_PLAN')
        require(sha(Path(item['bank_path']).read_bytes()) == item['bank_sha256'], 'SIDECAR_LEGACY_BANK')
        require(read(root/'sensitivity-evaluations'/f"{item['subject']}-{item['ordinal']:02d}.json") == row, 'SIDECAR_LEGACY_ROW')
    return dict(schema='HISTORICAL_SAVED_ONLY', status=out['status'], records=out['records'],
                accounting=dict(out['accounting'], session_evaluator_calls=0, session_charges=0,
                                known_returns=60, raw_payloads_preserved=0, accepted_metric_results=59),
                compatibility='Exact closed historical cohort; no new-format receipts or current-source impersonation')
