"""Sequential shared-P0 pilot orchestration; all transitions use run_pilot."""
import base64
import json
import os
from pathlib import Path

from .pilot_controller import run_pilot
from .pilot_journal import make_baseline_reference, reconstruct_journal
from .pilot_metrics import measure
from .pilot_ollama import MOCK_MODEL_MODE, LIVE_MODEL_MODE, COMPARATOR_MODE, decode_provider
from .pilot_prompts import EvidenceView, PROMPT_VERSION, SCHEMA_VERSION
from .pilot_response_contract import BASELINE_RESPONSE_VERSION
from .pilot_runtime import canonical_json, fingerprint
from .pilot_sources import PilotModelSource
from .pilot_treatment import ArchitectViewError, treatment_summary
from .pilot_readiness import request_accounting, IDENTITY_POLICY
from .pilot_integrity import REQUEST_POLICY, integrity_summary, valid_prompt_count


def durable_json(path, value):
    durable_bytes(path, (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)+'\n').encode('utf-8'))


def durable_bytes(path, value):
    with Path(path).open('xb') as stream:
        if stream.write(value) != len(value):
            raise OSError('Short write')
        stream.flush(); os.fsync(stream.fileno())


def read_events(root):
    """Only readable complete JSON lines; never interpret a damaged tail as success."""
    events = []
    path = Path(root)/'journal.jsonl'
    if not path.exists():
        return events
    for line in path.read_bytes().splitlines(keepends=True):
        if not line.endswith(b'\n'):
            break
        try:
            events.append(json.loads(line))
        except (ValueError, UnicodeError):
            break
    return events


def usage_summary(events):
    starts = [e for e in events if e['event_type'] == 'transport_start']
    results = [e for e in events if e['event_type'] == 'transport_result']
    fields = ('prompt_eval_count','eval_count','prompt_eval_cached_count','total_duration','load_duration','prompt_eval_duration','eval_duration')
    samples = []
    for event in results:
        try:
            obj = decode_provider(base64.b64decode(event['raw_body_base64'], validate=True))
            samples.append(obj if type(obj) is dict else {})
        except (ValueError, TypeError, UnicodeError):
            samples.append({})
    # A start with no durable result is also unknown, never zero generation.
    samples.extend({} for _ in range(len(starts)-len(results)))
    totals = {}
    for field in fields:
        known = [s[field] for s in samples if type(s.get(field)) is int and s[field] >= 0 and
                 (field != 'prompt_eval_count' or valid_prompt_count(s[field]))]
        totals[field] = {'known_subtotal': sum(known), 'unknown_requests': len(samples)-len(known),
                         'total': sum(known) if len(known) == len(samples) else None}
    logical = {e['logical_request_id'] for e in starts} | {
        e['attempt_id'] for e in events if e['event_type']=='attempt_start' and 'rendered_request' in e}
    return {'logical_requests': len(logical), 'physical_requests': len(starts),
            'physical_requests_scope':'architect generation only; see request_accounting for metadata/bootstrap',
            'durable_physical_results': len(results), 'ambiguous_results': sum(e.get('ambiguous_generation') is True for e in results),
            'origin': sorted({e['proposal_origin'] for e in starts}), 'fields': totals,
            'duration_unit': 'nanoseconds for provider fields; seconds for local transport/search',
            'cached_counts_are_subsets_not_added_to_prompt_total': True,
            'note': 'Missing counts remain unknown; shared P0 occurs once. Logical slots can stop before generation on identity failure. Token totals are tokenizer-specific.'}


def search_summary(events):
    # Each started attempt owns one fresh scan, even if identical parents,
    # results and timer values recur. Only unattempted final scans add work.
    scans = [e['context']['private_context'].get('scan') for e in events if e['event_type']=='attempt_start']
    for event in events:
        if event['event_type']=='terminal' and event.get('evaluation_context'):
            ctx = event['evaluation_context']
            if ctx.get('stop_category') is not None or event['reason'] in ('request_budget_blocked','request_render_failure'):
                scans.append(ctx.get('private_context',{}).get('scan'))
    scans = [s for s in scans if s is not None]
    return {'scans':scans, 'elapsed_seconds':sum(s['elapsed_seconds'] for s in scans),
            'operations':sum(s['proposed_count'] for s in scans),
            'metric_evaluations':sum(s['metric_evaluations'] for s in scans)}


