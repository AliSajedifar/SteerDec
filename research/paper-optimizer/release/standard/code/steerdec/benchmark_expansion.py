"""Fixed new-project schedule and packaging adapter; scientific policies unchanged."""
import json
from pathlib import Path
from time import perf_counter
import zipfile

from .llm_focus_interface import Profile, DECLARATION, VERSION, prospective_bound
from .llm_focus_delivery import MODEL_DIGEST, setup_native
from .weighted_episode_protocol import load_input, source_identity
from .weighted_episode_public import public_current
from .weighted_representation import require
from .weighted_pair_export import raw_json, archive_files, provider_projection, sha
from .v3_journal import _decode
from .v3_turbomq import fingerprint

CAMPAIGN = 'benchmark-expansion-v1-focus-v11-seed1730'
INPUT_NAME = 'SteerDec_Benchmark_Expansion_Inputs.zip'
NOTEBOOK_NAME = 'SteerDec_Benchmark_Expansion.ipynb'
PETCLINIC_CAMPAIGN = 'benchmark-expansion-petclinic-textblocks-v1-seed1730'
PETCLINIC_INPUT_NAME = 'SteerDec_PetClinic_TextBlocks_Inputs.zip'
PETCLINIC_NOTEBOOK_NAME = 'SteerDec_PetClinic_TextBlocks.ipynb'
CAMPAIGNS = (CAMPAIGN, PETCLINIC_CAMPAIGN)
ORDER = ('JPetStore', 'PetClinic-SpringFramework', 'DayTrader', 'Solo')


class ProgressClient:
    def __init__(self, client, progress, maximum):
        self.client,self.progress,self.maximum,self.calls=client,progress,maximum,0
    def __getattr__(self,name):return getattr(self.client,name)
    def complete(self,rendered,logical_id,record,**kwargs):
        self.calls+=1
        with self.progress.during('one v1.1 proposal; provider metadata and model wait',
                position=self.calls,total=self.maximum,unissued=self.maximum-self.calls,job=logical_id):
            result=self.client.complete(rendered,logical_id,record,**kwargs)
        self.progress.update('deterministic confirmation and durable reconstruction',completed=self.calls)
        return result


class ExpansionProfile:
    """Only schedule metadata varies. Rendering delegates to the untouched v1.1."""
    def __init__(self, project, campaign=CAMPAIGN):
        require(campaign in CAMPAIGNS, 'fixed_campaign_required')
        require(campaign != PETCLINIC_CAMPAIGN or project == 'PetClinic-SpringFramework', 'petclinic_only_campaign')
        self.project, self.campaign = project, campaign
        self.renderer = Profile()

    def verify(self):
        require(type(self) is ExpansionProfile and self.project in ORDER, 'new_project_profile_required')
        require(self.campaign in CAMPAIGNS and (self.campaign != PETCLINIC_CAMPAIGN or self.project == 'PetClinic-SpringFramework'), 'fixed_campaign_required')
        self.renderer.verify()

    @property
    def declaration(self):
        return {**DECLARATION, 'campaign_id': self.campaign, 'project_order': [self.project],
                'total_generation_starts': 3, 'graph_origin': 'new_same_P0_control',
                'claim': 'Frozen-interface transfer from one score-blind P0; descriptive paired outcomes only'}

    @property
    def identity(self):
        return {**self.renderer.identity, 'campaign_id': self.campaign, 'project': self.project}

    def render_attempt(self, public, info):
        return self.renderer.render_attempt(public, info)


def arm_binding(value):
    contract, p0 = load_input(value)
    return {'input_hash': fingerprint(value), 'preparation_id': p0.preparation_id,
            'P0_state_id': p0.state_id, 'weighted_context_id': contract.graph.context_id,
            'contract_hash': contract.contract_hash}


def require_control_binding(value, recorded):
    require(recorded == arm_binding(value), 'control_source_universe_P0_contract_mismatch')


