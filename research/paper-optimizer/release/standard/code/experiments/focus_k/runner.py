"""Claim and coordinate independent R2 arms. No new engine, journal or display."""
from pathlib import Path
import warnings
from steerdec import verifier_refinement as v
from steerdec.v3_journal import writer_lock
from steerdec.weighted_episode import durable_file
from steerdec.weighted_pair_export import raw_json, sha, archive_files
from steerdec.v3_turbomq import fingerprint
from steerdec.weighted_representation import require
from steerdec.lexical_ablation_spec import read
from steerdec.lexical_ablation_model import ModelProfile
from steerdec.study_progress import StudyProgress, Arm, NullProgress, MAX_ARMS, observing, operation, event
from steerdec.focus_k_progress import arm_observed
from steerdec.vgr_delivery import export as export_arm, result_projection
from steerdec.frozen_six_report import measure_confirmed
from .spec import validate_plan, arm_bundle
from .model import seeded, qualification, check_runtime
from .analysis import analyze, COSTS

def exact(path, body):
    path=Path(path)
    if path.exists(): require(path.read_bytes()==body,'IMMUTABLE_STUDY_EVIDENCE:'+str(path))
    else: durable_file(path,body)

def authorized(plan, authorization):
    require(authorization is not None and authorization.get('schema')=='steerdec-owner-study-authorization-v1' and
        authorization.get('run_id')==plan['run_id'] and authorization.get('source_identity')==plan['source_binding']['identity'] and
        authorization.get('ceilings')==plan['totals'] and bool(authorization.get('owner_record')) and
        authorization.get('scope')=='new independent study only; no legacy allowance reuse',
        'NO_MATCHING_OWNER_AUTHORIZATION; dry preparation grants zero allowance')

def configure(observer,plan):
    if len(plan['arms'])>MAX_ARMS:
        warnings.warn('StudyProgress capacity is 256 arms: display disabled, complete roster and control preserved')
        return NullProgress()
    if observer is not None:
        l=plan['spec']['limits']
        observer.configure(plan['spec']['study_id'],plan['run_id'],tuple(Arm(
            a['id'],a['project'],a['focus_k'],a['seed'],l['max_model_starts'],l['max_focus_scan_entries'],
            l['max_rounds'],l['max_component_movements'],position=i,service_count=a.get('service_count',0)) for i,a in enumerate(plan['arms'],1)))
    return observer

