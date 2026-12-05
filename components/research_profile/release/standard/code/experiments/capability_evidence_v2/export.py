"""Thin five-file selector over the existing durable summary; never rescores."""
from pathlib import Path
import csv, io, zipfile
from . import VERSION
from experiments.single_map_patch.contract import raw, decode, sha, identity, require
from experiments.single_map_patch.report import summary
from experiments.boundary_planner.ledger import exact
from steerdec.study_progress import notify

FILES=('REPORT.md','PROJECTS.csv','REQUESTS_RESPONSES.jsonl','P0.jsonl','AUDIT.json')


def metrics(row):
    values=row.get('metrics') or {}; accounting=row.get('accounting') or {}
    return dict(observation_status=(row.get('observation') or {}).get('status'),Q_exact=row.get('Q_exact'),Q_decimal=row.get('Q_decimal'),
        **{k:(values.get(k) or {}).get('value') for k in ('SM','ICP','IFN','NED')},
        metric_status={k:(values.get(k) or {}).get('status') for k in ('SM','ICP','IFN','NED')},
        IFN_numerator=accounting.get('IFN_numerator'),NED_out_of_band_mass=accounting.get('NED_out_of_band_entities'),
        sizes=[s['entity_count'] for s in row['services']] if row.get('services') else None,
        state_id=(row.get('state') or {}).get('state_id'),observation_key=row.get('observation_key'),
        physical_role=row.get('physical_role'),observation_alias=row.get('observation_alias'))


def validation_projection(value):
    if not value:return None
    result={k:value[k] for k in ('status','mechanically_valid','repairable','has_unique_complete_base','errors','feedback','not_checked','load_view','explanation_status','semantic_support','initializer_changed_components','initializer_changed_entities') if k in value}
    result['durable_validation_identity']=identity(value)
    receipt=value.get('patch_receipt')
    if receipt:
        result['patch_receipt']={k:receipt[k] for k in ('status','transaction_identity','slot','request_identity','original_raw_sha256','raw_patch_sha256','before_map_identity','after_map_identity','effective_changes','changed_components','changed_entities','future_R2_movements_debited','atomic','publication','patch_errors','not_checked') if k in receipt}
        result['patch_receipt']['post_validation']=validation_projection(receipt.get('post_validation'))
    return result


