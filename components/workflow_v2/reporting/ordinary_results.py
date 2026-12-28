"""Scientific fields shared by the fresh writer and the isolated readback."""
import csv
from fractions import Fraction
import io


def binding(auth, reg, bound, cold, candidate_rows, registration_sha256):
    baseline, descriptor = auth['b'], auth['d']
    snapshot = bound['snapshot']
    return dict(status='READY', subject=descriptor['subject_id'], N=baseline['N'], K=baseline['chosen_K'],
                candidate_rows=candidate_rows, baseline_run_id=reg['baseline_run_id'],
                baseline_partition_sha256=baseline['canonical_partition_hash'],
                initial_state_id=snapshot['input']['original']['parent']['state_id'],
                initial_Q=snapshot['start']['parent_Q'], cold=cold, source_binding=descriptor['scientific_binding'],
                provider_calls=0, candidate_assessments=0, official_evaluations=0, zero_native_history_tables=True,
                original_consumer_rebound=True, registration_sha256=registration_sha256)


def facts(auth, start, result, seal, initial, last, audit, trajectory, evaluated, policy, *, historical=False):
    baseline, handoff = auth['b'], auth['h']
    endpoint = seal['endpoint']
    q0, q1 = Fraction(start['initial_Q']), Fraction(endpoint['Q']['exact'])

    def rational(value):
        return dict(exact=str(value), decimal=float(value))

    def delta(name):
        before, after = initial[name], last[name]
        if historical:
            # The original ordinary producer divided before multiplying by 100.
            signed = after - before
            return dict(absolute=signed, relative_percent=None if before == 0 else signed / before * 100)
        return policy.metric(name, before, after)

    csv.field_size_limit(128*1024*1024)
    keep = {'round', 'status', 'terminal_reason', 'retained_state_id', 'Q', 'confirmed_round',
            'cumulative_movements', 'commit_reference', 'selected_stage_origin', 'timing'}
    rows = csv.DictReader(io.StringIO(trajectory.decode()))
    value = dict(status='COMPLETE', mode='FRESH_RAW_COMPOSITE', subject=auth['d']['subject_id'],
                 source_binding=auth['d']['scientific_binding'], descriptor_sha256=baseline['descriptor_sha256'],
                 N=baseline['N'], K=baseline['chosen_K'], occupied_K=baseline['occupied_K'],
                 candidate_row_capacity=start['candidate_rows'], baseline_seal=auth['seal'], endpoint_seal=seal,
                 baseline_ownership=handoff['assignment'], endpoint_ownership=endpoint['state']['assignments'],
                 type_order=baseline['type_order'], service_ids=handoff['configuration']['service_ids'],
                 initial_official=initial, endpoint_official=last,
                 signed_endpoint_minus_baseline={k:delta(k) for k in policy.METRICS},
                 Q=dict(initial=rational(q0), endpoint=rational(q1), delta=rational(q1-q0)),
                 native=result['arms'][0], initial_binding=start, source_fallback_v2='OFF', experimental_repair='OFF',
                 historical_endpoint_replacement=False, native_phase_clocks=audit['timings'],
                 postclosure_reporting=audit['postclosure_reporting'],
                 native_trajectory=[{k:v for k,v in row.items() if k in keep} for row in rows],
                 evaluation=dict(evaluator='global_k54.official.measure', evaluated_UTC=evaluated,
                                 baseline_and_endpoint_sealed_before_evaluation=True,
                                 legacy_observations='UNAVAILABLE_NOT_REQUESTED; no pre-optimizer official evaluation'))
    if not historical:
        value.update(schema='steerdec-ordinary-fixed-results-v2', scientific_endpoint_complete=True,
                     scientifically_closed=True, delivery_complete=False)
    return value