def branch_report(result, context):
    events = read_events(result.output_dir)
    rebuilt = result.reconstruction or reconstruct_journal(result.output_dir)
    original = None if rebuilt.baseline_state is None else measure(context, rebuilt.baseline_state).to_dict()
    final = None if rebuilt.accepted_state is None else measure(context, rebuilt.accepted_state).to_dict()
    # Retain raw decisions verbatim, with an explicit reconstruction-backed label.
    outcomes = [dict(e, decision_confirmed=i < rebuilt.events_read and (
        e['decision'] != 'accepted' or (rebuilt.accepted_revision is not None and
        e['accepted_revision'] <= rebuilt.accepted_revision))) for i, e in enumerate(events)
        if e['event_type'] == 'outcome']
    for event in outcomes:
        event['outcome_status'] = event['decision'] if event['decision_confirmed'] else 'unconfirmed'
    summary_path = Path(result.output_dir) / 'summary.json'
    summary = json.loads(summary_path.read_text(encoding='utf-8')) if summary_path.is_file() else {}
    return {'run_dir': result.output_dir, 'run_id': result.run_id, 'proposal_mode': result.execution_mode,
            'evaluator_origin': 'real T5/T6', 'stop_category': result.stop_category, 'reason': result.reason,
            'trace_integrity': result.trace_integrity, 'exports_complete': result.exports_complete,
            'reconstruction_integrity': rebuilt.integrity, 'accepted_revision': rebuilt.accepted_revision,
            'original_p0': original, 'final': final,
            'delta_from_p0': None if final is None else {k: final[k]-original[k] for k in ('c','B','S')},
            'final_service_sizes': None if rebuilt.accepted_state is None else {
                s:sum(a.service_id==s for a in rebuilt.accepted_state.assignments) for s in context.config.service_ids},
            'attempts': outcomes, 'attempts_started': result.attempts_started, 'attempts_completed': result.attempts_completed,
            'first_transition': next((e for e in outcomes if e['kind']=='patch'), None),
            'search': search_summary(events),
            'replication_diagnostics': summary.get('replication_diagnostics'),
            'input_integrity': integrity_summary(events), 'treatment_exposure': treatment_summary(events),
            'model_usage': usage_summary(events), 'diagnostics': [d.code+': '+d.message for d in result.diagnostics]}