def run_or_resume(plan, root, output, *, resources=None, authorization=None, progress=None, scripted=False,
                  adapter=None, reporter=None, global_failure=None):
    """resources(profile,runtime,k,arm_root,observation_root) -> client, accounting, gate, close.

    CLI exposes no scripted execution option. Python fixtures must use a scripted
    profile and supply an explicit fake resource adapter. Production resources
    require separate owner authorization and exact technical qualification.
    """
    (adapter.validate_plan if adapter else validate_plan)(plan)
    root,output=Path(root),Path(output)
    bundles=[(adapter.arm_bundle if adapter else arm_bundle)(plan,a) for a in plan['arms']]
    observer=configure(progress,plan)
    own_observer=progress is None
    if own_observer: observer=configure(StudyProgress(),plan)
    observer.start() if own_observer else None
    results=[]
    try:
        # A fresh root is never created by a dry or read-only invocation.
        if not (root/'claim.json').exists():
            if scripted:
                require(resources is not None and all(b['model_profile']['provider']=='scripted-offline-v1' for b in plan['blocks'].values()),'SCRIPTED_PROFILE_REQUIRED')
            else: authorized(plan,authorization)
            require(not root.exists() or not any(root.iterdir()),'UNKNOWN_OR_MISSING_ROOT_CLAIM')
            root.mkdir(parents=True,exist_ok=True)
        with writer_lock(root/'study'), observing(observer):
            claim=dict(run_id=plan['run_id'],source_identity=plan['source_binding']['identity'],
                totals=plan['totals'],authorization=authorization,scripted_only=scripted)
            existing=(root/'claim.json').exists()
            if existing:
                saved=read(root/'claim.json')
                require(saved['run_id']==plan['run_id'] and saved['source_identity']==plan['source_binding']['identity'] and
                        saved['totals']==plan['totals'] and saved['scripted_only']==scripted,'STUDY_CLAIM_CHANGED')
                if authorization is not None: require(saved['authorization']==authorization,'OWNER_AUTHORIZATION_CHANGED')
                authorization=saved['authorization']
            else: exact(root/'claim.json',raw_json(claim))
            # Validate every binding and recover status BEFORE any resource setup.
            for b in bundles:
                ar=root/b['settings']['arm']['id']; cp=ar/'claim.json'
                if existing: require(cp.is_file(),'MISSING_ARM_CLAIM_NOT_RENEWED')
                else: ar.mkdir(parents=True,exist_ok=True)
                exact(cp,raw_json(b['binding']))
                state=failure=None
                if (ar/'campaign.jsonl').exists():
                    _,state=v.read_journal(ar/'campaign.jsonl')
                    require(state['binding']==b['binding'],'ARM_JOURNAL_BINDING')
                if (ar/'UNAVAILABLE.json').exists(): failure=read(ar/'UNAVAILABLE.json')
                if state is None and failure is None and (ar/'STARTED.json').exists():
                    failure=dict(status='UNAVAILABLE_UNISSUED',reason='Interrupted setup or missing journal after entry; allowance not recreated')
                    exact(ar/'UNAVAILABLE.json',raw_json(failure))
                results.append(dict(bundle=b,root=ar,state=state,failure=failure))
                if state is None and failure is None: event('pending_arm',current=b['settings']['arm']['id'],state='PENDING')
            halted=None
            for item in results:
                b=item['bundle'];a=b['settings']['arm'];ar=item['root'];state=item['state'];failure=item['failure']
                event('arm_start',current=a['id'],state='RUNNING',phase='RECOVERY',task='Recovering bound arm')
                replay=bool(failure or state and state['status']=='COMPLETE')
                if replay:
                    event('arm_replay',task='Closed evidence; no setup or dispatch',replay=True)
                elif halted:
                    failure=dict(status='UNAVAILABLE_UNISSUED',reason='Prior technical stop: '+halted)
                    exact(ar/'UNAVAILABLE.json',raw_json(failure));item['failure']=failure
                else:
                    profile=ModelProfile.from_dict(b['settings']['model_profile']);runtime=plan['blocks'][a['block']]['runtime_profile']
                    close=None
                    try:
                        if not scripted:
                            authorized(plan,authorization)
                            require(qualification(profile)!='UNQUALIFIED' and a['dispatch_qualification']=='QUALIFIED_TECHNICAL_FACTORS_ONLY','UNQUALIFIED_MODEL_OR_K_BEFORE_RESERVATION')
                            check_runtime(runtime)
                        else:
                            require(profile.value['provider']=='scripted-offline-v1','SCRIPTED_PROFILE_REQUIRED')
                        require(resources is not None,'RESOURCE_ADAPTER_REQUIRED_BEFORE_RESERVATION')
                        observation_root=root/'runtime-observations'
                        observation_root.mkdir(parents=True,exist_ok=True)
                        exact(ar/'STARTED.json',raw_json(dict(binding=b['binding'],scope='Entry marker, not a scientific reservation')))
                        with operation('Preparing bound model, accounting and native resources',phase='SETUP'):
                            client,accounting,gate,close=resources(profile,runtime,a['focus_k'],ar,observation_root)
                        require(accounting.profile_identity==profile.identity and accounting.verified and gate.focus_k==a['focus_k'],'RESOURCE_PROFILE_BINDING')
                        observed=read(ar/'runtime.json')
                        require(observed.get('runtime_repair_binding')==runtime and observed.get('binary_sha256')==runtime['artifact_sha256'] and observed.get('downstream_transport_patch') is True,'ACTUAL_RUNTIME_OBSERVATION_REQUIRED')
                        require(bool(observed.get('scripted_only',False))==scripted,'RUNTIME_OBSERVATION_EXECUTION_SCOPE')
                        raw=(ar/'runtime.json').read_bytes();exact(observation_root/(sha(raw)+'.json'),raw)
                        event('optimization',phase='OPTIMIZATION',task='Running exact R2 coordinator')
                        state=v.run(b,ar,client,accounting,native=gate,progress=observer)
                        item['state']=state
                    except Exception as exc:
                        failure=dict(status='UNAVAILABLE_UNISSUED' if state is None else 'PARTIAL_TECHNICAL_STOP',reason=type(exc).__name__+': '+str(exc))
                        if (ar/'campaign.jsonl').exists(): _,state=v.read_journal(ar/'campaign.jsonl');item['state']=state
                        if state is None: exact(ar/'UNAVAILABLE.json',raw_json(failure))
                        item['failure']=failure
                        if global_failure is None or global_failure(state,failure): halted=failure['reason']
                    finally:
                        if close is not None: close()
                if global_failure is None or global_failure(state,failure):
                    if state and state.get('stop'): halted=state['stop']
                    if failure: halted=failure['reason']
                arm_observed(a,state,failure,replay=replay)
            closed=all((x['state'] and x['state']['status']=='COMPLETE') or
                       (adapter is not None and x['failure'] is not None) for x in results)
            event('science_closed' if closed else 'science_returned',science_closed=closed,
                phase='SCIENTIFIC CLOSURE',task='Scientific coordinator returned')
            return (reporter or report)(plan,results,output)
    finally:
        if own_observer: observer.close()

