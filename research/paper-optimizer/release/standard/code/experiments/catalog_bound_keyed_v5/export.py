"""Five-file actual owner report; selects saved records without extra scoring."""
from pathlib import Path
import csv,io,zipfile
from .contract import raw,decode,sha,identity,require,index
from .report import summary
from experiments.capability_evidence_v2.export import metrics
from experiments.boundary_planner.ledger import exact
from steerdec.study_progress import notify

FILES=('REPORT.md','PROJECTS.csv','REQUESTS_RESPONSES.jsonl','P0.jsonl','AUDIT.json')

def export(study,flow,root,output,input_path,*,progress=None):
    require(flow['closed'] and not flow['optimizer_authorized'],'CLOSED_V5_EXPORT')
    record=summary(study,flow,root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    from .postseal import evaluate
    detectors,blind=evaluate(study,record,output)
    exact(output/'REPORT.json',raw(record))
    with zipfile.ZipFile(input_path) as z:meta=decode(z.read('bundle.json'))
    projects=[];p0=[];requests=list(record['infrastructure_preflight']['steps'])
    for name in study['project_order']:
        p=record['projects'][name];plan=study['projects'][name];v=p['final_validation'] or {};valid=p['initializer'] is not None
        comparison={r['role']:metrics(r) for r in record['initializer_comparison']['rows'] if r['project']==name};cost=record['costs']['by_project'][name]
        projects.append(dict(project=name,status=p['status'],hard_valid=bool(v.get('mechanically_valid')),review_approved=valid,review_disposition=p.get('review_disposition'),semantic_support=p.get('semantic_support'),retained_but_unapproved=bool(p.get('retained_draft')),S=v.get('service_count'),first_status=p.get('first_status'),
            failure=p['failure'],errors=v.get('errors'),review_errors=p.get('review_errors'),service_masses=(v.get('load_view') or {}).get('groups'),
            correction_route=p['correction_route'],action_receipt=v.get('action_receipt'),
            changed_components=v.get('initializer_changed_components',0),changed_entities=v.get('initializer_changed_entities',0),
            planner_starts=cost['starts'],stage_costs=cost['stages'],**comparison['MODEL'],FQN_same_S=comparison.get('FQN_A_S'),FQN_S6=comparison.get('FQN_S6')))
        p0.append(dict(project=name,status=p['status'],exportable=valid,optimizer_authorized=False,component_registry=plan['components'],
            model_joint_plan=v.get('keyed_response') if valid else None,component_index=index(plan),complete_model_assignment=v.get('derived_assignment') if valid else None,
            validated_state=v.get('state') if valid else None,service_memberships=v.get('host_membership') if valid else None,
            failed_draft_evidence='REQUESTS_RESPONSES.jsonl' if not valid else None,
            evidence_identity=plan['joint_evidence']['identity'],future_export_status=record['future_P0_handoff']['projects'][name]['status']))
    for st in record['steps']:
        # Include ambiguous reservations and preflight failures too.
        value=study['projects'][st['project']]['joint_evidence']
        requests.append(dict(record_kind='PROJECT',step_id=st['id'],project=st['project'],stage=st['stage'],is_correction=st['is_repair'],
            exact_request=st.get('request'),raw_response=st.get('raw_response'),thinking=st.get('thinking'),provider_status=st.get('provider_status'),
            call={k:st.get(k) for k in ('reserved','physical_starts','provider_seconds','http_seconds','host_seconds','validation_seconds','usage','provider_details')},
            native_fit=st.get('native'),binding=st.get('binding'),transaction=st.get('transaction'),validation=st.get('validation'),
            evidence=dict(identity=value['identity'],view_identity=value['view_identity'],audit_identity=value['binding']['audit_identity'],
                coverage=value['binding']['coverage'],prepared_view_optional_counts=value['view']['optional_counts'],actual_stage_rendering=st.get('evidence_selection'),edges_total=len(value['view']['edges']),edges_omitted=0)))
    audit=dict(schema='catalog-bound-keyed-v5-actual-audit',status='CLOSED',study_identity=identity(study),study_id=study['study_id'],
        postseal_detectors=detectors,blind_review=blind,
        placement_receipts=[s.get('provider_details',{}).get('placement') for s in record['steps']],
        runtime_restarts=[s.get('provider_details',{}).get('runtime_restart_reverification') for s in record['steps'] if s.get('provider_details',{}).get('runtime_restart_reverification')],
        protocol=study['protocol'],protocol_identity=study['protocol_identity'],source_identity=meta['source_binding']['identity'],
        input_sha256=sha(Path(input_path).read_bytes()),model_profile=next(iter(study['projects'].values()))['model_profile'],
        runtime_binding=meta['runtime_binding'],infrastructure_preflight=record['infrastructure_preflight']['state'],optimizer_authorized=False,costs=record['costs'],
        all_attempts_sealed_before_scoring=True,shared_integrity_failure=record['shared_integrity_failure'],
        terminal_steps=[{k:s.get(k) for k in ('id','status','reserved','physical_starts','reason')} for s in record['steps']],
        evidence_bindings={n:p['joint_evidence']['identity'] for n,p in study['projects'].items()},
        durable_locators=dict(root=str(Path(root).resolve()),complete_report=str((output/'REPORT.json').resolve()),future_P0_record=flow['handoff']),
        limitations=['Catalog-bound keyed ownership and atomic model-authored edits with at most two shared corrections and capacity-aware prepared details on four exposed development projects.',
            'Qualification establishes implementation properties only; owner execution measures live delivery and quality.',
            'No SOTA, generalization or isolated causal claim. Hard validity is not deployment or semantic certification.'])
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=list(projects[0]),lineterminator='\n');writer.writeheader()
    writer.writerows({k:raw(v).decode().strip() if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in projects)
    lines=['# Catalog-Bound Keyed V5 actual report','',*audit['limitations'],'',
        'Planner starts: '+str(record['costs']['planner_starts'])+'/20. R2 starts/scans/commits/movements: 0/0/0/0.',
        'Every dispatched request, exact prompt/schema, raw response, validation, binding and timing is in REQUESTS_RESPONSES.jsonl.',
        'PROJECTS.csv contains failures, memberships/masses, costs, valid final metrics and unchanged FQN same-S/S6 references.',
        'P0.jsonl separates exportable model P0s from failed drafts. Durable future exports require separate R2 authorization.','',
        '| Project | S | First | Final | Replacement | Starts |','| --- | --- | --- | --- | --- | --- |']
    for r in projects:lines.append('| '+' | '.join(str(r[k]) for k in ('project','S','first_status','status','correction_route','planner_starts'))+' |')
    payload={'REPORT.md':('\n'.join(lines)+'\n').encode(),'PROJECTS.csv':stream.getvalue().encode(),
        'REQUESTS_RESPONSES.jsonl':b''.join(raw(r) for r in requests),'P0.jsonl':b''.join(raw(r) for r in p0),'AUDIT.json':raw(audit)}
    target=output/('v5_fix_result.zip')
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name in FILES:z.writestr(name,payload[name])
    with zipfile.ZipFile(target) as z:require(z.namelist()==list(FILES) and z.testzip() is None,'V5_ACTUAL_ROSTER')
    review=dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target.read_bytes()))
    notify(progress,'report_saved',phase='EXPORT',task='Five-file V5 actual report saved',report_state='SAVED',artifact_path=str(target))
    return dict(status='CLOSED',project_statuses={n:p['status'] for n,p in record['projects'].items()},costs=record['costs'],review=review,blind_review=blind)