def markdown_report(report):
    lines = ['# SteerDec paired pilot', '', 'Origin: '+report['proposal_origin']+'. Real T5/T6 metrics/search.', '',
             'Shared P0: '+str(report.get('shared_p0_reference')), '',
             'Pair complete: '+str(report['pair_complete'])+'. Stop: '+report['reason']+'.', '',
             'Input integrity: '+report['input_integrity']['status']+'. Exact pre-dispatch counting: unavailable.', '',
             'Treatment exposure: '+report['treatment_exposure']['status']+'. Construction receipts do not establish model attention.', '',
             'Baseline response contract: '+report['treatment_exposure']['baseline_response_contract']['baseline_response_contract_status']+'. Schema and decoding receipts; output validity is separate.', '',
             'Service coverage: '+canonical_json(report['treatment_exposure'].get('service_coverage'))+'.', '',
             'Baseline compliance exposure: '+report['treatment_exposure'].get('baseline_compliance_exposure', 'not_applicable')+'. Construction and dispatch only; output validation remains authoritative.', '',
             'First common-parent state: '+str(report['first_common_parent'])+'.', '',
             '| Branch | Revision | Final c / B / S | Change from P0 | Stop |', '|---|---:|---|---|---|']
    for name, branch in report['runs'].items():
        final = branch['final']
        values = 'unavailable' if final is None else ' / '.join(str(final[k]) for k in ('c','B','S'))
        lines.append('| '+name+' | '+str(branch['accepted_revision'])+' | '+values+' | '+str(branch['delta_from_p0'])+' | '+branch['reason']+' |')
    lines.extend(['', 'Unique logical requests: '+str(report['model_usage']['logical_requests'])+
                  '; physical requests: '+str(report['model_usage']['physical_requests'])+'.', '',
                  '## Candidate decisions', ''])
    for name, branch in report['runs'].items():
        lines.append('- '+name+': search '+str(branch['search']['operations'])+' operations, '+str(branch['search']['elapsed_seconds'])+
                     ' seconds; model '+str(branch['model_usage']['logical_requests'])+' logical / '+str(branch['model_usage']['physical_requests'])+
                     ' physical requests; final service sizes '+str(branch['final_service_sizes'])+'.')
        for event in branch['attempts']:
            if event.get('prompt_budget') is not None:
                budget = event['prompt_budget']
                lines.append('- '+name+' input integrity: '+budget['input_integrity_status']+' / '+budget['input_integrity_reason']+
                    '; heuristic tokens '+str(budget['heuristic_input_tokens'])+'; observed prompt tokens '+str(budget['observed_prompt_tokens'])+
                    '; input capacity '+str(budget['input_capacity_tokens'])+'; reserved output '+str(budget['reserved_output_tokens'])+'.')
            gate = event['gate'] or {}
            details = gate.get('details',{})
            metrics = details.get('candidate', details.get('metrics',{}))
            lines.extend(['- '+name+' slot '+str(event['attempt_index'])+': '+event['outcome_status']+' (recorded '+event['decision']+') / '+event['reason']+
                          '; parent '+str(event['parent_id'])+'; retained '+str(event['retained_state_id'])+'.',
                          '  Candidate c/B/S: '+str({k:metrics.get(k) for k in ('c','B','S')})+'; target '+str(details.get('target'))+
                          '; gates '+canonical_json(details.get('gates'))+'.',
                          '  Changed entities: '+canonical_json(event['changed_entity_ids'])+'.',
                          '  Interpretation: '+canonical_json(event['interpretation'])+'; citation review: '+canonical_json(event.get('citation_statuses',{}))+
                          '; review flags '+canonical_json(event['review_flags'])+'.'])
    lines.extend(['', 'Provider/mock usage totals (unknown is null; cached counts are not added):', '',
                  '```json', json.dumps(report['model_usage'],indent=2), '```'])
    lines.extend(['', 'Request accounting (generation, metadata and bootstrap are separate):', '',
                  '```json', json.dumps(report['request_accounting'],indent=2), '```'])
    lines.extend(['', '## Limits', '', *report['limitations'], '',
                  'The JSON report records full candidate states, gate details, changes, per-run search work and usage with unknown counts.'])
    from .pilot_replication import markdown_diagnostics
    return '\n'.join(lines)+'\n' + markdown_diagnostics(report['runs'])


