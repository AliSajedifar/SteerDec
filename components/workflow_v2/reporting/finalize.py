"""Offline reporting from authenticated selected/start/end/root records only."""
from copy import deepcopy
from pathlib import Path
import time, types, math, json
from bundle_runtime import atomic_create, need, read, ref, sha, raw
import presentation


def isolated(fn, **bindings):
    result = types.FunctionType(fn.__code__, dict(fn.__globals__, **bindings), fn.__name__, fn.__defaults__, fn.__closure__)
    result.__kwdefaults__ = fn.__kwdefaults__
    return result


def agree(existing, expected, out, endpoint, *, alternative=None):
    """Normalize one authenticated locator, then compare complete current forms."""
    value = deepcopy(existing)
    try:
        recorded = Path(value['next_state']['path'])
        if not recorded.is_absolute(): recorded = out / recorded
        need(recorded.resolve() == endpoint.resolve(), 'REPORT_ENDPOINT_LOCATOR_CONFLICT')
        value['next_state']['path'] = expected['next_state']['path']
        need(value == expected or (alternative is not None and value == alternative),
             'CONFLICTING_REPORT:' + str(out / 'RESULTS.json'))
    except (KeyError, TypeError) as exc:
        raise ValueError('CORRUPT_REPORT:' + str(out / 'RESULTS.json')) from exc


def finalize(from_state):
    import user_intent_adapter as a
    import user_intent_state as s
    started = time.perf_counter(); path = Path(from_state).resolve(); out = path.parent
    with s.validation_scope():
        final = a.load_parent(path)
        need(final['kind'] == s.RESULT_ORIGIN, 'VERIFIED_RESULT_STATE_REQUIRED')
        edited = a.load_parent(a.checked_reference(final['record']['edited_parent'], path), allow_own_active=True)
        selected = a.load_parent(a.checked_reference(final['record']['selected_parent'], path))
        result_path = a.checked_reference(final['record']['native_result'], path)
        seal_path = a.checked_reference(final['record']['endpoint_seal'], path)
        result = read(result_path); endpoint = read(seal_path)['endpoint']
        # Existing producer report logic supplies the exact original attribution.
        # Its writer alone is captured; no producer globals or source are edited.
        captured = []
        legacy = isolated(a.report, exact=lambda p, v: captured.append((Path(p), v)))(out, selected, edited, result, endpoint, final)
        need(len(captured) == 1 and captured[0][0] == out / 'RESULTS.json', 'REPORT_WRITER_CONTRACT')
        safe = isolated(a.report, exact=lambda *_: None, difference=presentation.difference)(out, selected, edited, result, endpoint, final)
        # JSON object keys are strings on disk (some evaluator support maps use
        # integer service indexes in memory). Compare the serialized contract.
        legacy=json.loads(raw(legacy));safe=json.loads(raw(safe))
        report_path = out / 'RESULTS.json'
        existing=None
        if report_path.exists():
            try: existing = read(report_path)
            except Exception as exc: raise ValueError('CORRUPT_REPORT:' + str(report_path)) from exc
        for label in safe['states']:
            # Evaluator wall time is an observation, not reproducible science.
            # Reuse recorded observations; never invent original evaluation time.
            observed=None
            if existing is not None:
                try: observed=existing['states'][label]['official']['evaluation_seconds']
                except (KeyError,TypeError) as exc: raise ValueError('CORRUPT_REPORT:state evaluation observation') from exc
                need(observed is None or (type(observed) in (int,float) and math.isfinite(observed) and observed>=0), 'CORRUPT_REPORT:evaluation_seconds')
            for value in (legacy,safe):value['states'][label]['official']['evaluation_seconds']=observed
        if existing is not None:
            # Both presentations come from the same authenticated pinned producer.
            agree(existing, safe, out, path, alternative=legacy)
            report_status = 'PRESERVED_EXISTING'
        else:
            atomic_create(report_path, safe); report_status = 'CREATED_MISSING'
        derived_path = out / 'RESULTS.presentation-v1.json'
        derived = dict(schema=presentation.VERSION, original_report=ref(report_path, derived_path),
                       result_state=ref(path, derived_path), report=safe)
        atomic_create(derived_path, derived)
        receipt_path = out / 'REPORT_FINALIZATION.json'
        evidence = {}
        for candidate in (out / 'FEATURE_STATUS.json', out / 'PARTITION_STATUS.json',
                          out.with_name(out.name + '.translation') / 'FEATURE_STATUS.json'):
            if candidate.exists(): evidence[str(candidate)] = ref(candidate, receipt_path)
        timing = out / 'TIMING.json'
        usage_files = [out / 'optimizer/MODEL_CALLS.jsonl', out.with_name(out.name + '.translation') / 'RAW_RESPONSE.json']
        stable = dict(schema='steerdec-offline-report-finalization-v1',
            result_state=ref(path, receipt_path), original_report=ref(report_path, receipt_path),
            derived_report=ref(derived_path, receipt_path), scientific_endpoint_complete=True,
            scientifically_closed=final['record']['closure']['scientifically_closed'], report_complete=True,
            delivery_complete=False, delivery_scope='Requires separate destination readback receipt',
            original_timing=read(timing) if timing.exists() else None,
            original_timing_status='RECORDED' if timing.exists() else 'UNAVAILABLE_NOT_RECONSTRUCTED',
            original_timing_reference=ref(timing, receipt_path) if timing.exists() else None,
            original_usage_references=[ref(p, receipt_path) for p in usage_files if p.exists()],
            original_usage_note='Recorded native counters retained; absent usage observations are unavailable, never zeroed',
            evaluation_timing_policy='Saved state evaluation observations preserved; missing originals are null; new evaluation included only in finalization_seconds',
            preserved_failure_evidence=evidence,
            new_calls=dict(provider_setups=0, model_calls=0, translations=0, native_episodes=0, candidate_scans=0))
        if receipt_path.exists():
            old = read(receipt_path)
            need({k: v for k, v in old.items() if k != 'finalization_seconds'} == stable, 'FINALIZATION_EVIDENCE_CHANGED')
        else:
            atomic_create(receipt_path, dict(stable, finalization_seconds=time.perf_counter() - started))
        return dict(status='ENDPOINT_AND_REPORT_COMPLETE', report_action=report_status,
                    scientific_endpoint_complete=True, report_complete=True, delivery_complete=False,
                    result_state=str(path), report=str(derived_path), receipt=str(receipt_path), new_model_calls=0)


def run_state(from_state, out, cache):
    import optimizer_partition as p
    answer = p.run_state(from_state, out, cache)
    finalized = finalize(Path(out) / 'OPTIMIZER_RESULT_STATE.json')
    return dict(finalized, legacy_status=answer.get('status'), reused=answer.get('status') == 'REUSED_COMPLETE')


def apply_intent(from_state, intent_file, out, cache):
    import user_intent_adapter as a
    answer = a.run_feature(from_state, intent_file, out, cache)
    if answer['status'] == 'NO_INTENT': return answer
    return dict(finalize(Path(out) / 'OPTIMIZER_RESULT_STATE.json'), legacy_status=answer.get('status'),
                reused=answer.get('status') == 'REUSED_COMPLETE')
