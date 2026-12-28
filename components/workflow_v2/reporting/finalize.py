"""Rebuild a fixed presentation without issuing a provider or optimizer call."""
from copy import deepcopy
from pathlib import Path
import json
import hashlib
import math
import time

from bundle_runtime import atomic_create, atomic_create_bytes, need, read, ref, raw
import presentation


def original_difference(before, after):
    changes = presentation.difference(before, after)
    for name, row in changes['metrics'].items():
        reference, signed = row['before'], row['signed']
        need(signed is not None, 'UNSUPPORTED_HISTORICAL_METRIC:' + name)
        changes['metrics'][name] = dict(signed=signed, percentage_points=row['percentage_points'],
                                       relative_percent=None if reference == 0 else 100 * signed / reference)
    return changes


def agree(existing, expected, final, edited):
    """Select the saved format only after the producing endpoint was authenticated."""
    import user_intent_state as s
    actual, computed = deepcopy(existing), deepcopy(expected)
    path = final['path']
    producer = final['record']['producer_sha256']
    old = bool(final.get('historical_reader'))
    v11 = old and producer == s.LEGACY_SHA
    historical_format = old and 'schema' not in actual
    if historical_format:
        need(producer in (s.LEGACY_SHA, s.PREVIOUS_SHA, s.STANDARD_V1_SHA),
             'UNSUPPORTED_HISTORICAL_PRODUCER')
        computed.pop('schema')
        # Filename-based usage from these generations cannot establish ownership.
        need(isinstance(actual.get('usage'), dict), 'UNSUPPORTED_HISTORICAL_USAGE_FORMAT')
        actual.pop('usage')
        computed.pop('usage')
        states = computed['states']
        for state in states.values():
            state['official'].pop('metric_status')
            state['official']['runtime_stage'] = 'COLAB_CPU_OFFICIAL_EVALUATOR'
        if v11 and 'next_state' not in actual:
            # The imported result manifest supplies the verified revision. The
            # original v1.1 writer knew only the selected reference and edit ID.
            need(edited['producer'] == 'legacy' and edited['base_snapshot_id'] == actual.get('edited_snapshot_id')
                 and final['record']['parent_revision'] == edited['revision_id'], 'CONFLICTING_V11_EDIT')
            for key in ('next_state', 'revisions', 'original_maker'):
                computed.pop(key)
            start = states['USER_EDITED_START']
            computed['deltas'] = dict(
                this_request=original_difference(states['SELECTED_PARENT'], start),
                all_user_edits_from_Maker=original_difference(states['ORIGINAL_MAKER_BASELINE'], start),
                optimizer=original_difference(start, states['OPTIMIZER_ENDPOINT']))
            need(actual.keys() == computed.keys(), 'UNSUPPORTED_V11_REPORT_FORMAT')
            need(raw(actual) == raw(computed), 'CONFLICTING_V11_REPORT:' + str(path.parent/'RESULTS.json'))
            return 'INTENT_V1_1'
        # v1.2 and standard v1 wrote the original formula. Offline report v1
        # could instead have written the complete denominator-aware presentation.
        root = states.get('ORIGINAL_MAKER_BASELINE', states.get('EXTERNAL_PARTITION_INPUT'))
        start, end = states[edited['kind']], states['OPTIMIZER_ENDPOINT']
        legacy = dict(current_user=original_difference(states['SELECTED_PARENT'], start),
                      current_optimizer=original_difference(start, end),
                      cumulative_net=original_difference(root, end))
        if actual.get('deltas') == legacy:
            computed['deltas'] = legacy
    else:
        need(actual.get('schema') == computed['schema'], 'UNSUPPORTED_RESULTS_SCHEMA')
    need(actual.keys() == computed.keys() and isinstance(actual.get('next_state'), dict) and
         isinstance(actual['next_state'].get('path'), str), 'UNSUPPORTED_RESULTS_FORMAT')
    recorded = Path(actual['next_state']['path'])
    if not recorded.is_absolute():
        recorded = path.parent/recorded
    need(recorded.resolve() == path, 'REPORT_ENDPOINT_LOCATOR_CONFLICT')
    actual['next_state']['path'] = computed['next_state']['path']
    need(raw(actual) == raw(computed), 'CONFLICTING_REPORT:' + str(path.parent/'RESULTS.json'))
    return 'HISTORICAL_WITH_REVISION' if historical_format else computed['schema']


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
        final = a.load_parent(path) if path.exists() else s.recover_result(path)
        need(final['kind'] == s.RESULT_ORIGIN, 'VERIFIED_RESULT_STATE_REQUIRED')
        try:
            return _publish(final)
        except Exception as exc:
            progress = a.endpoint_progress(final)
            work = live['invocation'] if live else invocation('OFFLINE_FINALIZATION')
            progress.update(status='ENDPOINT_REPORT_FAILED', detail=str(exc), invocation=work,
                            new_model_calls=work['physical_starts'])
            if live and live['status'] != 'REUSED_COMPLETE':
                from workflow_attempts import failed_publication
                try:
                    failed_publication(final, progress)
                except Exception as secondary:
                    progress['status_write_error'] = str(secondary)
            print(json.dumps(progress, sort_keys=True), flush=True)
            raise


