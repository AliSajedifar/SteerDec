"""Enabled six-project reference campaign. Historical controls are report-only."""
import json
from pathlib import Path
from time import perf_counter
from .graph_reference import VERSION, CAMPAIGN, ORDER, Profile, render, agreement
from .medium_capacity import CapacityError, MODEL_DIGEST, POLICY, input_budget, NativeVocabulary, Accounting
from .llm_focus_delivery import setup_native
from .benchmark_expansion import arm_binding, ProgressClient, report_payload as base_report
from .weighted_episode_protocol import load_input
from .weighted_episode_public import public_current
from .weighted_representation import require
from .weighted_pair_export import raw_json, sha
from .v3_journal import _decode
from .v3_turbomq import fingerprint

INPUT_NAME = 'SteerDec_Graph_Reference_v1_Inputs.zip'
NOTEBOOK_NAME = 'SteerDec_Graph_Reference_v1.ipynb'


def first_payload(name, value, accounting=None):
    c, p0 = load_input(value)
    info = {'contract': c, 'state': p0, 'states': [p0], 'edits': 0, 'attempts': []}
    return render(public_current(c, p0, 0, value['original']['source_cards']), info,
                  policy=POLICY if name == 'DayTrader' else None, accounting=accounting)


def load_bundle(path):
    from .explainability_evidence import read_zip
    raw = read_zip(path); manifest = json.loads(raw.pop('MANIFEST.json'))
    require(manifest['schema'] == CAMPAIGN and set(raw) == set(manifest['files']), 'reference_manifest')
    for n, b in raw.items():
        require(manifest['files'][n] == {'sha256': sha(b), 'bytes': len(b)}, 'reference_hash:' + n)
    meta = _decode(raw['bundle.json'])
    require(meta['campaign_id'] == CAMPAIGN and meta['input_interface'] == VERSION
            and meta['model_digest'] == MODEL_DIGEST and meta['schedule'] == list(ORDER)
            and meta['max_generation_starts'] == 18 and meta['max_graph_scans'] == 0
            and meta['arm_order'] == ['LLM'] and meta['default_enabled'] is True,
            'reference_fixed_settings')
    root = Path(__file__).resolve().parents[1]
    for n, h in meta['source_binding']['files'].items():
        require(sha((root/n).read_bytes()) == h == sha(raw['source/'+n]), 'reference_source:'+n)
    inputs = {}
    for name in ORDER:
        data = raw['inputs/'+name+'.json']; value = _decode(data)
        require(sha(data) == meta['frozen_inputs'][name], 'reference_frozen_input:'+name)
        require(arm_binding(value) == meta['arm_bindings'][name], 'reference_P0_contract:'+name)
        require(fingerprint(first_payload(name, value).payload) == meta['initial_payloads'][name], 'reference_first_request:'+name)
        inputs[name] = value
    return {'metadata': meta, 'inputs': inputs, 'roster': _decode(raw['ROSTER.json']),
            'baselines': _decode(raw['BASELINES.json']),
            'binding': {'campaign_id': CAMPAIGN, 'metadata_sha256': fingerprint(meta), 'input_sha256': sha(Path(path).read_bytes())}}


