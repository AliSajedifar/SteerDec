"""Detached six-member result. Complete journal/table objects stay in arm roots."""
from pathlib import Path
from fractions import Fraction
from time import perf_counter,process_time
import csv,io,json,zipfile,base64
from .common import ROOT,raw,sha,read,exact
from .boundaries import compare
from .closure import confirmed_prefix,completion
from .call_codec import VERSION as CALLS_VERSION,encode_call,read_calls
from steerdec import verifier_refinement as engine
from steerdec.final_reference_audit import audit_export
from steerdec.v3_turbomq import fingerprint,canonical_json

def compact(v):
    if isinstance(v,dict):
        out={}
        for k,x in v.items():
            if k in ('context','token_ids','prompt_token_ids','context_token_ids') and isinstance(x,list) and all(type(i) is int for i in x):continue
            if k=='raw_body_base64' and x:
                body=base64.b64decode(x)
                try:parsed=json.loads(body)
                except (ValueError,UnicodeDecodeError):parsed=body.decode('utf8',errors='replace')
                out['raw_body_sha256']=sha(body);out['raw_body_without_token_arrays']=compact(parsed)
            else:out[k]=compact(x)
        return out
    if isinstance(v,list):return [compact(x) for x in v]
    return v
def fraction(q):return dict(exact=str(Fraction(q)),decimal=float(Fraction(q))) if q is not None else None

def saved_external_endpoints(records):
    """Pure additive report API; never enters export() or legacy metric()."""
    from .external_report import endpoint, relation, table, VERSION, LEGACY
    rows=[endpoint(**record) for record in records]
    for subject in dict.fromkeys(row['subject'] for row in rows):
        pair=[row for row in rows if row['subject']==subject]
        if len(pair)==2 and [row['endpoint'] for row in pair]==['INITIAL','LAST_CONFIRMED']:
            comparison=relation(*pair)
            for row in pair:row.update(comparison)
    return dict(version=VERSION,legacy=LEGACY,rows=rows,external_csv=table(rows))
def csv_bytes(rows):
    out=io.StringIO(newline='');keys=list(dict.fromkeys(k for r in rows for k in r))
    if keys:
        writer=csv.DictWriter(out,fieldnames=keys);writer.writeheader()
        for r in rows:writer.writerow({k:canonical_json(v) if isinstance(v,(dict,list)) else v for k,v in r.items()})
    return out.getvalue().encode()

def selected_stage_origin(round_,issues=None):
    winner=round_.get('incumbent_table');origin=None
    for stage in round_['stages']:
        assessment=stage.get('assessment')
        if assessment is None:continue
        if not isinstance(assessment,dict):
            issue=dict(round=round_.get('id'),stage=stage.get('name'),error='MALFORMED_ASSESSMENT:'+type(assessment).__name__)
            if issues is not None and issue not in issues:issues.append(issue)
        elif winner and assessment.get('table_hash')==winner and origin is None:origin=stage['name']
    return origin

def metric_field(record,name):
    from steerdec.postrun_evaluation import DIRECTIONS
    import math
    observation=record.get('observation') if isinstance(record,dict) else None
    item=observation.get(name) if isinstance(observation,dict) else None
    if isinstance(item,dict):
        value=item.get('value');status=item.get('status')
        if (status=='available' and type(value) in (int,float) and math.isfinite(value)) or (isinstance(status,str) and status!='available' and value is None):return item
    return dict(value=None,status='unavailable_metric_observation',direction=DIRECTIONS[name])

def stage_display(stage):
    # Legacy keys remain readable; the full original receipt is never rewritten.
    reservation=stage.get('reservation_status',stage.get('reservation'))
    native=stage.get('native_scope');reason=native.get('reason') if isinstance(native,dict) else None
    return dict(reservation=reservation,reservation_status=reservation,
        unissued_reason=stage.get('error') or reason or stage.get('reason'),
        project_starts=0 if reservation=='NOT_RESERVED' else None)

