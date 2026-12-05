"""Self-contained packaging and hosted adapter for the existing weighted episode.

Historical controls and all-seed summaries are report-only. The proposer receives
only model_inputs plus its own reconstructed episode state.
"""
import json
from pathlib import Path
from time import perf_counter
import zipfile

from .llm_focus_interface import VERSION, CAMPAIGN, DECLARATION, Profile, prospective_bound
from .weighted_episode_protocol import PROJECTS, load_input as load_project, source_identity
from .weighted_episode_public import public_current
from .weighted_pair_bundle import FROZEN, sha
from .weighted_pair_export import raw_json, archive_files, provider_projection
from .weighted_representation import require
from .v3_journal import _decode
from .v3_turbomq import fingerprint

INPUT_NAME = 'SteerDec_LLM_Focus_v1_1_Inputs.zip'
MODEL_DIGEST = '7cdf5a0187d5c58cc5d369b255592f7841d1c4696d45a8c8a9489440385b22f6'


def build_input(original_input, historical_review, repo, target):
    from .explainability_evidence import ORIGINAL_SHA256
    root=Path(repo)
    with zipfile.ZipFile(original_input) as z:
        raw={n:z.read(n) for n in FROZEN}
    for n,h in FROZEN.items(): require(sha(raw[n])==h, 'frozen_input_changed:'+n)
    require(sha(Path(historical_review).read_bytes())==ORIGINAL_SHA256,'exact_archived_history_required')
    with zipfile.ZipFile(historical_review) as z:
        # One compact descriptive projection; never imported by the online builder.
        summary=_decode(z.read('SUMMARY.json'))
    history={'origin':'archived three-seed development; fixed Graph control, no new runs',
        'archive_sha256':sha(Path(historical_review).read_bytes()),
        'status':summary['status'],'decision':summary['decision'],'descriptive':summary['descriptive'],
        'rounds':[{k:r.get(k) for k in ('project','arm','seed','attempt','outcome','confirmed_Q_w',
            'committed_exact_gain','cumulative_component_movements','generation_starts')} for r in summary['rounds']],
        'projects':{p:{a:{**{k:v.get(k) for k in ('attempts','commits','component_movements','origin')},
            'final_Q_w':summary['projects'][p]['states'][v['final_state_id']]['Q_w']}
            for a,v in summary['projects'][p]['arms'].items()} for p in PROJECTS}}
    raw['historical_comparison.json']=raw_json(history)
    names=set(source_identity()) | {p.relative_to(root).as_posix() for p in (root/'steerdec').rglob('*')
        if p.is_file() and p.suffix in ('.py','.json','.txt') and '__pycache__' not in p.parts}
    names |= {'requirements-explainability.txt','scripts/report_weighted_pair.py'}
    source={n:sha((root/n).read_bytes()) for n in sorted(names)}
    raw.update({'source/'+n:(root/n).read_bytes() for n in source})
    raw['bundle.json']=raw_json({'input_interface':VERSION,'campaign_id':CAMPAIGN,'declaration':DECLARATION,
        'source_binding':{'files':source},'model_digest':MODEL_DIGEST,'frozen_files':FROZEN})
    return archive_files(raw,target,VERSION)