def setup_accounting(client,local,output):
    """One verbose metadata observation; reuse pinned runtime native library."""
    from .pilot_readiness import observed_request
    from .weighted_episode import durable_file
    root=Path(__file__).resolve().parents[1]/'tokenizer'
    reference=json.loads((root/'TOKENIZER_REFERENCE.json').read_bytes())
    binding=json.loads((root/'BINDING.json').read_bytes())
    # No vocabulary/tokenizer downloads in Colab: vocabulary is in the input,
    # libllama is part of the already pinned provider distribution.
    folder=Path(local)/'runtime/0.33.3/lib/ollama'
    libraries=sorted({p.resolve() for p in folder.glob('libllama.so*')})
    require(len(libraries)==1,'TOKENIZER_EQUIVALENCE_UNRESOLVED:pinned_native_library_missing_or_ambiguous')
    observations=[]
    def record(kind,**data):
        import base64
        encoded=data.pop('raw_body_base64',None)
        if encoded is not None:
            b=base64.b64decode(encoded);data.update(response_bytes=len(b),response_sha256=sha(b))
        observations.append({'kind':kind,**data})
    durable_file(Path(output)/'tokenizer-metadata-start.json',raw_json({'endpoint':'show','verbose':True,'generation':False}))
    show,error=observed_request(client,record,request_id='medium-tokenizer:show',endpoint='show',
                               payload={'model':'qwen2.5:14b','verbose':True})
    durable_file(Path(output)/'tokenizer-metadata.json',raw_json(observations))
    require(error is None and show['template']==reference['show']['template'],
            'TOKENIZER_EQUIVALENCE_UNRESOLVED:actual_template')
    info=show['model_info']
    selected={k:info.get(k) for k in binding['gguf_tokenizer_keys']}
    require(fingerprint(selected)==binding['gguf_tokenizer_sha256'],
            'TOKENIZER_EQUIVALENCE_UNRESOLVED:actual_vocabulary_merges_rules')
    tokenizer=NativeVocabulary(libraries[0],root/'vocabulary-only.gguf',binding)
    try:
        accounting=Accounting(tokenizer,reference,{c['request_file']:(root/c['request_file']).read_bytes()
                                                  for c in reference['calibrations']})
        fixture=binding['boundary_fixture']
        require(tokenizer.encode(fixture['text'])==fixture['ids'],'TOKENIZER_EQUIVALENCE_UNRESOLVED:literal_Unicode')
        durable_file(Path(output)/'tokenizer-attestation.json',raw_json({'identity':accounting.identity,
            'calibrations':accounting.calibrations,'native_boundary_fixture_equal':True,
            'generation_calls':0,'tensor_loads':0,'runtime_native_dependency':'VERIFIED'}))
        return accounting
    except BaseException:
        tokenizer.close();raise


def initial_capacity(bundle, accounting):
    measured = []
    for name, value in bundle['inputs'].items():
        request = first_payload(name, value)
        facts, _ = accounting.measure(request.payload)
        try:
            input_budget(facts['input_tokens']); status = 'COMPATIBLE'
        except CapacityError as exc:
            status = exc.facts['status']
        measured.append({'project': name, **facts, 'status': status, 'scheduled': status == 'COMPATIBLE',
            'byte_policy': request.base.envelope_policy or 'original-small-65536',
            'initial_utf8_bytes': len((request.payload['system']+request.payload['prompt']).encode()),
            'byte_limit': 131072 if name == 'DayTrader' else 65536,
            'initial_payload_sha256': fingerprint(request.payload)})
    return measured


class ReferenceClient:
    """Persist host timing after reservation, before the existing provider boundary."""
    def __init__(self, client, directory):
        self.client, self.directory = client, Path(directory)
    def __getattr__(self, name):
        return getattr(self.client, name)
    def complete(self, rendered, logical_id, record, **kwargs):
        from .weighted_episode import durable_file
        durable_file(self.directory/('reference-'+logical_id.rsplit(':', 1)[-1]+'.json'), raw_json({
            'logical_id': logical_id, 'payload_sha256': fingerprint(rendered.payload),
            'reference_construction_seconds': rendered.construction_seconds,
            'scope': 'one actual pre-dispatch reference construction; no candidate scoring'}))
        return self.client.complete(rendered, logical_id, record, **kwargs)