def metric(view,state,root):
    from steerdec.postrun_evaluation import EvaluationView,evaluate
    ev=EvaluationView(view['preparation_id'],canonical_json(view['configuration']),None if view['calls'] is None else tuple(map(tuple,view['calls'])),canonical_json(view['binding']),canonical_json(view['coverage']['enriched']))
    source=Path(__file__).resolve().parents[1]/'steerdec'
    identity=dict(state_id=state['state_id'],view_id=ev.identity,implementation={n:sha((source/n).read_bytes()) for n in ['postrun_evaluation.py','pilot_replication.py','pilot_contracts.py']})
    path=root/'metrics'/(fingerprint(identity)+'.json')
    if path.exists():
        from .metric_cache import validate_cached
        try:return validate_cached(read(path),identity,ev,state)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            return dict(status='UNAVAILABLE_REJECTED_CACHE',binding=identity,
                evidence_path=str(path),error=type(exc).__name__+': '+str(exc),observation=None)
    result=dict(binding=identity,observation=evaluate(ev,state),origin='OWNER_POST_CLOSURE_REOBSERVATION; saved baseline metrics not copied')
    exact(path,result);return result

def project_arm(manifest,row,root,bundles,receipts,timings,source,side,records,progress):
    states=[];calls=[];trajectory=[];pairs=[];audits={};issues=[]
    aid=row['arm_id'];name=row['project'];folder=root/'arms'/aid;bundle=bundles[aid];cold=engine.fresh_state(bundle);available=True
    try:
        if (folder/'campaign.jsonl').exists():
            _,state=engine.read_journal(folder/'campaign.jsonl')
            try:
                files=audit_export(folder,state);audit=json.loads(files['TERMINAL_AUDIT.json'])
            except Exception as exc:
                audit=dict(status='UNAVAILABLE',error=type(exc).__name__+': '+str(exc))
        else:
            from .observational import saved_timings
            if any(t.get('arm')==aid and t.get('scope')=='arm_wall_including_CPU_IO_provider' for t in saved_timings(root)):
                raise ValueError('Journal unavailable after recorded arm dispatch; work unknown')
            state=cold;audit={'status':'NOT_STARTED','journal':None}
    except Exception as exc:
        state=cold;available=False;audit=dict(status='UNAVAILABLE',error=str(exc),warning='P0 retained as frozen input; endpoint unavailable, not assumed unchanged')
    p=state['projects'][name]
    prefix=confirmed_prefix(p,cold['projects'][name],folder,engine)
    facts=completion(state,p,audit,available,prefix)
    confirmed=prefix['states'];closed=facts['scientifically_closed']
    endpoint_available=facts['confirmed_prefix_available']
    not_started=audit['status']=='NOT_STARTED'
    commit_records=prefix['commits']
    progress.update(audit=audit,closure=facts,cold_import=receipts.get(aid),durable_root=str(folder),table_references=state.get('tables'))
    progress['pair']=dict(project=name,arm=row['arm'],k=row['k'],projection_status='UNAVAILABLE',
        status='PROJECTION_UNAVAILABLE',scientifically_closed=closed,closure=facts,
        comparison_status=facts['comparison_status'],stop=state.get('stop'),
        starts=p['new_starts'] if available else None,scan_entries=p['fresh_scans'] if available else None,
        commits=p['commits'] if available else None,movements=p.get('edits') if available else None,
        rounds=len(p['rounds']) if available else None,initial_state_id=confirmed[0]['state_id'],
        endpoint_state_id=confirmed[-1]['state_id'] if endpoint_available else None,
        initial_Q=fraction(cold['projects'][name].get('imported_Q')),
        endpoint_Q=fraction(prefix['q'].get(confirmed[-1]['state_id'])) if endpoint_available else None)
    progress['states']=[dict(kind='COMMITTED_STATE' if i else 'INITIAL_STATE',project=name,arm=row['arm'],arm_id=aid,
        state=st,Q=fraction(prefix['q'].get(st['state_id'])),initial_source_binding=receipts.get(aid),
        retained_endpoint=i==len(confirmed)-1 and endpoint_available,endpoint_available=endpoint_available,
        scientifically_closed=closed,closure=facts,metrics={'status':'UNAVAILABLE_PROJECTION'},
        commit_provenance=None if not i else commit_records[i-1]['evidence']) for i,st in enumerate(confirmed)]
    from .baseline import observation
    artifact=read(source/row['member'])
    initial=observation(manifest,row,artifact,source)
    offline=observation(manifest,row,artifact,source,role='FQN_K')
    descriptive=compare(side['projects'].get(name,{}),records.get(name,{}).get('components',{}),confirmed[0],confirmed[-1],commit_records)
    byid={e['child_state_id']:e for e in descriptive['events'] or []}
    q_byid=prefix['q']
    for index,s in enumerate(confirmed):
        observed={'status':'UNAVAILABLE_NOT_CLOSED'}
        if index==0:observed=initial
        elif manifest.get('comparison_role') in ('SEALED_B6_P0','BASELINE_MAKER_V1_P0'):
            observed=dict(status='LEGACY_OBSERVATION_NOT_REQUESTED',namespace='R2_LEGACY_POSTRUN_OBSERVATIONS_V1')
        elif closed:
            try:observed=metric(bundle['metric_views'][name],s,root)
            except Exception as exc:observed=dict(status='UNAVAILABLE',error=str(exc))
        commit=next((c for c in commit_records if c['child']['state_id']==s['state_id']),None)
        states.append(dict(kind='COMMITTED_STATE' if index else 'INITIAL_STATE',project=name,arm=row['arm'],arm_id=aid,state=s,initial_source_binding=receipts[aid],
            retained_endpoint=index==len(confirmed)-1 and endpoint_available,endpoint_available=endpoint_available,closure=facts,scientifically_closed=closed,Q=fraction(q_byid.get(s['state_id'])),metrics=observed,
            commit_provenance=None if commit is None else commit['evidence'],descriptive_commit=byid.get(s['state_id'])))
    movement_count=0
    for r in p['rounds']:
        confirmed_round=r in prefix['rounds']
        if confirmed_round and r.get('commit'):movement_count=r['commit']['receipt']['verification']['edit_count']
        retained=(r['commit']['child']['state_id'] if r.get('commit') else r['context']['parent_state_id']) if confirmed_round else None
        trajectory.append(dict(project=name,arm=row['arm'],round=r['number'],status=r['status'],terminal_reason=r.get('terminal_reason'),retained_state_id=retained,Q=fraction(r.get('retained_Q')) if confirmed_round else None,confirmed_round=confirmed_round,cumulative_movements=movement_count,commit_reference=r.get('commit',{}).get('reference'),confirmed_operation=r.get('commit',{}).get('receipt',{}).get('verification') if confirmed_round else None,selected_stage_origin=selected_stage_origin(r,issues),timing={k:v for k,v in r.items() if k.endswith('_seconds')}))
        for stage in r['stages']:
            event=dict(project=name,arm=row['arm'],round=r['number'],stage=stage['name'],receipt=compact(stage))
            for key in ['request','completion']:
                if stage.get(key):
                    try:event[key]=compact(engine.get(folder,stage[key]))
                    except Exception as exc:event[key]={'unavailable':str(exc)}
            replies=[]
            for ref in stage.get('provider_events',[]):
                try:
                    obj=engine.get(folder,ref);data=obj.get('data',{})
                    if data.get('raw_body_base64'):
                        body=base64.b64decode(data['raw_body_base64'])
                        try:parsed=json.loads(body)
                        except (ValueError,UnicodeDecodeError):parsed=body.decode('utf8',errors='replace')
                        replies.append(dict(kind=obj['kind'],body_sha256=sha(body),body_without_context_token_arrays=compact(parsed)))
                except Exception as exc:replies.append({'unavailable':str(exc)})
            event['raw_model_replies']=replies;calls.append(event)
            trajectory.append(dict(project=name,arm=row['arm'],round=r['number'],stage=stage['name'],status=stage.get('status'),kind='STAGE',confirmed_round=confirmed_round,retained_state_id=retained,selected_stage_origin=selected_stage_origin(r,issues),stage_receipt=compact(stage),request_prepared=bool(stage.get('request')),**stage_display(stage)))
    startq=cold['projects'][name].get('imported_Q');endq=q_byid[confirmed[-1]['state_id']] if endpoint_available else None
    pairs.append(dict(projection_status='AVAILABLE',project=name,arm=row['arm'],k=row['k'],status='NOT_STARTED' if not_started else p.get('status') if available else 'ENDPOINT_UNAVAILABLE',scientifically_closed=closed,closure=facts,comparison_status=facts['comparison_status'],stop=state.get('stop'),
        initial_state_id=confirmed[0]['state_id'],endpoint_state_id=confirmed[-1]['state_id'] if endpoint_available else None,
        initial_Q=fraction(startq),endpoint_Q=fraction(endq),own_P0_gain=fraction(Fraction(endq)-Fraction(startq)) if endq is not None else None,
        starts=p['new_starts'] if available else None,scan_entries=p['fresh_scans'] if available else None,commits=p['commits'] if available else None,movements=p.get('edits') if available else None,
        rounds=len(p['rounds']) if available else None,initial_metrics=initial,final_metrics=states[-1]['metrics'] if closed else {'status':'UNAVAILABLE_NOT_SCIENTIFICALLY_CLOSED'},offline_FQN_initial=offline,offline_FQN_label='OFFLINE_INITIAL_REFERENCE',source_appendix=[{'round':r['number'],'stage':x['name'],'profile':x.get('sizing',{}).get('profile'),'projection_reference':x.get('projection_audit')} for r in p['rounds'] for x in r['stages']],timings=[t for t in timings if t.get('arm')==aid],boundary_summary=descriptive['summary']))
    for metric_name in ['SM','ICP','IFN','NED']:
        pairs[-1]['initial_'+metric_name]=metric_field(initial,metric_name)
        pairs[-1]['final_'+metric_name]=metric_field(states[-1]['metrics'],metric_name) if closed else {'status':'unavailable_not_closed','value':None}
        pairs[-1]['offline_FQN_'+metric_name]=metric_field(offline,metric_name)
    audits[aid]=dict(terminal=audit,closure=facts,manifest=row,cold_import=receipts[aid],durable_root=str(folder),table_references=state.get('tables'),descriptive_coverage=descriptive['summary'],projection_status='AVAILABLE',projection_issues=issues)
    return states,calls,trajectory,pairs,audits

