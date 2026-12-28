"""Rebuild a fixed presentation without issuing a provider or optimizer call."""
from copy import deepcopy
from pathlib import Path
import json
import math
import time

from bundle_runtime import atomic_create, need, read, ref, raw
import presentation


def agree(existing, expected, endpoint, *, historical):
    """Preserve old presentation and usage bytes without treating them as proof."""
    actual = deepcopy(existing)
    computed = deepcopy(expected)
    recorded = Path(actual['next_state']['path'])
    if not recorded.is_absolute():
        recorded = endpoint.parent / recorded
    need(recorded.resolve() == endpoint, 'REPORT_ENDPOINT_LOCATOR_CONFLICT')
    actual['next_state']['path'] = computed['next_state']['path']
    if historical and 'schema' not in actual:
        computed.pop('schema')
        # Historical usage was inferred from filenames. It cannot authorize
        # any calls here. Check the original scientific states and deltas.
        actual.pop('usage')
        computed.pop('usage')
        for label, state in computed['states'].items():
            official = state['official']
            official.pop('metric_status')
            official['runtime_stage'] = 'COLAB_CPU_OFFICIAL_EVALUATOR'
        for name, changes in computed['deltas'].items():
            for key, row in changes['metrics'].items():
                before = row['before']
                legacy = dict(signed=row['signed'], percentage_points=row['percentage_points'],
                              relative_percent=None if not before else 100 * row['signed'] / before)
                saved = actual['deltas'][name]['metrics'][key]
                # Both the original writer and the v1 offline presentation
                # were supported. Only the relative presentation can differ.
                need(saved in (legacy, row), 'CONFLICTING_HISTORICAL_DELTA:' + key)
                changes['metrics'][key] = saved
    need(actual == computed, 'CONFLICTING_REPORT:' + str(endpoint.parent / 'RESULTS.json'))


def finalize(from_state):
    from workflow_operations import operation_lock
    path = Path(from_state).resolve()
    with operation_lock(path.parent):
        return _finalize_locked(path)


def _finalize_locked(from_state, live=None):
    import user_intent_adapter as a
    import user_intent_state as s
    from workflow_usage import invocation
    path = Path(from_state).resolve()
    with s.validation_scope():
        final = a.load_parent(path)
        need(final['kind'] == s.RESULT_ORIGIN, 'VERIFIED_RESULT_STATE_REQUIRED')
        try:
            return _publish(final)
        except Exception as exc:
            progress = a.endpoint_progress(final)
            work = live['invocation'] if live else invocation('OFFLINE_FINALIZATION')
            progress.update(status='ENDPOINT_REPORT_FAILED', detail=str(exc), invocation=work,
                            new_model_calls=work['physical_starts'])
            print(json.dumps(progress, sort_keys=True), flush=True)
            raise


