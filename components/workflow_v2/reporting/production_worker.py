"""Isolated producing-version read of a completed rule-free composite."""
from pathlib import Path
from copy import deepcopy
from fractions import Fraction
import json, sys
from bundle_runtime import production, PINS, need, read, sha


def inspect(key, composite):
    release, wrapper = production(key)
    sys.path[:0] = [str(wrapper), str(release / 'code')]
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
    need((out/'RUN_PLAN.json').is_file() and (out/'COMPOSITE_STATUS.json').is_file(),
         'SUPPORTED_ORDINARY_COMPOSITE_REQUIRED; constrained states must use their existing native_state export')
    plan = read(out / 'RUN_PLAN.json'); status = read(out / 'COMPOSITE_STATUS.json')
    report_failure = status['status'] == 'FAILED' and status.get('stage') == 'official_report'
    need(plan['mode'] == status['mode'] == 'FRESH_RAW_COMPOSITE' and
         (status['status'] == 'COMPLETE' or report_failure), 'COMPOSITE_NOT_COMPLETE_OR_UNSUPPORTED')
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
    if key in ('production', 'small_n'):
        from single_report import usage
        original_usage = usage(out, auth, result, archive)
        saved = out/'report/USAGE.json'
        if saved.is_file():
            need(read(saved) == original_usage, 'CONFLICTING_ORDINARY_USAGE')
        if not report_failure:
            need(status['invocation'] == original_usage['invocation'] and
                 status['new_model_calls'] == original_usage['total_scientific_calls'] and
                 status['scientific_endpoint_complete'] is True and status['scientifically_closed'] is True and
                 status['report_complete'] is True, 'CONFLICTING_COMPOSITE_STATUS')
    else:
        original_usage = dict(status='UNAVAILABLE', reason='HISTORICAL_MAKER_ACCEPTANCE_NOT_RETAINED')
    evidence = dict(composite_plan=out/'RUN_PLAN.json', composite_status=out/'COMPOSITE_STATUS.json',
        producing_manifest=release/'metadata/RELEASE_IDENTITIES.json', descriptor=auth['descriptor'],
        baseline_seal=auth['base']/'FINAL_SEAL.json', native_result=native/'R2_RESULT.json', endpoint_seal=native/'ENDPOINT_SEAL.json',
        native_archive=archive, native_campaign=native/'r2/PAIR.json', registration=native/'input/pair_data/SINGLE_REGISTRATION.json',
        native_input=artifact, binding=Path(reg['study'])/'native/bind.json', journal=folder/'campaign.jsonl')
    return dict(producer=key, original_status=status, original_usage=original_usage, descriptor=str(auth['descriptor']), assignment=owners, services=services,
                Q_exact=endpoint['Q']['exact'], initial_Q_exact=bound['snapshot']['start']['parent_Q'],
                closure=closure, native=arm, endpoint_state_id=endpoint['state']['state_id'],
                evidence={k:dict(path=str(p.resolve()),sha256=sha(p)) for k,p in evidence.items()},
                evidence_root_identity=review.get('evidence_root_identity'), native_verification=verified,
                initial_official=initial, endpoint_official=final, source_binding=auth['d']['scientific_binding'],
                baseline_assignment=auth['h']['assignment'], endpoint_assignments=endpoint['state']['assignments'])


if __name__ == '__main__':
    print(json.dumps(inspect(sys.argv[1], sys.argv[2]), sort_keys=True))