def load_bundle(path):
    from .explainability_evidence import read_zip
    raw = read_zip(path); manifest = json.loads(raw.pop('MANIFEST.json'))
    require(manifest['schema'] in CAMPAIGNS and set(raw) == set(manifest['files']), 'expansion_manifest')
    for name, data in raw.items():
        require(manifest['files'][name] == {'sha256': sha(data), 'bytes': len(data)}, 'expansion_hash:' + name)
    meta = _decode(raw['bundle.json']); roster = _decode(raw['ROSTER.json'])
    schedule = meta['schedule']; campaign = meta['campaign_id']
    require(campaign == manifest['schema'], 'campaign_manifest_mismatch')
    require(campaign != PETCLINIC_CAMPAIGN or schedule == ['PetClinic-SpringFramework'], 'petclinic_only_campaign')
    require(campaign in CAMPAIGNS and meta['model_digest'] == MODEL_DIGEST and
            meta['input_interface'] == VERSION and meta['arm_order'] == ['GRAPH', 'LLM'], 'fixed_expansion_profile')
    expected = [r['project'] for r in roster if r.get('scheduled')]
    require(schedule == [p for p in ORDER if p in expected] and set(schedule) == set(expected) and
            bool(schedule) and meta['max_generation_starts'] == 3*len(schedule) <= 12 and
            meta['max_graph_scans'] == 3*len(schedule), 'fixed_new_schedule')
    root = Path(__file__).resolve().parents[1]
    for name, digest in meta['source_binding']['files'].items():
        require(sha((root/name).read_bytes()) == digest == sha(raw['source/'+name]), 'expansion_source:' + name)
    inputs = {}
    for project in schedule:
        value = _decode(raw['inputs/'+project+'.json'])
        require_control_binding(value, meta['arm_bindings'][project])
        contract, p0 = load_input(value)
        bound = prospective_bound(public_current(contract, p0, 0, value['original']['source_cards']))
        require(bound['within_envelope'], 'expansion_future_envelope:' + project)
        inputs[project] = value
    return {'metadata': meta, 'roster': roster, 'inputs': inputs,
            'binding': {'campaign_id': campaign, 'metadata_sha256': fingerprint(meta), 'input_sha256': sha(Path(path).read_bytes())}}


def build_input(prepared, sources, roster_path, repo, target, *, campaign=CAMPAIGN):
    require(campaign in CAMPAIGNS, 'fixed_campaign_required')
    root = Path(repo); prepared = Path(prepared); sources = Path(sources)
    roster = json.loads(Path(roster_path).read_text())
    schedule = [p for p in ORDER if next(r for r in roster if r['project'] == p)['scheduled']]
    require(bool(schedule), 'no_compatible_project_no_ready_pair')
    require(campaign != PETCLINIC_CAMPAIGN or schedule == ['PetClinic-SpringFramework'], 'petclinic_only_campaign')
    payload = {'ROSTER.json': raw_json(roster)}; bindings = {}
    for project in schedule:
        data = (prepared/project/'input.json').read_bytes()
        payload['inputs/'+project+'.json'] = data
        bindings[project] = arm_binding(_decode(data))
        for name in ('source-manifest.json', 'lexical.json', 'P0_FROZEN_BEFORE_Q.json'):
            payload['preparation/'+project+'/'+name] = (prepared/project/name).read_bytes()
        # Original production source and notices supply the extraction witnesses.
        base = sources/project/'raw'
        for p in sorted(base.rglob('*')):
            if p.is_file() and (p.suffix == '.java' or p.name.lower().startswith(('license', 'notice')) or p.name == 'pom.xml'):
                payload['upstream/'+project+'/'+p.relative_to(base).as_posix()] = p.read_bytes()
    names = set(source_identity()) | {p.relative_to(root).as_posix() for p in (root/'steerdec').rglob('*')
        if p.is_file() and p.suffix in ('.py', '.json', '.txt') and '__pycache__' not in p.parts}
    names |= {'requirements-explainability.txt', 'scripts/report_weighted_pair.py'}
    source = {n: sha((root/n).read_bytes()) for n in sorted(names)}
    payload.update({'source/'+n: (root/n).read_bytes() for n in source})
    payload['bundle.json'] = raw_json(dict(campaign_id=campaign, input_interface=VERSION,
        model_digest=MODEL_DIGEST, source_binding={'files': source}, schedule=schedule,
        arm_order=['GRAPH', 'LLM'], arm_bindings=bindings, max_generation_starts=3*len(schedule),
        max_graph_scans=3*len(schedule), additional_explanation_starts=0,
        blocked_slot_reallocation=False, historical_reruns=False, default_enabled=True))
    return archive_files(payload, target, campaign)