def load_bundle(path):
    from .explainability_evidence import read_zip
    raw=read_zip(path);manifest=json.loads(raw.pop('MANIFEST.json'))
    require(manifest['schema']==VERSION and set(raw)==set(manifest['files']), 'focus_bundle_manifest')
    for n,b in raw.items(): require(manifest['files'][n]=={'sha256':sha(b),'bytes':len(b)},'focus_bundle_hash:'+n)
    metadata=_decode(raw['bundle.json'])
    require(metadata['input_interface']==VERSION and metadata['campaign_id']==CAMPAIGN and
        metadata['declaration']==DECLARATION and metadata['model_digest']==MODEL_DIGEST and
        metadata['frozen_files']==FROZEN, 'focus_bundle_profile')
    root=Path(__file__).resolve().parents[1]
    for n,h in metadata['source_binding']['files'].items():
        require(sha((root/n).read_bytes())==h and sha(raw['source/'+n])==h,'focus_source_changed:'+n)
    for n,h in FROZEN.items(): require(sha(raw[n])==h,'frozen_input_changed:'+n)
    inputs={};bounds={}
    for p in PROJECTS:
        inputs[p]={'original':_decode(raw[p+'/input.json']),'weighted_graph':_decode(raw[p+'/graph.json'])}
        c,p0=load_project(inputs[p]);public=public_current(c,p0,0,inputs[p]['original']['source_cards'])
        bounds[p]=prospective_bound(public)
        require(bounds[p]['within_envelope'],'focus_future_byte_capacity:'+p)
    return {'model_inputs':inputs,'controls':{p:_decode(raw[p+'/control.json']) for p in PROJECTS},
        'views':{p:raw[p+'/lexical.json'].decode() for p in PROJECTS},
        'legacy_bindings':_decode(raw['legacy_bindings.json']), 'readiness':bounds,
        'historical':_decode(raw['historical_comparison.json']),
        'binding':{'input_interface':VERSION,'campaign_id':CAMPAIGN,'model_digest':MODEL_DIGEST,
                   'metadata_sha256':fingerprint(metadata)}}


def setup_native(root, local, progress):
    """Reuse the repaired local GPU setup and scientific 900-second native client."""
    from .colab_runtime import ensure_pinned_binary, OwnedOllama, gpu_facts
    from .v3_focus_colab import validate_gpu
    from .v3_focus_provider import client_for_focus
    from .pilot_readiness import observed_request, run_readiness
    from .explainability_gpu import library_resolution, owned_discovery, model_gpu
    from .explainability_progress import setup_command
    from .weighted_pilot import write_new
    owned=None
    try:
        with progress.during('driver and pinned CUDA distribution'):
            write_new(root/'GPU_DEVICE.json',validate_gpu(gpu_facts()))
            with (root/'setup.log').open('x',encoding='utf-8') as log:
                runtime=ensure_pinned_binary(local, managed_only=True, require_gpu=True, setup_log=log)
            write_new(root/'runtime.json',runtime)
            libraries=library_resolution(local);write_new(root/'gpu-libraries.json',libraries)
            require(libraries['any_resolved'],'CUDA_dependencies_unavailable')
            owned=OwnedOllama(local,root,runtime['binary'],local_execution=True)
            result=owned.start(allow=True);write_new(root/'runtime-start.json',result)
            require(result.get('status')!='existing_loopback_server','owned_server_required')
            discovery=owned_discovery(owned);write_new(root/'gpu-backend.json',discovery)
            require(discovery['ready'],discovery['status'])
        client=client_for_focus(allow_live=True,http_timeout=900)
        with progress.during('model identity and explicit empty readiness load'), (root/'setup-metadata.jsonl').open('x',encoding='utf-8') as stream:
            import os
            def record(kind,**data):
                stream.write(raw_json({'kind':kind,'data':data}).decode());stream.flush();os.fsync(stream.fileno())
            version,error=observed_request(client,record,request_id='focus-setup:version',endpoint='version')
            require(not error and version.get('version')==DECLARATION['ollama'],'pinned_server_version')
            tags,error=observed_request(client,record,request_id='focus-setup:tags',endpoint='tags')
            require(not error and isinstance(tags.get('models'),list),'model_inventory')
            matches=[m for m in tags['models'] if DECLARATION['model'] in (m.get('name'),m.get('model'))]
            require(len(matches)<=1,'ambiguous_model')
            if not matches:
                with (root/'model-pull.log').open('x',encoding='utf-8') as log:
                    setup_command([runtime['binary'],'pull',DECLARATION['model']],env=owned._env(),timeout=1800,log=log)
            # Existing readiness makes one empty preload, never a warm-up proposal.
            ready=run_readiness(client,output_dir=root/'readiness',allow_load=True)
            require(ready['ready'] and ready['final']['model_digest']==MODEL_DIGEST,'scientific_model_readiness')
            gpu=model_gpu(ready['final']['observations']['ps'],
                {'model':DECLARATION['model'],'model_digest':MODEL_DIGEST,'num_ctx':32768},discovery)
            write_new(root/'model-gpu.json',gpu);require(gpu['ready'],gpu['status'])
        return client,MODEL_DIGEST,lambda:owned.stop(allow=True)
    except BaseException:
        if owned is not None: owned.stop(allow=True)
        raise