def run_paired_pilot(context, view, client, *, output_dir, journal_factory=None, scan_options=None):
    """Offline fake or explicit live adapter. No callback gate overrides exist.

    Execution order is shared P0, C2, C3, deterministic comparator. New output
    directories only; no retries of blocks, replacements, or automatic resumption.
    """
    from .pilot_ollama import PilotOllamaClient
    if type(client) is not PilotOllamaClient or type(view) is not EvidenceView or view.preparation_id != context.preparation_id or view.config.to_dict() != context.config.to_dict():
        raise ValueError('Frozen preparation, evidence and native client must match')
    if client.origin == 'live_ollama' and (journal_factory is not None or scan_options is not None):
        raise ValueError('Live runs cannot inject journal or search dependencies')
    root = Path(output_dir).absolute(); root.mkdir(parents=True, exist_ok=False)
    frozen = {'schema_version': 1, 'preparation_id': context.preparation_id, 'metric_context_id': context.context_id,
              'configuration': context.config.to_dict(), 'prompt_version': PROMPT_VERSION, 'schema_version_output': SCHEMA_VERSION, 'baseline_response_contract_version': BASELINE_RESPONSE_VERSION,
              'settings': client.settings.to_dict(), 'proposal_origin': client.origin, 'evidence_sha256': fingerprint(view.data),
              'order': ['shared_p0','C2','C3','comparator'], 'patch_slots': 2, 'max_logical_model_calls': 5,
              'comparator_transition_limit': 2, 'metric_policy': 'pilot-cut-all-within-pair-cosine-v1'}
    frozen['identity_policy'] = IDENTITY_POLICY
    frozen['request_policy'] = REQUEST_POLICY
    durable_json(root/'block.json', frozen)
    treatment_registry = []
    runs = {}; reference = None; reason = 'not_started'; preflight = None
    preflight_events = []; expected_digest = None
    # Known blocked input needs no service observation. The controller records
    # the same budget rejection; it cannot reach complete() without a binding.
    from .pilot_prompts import build_request
    try:
        from .pilot_treatment import verify_rendered
        preview_request = build_request(context,view,client.settings,phase='baseline')
        verify_rendered(preview_request)
        budget_blocked = preview_request.preview['blocked']
    except ArchitectViewError:
        budget_blocked = True  # Controller persists the typed failure without preflight/generation.
    if not budget_blocked:
        # Identical identity protocol for fake and explicitly opted-in native transport.
        with (root/'preflight.jsonl').open('xb') as stream:
            def record(event, **data):
                encoded = (canonical_json({'event_type': event, **data})+'\n').encode()
                if stream.write(encoded) != len(encoded):
                    raise OSError('Short preflight write')
                stream.flush(); os.fsync(stream.fileno())
                preflight_events.append({'event_type':event, **data})
            try:
                preflight = client.preflight(record)
            except Exception as exc:
                # No more metadata/generation calls after protocol or sink failure.
                preflight = {'ready':False,'reason':'preflight_failed','error':type(exc).__name__+': '+str(exc),
                             'persistence_or_protocol_uncertain':True,'origin':client.origin}
        durable_json(root/'preflight.json', preflight)
        if preflight['ready']:
            expected_digest = preflight['model_digest']
            durable_json(root/'model-identity.json', {'expected_digest':expected_digest,'policy':IDENTITY_POLICY,
                'limitation':'Boundary-observed consistency under a controlled runtime; not atomic attestation'})
    if preflight is None or preflight['ready']:
        mode = MOCK_MODEL_MODE if client.origin == 'mock_transport' else LIVE_MODEL_MODE
        shared = run_pilot(context.preparation_id, context.config, output_dir=root/'shared-p0', attempt_budget=1,
            execution_mode=mode, metric_context=context,
            source_driver=PilotModelSource(context,view,client,'C2',expected_digest=expected_digest,treatment_registry=treatment_registry), journal_factory=journal_factory)
        runs['shared_p0'] = branch_report(shared, context); reason = shared.reason
        if shared.has_baseline and shared.trace_integrity == 'intact' and shared.exports_complete and runs['shared_p0']['reconstruction_integrity']=='complete':
            reference = make_baseline_reference(shared.output_dir)
            for condition in ('C2','C3','comparator'):
                result = run_pilot(context.preparation_id, context.config, output_dir=root/condition, attempt_budget=2,
                    execution_mode=COMPARATOR_MODE if condition=='comparator' else mode,
                    metric_context=context, baseline_reference=reference, journal_factory=journal_factory, scan_options=scan_options,
                    diagnostic_view=view, diagnostic_condition=condition,
                    source_driver=None if condition=='comparator' else PilotModelSource(context,view,client,condition,expected_digest=expected_digest,treatment_registry=treatment_registry))
                runs[condition] = branch_report(result, context); reason = result.reason
                if (result.stop_category not in ('budget_exhausted','neighborhood_exhausted') or
                        result.trace_integrity != 'intact' or not result.exports_complete or runs[condition]['reconstruction_integrity']!='complete'):
                    break
    else:
        reason = 'preflight_'+preflight['reason']
    complete = all(name in runs and runs[name]['stop_category'] in ('budget_exhausted','neighborhood_exhausted') and
                   runs[name]['trace_integrity']=='intact' and runs[name]['exports_complete'] and runs[name]['reconstruction_integrity']=='complete'
                   for name in ('shared_p0','C2','C3','comparator'))
    all_events = [e for run in runs.values() for e in read_events(run['run_dir'])]
    input_integrity = integrity_summary(all_events)
    treatment_exposure = treatment_summary(all_events)
    eligible = complete and treatment_exposure['status'] in ('verified', 'not_applicable') and all(r['input_integrity_status'] == 'verified' for r in input_integrity['records'])
    report = {'schema_version':1, 'proposal_origin':client.origin, 'frozen_configuration':frozen,
              'shared_p0_reference':reference, 'preflight':preflight, 'pair_complete':complete, 'incomplete_pair':not complete,
              'reason':'paired_slots_finished' if complete else reason, 'runs':runs, 'model_usage':usage_summary(all_events),
              'model_identity_binding':None if expected_digest is None else {'expected_digest':expected_digest,'policy':IDENTITY_POLICY},
              'request_accounting':request_accounting(preflight_events+all_events),
              'input_integrity':input_integrity, 'treatment_exposure':treatment_exposure, 'comparison_eligible':eligible,
              'first_common_parent':None if reference is None else reference['state_id'],
              'architectural_correctness_verified':False, 'live_compatibility_verified':False,
              'limitations':['Visible-proxy instrumentation; no held-out architectural validation.',
                  'C3 minus C2 includes actionable search-supported critique and bounded evidence enrichment within a sequential policy.',
                  'Scripted advantages are test construction, not evidence of LLM effectiveness.' if client.origin=='mock_transport' else
                  'Matching slot seeds do not guarantee identical outputs or remove sequential effects.',
                  'An incomplete pair cannot establish a feedback-effect comparison.',
                  'Model identity is observed before each physical generation (including retries) and after each returned HTTP response; observations are not atomic attestation.',
                  'Context estimates do not establish actual token retention; source-reference hashes require the retained source run.']}
    durable_json(root/'report.json', report)
    durable_bytes(root/'report.md', markdown_report(report).encode('utf-8'))
    return report