def report_payload(bundle, states, failure, timings, ledger):
    from fractions import Fraction
    from .weighted_pair_report import markdown_table
    # Preserve existing deterministic post-run arithmetic/tradeoffs and raw evidence.
    payload, report = base_report(bundle, states, {}, failure, timings, ledger)
    report.update(input_interface=VERSION, arm_order=['LLM'], max_generation_starts=18,
                  max_graph_scans=0, deferred={'Solo': 'DEFERRED_CAPACITY_BLOCKED'},
                  capacity=bundle['roster'], baselines=bundle['baselines'])
    report['rounds'] = [r for r in report['rounds'] if r['arm'] == 'LLM']
    for name, p in report['projects'].items():
        p['arms'].pop('GRAPH')
        actual = states.get(name, {}).get('attempts', [])
        p['positive_rounds'] = sum(a.get('outcome') == 'committed' for a in actual)
        p['repeated_negative_scopes'] = sum(a.get('outcome') == 'repeated_focus_same_parent' for a in actual)
        p['cumulative_movements'] = states[name]['projects'][name]['edits'] if name in states else 0
        p['baseline_comparison'] = {}
        baseline = bundle['baselines']['projects'][name]
        for arm in ('LLM_v1.1', 'GRAPH'):
            p['baseline_comparison'][arm] = {
                'final_Q_difference': str(Fraction(p['arms']['LLM']['final_Q_w'])-Fraction(baseline[arm]['final_Q_w'])),
                'scope': 'Within-project trajectory comparison; no unscanned same-parent reference gain is inferred.'}
        p['Graph_path_equal'] = len(actual) == 3 and [a.get('child', None).state_id if a.get('outcome') == 'committed'
            else a['reservation']['parent_state_id'] for a in actual] == [r['retained_state_id'] for r in baseline['GRAPH']['rounds']]
        for row in (r for r in report['rounds'] if r['project'] == name and r['round']):
            if row['round'] > len(actual):
                row['reference_focus'] = None
                continue
            a = actual[row['round']-1]
            ref = a['reservation']['verification']['reference_focus']
            row.update(reference_focus=ref, final_LLM_focus=a.get('focus'), **agreement(ref['focus'], a.get('focus')))
            timing = ledger/name/'LLM'/('reference-'+str(a['reservation']['slot'])+'.json')
            row['reference_construction_seconds'] = _decode(timing.read_bytes())['reference_construction_seconds'] if timing.exists() else None
            # Trace is present once in the provider receipt, never in the prompt.
            row['reference_trace_member'] = name+'/provider/slot-'+str(a['reservation']['slot'])+'/receipt.json'
    report['interpretation'] = ('All six recorded paths reproduce Graph: Graph-like behavior with LLM overhead; no demonstrated LLM advantage.'
        if all(p['Graph_path_equal'] for p in report['projects'].values()) else
        'Development hypothesis only. Equality/overlap describe outputs, not neural copying, faithfulness, or efficacy. '
        'A reference can repeat an exhausted scope or anchor away from a useful deviation. All failures and worse outcomes remain included.')
    report['limits'] = [x for x in report['limits'] if not x.startswith(('Graph start checkpoints', 'Byte bounds'))] + [
        'Every full prospective request uses matched native token accounting before reservation; runtime GPU execution remains environment-specific.',
        'Six exposed development projects; Solo deferred. No held-out or uniform-study claim. Plants retains its historical initializer exception.',
        'No raw-Q aggregation across projects, accuracy over correlated rounds, reference efficacy score, or guaranteed improvement.',
        'Companion is deterministic, post-run and read-only. No online rationale, critic, reflection, or explanation generation.']
    payload['SUMMARY.json'] = raw_json(report)
    payload['TABLES.md'] = markdown_table(report['rounds'], ['project', 'round', 'outcome', 'exact_Q_w', 'exact_delta_Q_w', 'cumulative_movements']).encode()
    payload['COMPANION.md'] = ('# Post-run evidence companion\n\n'+report['interpretation']+'\n\n'
        'SUMMARY.json preserves per-round endpoint arithmetic, affected relations, legacy metrics, negative contributions, '
        'movement costs, candidate counts and provider usage. Enriched metrics and neural causes are not inferred. '
        'Reference traces are host-owned receipt evidence. Baseline comparisons are within-project trajectories after divergence.\n\n'
        +'\n'.join('- '+x for x in report['limits'])+'\n').encode()
    return payload, report


