"""Compact factual reporting; never assigns semantic success."""
from pathlib import Path
import zipfile
from experiments.semantic_feasible_hybrid.contract import raw,decode,sha
from experiments.semantic_feasible_hybrid.profile import ROOT,INHERITED
from experiments.boundary_planner.ledger import get,read
from . import requests

def export(rows,state,root,output,*,bindings,failure=None):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    calls=[];readouts=[];steps=(state or {}).get('steps',{})
    infra=None
    if (root/'profile-preflight.jsonl').exists():
        infra=read(root/'profile-preflight.jsonl')[1]
        for i,s in enumerate(infra['steps']):
            if not s.get('reserved'):continue
            calls.append(dict(record_kind='INFRASTRUCTURE_CALL',slot='INFRASTRUCTURE_PREFLIGHT_'+str(i+1),
                request=get(root,s['request']),native=get(root,s['native']),
                completion=get(root,s['completion']) if s.get('completion') else None,
                charge=1,status='RETURNED' if s.get('completion') else 'UNKNOWN_AFTER_DISPATCH'))
    for slot in requests.schedule(rows):
        s=steps.get(slot['slot']);completion=get(root,s['completion']) if s and s.get('completion') else None
        if s:
            provider=(completion or {}).get('details',{}).get('raw_provider_response',{})
            calls.append(dict(record_kind='SEM_READ_CALL',slot=slot['slot'],project=slot['project'],condition=slot['condition'],
                request=get(root,s['request']),native=get(root,s['native']),completion=completion,
                completion_reason=provider.get('done_reason'),provider_usage=(completion or {}).get('details',{}).get('usage'),
                elapsed_seconds=(completion or {}).get('details',{}).get('elapsed_generation_transport_seconds'),
                status=s['dispatch_state'] if completion else 'UNKNOWN_AFTER_DISPATCH',charge=1,
                reserved_at=s['reserved_at'],finished_at=s.get('finished_at')))
        rr=requests.readouts(rows[slot['project']],slot['condition'],completion)
        for r in rr:r['execution_status']='RETURNED' if completion else 'UNKNOWN_AFTER_DISPATCH' if s else 'NOT_DISPATCHED'
        readouts.extend(rr)
    audit=dict(experiment='SEM-READ',semantic_status='NOT_ASSESSED',bindings=bindings,
        full_view_provenance=decode((ROOT/'sem_data/PROVENANCE.json').read_bytes()),
        target_facts=[dict(project=r['project'],targets=r['targets'],cards=requests.selected(r,'LOCAL')[0],
            details=requests.selected(r,'LOCAL')[1],alias_map=r['alias_map']) for r in rows.values()],
        profile=INHERITED,project_options=dict(INHERITED['options'],num_predict=8192),
        scheduled_calls=8,project_charges=len(steps),infrastructure_charges=sum(1 for c in calls if c['record_kind']=='INFRASTRUCTURE_CALL'),
        total_charges=len(calls),preflight=infra or (state or {}).get('preflight'),state=state,
        target_fact_omissions=0,full_frozen_fact_omissions=0,
        local_background_omissions=[dict(project=r['project'],cards=len(r['view']['cards'])-6,
            edges=len(r['view']['edges'])-len(requests.selected(r,'LOCAL')[2]),
            details=len(requests.selected(r,'FULL')[1])-len(requests.selected(r,'LOCAL')[1])) for r in rows.values()],
        failure=failure or (state or {}).get('failure'),real_project_solves=0,project_scoring=0,r2_authority=False,
        bootstrap_tiny_solve='Inherited installation-only smoke, if bootstrap executed; not a project solve',
        analyst_review='Required. Context extent is a diagnostic, not proof of a neural mechanism. Purposively selected exposed targets, not a benchmark.')
    valid=sum(r['structural_status']=='STRUCTURALLY_VALID' for r in readouts)
    report=(f'# SEM-READ execution\n\nProject charges: {len(steps)} / 8 scheduled. Infrastructure charges: {audit["infrastructure_charges"]}. '
        f'Structurally valid target records: {valid} / 48.\n\nFailure: {audit["failure"] or "none recorded"}. '
        'Unknown dispatched calls remain charged; undispatched slots remain explicit.\n\n'
        'Semantic success is NOT_ASSESSED. Literal evidence lookup is not expert grading. '
        'Review primary claims against target facts and retain context-based inferences separately. '
        'There is no architecture, solver output, partition, scoring or R2 authority.\n')
    if (state or {}).get('scripted'):report+='\nSCRIPTED OFFLINE FIXTURE ONLY. No measured model response.\n'
    data={'REPORT.md':report.encode(),'CALLS.jsonl':b''.join(raw(c) for c in calls),
        'READOUTS.jsonl':b''.join(raw(r) for r in readouts),'AUDIT.json':raw(audit)}
    target=output/'sem_result.zip'
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for n,b in data.items():z.writestr(n,b)
    return dict(status='EXPORTED',semantic_status='NOT_ASSESSED',project_charges=len(steps),failure=audit['failure'],
        review=dict(path=str(target),sha256=sha(target.read_bytes())))