def projection_failure(row,progress,exc):
    error=dict(type=type(exc).__name__,detail=str(exc))
    pair=progress.get('pair',dict(project=row['project'],arm=row['arm'],k=row['k'],
        status='PROJECTION_UNAVAILABLE',scientifically_closed=False,closure=None,
        starts=None,scan_entries=None,commits=None,movements=None,rounds=None,
        initial_state_id=None,endpoint_state_id=None,initial_Q=None,endpoint_Q=None))
    pair.update(projection_status='UNAVAILABLE',projection_error=error)
    for prefix in ('initial','final','offline_FQN'):
        for name in ('SM','ICP','IFN','NED'):pair[prefix+'_'+name]=metric_field(None,name)
    audit={k:v for k,v in progress.items() if k not in ('pair','states')}
    audit.update(projection_status='UNAVAILABLE',projection_error=error,manifest=row)
    audit.setdefault('terminal',audit.pop('audit',dict(status='UNAVAILABLE',error='Projection failed before authentication')))
    return progress.get('states',[]),[],[],[pair],{row['arm_id']:audit}

def export(manifest,root,bundles,receipts,failure,timings,*,source=ROOT,export_mode="full",export_timings=None):
    tick=perf_counter();cpu=process_time();root=Path(root)
    states=[];calls=[];trajectory=[];pairs=[];audits={}
    try:
        side=read(source/'pair_data/BOUNDARY_SIDECAR.json')
        records={r['project']:r for r in map(json.loads,(source/'pair_data/P0.jsonl').read_text(encoding='utf8').splitlines())}
    except (OSError,ValueError,KeyError) as exc:side={'projects':{}};records={}
    from .observational import Observations
    observations=Observations(root)
    for row in manifest['arms']:
        progress={}
        try:
            with observations.segment('arm_projection',arm=row['arm_id']):
                projected=project_arm(manifest,row,root,bundles,receipts,timings,source,side,records,progress)
                # Serialization is part of an arm's projection boundary too.
                # A bad optional field must not poison five healthy siblings.
                a,b,c,d,e=projected
                csv_bytes(c);csv_bytes(d);raw(e)
                for item in a:raw(item)
                encoded=b''.join(raw(encode_call(item,i)) for i,item in enumerate(b))
                if raw(read_calls(encoded,{'calls_format':CALLS_VERSION}))!=raw(b):
                    raise ValueError('Arm CALLS roundtrip failed')
        except Exception as exc:projected=projection_failure(row,progress,exc)
        a,b,c,d,e=projected;states.extend(a);calls.extend(b);trajectory.extend(c);pairs.extend(d);audits.update(e)
    timings=list(timings)+observations.rows
    complete=all(p['scientifically_closed'] and p.get('projection_status')=='AVAILABLE' for p in pairs) and not any(a.get('projection_issues') for a in audits.values())
    text='Parser B: descriptor-bound model P0, single R2 trajectory\n\n'+('COMPLETE' if complete else 'INCOMPLETE / PARTIAL')+'\n\n'
    text+='B4 MAIN. One source-assisted P0 authored for this pinned input. FQN values are OFFLINE_INITIAL_REFERENCE only; no FQN trajectory exists.\n\n'
    text+='Workflow end, confirmed-prefix availability and scientific closure are separate fields. Final means last confirmed state; metrics cannot select an endpoint. Initial observations were authenticated from preparation. Other metrics are detached observations after scientific closure.\n\n'
    for p in pairs:
        text+=p['project']+': '+canonical_json(p)+'\n\n'
    text+='Source-assisted groups are whole-atom responsibility conventions, not verified deployments or unseen-project generalization. Setup, provider and arm wall times have nested scopes; do not sum them. Journals and full tables remain at AUDIT durable locations. Offline tests do not certify GPU/Drive reliability.\n'
    if manifest.get('comparison_role')=='CPU_STRUCTURAL':
        text=text.replace('descriptor-bound model P0','exact saved CPU_STRUCTURAL P0').replace('B4 MAIN. One source-assisted P0 authored for this pinned input. FQN values are OFFLINE_INITIAL_REFERENCE only; no FQN trajectory exists.','Inherited VA-B6-STRUCT-CORE-1 MOD_PEAK selection; no MAIN promotion or initializer. External primary metrics are separate owner-closure records.')
    if manifest.get('comparison_role')=='BASELINE_MAKER_V1_P0':
        text=text.replace('B4 MAIN. One source-assisted P0 authored for this pinned input. FQN values are OFFLINE_INITIAL_REFERENCE only; no FQN trajectory exists.','Task66: one fresh Baseline Maker v1 output and its exact native R2 arm. B4 is an internal slot only. Official metrics are recorded separately after endpoint sealing.')
        if manifest.get('live_adapter') == 'STEERDEC_GENERIC_SINGLE_INPUT_V2':
            text = text.replace('Task66: one fresh Baseline Maker v1 output', 'One fresh Baseline Maker output')
            text = text.replace('Initial observations were authenticated from preparation.',
                                'Initial exact Q was computed from the bound Maker owners.')
        if manifest.get('live_adapter')=='P3_BASELINE_MAKER_LIVE_V1':
            text=text.replace('Task66: one fresh Baseline Maker v1 output', 'Performance P3: one fresh Baseline Maker v1 output', 1)
    if manifest.get('comparison_role')=='SEALED_B6_P0':
        text=text.replace('B4 MAIN. One source-assisted P0 authored for this pinned input. FQN values are OFFLINE_INITIAL_REFERENCE only; no FQN trajectory exists.','SEALED_B6_P0. One freshly generated, original consumer-accepted B6 baseline. B4 is the existing internal arm slot, not baseline provenance. Current external endpoint metrics are separately authenticated; no default promotion.')
    if manifest.get('live_adapter')=='STEERDEC_USER_INTENT_V1':
        text=text.replace('descriptor-bound model P0','authenticated selected partition').replace('B4 MAIN. One source-assisted P0 authored for this pinned input. FQN values are OFFLINE_INITIAL_REFERENCE only; no FQN trajectory exists.', 'Selected start origin: '+manifest['run_spec']['P0_origin']+'. B4 is an internal arm slot, not Maker provenance; no initializer runs here.').replace('Initial observations were authenticated from preparation.', 'Initial exact Q was computed from the selected bound owners.').replace('Source-assisted groups are whole-atom responsibility conventions', 'Supplied groups are TYPE-level partition memberships')
    detached_result=None
    try:
        from .detached import owner_comparisons
        detached_result=dict(status='NOT_SCHEDULED',observations=[]) if manifest.get('comparison_role') in ('CPU_STRUCTURAL','SEALED_B6_P0','BASELINE_MAKER_V1_P0','USER_EDITED_START','PARTITION_INPUT_START') else owner_comparisons(source,states,root)
    except Exception as exc:
        detached_result=dict(namespace='DETACHED_COMPARISON',status='UNAVAILABLE',error=type(exc).__name__+': '+str(exc))
    text+='\nDetached archived A/B comparisons (not R2 arms). Complete identities, cuts and costs are in AUDIT.json.\n'
    for x in detached_result.get('observations',[]):text+=x['partition']+' on '+x['view']+'; k='+str(x['k'])+'; Q='+x['Q']['exact']+'; reuse='+str(x.get('reuse'))+'\n'
    if detached_result.get('unavailable'):text+='Unavailable optional comparisons: '+canonical_json(detached_result['unavailable'])+'\n'
    comparison_rows=[dict(namespace='DETACHED_COMPARISON',partition=x['partition'],evaluation_view=x['view'],k=x['k'],Q=x['Q'],state_id=x['original_state']['state_id'],view_identity=x.get('identity'),metrics=x['observation'],reuse=x.get('reuse'),cut_weight=x.get('cut_weight')) for x in detached_result.get('observations',[])]
    for row in pairs:row['namespace']='B_R2_ARM'
    members={'REPORT.md':text.encode(),'RESULTS.csv':csv_bytes(pairs+comparison_rows),'TRAJECTORY.csv':csv_bytes(trajectory),'STATES.jsonl':b''.join(raw(x) for x in states),'CALLS.jsonl':b''.join(raw(encode_call(x,i)) for i,x in enumerate(calls))}
    audit=dict(calls_format=CALLS_VERSION,engineering_revision='B6-DELIVERY-MAINT-2',effective_profile=manifest.get('effective_profile'),campaign_manifest=manifest,arms=audits,failure=failure,timings=timings,postclosure_reporting=dict(wall_seconds=perf_counter()-tick,cpu_seconds=process_time()-cpu,additional_model_calls=0,additional_scans=0),
        archive_member_hashes={n:sha(b) for n,b in members.items()},limits=manifest['budgets'],live_GPU_Drive_attestation='Owner observations only; no offline GPU or remote-durability certification')
    audit['detached_comparisons']=detached_result
    from .native_export import publish
    review=publish(members,audit,calls,root,mode=export_mode,timings=export_timings)
    return dict(status='COMPLETE' if complete else 'PARTIAL',review=review,arms=pairs)