def report_payload(bundle, states, controls, failure, timings, ledger):
    from .pilot_journal import state_from_dict
    from .pilot_proposals import state_dict
    from .weighted_pair_report import table_facts, markdown_table
    from .weighted_representation import verify_weighted_endpoint
    from .explainability_evidence import endpoint_pair, affected_relations, owners
    from .pilot_metrics import measure
    from fractions import Fraction
    report = dict(campaign_id=bundle['metadata']['campaign_id'], input_interface=VERSION, status='FAILED_OR_INTERRUPTED' if failure else 'schedule_complete',
        failure=failure, roster=bundle['roster'], schedule=bundle['metadata']['schedule'], arm_order=['GRAPH','LLM'],
        binding=bundle['binding'], arm_bindings=bundle['metadata']['arm_bindings'], timings=timings,
        generation_reservations=sum(len(s['attempts']) for s in states.values()),
        generation_starts=sum(s['generation_starts'] for s in states.values()),
        graph_scan_reservations=sum(3 for p in bundle['metadata']['schedule'] if (ledger/p/'GRAPH'/'claim.json').exists()),
        graph_scan_start_records=sum(len(list((ledger/p/'GRAPH').glob('scan-start-*.json'))) for p in bundle['metadata']['schedule']),
        graph_completed_scans=sum(sum(a.get('table') is not None for a in c['attempts']) for c in controls.values()),
        graph_interrupted_scan_count='unknown within reserved ceiling' if any((ledger/p/'GRAPH'/'claim.json').exists() and controls.get(p,{}).get('closed') not in ('bounded_schedule_complete','failure_retained') for p in bundle['metadata']['schedule']) else None,
        limits=['Score-blind FQN order can correlate with packages; equal component counts are not a refinement objective.',
            'Static extraction is not complete call-graph recovery or a deployment trace.',
            'Requested medium stratum is not a measured scaling certification.',
            'Historical Plants is an original LLM-path initializer exception; no uniform seven-project cohort.',
            'No pretraining decontamination or realistic human-approved architecture claim.',
            'Byte bounds and token estimates are not measured tokenizer proof; runtime verifies every request.',
            'Graph start checkpoints precede scan entry; a process killed at that boundary is conservatively charged and never reissued.',
            'Fresh scan seconds exclude journal reconstruction; total episode seconds include reconstruction.'],
        rounds=[], projects={})
    origins=[a.get('completion',{}).get('proposal_origin') for s in states.values() for a in s['attempts'] if a['starts']]
    report['scientific_status']='MOCK_ONLY' if origins and all(x=='mock_transport' for x in origins) else 'LIVE_DEVELOPMENT' if origins and all(x=='live_ollama' for x in origins) else 'NOT_STARTED_OR_UNVERIFIED'
    payload={}; assignments={}; graphs={}
    for name,value in bundle['inputs'].items():
        contract,p0=load_input(value); graphs[name]=value['weighted_graph']; assignments[name]={p0.state_id:state_dict(p0)}
        q0=verify_weighted_endpoint(contract.graph,p0); project={'P0':p0.state_id,'initial_Q_w':str(q0),'arms':{}}
        for arm in ('GRAPH','LLM'):
            actual=controls.get(name,{}).get('attempts',[]) if arm=='GRAPH' else states.get(name,{}).get('attempts',[])
            current=p0; edits=0
            report['rounds'].append(dict(project=name,arm=arm,round=0,outcome='P0',exact_Q_w=str(q0),decimal_Q_w=float(q0),exact_delta_Q_w='0',decimal_delta_Q_w=0.,cumulative_movements=0))
            for number in range(1,4):
                a=actual[number-1] if number<=len(actual) else None; before=current
                if a and a.get('outcome')=='committed':
                    current=a['child'] if arm=='LLM' else state_from_dict(a['child'],contract.graph.config,p0.preparation_id)
                    edits=(a['endpoint']['verification']['edit_count'] if arm=='LLM' else a['edits_after'])
                    assignments[name][current.state_id]=state_dict(current)
                q=verify_weighted_endpoint(contract.graph,current); delta=q-verify_weighted_endpoint(contract.graph,before)
                table=a.get('table') if a else None
                row=dict(project=name,arm=arm,round=number,outcome=(a.get('outcome') or 'interrupted_unconfirmed') if a else 'unissued',
                    exact_Q_w=str(q),decimal_Q_w=float(q),exact_delta_Q_w=str(delta),decimal_delta_Q_w=float(delta),
                    parent_state_id=before.state_id,retained_state_id=current.state_id,cumulative_movements=edits,
                    evaluation=table_facts(table), scan_seconds=a.get('scan_receipt',{}).get('seconds') if a and arm=='LLM' else None,
                    graph_attempt_seconds=a.get('seconds') if a and arm=='GRAPH' else None,
                    generation_starts=a.get('starts',0) if a else 0,
                    usage=a.get('completion',{}).get('usage') if a else None,
                    input_evidence=a['reservation']['verification'] if a and arm=='LLM' else None,
                    provider_seconds=a.get('completion',{}).get('elapsed_generation_transport_seconds') if a else None,
                    commit_receipt=(a.get('endpoint') if arm=='LLM' else a.get('commit')) if a else None)
                if a:
                    row['postrun_tradeoffs']={'arithmetic':endpoint_pair(contract.graph,before,current),
                        'affected_relations':affected_relations(contract.graph.weighted_edges,owners(before),owners(current)),
                        'legacy_metrics_before':measure(contract.base.context,before).to_dict(),
                        'legacy_metrics_after':measure(contract.base.context,current).to_dict()}
                report['rounds'].append(row)
            final=verify_weighted_endpoint(contract.graph,current)
            project['arms'][arm]=dict(final_state_id=current.state_id,final_Q_w=str(final),gain_Q_w=str(final-q0),decimal_gain_Q_w=float(final-q0))
        report['projects'][name]=project
        if name in states:
            for member,data in provider_projection(states[name]).items():
                if member.endswith('/receipt.json'):
                    receipt=json.loads(data)
                    for event in receipt['provider_events']:
                        for key in ('request_member','raw_response_member'):
                            if key in event['data']:event['data'][key]=name+'/'+event['data'][key]
                        if event['kind'].startswith('transport_') and 'payload' in event['data']:
                            event['data'].pop('payload');event['data']['request_member']=name+'/'+member.rsplit('/',1)[0]+'/request.json'
                    data=raw_json(receipt)
                payload[name+'/'+member]=data
    payload.update({'SUMMARY.json':raw_json(report),'ASSIGNMENTS.json':raw_json(assignments),'GRAPHS.json':raw_json(graphs),
        'TABLES.md':markdown_table(report['rounds'],['project','arm','round','outcome','exact_Q_w','decimal_Q_w','exact_delta_Q_w','cumulative_movements']).encode()})
    return payload,report