def export(study,flow,root,output,input_path,*,progress=None):
    require(flow['closed'] and flow['optimizer_authorized'] is False,'CLOSED_V2_EXPORT_ONLY')
    record=summary(study,flow,root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    exact(output/'REPORT.json',raw(record)) # Complete durable original stays in the run workspace.
    with zipfile.ZipFile(input_path) as z:meta=decode(z.read('bundle.json'))
    projects=[];p0=[];requests=[]
    for name in study['project_order']:
        p=record['projects'][name];plan=study['projects'][name];final=p.get('final_validation') or {}
        catalog=p.get('catalog');valid=final.get('status')=='VALID_INITIALIZER'
        outcome=next(r for r in record['delivery_outcomes'] if r['project']==name and r['phase']=='FINAL')
        comparison={r['role']:metrics(r) for r in record['initializer_comparison']['rows'] if r['project']==name}
        cost=record['costs']['by_project'][name]
        loads=(final.get('load_view') or {}).get('groups')
        projects.append(dict(project=name,S=catalog['service_count'] if catalog else None,status=p['status'],hard_valid=valid,
            first_status=p.get('first_status'),failure=p.get('failure'),errors=final.get('errors'),service_masses=loads,
            correction_route=p.get('correction_route'),A_correction_used=p['A_correction_used'],
            changed_components=outcome['changed_components'],changed_entities=outcome['changed_entities'],
            planner_starts=cost['starts'],costs_and_timing=cost['projection'],stage_costs=cost['stages'],
            **comparison['MODEL'],FQN_same_S=comparison.get('FQN_A_S'),FQN_S6=comparison.get('FQN_S6')))
        receipt=final.get('patch_receipt') or {}
        mapping=(final.get('response') or {}).get('assignment') if valid else receipt.get('candidate_mapping') or (final.get('response') or {}).get('assignment') or (p.get('first_validation') or {}).get('base_mapping')
        p0.append(dict(project=name,status=p['status'],exportable=valid,optimizer_authorized=False,
            catalog=catalog['response'] if catalog else None,component_registry=plan['components'],
            complete_model_assignment=mapping if valid else None,validated_state=final.get('state') if valid else None,
            latest_draft_nonexportable=mapping if not valid else None,
            failure=None if valid else dict(reason=p.get('failure'),final_status=final.get('status'),errors=final.get('errors'),not_checked=final.get('not_checked')),
            future_export_status=record['future_P0_handoff']['projects'][name]['status'],
            evidence_identity=plan['capability_evidence']['identity']))
    for st in record['steps']:
        if not st.get('physical_starts'):continue
        value=study['projects'][st['project']]['capability_evidence']
        requests.append(dict(step_id=st['id'],project=st['project'],stage=st['stage'],is_correction=st['is_repair'],
            exact_request=st.get('request'),raw_response=st.get('raw_response'),provider_status=st.get('provider_status'),
            call=dict(reserved=st['reserved'],physical_starts=st['physical_starts'],provider_seconds=st.get('provider_seconds'),
                      http_seconds=st.get('http_seconds'),host_seconds=st.get('host_seconds'),usage=st.get('usage'),provider_details=st.get('provider_details')),
            fit=st.get('native'),binding=st.get('binding'),validation=validation_projection(st.get('validation')),
            evidence=dict(version=VERSION,identity=value['identity'],view_identity=value['view_identity'],
                audit_identity=value['binding']['audit_identity'],source_evidence_ids=sorted(value['binding']['evidence_sources']),
                coverage=value['binding']['coverage'],optional_counts=value['view']['optional_counts'],
                edges_total=value['view']['static_weighted_edges_total'],edges_omitted=value['view']['static_weighted_edges_omitted'])))
    audit=dict(schema='capability-evidence-v2-actual-audit',status='CLOSED',study_id=study['study_id'],study_identity=identity(study),
        protocol=study['protocol'],protocol_identity=study['protocol_identity'],source_identity=meta['source_binding']['identity'],
        input_sha256=sha(Path(input_path).read_bytes()),model_profile=next(iter(study['projects'].values()))['model_profile'],
        runtime_binding=meta['runtime_binding'],optimizer_authorized=False,costs=record['costs'],
        evidence_bindings={n:dict(identity=p['capability_evidence']['identity'],audit=p['capability_evidence']['binding']['audit_identity']) for n,p in study['projects'].items()},
        terminal_steps=[{k:st.get(k) for k in ('id','project','stage','is_repair','status','reserved','physical_starts','reason')} for st in record['steps']],
        undispatched_steps=[st['id'] for st in record['steps'] if not st.get('physical_starts')],
        shared_integrity_failure=record['shared_integrity_failure'],
        observed_checks=dict(existing_host_global_seal=True,existing_summary_ceiling_check=True,source_input_checks='Existing load_pair verified manifest, source hashes, study/profile/runtime and module origins',
                             recovery_scope='Existing ledger read/recovery checks used on this invocation; no independent fault-injection audit claimed'),
        durable_locators=dict(root=str(Path(root).resolve()),complete_report=str((output/'REPORT.json').resolve()),
            original_summary_sha256=identity(record),future_P0_record=flow['handoff'],planning_record=flow['planning'],initial_report=flow['initial_report']),
        limitations=['Combined evidence/prompt intervention on microfixed controller; earlier V1 predates microfix, so differences are not evidence-only causal effects.',
            'Four exposed development projects; hard validity, semantic plausibility, count and deployability are separate claims.',
            'Only valid final states scored post-seal; no best-of-history selection or cross-S Q/IFN ranking.'])
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=list(projects[0]),lineterminator='\n');writer.writeheader()
    writer.writerows({k:raw(v).decode().strip() if isinstance(v,(list,dict)) else v for k,v in r.items()} for r in projects)
    lines=['# Capability-evidence V2 actual four-project pilot','',*audit['limitations'],'',
        'Optimizer starts/scans/commits/movements: 0/0/0/0. Pipeline closure grants no downstream authority.',
        'Every dispatched request and raw response is retained in REQUESTS_RESPONSES.jsonl. Unissued slots are only in AUDIT.json, not counted as calls.',
        'Complete originals and future-P0 data remain at the durable locators in AUDIT.json. The compact files select existing records; no extra scoring occurred.','',
        '| Project | S | First | Final | Correction | Starts | Q (same-S comparisons only) |',
        '| --- | --- | --- | --- | --- | --- | --- |']
    for r in projects:lines.append('| '+' | '.join(str(r.get(k)) for k in ('project','S','first_status','status','correction_route','planner_starts','Q_exact'))+' |')
    lines+=['','See PROJECTS.csv for all metric vectors, reference aliases, service masses, failures, changes, costs and timing; P0.jsonl distinguishes valid mappings from non-exportable drafts.',
            'Return this actual ZIP to the current ChatGPT conversation.']
    payload={'REPORT.md':('\n'.join(lines)+'\n').encode(),'PROJECTS.csv':stream.getvalue().encode(),
        'REQUESTS_RESPONSES.jsonl':b''.join(raw(r) for r in requests),'P0.jsonl':b''.join(raw(r) for r in p0),'AUDIT.json':raw(audit)}
    require(set(payload)==set(FILES) and len(projects)==len(p0)==4,'V2_ACTUAL_COMPACT_ROSTER')
    target=output/'report_for_chatgpt_capability_evidence_v2_actual.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name in FILES:z.writestr(name,payload[name])
    with zipfile.ZipFile(target) as z:require(z.namelist()==list(FILES) and z.testzip() is None,'V2_ACTUAL_CRC_ROSTER')
    review=dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target.read_bytes()))
    notify(progress,'report_saved',phase='EXPORT',task='Five-file capability evidence V2 actual report saved',report_state='SAVED',artifact_path=review['path'],artifact_bytes=review['bytes'])
    return dict(status='CLOSED',project_statuses={n:p['status'] for n,p in record['projects'].items()},costs=record['costs'],review=review)