def run_prepared_pair(prepared, client, **options):
    from .pilot_pipeline import validated_snapshot
    from .pilot_metrics import MetricContext
    snapshot = validated_snapshot(prepared)
    return run_paired_pilot(MetricContext.from_prepared(snapshot), EvidenceView.from_prepared(snapshot), client, **options)


def validate_reference_baseline(context, view, settings, baseline_run, origin):
    """Import a confirmed T8 shared P0 with its frozen runtime/prompt lineage.

    Canonical T9 requires a complete, eligible and reconstruction-consistent T8.
    No old refined final state or transitive baseline import is accepted.
    """
    from .pilot_journal import _decode, load_baseline_reference
    from .pilot_prompts import build_request
    from .pilot_metrics import METRIC_POLICY
    from .pilot_readiness import usable_digest
    source = Path(baseline_run).resolve()
    reference = make_baseline_reference(source)
    parent = load_baseline_reference(reference, context.preparation_id, context.config, context.context_id)
    block = _decode((source.parent/'block.json').read_bytes())
    expected = {'preparation_id':context.preparation_id, 'metric_context_id':context.context_id,
        'configuration':context.config.to_dict(), 'prompt_version':PROMPT_VERSION, 'schema_version_output':SCHEMA_VERSION, 'baseline_response_contract_version':BASELINE_RESPONSE_VERSION,
        'settings':settings.to_dict(), 'proposal_origin':origin, 'evidence_sha256':fingerprint(view.data),
        'metric_policy':METRIC_POLICY, 'identity_policy':IDENTITY_POLICY, 'request_policy':REQUEST_POLICY}
    if any(block.get(k) != v for k,v in expected.items()):
        raise ValueError('Imported P0 block preparation/metric/prompt/evidence/runtime lineage mismatch')
    events = read_events(source)
    starts = [e for e in events if e['event_type']=='attempt_start']
    rendered = build_request(context,view,settings,phase='baseline')
    if (len(starts)!=1 or starts[0]['kind']!='baseline' or
            starts[0].get('rendered_request',{}).get('payload')!=rendered.payload or
            starts[0]['execution_mode'] != (MOCK_MODEL_MODE if origin=='mock_transport' else LIVE_MODEL_MODE)):
        raise ValueError('Imported P0 is not the current teacher-blind native baseline request')
    identity = starts[0].get('model_identity',{})
    if identity.get('policy')!=IDENTITY_POLICY or not usable_digest(identity.get('expected_digest')):
        raise ValueError('Imported P0 has no compatible model identity binding')
    # Reports alone cannot authorize T9: bind every required sibling to the
    # reconstructed journal, exact shared P0, current block and integrity receipts.
    report = _decode((source.parent/'report.json').read_bytes())
    required = {'shared_p0': 'shared-p0', 'C2': 'C2', 'C3': 'C3', 'comparator': 'comparator'}
    if (source.name != 'shared-p0' or block.get('order') != list(required) or
            report.get('pair_complete') is not True or report.get('comparison_eligible') is not True or
            report.get('frozen_configuration') != block or set(report.get('runs', {})) != set(required) or
            report.get('shared_p0_reference') != reference or report.get('first_common_parent') != parent.state_id or
            report.get('input_integrity', {}).get('status') != 'verified' or
            report.get('treatment_exposure', {}).get('status') != 'verified'):
        raise ValueError('Canonical T9 requires a complete comparison-eligible T8 source')
    all_events = []
    for condition, directory in required.items():
        path = source.parent/directory
        branch = report['runs'][condition]
        rebuilt = reconstruct_journal(path, expected_preparation_id=context.preparation_id,
            expected_config=context.config)
        run = _decode((path/'run.json').read_bytes())
        branch_events = read_events(path)
        summary = _decode((path/'summary.json').read_bytes())
        expected_mode = COMPARATOR_MODE if condition == 'comparator' else starts[0]['execution_mode']
        if (Path(branch.get('run_dir', '')).resolve() != path or run.get('run_id') != branch.get('run_id') or
                run.get('execution_mode') != expected_mode or rebuilt.integrity != 'complete' or
                rebuilt.stop_category not in ('budget_exhausted', 'neighborhood_exhausted') or
                rebuilt.baseline_state != parent or rebuilt.accepted_state is None or
                branch.get('trace_integrity') != 'intact' or branch.get('exports_complete') is not True or
                branch.get('reconstruction_integrity') != 'complete' or
                branch.get('stop_category') != rebuilt.stop_category or branch.get('reason') != rebuilt.reason or
                branch.get('accepted_revision') != rebuilt.accepted_revision or
                (branch.get('final') or {}).get('state_id') != rebuilt.accepted_state.state_id or
                (branch.get('original_p0') or {}).get('state_id') != parent.state_id or
                summary.get('accepted_revision') != rebuilt.accepted_revision or
                summary.get('accepted_state_id') != rebuilt.accepted_state.state_id):
            raise ValueError('Canonical T9 source T8 reconstruction/confirmed-state mismatch: ' + condition)
        if condition != 'shared_p0' and (not branch_events or
                branch_events[0].get('event_type') != 'baseline_import' or
                branch_events[0].get('reference') != reference):
            raise ValueError('Canonical T9 source T8 shared-P0 lineage mismatch: ' + condition)
        all_events.extend(branch_events)
    if (integrity_summary(all_events)['status'] != 'verified' or
            treatment_summary(all_events)['status'] != 'verified'):
        raise ValueError('Canonical T9 source T8 input/treatment integrity is unverified')
    return reference, parent, identity['expected_digest'], block


