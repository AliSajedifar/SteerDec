"""Preserve a blocked/interrupted run without granting scoring or P0 authority."""
from pathlib import Path
import zipfile,csv,io
from .contract import raw,sha
from .export import FILES
from .report import preflight_records
from .roots import policies
from .diagnostics import diagnostic_files,safe_text
from experiments.boundary_planner.ledger import read,get

def export_failure(study,root,output,exc):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    infra=preflight_records(root);requests=list(infra['steps']);path=root/'planning/planning.jsonl'
    state=None
    if path.exists():
        _,state=read(path)
        for s in state['steps'].values():
            row=dict(record_kind='PROJECT',**s)
            for k in ('request','native','completion','validation','transaction','binding','evidence_selection'):
                if s.get(k):row[k]=get(root/'planning',s[k])
            requests.append(row)
    starts=sum(bool(r.get('reserved')) for r in requests if r['record_kind']=='PROJECT')
    status,resume_policy=policies(infra['state'],state)
    saved_execution=None;saved_reports={}
    if (root/'execution.jsonl').exists():
        _,saved_execution=read(root/'execution.jsonl')
        for k in ('initial_report','handoff'):
            if saved_execution.get(k):saved_reports[k]=get(root,saved_execution[k])
    sealed=bool(state and state['sealed'] and all(p['sealed'] for p in state['projects'].values()))
    audit=dict(status=status,reason=safe_text(type(exc).__name__+': '+str(exc)),project_starts=starts,
        infrastructure_preflight=infra['state'],optimizer=dict(starts=0,scans=0,commits=0,movements=0),
        optimizer_authorized=False,scoring_performed_by_failure_export=False,all_attempts_sealed=sealed,
        saved_execution=saved_execution,previously_saved_reports=saved_reports,
        saved_planning_projects=state['projects'] if state else None,
        durable_root=str(root.resolve()),resume_policy=resume_policy)
    if isinstance(audit['infrastructure_preflight'].get('reason'),str):
        audit['infrastructure_preflight']=dict(audit['infrastructure_preflight'],reason=safe_text(audit['infrastructure_preflight']['reason']))
    diagnostics=diagnostic_files(output);audit['diagnostics_files']=list(diagnostics)
    audit['scientific_root_claimed']=True
    rows=[dict(project=n,status=status,hard_valid=None,reason=audit['reason']) for n in study['project_order']]
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n');writer.writeheader();writer.writerows(rows)
    payload={'REPORT.md':('# V5 execution blocked\n\n'+audit['reason']+'\n\nProject starts: '+str(starts)+'. Infrastructure reservations: '+str(infra['state']['calls'])+'. R2 activity: zero.\n\n'+audit['resume_policy']+'\n').encode(),
        'PROJECTS.csv':stream.getvalue().encode(),'REQUESTS_RESPONSES.jsonl':b''.join(raw(r) for r in requests),
        'P0.jsonl':b''.join(raw(dict(project=n,status=status,exportable=False,optimizer_authorized=False)) for n in study['project_order']),
        'AUDIT.json':raw(audit)}
    payload.update(diagnostics)
    target=output/('v5_fix_result.zip')
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name,body in payload.items():z.writestr(name,body)
    return dict(status=status,reason=audit['reason'],project_starts=starts,review=dict(path=str(target),sha256=sha(target.read_bytes())))