def report(plan, results, output):
    output.mkdir(parents=True,exist_ok=True)
    event('reporting',phase='REPORTING',task='Exporting bound arm evidence',report_state='BUILDING')
    try:
        payload={};rows=[]
        for item in results:
            b=item['bundle'];a=b['settings']['arm'];state=item['state'];failure=item['failure'];ar=item['root'];name=a['project']
            event('arm_report',current=a['id'],task='Projecting last retained endpoint')
            with operation('Exporting requests, costs and retained evidence'):
                part=export_arm(b,ar,output/a['id'],state,failure,collect=True)
            import json
            metrics=json.loads(part['METRICS.json'])
            payload.update({'arms/'+a['id']+'/'+n:raw for n,raw in part.items()})
            projected=result_projection(state)['projects'][name] if state else {}
            p=state['projects'][name] if state else {};rounds=p.get('rounds',[]);stages=[s for r in rounds for s in r['stages']]
            mp=metrics['projects'][name];last=mp['rows'][mp['final_state_id']]
            tables=v.load_tables(ar,state,{}) if state else {}
            block=plan['blocks'][a['block']];lim=plan['spec']['limits']
            row=dict(**a,algorithm=block['algorithm'],source_semantics=block['source_semantics'],
                model=block['model_profile']['model'],model_digest=block['model_profile']['model_digest'],
                phase=block['runtime_profile'].get('revision','UNQUALIFIED'),runtime_profile_identity=fingerprint(block['runtime_profile']),
                status=projected.get('status',failure['status'] if failure else 'UNISSUED'),
                workflow_status=state['status'] if state else 'UNISSUED',failure=failure,
                P0_state_id=plan['projects'][name]['original_P0_id'],
                metric_view_id=mp['view_id'],formula_profile=mp['formula_profile'],
                last_confirmed_state_id=projected.get('retained_state_id'),last_confirmed_Q=projected.get('retained_Q'),
                diagnostics={m:last[m] for m in ('SM','ICP','IFN','NED')},
                starts=p.get('new_starts',0),scans=p.get('fresh_scans',0),commits=p.get('commits',0),
                movements=p.get('edits',0),rounds=len(rounds),
                unused_starts=lim['max_model_starts']-p.get('new_starts',0),unused_scans=lim['max_focus_scan_entries']-p.get('fresh_scans',0),
                generated_rows=sum(t['domain_size'] for t in tables.values()),evaluated_rows=sum(len(t['candidates']) for t in tables.values()),
                oracle_status='UNAVAILABLE: no exact-context bridge supplied; no name-only joins')
            for field in ('round_seconds','provider_seconds','preparation_seconds','grammar_seconds','scan_seconds'):
                records=rounds if field=='round_seconds' else stages
                row[field]=sum(r[field] for r in records) if records and all(r.get(field) is not None for r in records) else None
            for field,key in (('input_tokens','prompt_eval_count'),('output_tokens','eval_count')):
                row[field]=sum(s['usage'][key] for s in stages) if stages and all(isinstance(s.get('usage'),dict) and s['usage'].get(key) is not None for s in stages) else None
            completions=[json.loads(part[s['completion']['member']]) for s in stages if s.get('completion')]
            http=[c.get('elapsed_generation_transport_seconds') for c in completions]
            row['http_seconds']=sum(http) if len(http)==len(stages) and http and all(x is not None for x in http) else None
            rows.append(row)
        analysis=analyze(rows,plan['spec']['baseline_k'])
        payload['ANALYSIS.json']=raw_json(analysis)
        payload['PLAN.json']=raw_json(plan)
        payload['SCOPE.md']=b'Generic fixed-focus evidence. Last retained endpoints, no best-of-K policy. Full request/source/native/accounting and stage timing records remain in arm reports. No independent generic provider replay claim; historical terminal audit remains historical-only.\n'
        target=output/(fingerprint({n:sha(body) for n,body in payload.items()})+'.zip')
        with operation('Building generic study report archive'):
            if target.exists():
                import zipfile
                with zipfile.ZipFile(target) as z:
                    require(all(z.read(n)==body for n,body in payload.items()),'REPORT_REOPEN_BYTES')
                result=dict(path=str(target),bytes=target.stat().st_size)
            else: result=archive_files(payload,target,'steerdec-generic-focus-report-v1')
        event('report_saved',phase='REPORTING',task='Report archive saved',report_state='SAVED',artifact_path=result['path'],artifact_bytes=result['bytes'])
        return dict(analysis=analysis,report=result)
    except BaseException as exc:
        event('report_failed',task='Report/export failed',report_state='FAILED',detail=type(exc).__name__+': '+str(exc))
        raise