def run_reference_pair(context, view, client, *, baseline_run, reference, output_dir,
                       journal_factory=None, scan_options=None):
    """Explicit staged C3/C4, <=4 new slots; no P0 generation or comparator.

    A missing/bad reference makes this comparison unavailable without transport.
    Independently requested C3 remains available through the teacher-free APIs.
    """
    from .pilot_ollama import PilotOllamaClient
    from .pilot_reference import ReferenceArtifact, load_reference, save_reference
    from .pilot_evaluation import PilotEvaluation
    from .pilot_prompts import build_request
    if (type(client) is not PilotOllamaClient or type(view) is not EvidenceView or
            view.preparation_id!=context.preparation_id or view.config.to_dict()!=context.config.to_dict()):
        raise ValueError('Frozen context/evidence and native client must match')
    if client.origin=='live_ollama' and (journal_factory is not None or scan_options is not None):
        raise ValueError('Live reference comparisons cannot inject journal/search dependencies')
    root = Path(output_dir).absolute()
    root.mkdir(parents=True,exist_ok=False)
    runs, preflight_events = {}, []
    treatment_registry = []
    historical = baseline = expected_digest = frozen_reference = preflight = precheck = None
    reference_compatible = False
    status, reason = 'unavailable', 'invalid_imported_baseline'
    error = None
    construction_failure = None
    frozen = {'schema_version':1, 'stage':'C3/C4-reference-comparison-v1', 'order':['C3','C4'],
        'preparation_id':context.preparation_id,'metric_context_id':context.context_id,
        'configuration':context.config.to_dict(), 'settings':client.settings.to_dict(),
        'prompt_version':PROMPT_VERSION, 'schema_version_output':SCHEMA_VERSION, 'baseline_response_contract_version':BASELINE_RESPONSE_VERSION,
        'evidence_sha256':fingerprint(view.data), 'identity_policy':IDENTITY_POLICY, 'request_policy':REQUEST_POLICY,
        'patch_slots_per_branch':2, 'max_new_logical_generation_slots':4, 'new_baseline_slots':0}
    durable_json(root/'block.json',frozen)
    try:
        historical, baseline, expected_digest, source_block = validate_reference_baseline(
            context,view,client.settings,baseline_run,client.origin)
        durable_json(root/'baseline-lineage.json',{'reference':historical,'source_block':source_block,
            'source_block_sha256':fingerprint(source_block),'historical_usage':usage_summary(read_events(baseline_run)),
            'charged_as_new_generation':False})
        reason = 'c4_unavailable'
        frozen_reference = (reference if type(reference) is ReferenceArtifact else load_reference(reference))
        frozen_reference.check_compatible(context.preparation_id, context.config.entity_ids)
        reference_compatible = True
        status = frozen_reference.metadata['status']
        reason = 'reference_audit_failure'
        save_reference(frozen_reference,root/'reference')
        if not frozen_reference.usable:
            reason = 'c4_unavailable_uninformative_reference'
        else:
            reason = 'comparison_precheck_failed'
            attempt = PilotEvaluation(context,scan_options=scan_options).prepare(baseline,baseline)
            precheck = attempt.to_dict()
            durable_json(root/'initial-scan.json',precheck)
            if attempt.stop_category in ('evidence_failure','infrastructure_failure'):
                reason = attempt.reason
            else:
                previews = {}
                if attempt.stop_category is None:
                    for condition in ('C3','C4'):
                        rendered = build_request(context,view,client.settings,phase='patch',parent=baseline,
                            condition=condition,private_context=attempt.private_context,
                            reference=frozen_reference if condition=='C4' else None)
                        previews[condition] = rendered.to_dict()
                    durable_json(root/'initial-requests.json',previews)
                if any(r['preview']['blocked'] for r in previews.values()):
                    reason = 'request_budget_blocked'
                else:
                    reason = 'preflight_failed'
                    with (root/'preflight.jsonl').open('xb') as stream:
                        def record(event, **data):
                            value = {'event_type':event,**data}
                            encoded = (canonical_json(value)+'\n').encode('utf-8')
                            if stream.write(encoded)!=len(encoded):
                                raise OSError('Short preflight write')
                            stream.flush(); os.fsync(stream.fileno())
                            preflight_events.append(value)
                        preflight = client.preflight(record)
                    durable_json(root/'preflight.json',preflight)
                    if not preflight['ready']:
                        reason = 'preflight_'+preflight['reason']
                    elif preflight['model_digest'] != expected_digest:
                        reason = 'imported_model_identity_mismatch'
                    else:
                        durable_json(root/'model-identity.json',{'expected_digest':expected_digest,'policy':IDENTITY_POLICY})
                        mode = MOCK_MODEL_MODE if client.origin=='mock_transport' else LIVE_MODEL_MODE
                        for condition in ('C3','C4'):
                            result = run_pilot(context.preparation_id,context.config,output_dir=root/condition,
                                attempt_budget=2,execution_mode=mode,metric_context=context,baseline_reference=historical,
                                source_driver=PilotModelSource(context,view,client,condition,expected_digest=expected_digest,
                                    reference=frozen_reference if condition=='C4' else None,treatment_registry=treatment_registry),
                                journal_factory=journal_factory,scan_options=scan_options)
                            runs[condition] = branch_report(result,context)
                            reason = result.reason
                            if (result.stop_category not in ('budget_exhausted','neighborhood_exhausted') or
                                result.trace_integrity!='intact' or not result.exports_complete or
                                runs[condition]['reconstruction_integrity']!='complete'):
                                break
    except Exception as exc:
        # A failed requested comparison never generates replacement P0 or drops
        # confirmed branch results. Reports distinguish unavailable input from IO.
        error = type(exc).__name__+': '+str(exc)
        if isinstance(exc, ArchitectViewError):
            construction_failure = exc.details
            reason = exc.reason
        if reason == 'c4_unavailable':
            status = 'invalid_or_incompatible'
    complete = all(name in runs and runs[name]['stop_category'] in ('budget_exhausted','neighborhood_exhausted') and
        runs[name]['trace_integrity']=='intact' and runs[name]['exports_complete'] and
        runs[name]['reconstruction_integrity']=='complete' for name in ('C3','C4'))
    all_events = [e for branch in runs.values() for e in read_events(branch['run_dir'])]
    input_integrity = integrity_summary(all_events)
    treatment_exposure = treatment_summary(all_events)
    eligible = complete and treatment_exposure['status'] in ('verified', 'not_applicable') and all(r['input_integrity_status'] == 'verified' for r in input_integrity['records'])
    if construction_failure is not None:
        treatment_exposure['failures'].append(construction_failure)
        treatment_exposure['status'] = construction_failure['reason']
        eligible = False
    exposed = [e for e in all_events if e['event_type']=='attempt_start' and
               e['rendered_request']['preview'].get('reference_advice',{}).get('exposed') is True]
    report = {'schema_version':1,'stage':'C3/C4-reference-comparison-v1', 'proposal_origin':client.origin,
        'frozen_configuration':frozen,'pair_complete':complete,'incomplete_pair':not complete,
        'reason':'reference_pair_slots_finished' if complete else reason,'error':error,'runs':runs,
        'shared_p0_reference':historical, 'first_common_parent':None if baseline is None else baseline.state_id,
        'reference_status':status, 'reference_id':None if frozen_reference is None else frozen_reference.artifact_id,
        'c4_available':reference_compatible and frozen_reference.usable,
        'reference_upstream_costs':None if frozen_reference is None else frozen_reference.metadata['provenance']['costs'],
        'exposed_attempts':len(exposed), 'teacher_effect_established':False, 'aggregate_fidelity':None,
        'initial_scan':precheck,'preflight':preflight,
        'model_identity_binding':{'expected_digest':expected_digest,'policy':IDENTITY_POLICY},
        'historical_p0_usage':None if historical is None else usage_summary(read_events(baseline_run)),
        'historical_p0_charged_again':False,'new_baseline_generation_slots':0,
        'model_usage':usage_summary(all_events), 'request_accounting':request_accounting(preflight_events+all_events),
        'input_integrity':input_integrity, 'treatment_exposure':treatment_exposure, 'comparison_eligible':eligible,
        'limitations':['First transition has a shared parent; later accepted parents may diverge.',
            'Synthetic references/scripted completions test mechanics, not teacher benefit.',
            'No aggregate fidelity formula adopted; association/exposure/membership relationships are recorded separately.',
            'Claim support and justification of divergence are not assessed automatically.',
            'Runtime identity checks are boundary observations, not atomic attestation.',
            'C4 unavailability does not prevent independently requested teacher-free execution.']}
    durable_json(root/'report.json',report)
    from .pilot_replication import markdown_diagnostics
    durable_bytes(root/'report.md', ('# Staged C3/C4 reference comparison\n\n'+
        'Origin: '+client.origin+'. Pair complete: '+str(complete)+'. Reason: '+report['reason']+'.\n\n'+
        'Input integrity: '+report['input_integrity']['status']+'. See report.json for per-attempt observed counts and reserved capacity.\n\n'+
        'Baseline response contract: '+treatment_exposure['baseline_response_contract']['baseline_response_contract_status']+'.\n\n'+
        'Treatment exposure: '+treatment_exposure['status']+'. Construction receipts do not establish model attention.\n\n'+
        'New logical slots: '+str(report['model_usage']['logical_requests'])+' (ceiling 4); P0 imported, no new P0 dispatch.\n\n'+
        '\n'.join(report['limitations'])+'\n' + markdown_diagnostics(report['runs'])).encode('utf-8'))
    return report


def run_prepared_reference_pair(prepared, client, **options):
    from .pilot_pipeline import validated_snapshot
    from .pilot_metrics import MetricContext
    snapshot = validated_snapshot(prepared)
    return run_reference_pair(MetricContext.from_prepared(snapshot),EvidenceView.from_prepared(snapshot),client,**options)
