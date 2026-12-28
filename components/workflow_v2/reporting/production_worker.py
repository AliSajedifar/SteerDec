"""Isolated producing-version read of a completed rule-free composite."""
from pathlib import Path
from copy import deepcopy
from fractions import Fraction
import json, sys
from bundle_runtime import production, PINS, need, read, sha


def same(saved, expected, label):
    # JSON object keys in official support maps are strings on disk. Keep
    # numbers and booleans distinct when comparing provenance and counts.
    from bundle_runtime import raw
    normalized = json.loads(json.dumps(expected, allow_nan=False))
    need(raw(saved) == raw(normalized), 'CONFLICTING_ORDINARY_' + label)


def reconcile(out, key, auth, reg, bound, result, seal, archive, members, audit, cold, initial, final):
    from global_k54.common import digest
    from ordinary_results import facts, binding
    import presentation
    import single_report
    from datetime import datetime
    import math
    historical = key in ('production_v1', 'previous_production')
    files = dict(results=out/'report/RUN_RESULTS.json', usage=out/'report/USAGE.json',
                 evaluation=out/'report/OFFICIAL_INTENT.json', initial_binding=out/'optimizer/BINDING_CHECK.json',
                 composite_status=out/'COMPOSITE_STATUS.json')
    originals = {name:'PRESENT' if path.is_file() else 'MISSING' for name,path in files.items()}
    for row in (initial, final):
        row['evaluation_seconds'] = None
    usage = dict(status='UNAVAILABLE', reason='HISTORICAL_MAKER_ACCEPTANCE_NOT_RETAINED' if historical
                 else 'CURRENT_USAGE_EVIDENCE_INCOMPLETE')
    status = dict(status='UNREAD' if files['composite_status'].is_file() else 'MISSING')
    try:
        if not historical:
            usage = single_report.usage(out, auth, result, archive)
        if files['usage'].is_file():
            # Legacy zero defaults are checked as that writer emitted them.
            # They are not promoted to authenticated current counts.
            prior_usage = single_report.usage(out) if historical else usage
            same(read(files['usage']), prior_usage, 'USAGE')
        if files['composite_status'].is_file():
            status = dict(status='UNREADABLE')
            saved_status = read(files['composite_status'])
            need(isinstance(saved_status, dict), 'UNSUPPORTED_COMPOSITE_STATUS')
            status = saved_status
            failed = status.get('status') == 'FAILED' and status.get('stage') == 'official_report'
            need(status['mode'] == 'FRESH_RAW_COMPOSITE' and (failed or status['status'] == 'COMPLETE'),
                 'CONFLICTING_COMPOSITE_STATUS')
            if not failed:
                need(status['one_public_invocation'] is True and status['source_fallback_v2'] ==
                     status['experimental_repair'] == 'OFF', 'CONFLICTING_COMPOSITE_POLICY')
            if not historical:
                need(status['scientific_endpoint_complete'] is True and status['scientifically_closed'] is True and
                     status['delivery_complete'] is False, 'CONFLICTING_COMPOSITE_CLOSURE')
                if not failed:
                    need(status['baseline_sealed'] is True and status['report_complete'] is True,
                         'CONFLICTING_COMPOSITE_REPORT_STATUS')
                else:
                    need(status['closure'] == result['arms'][0]['closure'] and status['endpoint_seal_retained']
                         and status['known_maker_calls'] == usage['invocation']['maker_calls'],
                         'CONFLICTING_COMPOSITE_FAILURE')
                if not failed or status.get('invocation') is not None:
                    same(status['invocation'], usage['invocation'], 'INVOCATION')
                    same(status['new_model_calls'], usage['total_scientific_calls'], 'CALL_TOTAL')
                else:
                    need(status['new_model_calls'] is None, 'CONFLICTING_COMPOSITE_COUNT')
        start = binding(auth, reg, bound, cold, audit['campaign_manifest']['budgets']['candidate_rows'], digest(reg))
        if files['initial_binding'].is_file():
            same(read(files['initial_binding']), start, 'INITIAL_BINDING')
        if files['evaluation'].is_file():
            intent = read(files['evaluation'])
            need(intent['selection_dependency'] is False and intent['baseline_seal_sha256'] == digest(auth['seal'])
                 and intent['endpoint_seal_sha256'] == digest(seal), 'CONFLICTING_OFFICIAL_INTENT')
        if files['results'].is_file():
            saved = read(files['results'])
            stamp = saved['evaluation']['evaluated_UTC']
            need(datetime.fromisoformat(stamp).tzinfo is not None, 'INVALID_EVALUATION_TIMESTAMP')
            rows = []
            for name, row in (('initial_official', initial), ('endpoint_official', final)):
                seconds = saved[name]['evaluation_seconds']
                need(type(seconds) in (float,int) and math.isfinite(seconds) and seconds >= 0,
                     'CORRUPT_ORDINARY_EVALUATION_TIMING')
                row['evaluation_seconds'] = seconds
                original = deepcopy(row)
                if historical:
                    original.pop('metric_status')
                    original['runtime_stage'] = 'COLAB_CPU_OFFICIAL_EVALUATOR'
                rows.append(original)
            expected = facts(auth, start, result, seal, *rows, audit, members['TRAJECTORY.csv'], stamp,
                             presentation, historical=historical)
            need(saved.keys() == expected.keys(), 'UNSUPPORTED_ORDINARY_REPORT_FORMAT')
            for field, value in expected.items():
                same(saved[field], value, 'REPORT:' + field)
        return originals, usage, files, status, None
    except (ValueError, KeyError, TypeError, IndexError, OSError, ArithmeticError) as exc:
        # Closure and exact assignments were independently verified before this
        # comparison. A contradiction blocks derived success, never a new call.
        return originals, usage, files, status, type(exc).__name__ + ': ' + str(exc)