def original_bytes(path, producer_bytes, presentation_report, references):
    """Only live producer bytes or the offline JSON-normalized format are supported."""
    candidates = [raw(presentation_report), producer_bytes]
    for data in candidates:
        identity = dict(path=path.name, sha256=hashlib.sha256(data).hexdigest())
        if all(reference == identity for reference in references):
            return data, identity
    raise ValueError('CONFLICTING_REPORT:' + str(path))


def _publish(final):
    import user_intent_adapter as a
    import user_intent_state as s
    from workflow_usage import original_invocation, public_timing, invocation
    started = time.perf_counter()
    path = final['path']
    out = path.parent
    with s.validation_scope():
        record = final['record']
        edited = a.load_parent(a.checked_reference(record['edited_parent'], path), allow_own_active=True)
        selected = a.load_parent(a.checked_reference(record['selected_parent'], path))
        result = read(a.checked_reference(record['native_result'], path))
        endpoint = read(a.checked_reference(record['endpoint_seal'], path))['endpoint']
        # Keep the evaluator's integer IFN keys through the live encoding. The
        # presentation deliberately uses the string keys produced by JSON.
        producer = a.report(out, selected, edited, result, endpoint, final, write=False)
        report_path = out/'RESULTS.json'
        derived_path = out/'RESULTS.presentation-v2.json'
        receipt_path = out/'REPORT_FINALIZATION.v2.json'
        for target in (report_path, derived_path, receipt_path):
            need(not target.is_symlink(), 'CONFLICTING_REPORT:' + str(target))
        references = []
        previous = None
        if receipt_path.exists():
            previous = read(receipt_path)
            need(isinstance(previous, dict) and type(previous.get('finalization_seconds')) in (int, float)
                 and math.isfinite(previous['finalization_seconds']) and previous['finalization_seconds'] >= 0,
                 'INVALID_FINALIZATION_RECEIPT')
            references.append(previous['original_report'])
        existing = observations = None
        if report_path.exists():
            original_ref = ref(report_path, receipt_path)
            existing = observations = read(report_path)
            need(isinstance(existing, dict), 'UNSUPPORTED_RESULTS_FORMAT')
        if derived_path.exists():
            saved = read(derived_path)
            references.append(saved['original_report'])
            if existing is None:
                observations = saved['report']
                need(isinstance(observations, dict), 'UNSUPPORTED_PRESENTATION_FORMAT')
        if observations is not None:
            need(isinstance(observations.get('states'), dict) and
                 observations['states'].keys() == producer['states'].keys(), 'UNSUPPORTED_RESULTS_STATE_FORMAT')
        for label, state in producer['states'].items():
            observed = observations['states'][label]['official']['evaluation_seconds'] if observations else None
            need(observed is None or (type(observed) in (float, int) and math.isfinite(observed) and observed >= 0),
                 'CORRUPT_REPORT:evaluation_seconds')
            state['official']['evaluation_seconds'] = observed
        encoded = raw(producer)
        safe = json.loads(encoded)
        if existing is not None:
            original_format = agree(existing, safe, final, edited)
            report_status = 'PRESERVED_EXISTING'
            need(all(reference == original_ref for reference in references), 'CONFLICTING_REPORT:' + str(report_path))
        else:
            original_format = safe['schema']
            report_status = 'CREATED_MISSING'
            original, original_ref = original_bytes(report_path, encoded, safe, references)
        derived = dict(schema=presentation.VERSION, original_report=original_ref,
                       result_state=ref(path, derived_path), report=safe)
        if derived_path.exists():
            need(derived_path.read_bytes() == raw(derived), 'CONFLICTING_REPORT:' + str(derived_path))
        derived_ref = dict(path=derived_path.name, sha256=hashlib.sha256(raw(derived)).hexdigest())
        timing = public_timing(edited, safe['usage']['optimizer'])
        from workflow_attempts import evidence as attempt_evidence
        work = original_invocation(edited, safe['usage']['optimizer'])
        evidence, earlier = attempt_evidence(edited, final, receipt_path, work['value'])
        references = dict(native_archive=record['native_archive'],
                          native_calls_member=safe['usage']['provenance']['calls_member'])
        link = safe['usage']['translation'].get('ownership')
        if link:
            references['translation_acceptance'] = ref(a.checked_reference(link['acceptance'], edited['path']), receipt_path)
        first_report = previous['original_status']['report_at_first_finalization'] if previous else report_status
        need(first_report in ('CREATED_MISSING', 'PRESERVED_EXISTING'), 'INVALID_ORIGINAL_REPORT_STATUS')
        original_status = dict(optimizer=result['status'], closure=record['closure'], original_format=original_format,
                               producer_sha256=record['producer_sha256'],
                               report_at_first_finalization=first_report,
                               producer_failures=evidence, delivery='UNVERIFIED')
        if not edited.get('historical_reader'):
            original_status.update(invocation_id=work['invocation_id'], original_invocation=work['value'],
                                   earlier_attempt_failures=earlier)
        stable = dict(schema='steerdec-offline-report-finalization-v2', original_status=original_status,
            result_state=ref(path, receipt_path), original_report=original_ref,
            derived_report=derived_ref, scientific_endpoint_complete=True,
            scientifically_closed=record['closure']['scientifically_closed'], report_complete=True,
            delivery_complete=False, delivery_scope='Requires separate destination readback receipt',
            original_timing=timing, original_usage_references=references,
            original_timing_reference=ref(edited['path'].parent/'TIMING.json', receipt_path) if timing.get('sha256') else None,
            evaluation_timing_policy='Only saved evaluation observations are retained. Missing observations stay null.',
            preserved_failure_evidence=evidence,
            new_calls=dict(provider_setups=0, model_calls=0, translations=0, native_episodes=0, candidate_scans=0))
        if previous is not None:
            need(raw({k: v for k, v in previous.items() if k != 'finalization_seconds'}) == raw(stable),
                 'FINALIZATION_EVIDENCE_CHANGED')
        # Validate all surviving evidence before filling any gaps.
        if existing is None:
            atomic_create_bytes(report_path, original)
        atomic_create(derived_path, derived)
        need(ref(report_path, receipt_path) == original_ref and ref(derived_path, receipt_path) == derived_ref,
             'FINALIZATION_REPORT_CHANGED')
        if previous is None:
            atomic_create(receipt_path, dict(stable, finalization_seconds=time.perf_counter() - started))
        return dict(status='ENDPOINT_AND_REPORT_COMPLETE', report_action=report_status,
                    scientific_endpoint_complete=True, scientifically_closed=record['closure']['scientifically_closed'],
                    report_complete=True, delivery_complete=False, result_state=str(path),
                    report=str(derived_path), receipt=str(receipt_path), new_model_calls=0,
                    invocation=invocation('OFFLINE_FINALIZATION'), finalization_work=stable['new_calls'],
                    original_status=original_status, original_invocation=work,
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