class ProgressClient:
    def __init__(self, client, progress): self.client,self.progress,self.calls=client,progress,0
    def __getattr__(self, name): return getattr(self.client,name)
    def complete(self, rendered, logical_id, record, **kwargs):
        self.calls+=1
        with self.progress.during('one focus proposal; provider metadata and model wait',
                position=self.calls,total=9,unissued=9-self.calls,job=logical_id.rsplit(':',1)[-1]):
            result=self.client.complete(rendered,logical_id,record,**kwargs)
        self.progress.update('controller scan, confirmation and journal reconstruction',completed=self.calls)
        return result


def report_payload(bundle, state, failure, timings):
    from .weighted_pair_report import build_report, tables
    from .explainability_evidence import endpoint_pair, affected_relations, owners, operation_details
    from fractions import Fraction
    from .pilot_journal import state_from_dict
    # Reuse the closed deterministic diagnostics; it cannot call a provider.
    from scripts.report_weighted_pair import evaluate_closed
    try: report=evaluate_closed(bundle,state,failure=failure) if state else build_report(bundle,state,failure=failure)
    except Exception as exc:
        report=build_report(bundle,state,failure=failure);report['diagnostics_failure']=str(exc)
    report.update(input_interface=VERSION,declaration=DECLARATION,timings=timings)
    report['limits']='Exposed nine-start development; no general superiority, isolated feedback causality, medium performance or cross-environment speedup claim.'
    report['historical_comparison']=bundle['historical']
    report['measurements']={}
    payload=provider_projection(state)
    for member,raw in list(payload.items()):
        if member.endswith('/receipt.json'):
            receipt=json.loads(raw)
            for event in receipt['provider_events']:
                if 'payload' in event['data'] and event['kind'].startswith('transport_'):
                    event['data'].pop('payload')
                    event['data']['request_member']=member.rsplit('/',1)[0]+'/request.json'
            payload[member]=raw_json(receipt)
    for name,p in report['projects'].items():
        own=[r for r in report['rounds'] if r['project']==name and r['arm']=='WEIGHTED_LLM']
        actual=[r for r in own if r['actual_attempt']]
        report['measurements'][name]={'productive_attempts':sum(r['outcome']=='committed' for r in actual),
            'productive_attempt_fraction':str(Fraction(sum(r['outcome']=='committed' for r in actual),len(actual))) if actual else None,
            'actual_attempts':len(actual),'repeat_outcomes':sum(r['outcome']=='repeated_focus_same_parent' for r in actual),
            'fresh_negative_scans':sum(r['outcome']=='no_positive_in_focus' for r in actual),
            'unique_focuses':len({tuple(sorted(r['focus'])) for r in actual if r['focus']}),
            'unique_evaluated_operation_ids':len({r['operation_id'] for a in (state['projects'][name]['attempts'] if state else []) for r in a.get('table',{}).get('candidates',[])}),
            'final_exact_Q_w':p['states'][p['arms']['WEIGHTED_LLM']['final_state_id']]['Q_w'],
            'component_movements':p['arms']['WEIGHTED_LLM']['component_movements']}
        config=load_project(bundle['model_inputs'][name])[0].graph.config
        graph=load_project(bundle['model_inputs'][name])[0].graph
        tradeoffs=[]
        for row in own:
            parent=state_from_dict(p['states'][row['parent_state_id']]['state'],config,graph.preparation_id)
            retained=state_from_dict(p['states'][row['confirmed_state_id']]['state'],config,graph.preparation_id)
            arithmetic=endpoint_pair(graph,parent,retained)
            relations=affected_relations(graph.weighted_edges,owners(parent),owners(retained))
            tradeoffs.append({'attempt':row['attempt'],'outcome':row['outcome'],
                'operation':operation_details(row['committed_operation'],parent,retained,config),
                'arithmetic':arithmetic,'affected_relations':relations,
                'negative_service_contributions':[r for r in arithmetic['services'] if Fraction(r['Delta_CF'])<0],
                'externalized_relations':[r for r in relations if r['classification']=='externalized'],
                'movement_use':row['moved_components'], 'occupancy_changes':[r for r in arithmetic['services'] if r['size_change']],
                'provider_resources':{k:row[k] for k in ('generation_starts','generation_transport_seconds','scan_seconds','usage')},
                'diagnostics':{v:{m:{'before':p['states'][parent.state_id].get(v,{}).get(m),
                                    'after':p['states'][retained.state_id].get(v,{}).get(m)} for m in ('SM','ICP','IFN','NED')}
                               for v in ('legacy','enriched')},
                'unknown':'Runtime/deployment/business effects and neural decision cause are unmeasured. Structural features and later narratives do not explain hidden reasoning.'})
            diagnostics=tradeoffs[-1]['diagnostics']
            for view in diagnostics.values():
                for metric,values in view.items():
                    before,after=values['before'],values['after']
                    available=all(isinstance(v,dict) and v.get('status')=='available' for v in (before,after))
                    values['worsened']=(after['value']<before['value'] if metric=='SM' else after['value']>before['value']) if available else None
            tradeoffs[-1]['worsened_diagnostics']=[{'view':v,'metric':m,**values} for v,rows in diagnostics.items()
                for m,values in rows.items() if values['worsened'] is True]
        payload['explanations/'+name+'.json']=raw_json(tradeoffs)
    if state:
        for a in state['attempts']:
            slot=a['reservation']['slot']; d=json.loads(a['public'])
            row=next(r for r in report['rounds'] if r['arm']=='WEIGHTED_LLM' and r['project']==a['reservation']['project'] and r['attempt']==a['reservation']['project_attempt'])
            row['input_evidence']={'request_member':f'provider/slot-{slot}/request.json',
                'structural_aid_section':'CURRENT STRUCTURAL AID','feedback_section':'CONTROLLER FEEDBACK',
                'input_interface':VERSION, 'bytes':a['reservation']['verification']['input_envelope']['system_prompt_utf8_bytes'],
                'N':len(d['components']),'component_sizes':[len(c[1]) for c in d['components']],
                'E':len(d['weighted_edges']),'K':len(d['services'])}
    payload['SUMMARY.json']=raw_json(report);payload['TABLES.md']=tables(report).encode()
    payload['STATUS.md']=(f"Status: {report['status']}; scientific origin: {report['scientific_status']}.\n"
        'All scheduled outcomes and failures are retained. Only recorded exact-positive children commit.\n'
        'Scan seconds measure fresh evaluated scans, not total engine work. Journal reconstruction re-evaluates prior scans.\n'
        'View timing measures aid, feedback and rendering, including reconstruction renders; it excludes original public-table construction. Total episode timing includes reconstruction and provider verification.\n'
        'Companion endpoint arithmetic and trade-offs are post-run only; no explanatory model is called.\n'
        'Compare seed 1730 descriptively and retain all-seed context. Next evaluate one preselected compatible real medium project with this frozen interface.\n'
        'Review this report in a fresh ChatGPT chat using Astra high.\n').encode()
    return payload,report