def inspect(key, composite):
    release, wrapper = production(key)
    sys.path[:0] = [str(wrapper), str(release / 'code')]
    if key in ('production', 'small_n'):
        from workflow_operations import operation_lock
        with operation_lock(composite):
            return _inspect(key, composite, release)
    return _inspect(key, composite, release)


def _inspect(key, composite, release):
    import single_adapter as bridge
    from global_k54.common import digest
    from r2_pair.native_export import read_native
    from r2_pair.closure import confirmed_prefix, completion
    from steerdec import verifier_refinement as engine
    from steerdec.final_reference_audit import audit_export
    from steerdec.vgr_import import restore
    from steerdec.pilot_contracts import PilotState
    from steerdec.weighted_representation import verify_weighted_endpoint
    out = Path(composite).resolve(); native = out / 'optimizer'
    plan = read(out/'RUN_PLAN.json')
    need(plan['mode'] == 'FRESH_RAW_COMPOSITE', 'SUPPORTED_ORDINARY_COMPOSITE_REQUIRED')
    need(plan['release_manifest_sha256'] == PINS['dependencies'][key]['sha256'], 'UNTRUSTED_PRODUCING_RELEASE')
    need(plan['bridge_files'] == PINS['production_wrappers'][key]['files'], 'UNTRUSTED_PRODUCING_WRAPPER')
    result = read(native / 'R2_RESULT.json'); seal = read(native / 'ENDPOINT_SEAL.json')
    review = deepcopy(result['review']); archive = native / 'r2' / Path(review['path']).name
    review['path'] = str(archive)
    members, audit, verified = read_native(review, evidence_root=native / 'r2', expected_root_identity=review.get('evidence_root_identity'))
    m = audit['campaign_manifest']
    need(m == read(native / 'r2/PAIR.json'), 'NATIVE_CAMPAIGN_MISMATCH')
    reg, auth, bound = bridge.validate_authority(m, native / 'input')
    if key in ('production', 'small_n'):
        need(plan['native_profile'] == PINS['dependencies'][key]['component'] and
             plan['maker_manifest_sha256'] == PINS['dependencies']['production']['sha256'],
             'UNTRUSTED_MAKER_NATIVE_PAIR')
    else:
        # The frozen adapter remains authoritative for its native arm. Current
        # selection additionally requires the same Maker evidence as maker-parent.
        from maker_completion import authenticate
        historical = authenticate(auth['descriptor'], auth['base'], reg['baseline_run_id'])
        need(historical['seal'] == auth['seal'] and
             historical['evidence']['producer_sha256'] == plan['release_manifest_sha256'],
             'HISTORICAL_MAKER_BINDING')
    need(Path(reg['plan']).resolve() == out / 'RUN_PLAN.json' and Path(reg['study']).resolve() == native and
         Path(reg['release']).resolve() == release, 'COMPOSITE_REGISTRATION_PATH_MISMATCH')
    need(auth['h']['configuration']['constraints'] == [] and
         bound['snapshot']['input']['original']['context']['configuration']['constraints'] == [], 'ACTIVE_CONSTRAINTS_REQUIRE_NATIVE_EXPORT')
    need(result['status'] == 'COMPLETE' and len(result['arms']) == len(audit['arms']) == len(m['arms']) == 1, 'ONE_COMPLETED_NATIVE_ARM_REQUIRED')
    arm = result['arms'][0]; audited = next(iter(audit['arms'].values())); closure = audited['closure']
    need(arm['scientifically_closed'] and closure['scientifically_closed'] and closure['terminal_audit_verified'] and
         closure['workflow_ended'] and closure['termination_eligible'] and not closure['prefix_errors'] and
         not closure['postclosure_availability_error'] and arm['closure'] == closure, 'SCIENTIFIC_CLOSURE_REQUIRED')
    row = m['arms'][0]; artifact = native / 'input' / row['member']
    need(sha(artifact) == row['sha256'] and read(artifact)['snapshot'] == bound['snapshot'], 'ACTUAL_NATIVE_INPUT_MISMATCH')
    folder = native / 'r2/arms' / row['arm_id']
    _, journal = engine.read_journal(folder / 'campaign.jsonl')
    terminal = json.loads(audit_export(folder, journal)['TERMINAL_AUDIT.json'])
    project = journal['projects'][row['project']]
    cold_parent = dict(states=[bound['snapshot']['input']['original']['parent']], imported_Q=bound['snapshot']['start']['parent_Q'])
    prefix = confirmed_prefix(project, cold_parent, folder, engine)
    need(completion(journal, project, terminal, True, prefix) == closure, 'NATIVE_CLOSURE_RECOUNT_MISMATCH')
    restored = restore(bound['snapshot'], {}); contract = restored['contract']; cold = audited['cold_import']
    need(cold['status'] == 'PASS' and cold['zero_used'] and cold['state_id'] == restored['state'].state_id and
         cold['original_arm_binding'] == bound['snapshot']['start']['original_arm_binding'], 'COLD_IMPORT_BINDING')
    states = [json.loads(line) for line in members['STATES.jsonl'].splitlines() if line]
    need([r['state'] for r in states] == prefix['states'], 'CONFIRMED_NATIVE_STATES_MISMATCH')
    axis = auth['b']['type_order']; services = auth['h']['configuration']['service_ids']
    for record in states:
        assignments = record['state']['assignments']; owners = {r['entity_id']:r['service_id'] for r in assignments}
        need(len(assignments) == len(owners) == len(axis) and set(owners) == set(axis) and set(owners.values()) == set(services), 'ENDPOINT_TYPE_COVERAGE_OR_OCCUPANCY')
        state = PilotState.from_candidate(record['state']['preparation_id'], assignments, contract.graph.config)
        need(state.state_id == record['state']['state_id'] and contract.hard_valid(state) and contract.guard(state) and
             verify_weighted_endpoint(contract.graph, state) == Fraction(record['Q']['exact']) and record['initial_source_binding'] == cold, 'NATIVE_FIXED_STATE_VERIFICATION')
    selected = [r for r in states if r.get('retained_endpoint') and r.get('endpoint_available')]
    need(len(selected) == 1, 'ONE_ACTUAL_ENDPOINT_REQUIRED'); endpoint = selected[0]
    need(endpoint['scientifically_closed'] and endpoint['closure'] == closure and endpoint['state']['state_id'] == arm['endpoint_state_id'] and
         endpoint['Q'] == arm['endpoint_Q'] and seal['endpoint'] == endpoint and seal['result_sha256'] == digest(result) and seal['verification'] == verified,
         'ACTUAL_RESULT_SEAL_VERIFICATION_MISMATCH')
    from fixed_metrics import measure
    owners = {r['entity_id']:r['service_id'] for r in endpoint['state']['assignments']}
    labels = [services.index(owners[e]) for e in axis]
    # Fixed saved states only. These values never enter native selection.
    profile = auth['d']['future_profile']
    limits = dict(service_count=len(services), minimum=profile['minimum_service_mass'],
                  maximum=len(axis)//profile['maximum_mass_denominator'])
    initial = measure(auth['f'], auth['b']['canonical_assignment'], **limits)
    final = measure(auth['f'], labels, **limits)
    originals, original_usage, paths, status, conflict = reconcile(
        out, key, auth, reg, bound, result, seal, archive, members, audit, cold, initial, final)
    evidence = dict(composite_plan=out/'RUN_PLAN.json',
        producing_manifest=release/'metadata/RELEASE_IDENTITIES.json', descriptor=auth['descriptor'],
        baseline_seal=auth['base']/'FINAL_SEAL.json', native_result=native/'R2_RESULT.json', endpoint_seal=native/'ENDPOINT_SEAL.json',
        native_archive=archive, native_campaign=native/'r2/PAIR.json', registration=native/'input/pair_data/SINGLE_REGISTRATION.json',
        native_input=artifact, binding=Path(reg['study'])/'native/bind.json', journal=folder/'campaign.jsonl')
    evidence.update({name:path for name,path in paths.items() if path.is_file()})
    return dict(producer=key, observed_originals=originals, report_conflict=conflict, original_status=status, original_usage=original_usage, descriptor=str(auth['descriptor']), assignment=owners, services=services,
                Q_exact=endpoint['Q']['exact'], initial_Q_exact=bound['snapshot']['start']['parent_Q'],
                closure=closure, native=arm, endpoint_state_id=endpoint['state']['state_id'],
                evidence={k:dict(path=str(p.resolve()),sha256=sha(p)) for k,p in evidence.items()},
                evidence_root_identity=review.get('evidence_root_identity'), native_verification=verified,
                initial_official=initial, endpoint_official=final, source_binding=auth['d']['scientific_binding'],
                baseline_assignment=auth['h']['assignment'], endpoint_assignments=endpoint['state']['assignments'])


if __name__ == '__main__':
    print(json.dumps(inspect(sys.argv[1], sys.argv[2]), sort_keys=True))