def hosted_run(input_path, folder, output, *, prepare=None, local_runtime='/content/steerdec-explainability-runtime', accounting_factory=None):
    from .weighted_episode import run_episode, durable_file
    from .explainability_progress import Progress
    from .explainability_reporting import compact_report, DIAGNOSTICS
    import traceback
    root = Path(output); root.mkdir(parents=True, exist_ok=True); bundle = load_bundle(input_path)
    ledger = Path(folder)/'benchmark-expansion-ledger'/CAMPAIGN
    try:
        ledger.mkdir(parents=True, exist_ok=False); fresh = True
    except FileExistsError:
        fresh = False
    if not fresh:
        if (ledger/'claim.json').exists():
            require(_decode((ledger/'claim.json').read_bytes()) == bundle['binding'], 'existing_reference_binding_changed')
        if (ledger/'export.json').exists():
            result = _decode((ledger/'export.json').read_bytes())
            require(sha(Path(result['review']['path']).read_bytes()) == result['review']['sha256'], 'saved_export_changed')
            return result
        payload = {'STATUS.json': raw_json({'status': 'INTERRUPTED_NO_REDISPATCH', 'binding': bundle['binding'],
            'actual_costs': 'Durable prefix retained; no new setup, scan, or dispatch'})}
        for p in ledger.rglob('*'):
            if p.is_file() and p.suffix in ('.json', '.jsonl'):
                payload['durable-prefix/'+p.relative_to(ledger).as_posix()] = p.read_bytes()
        return {'status': 'INTERRUPTED_NO_REDISPATCH', 'review': compact_report(root/'report_for_chatgpt.zip', payload)}
    durable_file(ledger/'claim.json', raw_json(bundle['binding']))
    states = {}; timings = {}; failure = None; stop = None; accounting = None; started = perf_counter()
    with (root/'progress.log').open('x', encoding='utf-8') as log:
        progress = Progress(log=log)
        try:
            with progress.during('pinned GPU runtime and native vocabulary accounting', total=18, unissued=18):
                client, digest, stop = (prepare or (lambda: setup_native(root, Path(local_runtime), progress)))()
                require(digest == MODEL_DIGEST, 'reference_model_identity')
                accounting = (accounting_factory or setup_accounting)(client, Path(local_runtime), root)
                bundle['roster'] = initial_capacity(bundle, accounting)
                durable_file(ledger/'CAPACITY.json', raw_json(bundle['roster']))
            client = ProgressClient(client, progress, 18)
            for name, value in bundle['inputs'].items():
                row = next(r for r in bundle['roster'] if r['project'] == name)
                if not row['scheduled']:
                    progress.update(name+' '+row['status']); continue
                profile = Profile(name, accounting); t = perf_counter(); episode_dir = ledger/name/'LLM'
                episode_failure = None
                try:
                    with progress.during(name+' Graph-Reference v1: one model focus, at most three starts'):
                        states[name] = run_episode({name: value}, episode_dir, ReferenceClient(client, episode_dir), digest,
                            {**bundle['binding'], 'arm_binding': arm_binding(value)}, enabled=True, profile=profile)
                except CapacityError as exc:
                    # Honest affected-episode stop; no truncation, retry, or slot transfer.
                    row.update(status=exc.facts['status'], later_request_blocker=exc.facts)
                    episode_failure = exc.facts
                    states[name] = run_episode({name: value}, episode_dir, None, None,
                        {**bundle['binding'], 'arm_binding': arm_binding(value)}, enabled=True, profile=profile)
                finally:
                    timings[name] = {'LLM_episode_seconds_including_reconstruction': perf_counter()-t,
                        'view_seconds_including_reconstruction': profile.view_seconds,
                        'reference_seconds_including_reconstruction': profile.reference_seconds,
                        'reference_constructions_including_reconstruction': profile.reference_constructions}
                if episode_failure is None:
                    require(states[name]['closed'] == 'schedule_complete', 'LLM_first_infrastructure_failure')
        except (Exception, KeyboardInterrupt) as exc:
            failure = {'type': type(exc).__name__, 'message': str(exc)}
            if isinstance(exc, CapacityError): failure.update(exc.facts)
            (root/'EXECUTION_ERROR.txt').write_text(traceback.format_exc(), encoding='utf-8')
            for name, value in bundle['inputs'].items():
                path = ledger/name/'LLM/episode.jsonl'
                if name not in states and path.exists() and accounting:
                    try:
                        states[name] = run_episode({name: value}, path.parent, None, None,
                            {**bundle['binding'], 'arm_binding': arm_binding(value)}, enabled=True, profile=Profile(name, accounting))
                    except Exception as recovery:
                        failure.setdefault('recovery_errors', {})[name] = str(recovery)
        finally:
            if stop:
                try: stop()
                except Exception as exc: (root/'CLEANUP_ERROR.json').write_bytes(raw_json({'error': str(exc)}))
    timings['total_hosted_seconds_before_report'] = perf_counter()-started
    payload, report = report_payload(bundle, states, failure, timings, ledger)
    if not failure and any(r['status'] != 'COMPATIBLE' for r in bundle['roster']):
        report['status'] = 'schedule_complete_with_capacity_blocker'
    unresolved = [p for p in bundle['inputs'] if p not in states and (ledger/p/'LLM/episode.jsonl').exists()]
    if unresolved:
        report.update(generation_starts_known_prefix=report['generation_starts'], generation_starts=None,
            generation_reservations=None, scientific_status='UNVERIFIABLE_PREFIX', unreconstructed_projects=unresolved)
        for name in unresolved:
            payload['unreconstructable/'+name+'/episode.jsonl'] = (ledger/name/'LLM/episode.jsonl').read_bytes()
    report['technical_runtime_accounting'] = {'readiness': 'NOT_RECORDED', 'separate_from_scientific_starts': True,
        'tokenization_calls': accounting.tokenizer.calls if accounting else None,
        'tokenization_seconds': accounting.tokenizer.seconds if accounting else None,
        'tokenizer_generation_calls': 0, 'vocabulary_tensor_count': 0}
    readiness = root/'readiness/readiness.json'
    if readiness.is_file():
        report['technical_runtime_accounting']['readiness'] = _decode(readiness.read_bytes())['request_accounting']
    for path in [*root.glob('tokenizer-*.json'), *[(root/n) for n in DIAGNOSTICS], *root.glob('readiness/*.json*')]:
        if path.is_file(): payload['runtime/'+path.relative_to(root).as_posix()] = path.read_bytes()
    report['allowance'] = {'campaign_id': CAMPAIGN, 'maximum_starts': 18, 'per_project': 3,
        'reuse_or_reallocation': False, 'graph_control_starts': 0,
        'claimed_projects': list(ORDER), 'binding': bundle['binding'],
        'charged_reservations': report['generation_reservations'], 'observed_transport_starts': report['generation_starts']}
    payload['SUMMARY.json'] = raw_json(report)
    payload['AUDIT_REFERENCE.json'] = raw_json({'durable_directory': str(ledger),
        'full_candidate_tables': 'Per-project LLM/attempt-N.scan.json.gz retained in Drive',
        'journals': 'Per-project LLM/episode.jsonl retained intact; current report projects raw request/response evidence once',
        'source_binding': bundle['metadata']['source_binding'], 'frozen_inputs': bundle['metadata']['frozen_inputs']})
    if accounting: accounting.tokenizer.close()
    review = compact_report(root/'report_for_chatgpt.zip', payload,
        omissions=['Full unselected candidate tables and journals remain in Drive; no models, nested archives or historical report copies.'])
    result = {k: report[k] for k in ('status', 'scientific_status', 'generation_starts', 'generation_reservations',
        'graph_scan_reservations', 'graph_scan_start_records', 'graph_completed_scans', 'failure')}
    result.update(capacity=report['capacity'], review=review)
    durable_file(ledger/'export.json', raw_json(result))
    return result