def hosted_run(input_path, folder, output, *, prepare=None, local_runtime='/content/steerdec-explainability-runtime'):
    """One fixed durable directory claim; delegates all search/accounting to run_episode."""
    from .weighted_episode import run_episode, durable_file
    from .explainability_progress import Progress
    from .explainability_reporting import compact_report
    import traceback
    start=perf_counter();root=Path(output);root.mkdir(parents=True,exist_ok=True)
    ledger=Path(folder)/'llm-focus-development'/CAMPAIGN
    state=None;failure=None;stop=None;profile=Profile();episode_seconds=None
    bundle=load_bundle(input_path)  # no runtime setup before exact source/input/byte checks
    with (root/'progress.log').open('x',encoding='utf-8') as log:
        progress=Progress(log=log);progress.update('resolve fixed nine-start allowance',total=9,unissued=9)
        try:
            try: ledger.mkdir(parents=True,exist_ok=False);fresh=True
            except FileExistsError: fresh=False
            if fresh:
                durable_file(ledger/'claim.json',raw_json(bundle['binding']))
                # Dependency/bootstrap failure after the claim never grants a second allowance.
                with progress.during('scientific runtime setup'):
                    client,digest,stop=(prepare or (lambda:setup_native(root,Path(local_runtime),progress)))()
                require(digest==MODEL_DIGEST,'pinned_scientific_digest')
                client=ProgressClient(client,progress)
            else:
                require(_decode((ledger/'claim.json').read_bytes())==bundle['binding'],'existing_claim_changed')
                require((ledger/'episode.jsonl').exists(),'claimed_setup_failed_or_interrupted_no_redispatch')
                client=None;digest=None
            begin=perf_counter()
            try: state=run_episode(bundle['model_inputs'],ledger,client,digest,bundle['binding'],enabled=True,profile=profile)
            finally: episode_seconds=perf_counter()-begin
        except (Exception,KeyboardInterrupt) as exc:
            failure={'type':type(exc).__name__,'message':str(exc)}
            (root/'EXECUTION_ERROR.txt').write_text(traceback.format_exc(),encoding='utf-8')
            if (ledger/'episode.jsonl').exists():
                try: state=run_episode(bundle['model_inputs'],ledger,None,None,bundle['binding'],enabled=True,profile=profile)
                except Exception as recovery: failure['recovery_error']=str(recovery)
        finally:
            if stop:
                try: stop()
                except (Exception,KeyboardInterrupt) as exc:
                    (root/'CLEANUP_ERROR.json').write_bytes(raw_json({'error':str(exc)}))
    timings={'episode_seconds_including_reconstruction':episode_seconds,
        'aid_feedback_render_seconds_including_reconstruction':profile.view_seconds,'view_constructions_including_reconstruction':profile.view_constructions,
        'total_seconds_before_report':perf_counter()-start,'reconstruction_seconds_separate':None,
        'fresh_scan_seconds_scope':'recorded per-attempt evaluated scan only; excludes journal re-evaluations'}
    payload,report=report_payload(bundle,state,failure,timings)
    if state is None and (ledger/'episode.jsonl').exists():
        report.update(generation_starts=None,scientific_status='UNVERIFIABLE_PREFIX',
            accounting_limitation='Consumption and last confirmed state could not be reconstructed; zero work is not inferred.')
        payload['unreconstructable/episode.jsonl']=(ledger/'episode.jsonl').read_bytes()
    timings['total_seconds_through_report_before_export']=perf_counter()-start
    payload['SUMMARY.json']=raw_json(report)
    for path in root.rglob('*'):
        if path.is_file(): payload['runtime/'+path.relative_to(root).as_posix()]=path.read_bytes()
    if ledger.exists():
        # Only minimal durable accounting; requests/responses appear in the provider projection.
        try: claim=_decode((ledger/'claim.json').read_bytes())
        except (OSError,ValueError): claim=None
        payload['ACCOUNTING.json']=raw_json({'claim':claim,
            'generation_starts':state['generation_starts'] if state else None,
            'reserved_slots':len(state['attempts']) if state else None,'closed':state['closed'] if state else None,
            'ledger_path':str(ledger),'journal_sha256':state['journal_hash'] if state else None,
            'uncertain_if_unreconstructable':state is None,'redispatch_allowed':False})
    review=compact_report(root/'report_for_chatgpt.zip',payload,
        omissions=['Full candidate tables and journal remain in the fixed Drive ledger; no nested archive or duplicate request copies.',
                   'Complete frozen source-site inputs remain in the delivered input archive.'])
    return {'status':report['status'],'scientific_status':report['scientific_status'],
            'generation_starts':report['generation_starts'],'failure':failure,'review':review}