def _publish(final):
    import user_intent_adapter as a
    import user_intent_state as s
    from workflow_usage import public_timing, invocation
    started = time.perf_counter()
    path = final['path']
    out = path.parent
    with s.validation_scope():
        record = final['record']
        edited = a.load_parent(a.checked_reference(record['edited_parent'], path), allow_own_active=True)
        selected = a.load_parent(a.checked_reference(record['selected_parent'], path))
        result = read(a.checked_reference(record['native_result'], path))
        endpoint = read(a.checked_reference(record['endpoint_seal'], path))['endpoint']
        # Normalize numeric support-map keys to the on-disk JSON contract.
        safe = json.loads(raw(a.report(out, selected, edited, result, endpoint, final, write=False)))
        report_path = out/'RESULTS.json'
        existing = read(report_path) if report_path.exists() else None
        for label, state in safe['states'].items():
            observed = existing['states'][label]['official']['evaluation_seconds'] if existing is not None else None
            need(observed is None or (type(observed) in (float, int) and math.isfinite(observed) and observed >= 0),
                 'CORRUPT_REPORT:evaluation_seconds')
            state['official']['evaluation_seconds'] = observed
        if existing is not None:
            agree(existing, safe, path, historical=bool(final.get('historical_reader')))
            report_status = 'PRESERVED_EXISTING'
        else:
            atomic_create(report_path, safe)
            report_status = 'CREATED_MISSING'
        derived_path = out/'RESULTS.presentation-v2.json'
        atomic_create(derived_path, dict(schema=presentation.VERSION, original_report=ref(report_path, derived_path),
                                        result_state=ref(path, derived_path), report=safe))
        receipt_path = out/'REPORT_FINALIZATION.v2.json'
        timing = public_timing(edited)
        evidence = {}
        # Only the operation that produced the start can claim its failure.
        if not edited.get('historical_reader'):
            name = 'PARTITION_STATUS.json' if edited['kind'] == a.PARTITION_START else 'FEATURE_STATUS.json'
            candidate = edited['path'].parent/name
            if candidate.is_file():
                failure = read(candidate)
                if (failure.get('request_id') == edited['record']['request_id'] and
                        failure.get('revision_id') == edited['revision_id']):
                    evidence[name] = ref(candidate, receipt_path)
        references = dict(native_archive=record['native_archive'],
                          native_calls_member=safe['usage']['provenance']['calls_member'])
        link = safe['usage']['translation'].get('ownership')
        if link:
            references['translation_acceptance'] = ref(a.checked_reference(link['acceptance'], edited['path']), receipt_path)
        previous = read(receipt_path) if receipt_path.exists() else None
        first_report = previous['original_status']['report_at_first_finalization'] if previous else report_status
        need(first_report in ('CREATED_MISSING', 'PRESERVED_EXISTING'), 'INVALID_ORIGINAL_REPORT_STATUS')
        original_status = dict(optimizer=result['status'], closure=record['closure'],
                               report_at_first_finalization=first_report,
                               producer_failures=evidence, delivery='UNVERIFIED')
        stable = dict(schema='steerdec-offline-report-finalization-v2', original_status=original_status,
            result_state=ref(path, receipt_path), original_report=ref(report_path, receipt_path),
            derived_report=ref(derived_path, receipt_path), scientific_endpoint_complete=True,
            scientifically_closed=record['closure']['scientifically_closed'], report_complete=True,
            delivery_complete=False, delivery_scope='Requires separate destination readback receipt',
            original_timing=timing, original_usage_references=references,
            original_timing_reference=ref(edited['path'].parent/'TIMING.json', receipt_path) if timing['complete'] else None,
            evaluation_timing_policy='Only saved evaluation observations are retained. Missing observations stay null.',
            preserved_failure_evidence=evidence,
            new_calls=dict(provider_setups=0, model_calls=0, translations=0, native_episodes=0, candidate_scans=0))
        if previous is not None:
            need({k: v for k, v in previous.items() if k != 'finalization_seconds'} == stable,
                 'FINALIZATION_EVIDENCE_CHANGED')
        else:
            atomic_create(receipt_path, dict(stable, finalization_seconds=time.perf_counter() - started))
        return dict(status='ENDPOINT_AND_REPORT_COMPLETE', report_action=report_status,
                    scientific_endpoint_complete=True, scientifically_closed=record['closure']['scientifically_closed'],
                    report_complete=True, delivery_complete=False, result_state=str(path),
                    report=str(derived_path), receipt=str(receipt_path), new_model_calls=0,
                    invocation=invocation('OFFLINE_FINALIZATION'), finalization_work=stable['new_calls'],
                    original_status=original_status,
                    original_usage=dict(report=str(derived_path), field='report.usage',
                                        translation_status=safe['usage']['translation']['status'],
                                        optimizer_status=safe['usage']['optimizer']['status']))


def live_result(answer, out):
    if answer['status'] in ('NO_INTENT', 'NATIVE_NOT_APPLICABLE'):
        return answer
    finalized = _finalize_locked(Path(out)/'OPTIMIZER_RESULT_STATE.json', live=answer)
    return dict(finalized, operation_status=answer['status'], reused=answer['status']=='REUSED_COMPLETE',
                invocation=answer['invocation'], new_model_calls=answer['new_model_calls'])


def run_state(from_state, out, cache):
    import optimizer_partition as p
    return p.run_state(from_state, out, cache, finish=live_result)


def apply_intent(from_state, intent_file, out, cache):
    import user_intent_adapter as a
    return a.run_feature(from_state, intent_file, out, cache, finish=live_result)