def hosted_run(input_path, folder, output, *, prepare=None, local_runtime='/content/steerdec-explainability-runtime'):
    from .weighted_episode import run_episode, durable_file
    from .weighted_pilot import run_project
    from .explainability_progress import Progress
    from .explainability_reporting import compact_report, DIAGNOSTICS
    import traceback
    root=Path(output); root.mkdir(parents=True,exist_ok=True); bundle=load_bundle(input_path)
    campaign=bundle['metadata']['campaign_id']
    ledger=Path(folder)/'benchmark-expansion-ledger'/campaign
    try: ledger.mkdir(parents=True,exist_ok=False);fresh=True
    except FileExistsError: fresh=False
    if not fresh:
        require(_decode((ledger/'claim.json').read_bytes())==bundle['binding'],'existing_expansion_binding_changed')
        if (ledger/'export.json').exists():
            result=_decode((ledger/'export.json').read_bytes())
            require(sha(Path(result['review']['path']).read_bytes())==result['review']['sha256'],'saved_export_changed')
            return result
        # The first invocation may have died before export. No setup/scan/dispatch.
        payload={'STATUS.json':raw_json({'status':'INTERRUPTED_NO_REDISPATCH','binding':bundle['binding'],
            'actual_costs':'Inspect included durable prefix; sent requests and scans are never reissued'})}
        for p in ledger.rglob('*'):
            if p.is_file() and p.suffix in ('.json','.jsonl'):
                payload['durable-prefix/'+p.relative_to(ledger).as_posix()]=p.read_bytes()
        return {'status':'INTERRUPTED_NO_REDISPATCH','review':compact_report(root/'report_for_chatgpt.zip',payload)}
    durable_file(ledger/'claim.json',raw_json(bundle['binding']))
    states={};controls={};timings={};failure=None;stop=None;started=perf_counter()
    with (root/'progress.log').open('x',encoding='utf-8') as log:
        progress=Progress(log=log)
        try:
            with progress.during('pinned scientific runtime setup',total=bundle['metadata']['max_generation_starts'],unissued=bundle['metadata']['max_generation_starts']):
                client,digest,stop=(prepare or (lambda:setup_native(root,Path(local_runtime),progress)))()
            require(digest==MODEL_DIGEST,'expansion_model_identity')
            client=ProgressClient(client,progress,bundle['metadata']['max_generation_starts'])
            for name,value in bundle['inputs'].items():
                contract,p0=load_input(value)
                graph_dir=ledger/name/'GRAPH';graph_dir.mkdir(parents=True)
                # Full three-scan ceiling reserved before the unchanged Graph policy.
                durable_file(graph_dir/'claim.json',raw_json({'binding':arm_binding(value),'scan_reservations':3,'empty_initial_history':True}))
                with progress.during(name+' unchanged Graph control; at most three scans'):
                    controls[name]=run_project(name,contract,p0,enabled=True,
                        persist=lambda label,data:durable_file(graph_dir/(label+'.json'),raw_json(data)),
                        before_scan=lambda number,parent:durable_file(graph_dir/('scan-start-'+str(number)+'.json'),
                            raw_json({'attempt':number,'parent_state_id':parent,'binding':arm_binding(value)})))
                require(controls[name]['closed']=='bounded_schedule_complete','graph_infrastructure_failure')
                profile=ExpansionProfile(name, campaign);t=perf_counter()
                with progress.during(name+' v1.1 LLM episode; at most three proposals'):
                    states[name]=run_episode({name:value},ledger/name/'LLM',client,digest,
                        {**bundle['binding'],'arm_binding':arm_binding(value)},enabled=True,profile=profile)
                timings[name]={'LLM_episode_seconds_including_reconstruction':perf_counter()-t,
                    'Graph_wall_seconds':controls[name]['wall_seconds'],
                    'view_seconds_including_reconstruction':profile.renderer.view_seconds}
                require(states[name]['closed']=='schedule_complete','LLM_first_infrastructure_failure')
        except (Exception,KeyboardInterrupt) as exc:
            failure={'type':type(exc).__name__,'message':str(exc)}
            (root/'EXECUTION_ERROR.txt').write_text(traceback.format_exc(),encoding='utf-8')
            for name,value in bundle['inputs'].items():
                graph_dir=ledger/name/'GRAPH'
                if name not in controls and (graph_dir/'P0.json').exists():
                    controls[name]={'states':[_decode((graph_dir/'P0.json').read_bytes())],
                        'attempts':[_decode(p.read_bytes()) for p in sorted(graph_dir.glob('attempt_*.json'))],
                        'closed':'interrupted','wall_seconds':None}
                path=ledger/name/'LLM'/'episode.jsonl'
                if name not in states and path.exists():
                    try: states[name]=run_episode({name:value},path.parent,None,None,
                        {**bundle['binding'],'arm_binding':arm_binding(value)},enabled=True,profile=ExpansionProfile(name, campaign))
                    except Exception as recovery: failure['recovery_error']=str(recovery)
        finally:
            if stop:
                try:stop()
                except Exception as exc:(root/'CLEANUP_ERROR.json').write_bytes(raw_json({'error':str(exc)}))
    timings['total_hosted_seconds_before_report']=perf_counter()-started
    payload,report=report_payload(bundle,states,controls,failure,timings,ledger)
    unresolved=[p for p in bundle['inputs'] if p not in states and (ledger/p/'LLM'/'episode.jsonl').exists()]
    if unresolved:
        report.update(generation_starts_known_prefix=report['generation_starts'],generation_starts=None,
            generation_reservations=None,scientific_status='UNVERIFIABLE_PREFIX',unreconstructed_projects=unresolved)
        for name in unresolved:
            payload['unreconstructable/'+name+'/episode.jsonl']=(ledger/name/'LLM'/'episode.jsonl').read_bytes()
    report['technical_runtime_accounting']={'readiness':'NOT_RECORDED','separate_from_scientific_starts':True}
    readiness=root/'readiness'/'readiness.json'
    if readiness.is_file():
        report['technical_runtime_accounting']['readiness']=_decode(readiness.read_bytes())['request_accounting']
    for name in ('readiness.json','readiness.jsonl'):
        path=root/'readiness'/name
        if path.is_file():payload['runtime/readiness/'+name]=path.read_bytes()
    payload['SUMMARY.json']=raw_json(report)
    for n in DIAGNOSTICS:
        if (root/n).is_file():payload['diagnostics/'+n]=(root/n).read_bytes()
    payload['AUDIT_REFERENCE.json']=raw_json({'durable_directory':str(ledger),'full_candidate_tables':'Per-project GRAPH/attempt_N.json and LLM/attempt-N.scan.json.gz; not nested in compact report'})
    review=compact_report(root/'report_for_chatgpt.zip',payload,omissions=['Full unselected candidate tables retained in durable ledger; model files, repositories, nested archives omitted.'])
    result={k:report[k] for k in ('status','scientific_status','generation_starts','generation_reservations','graph_scan_reservations','graph_scan_start_records','graph_completed_scans','failure')}
    result['review']=review
    durable_file(ledger/'export.json',raw_json(result))
    return result
