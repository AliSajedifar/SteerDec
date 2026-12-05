"""Compact content-addressed export; no recomputation, scoring or selection."""
from pathlib import Path
import zipfile
from .contract import identity,raw,sha,decode,require
from .ledger import get,exact
from .diagnostics import distance,worksheet
from steerdec.study_progress import notify

def compact_bodies(value,bodies,*,top=False):
    """Deduplicate large nested JSON bodies; each object has one hash-named body."""
    if type(value) is dict:value={k:compact_bodies(v,bodies) for k,v in value.items()}
    elif type(value) is list:value=[compact_bodies(v,bodies) for v in value]
    if not top and type(value) in (dict,list,str) and len(raw(value))>=1024:
        body=raw(value);digest=sha(body);bodies[digest]=body;return {'$body':digest}
    return value

def saved_comparison(plan,history,validation):
    # Authenticated saved P0 only. Reject any missing or incompatible provenance.
    if history.get('prepared_sha256')!=plan['prepared_sha256']:return dict(status='UNAVAILABLE_HISTORY_BINDING')
    row=history.get('rows',{}).get(str(validation['used_count']))
    if not row:return dict(status='UNAVAILABLE_SAVED_P0')
    old=row['data'];state=old.get('state',{});assignments=state.get('assignments',[])
    owners={a['entity_id']:a['service_id'] for a in assignments}
    if state.get('preparation_id')!=plan['preparation_id'] or set(owners)!=set(plan['configuration']['entity_ids']) or len(owners)!=len(assignments):return dict(status='UNAVAILABLE_HISTORY_UNIVERSE')
    # Exact outcome-blind contiguous FQN recipe, no scoring to certify it.
    ordered=sorted(plan['aliases']);s=validation['used_count'];q,r=divmod(len(ordered),s);expected={};start=0
    for i in range(s):
        for a in ordered[start:start+q+(i<r)]:
            for e in plan['aliases'][a]['entities']:expected[e]='service_'+str(i+1)
        start+=q+(i<r)
    if owners!=expected:return dict(status='UNAVAILABLE_HISTORY_NOT_FQN_P0')
    return dict(status='SAVED_P0_ONLY',Q=old['Q'],Q_per_service=old['Q_per_service'],metrics=old['metrics'],
        accounting=old['accounting'],saved_sha256=row['saved_sha256'],provenance='exposed development P0, not an independent benchmark or endpoint',
        distance=distance(validation['canonical_assignment'],{a:owners[c['entities'][0]] for a,c in plan['aliases'].items()}))

def export(plan,state,root,output,input_path,*,history,progress=None):
    require(state['closed'] and state['sealed'],'REPORT_REQUIRES_SEALED_CLOSURE')
    rows=[];valid={};counts=dict(reserved_planner_starts=0,observed_physical_starts=0,diagnostic_evaluations_charged=0,
        r2_starts=0,candidate_scans=0,optimizer_commits=0,movements=0,quality_retries=0)
    for job in state['jobs']:
        row={k:job[k] for k in ('id','condition','display','primary','status','reserved','transport_starts','diagnostic_reserved')}
        counts['reserved_planner_starts']+=job['reserved'];counts['observed_physical_starts']+=job['transport_starts'];counts['diagnostic_evaluations_charged']+=job['diagnostic_reserved']
        if job.get('reply'):
            response=get(root,job['reply']);details=response.get('details',{})
            row['cost']=dict(usage=details.get('usage'),transport_seconds=details.get('elapsed_generation_transport_seconds'),
                wall_seconds=job.get('generation_host_seconds'),provider_status=response['status'])
        if job.get('reason'):row['reason']=job['reason']
        validation=get(root,job['validation']) if job.get('validation') else dict(status=job['status'])
        row['semantic_worksheet']=worksheet(validation)
        if job['status']=='VALID':
            valid[job['id']]=validation;row['used_count']=validation['used_count'];row['partition_identity']=validation['partition_identity']
            row['diagnostics']=get(root,job['diagnostic']);row['saved_P0_comparison']=saved_comparison(plan,history,validation)
            handoff=dict(schema='steerdec-initializer-candidate-v1',authority='READ_ONLY_INITIALIZER_CANDIDATE_NO_RUN_AUTHORITY',
                commit_authority=False,r2_run_authority=False,service_count=validation['used_count'],focus_k=6,
                job=job['id'],primary=job['primary'],
                source_identity=plan['source_identity'],evidence_identity=plan['evidence_identity'],purpose_identity=plan['purpose_identity'],
                model_profile=plan['model_profile'],presentation=job['display'],validation=validation)
            exact(Path(root)/'handoffs'/job['id']/'INITIALIZER_CANDIDATE.json',raw(handoff))
        rows.append(row)
    comparisons={}
    pairs=[('PRIMARY_FIXED_S6','PERMUTED_FIXED_S6'),('PRIMARY_FREE_S3_9','PERMUTED_FREE_S3_9'),('PRIMARY_FIXED_S6','PRIMARY_FREE_S3_9')]
    for a,b in pairs:comparisons[a+'__'+b]=distance(valid[a]['canonical_assignment'],valid[b]['canonical_assignment']) if a in valid and b in valid else dict(status='UNAVAILABLE_INVALID_OR_NONPROPOSAL')
    duplicates=[dict(a=a,b=b,partition_identity=valid[a]['partition_identity']) for i,a in enumerate(valid) for b in list(valid)[i+1:] if valid[a]['partition_identity']==valid[b]['partition_identity']]
    event_counts={}
    for ref in state['events']:
        event=get(root,ref)['event'];event_counts[event]=event_counts.get(event,0)+1
    counts['metadata_http_starts']=event_counts.get('metadata_start',0)
    counts['native_formats_checked']=sum(bool(r.get('receipt')) for r in state['jobs'])
    report=dict(status='CLOSED',study_id=plan['study_id'],jobs=rows,counts=counts,comparisons=comparisons,duplicates=duplicates,
        primary_policy='First primary fixed-six and primary free outputs retained regardless of sensitivity quality. Six and duplicate partitions are valid free results.',
        semantics='Mechanical validation only; human semantic worksheet pending. No endpoint efficacy, promotion or downstream authority.',
        return_to='CURRENT ChatGPT conversation',evidence_mode=plan['evidence']['mode'],evidence_identity=plan['evidence_identity'],
        event_counts=event_counts,setup_cost_scope='separate owner-setup records; empty readiness loads excluded from scientific planner calls')
    exact(Path(output)/'REPORT.json',raw(report))
    lines=['# Minimal partition planner: sealed owner outcomes','',report['primary_policy'],'',report['semantics'],'',
        '| Job | Role | Status | Used groups | Initial Q | Initial SM | Initial ICP | Initial IFN | Initial NED |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in rows:
        d=r.get('diagnostics',{});m=d.get('metrics',{})
        lines.append('| '+' | '.join(str(x) for x in [r['id'],'primary' if r['primary'] else 'sensitivity',r['status'],r.get('used_count','unavailable'),d.get('Q','unavailable'),*[m.get(k,{}).get('value','unavailable') for k in ('SM','ICP','IFN','NED')]])+' |')
    lines+=['','Counts: '+str(counts),'','Diagnostic work is charged after sealing. Missing/invalid outcomes are not scored; semantic worksheets remain pending human assessment.',
        '','Full immutable evidence remains in boundary-planner-ledger in Drive. Return the actual report_for_chatgpt.zip to the CURRENT ChatGPT conversation.']
    exact(Path(output)/'REPORT.md',('\n'.join(lines)+'\n').encode())
    bodies={};payload={}
    def add(name,value):payload[name]=raw(compact_bodies(value,bodies,top=True))
    add('REPORT.json',report);add('PLAN.json',plan);add('LEDGER_STATE.json',state);payload['REPORT.md']=(Path(output)/'REPORT.md').read_bytes()
    for p in sorted(Path(root).rglob('*')):
        if not p.is_file() or p.suffix=='.lock':continue
        name='durable/'+p.relative_to(root).as_posix()
        if p.parent.name=='objects':add(name+'.json',decode(p.read_bytes()))
        elif p.suffix=='.json':add(name,decode(p.read_bytes()))
        elif p.suffix=='.jsonl':add(name+'.json',dict(checkpoints=[decode(line) for line in p.read_bytes().splitlines()]))
        else:payload[name]=p.read_bytes()
    with zipfile.ZipFile(input_path) as z:
        for n in z.namelist():
            # Carry actual new code + pure evaluator/provider implementation, full
            # source evidence and preparation facts. Never nested archives/binaries.
            if n.startswith('source/') and n.endswith('.py') or n in ('EVIDENCE_SCOPE.json','READINESS.json','PROTOCOL.json','REUSE_GUIDE.md','AUTHORIZATION.json'):
                payload['preparation/'+n]=z.read(n)
    for p in sorted(Path(output).rglob('*')):
        if p.is_file() and p.name!='REPORT.json' and p.suffix in ('.json','.jsonl','.log','.txt'):
            payload['owner-setup/'+p.relative_to(output).as_posix()]=p.read_bytes()
    payload.update({'bodies/'+h+'.json':b for h,b in bodies.items()})
    payload['BODY_FORMAT.txt']=b'JSON {"$body":"sha256"} references bodies/<sha256>.json recursively. Hash verifies original body bytes. No response was repaired. Durable originals remain in Drive.\n'
    payload['MANIFEST.json']=raw(dict(files={n:dict(bytes=len(b),sha256=sha(b)) for n,b in payload.items()}))
    target=Path(output)/'report_for_chatgpt.zip'
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for n,b in payload.items():z.writestr(n,b)
    notify(progress,'report_saved',phase='CLOSED',task='Compact actual owner report saved',report_state='SAVED',artifact_path=str(target),artifact_bytes=target.stat().st_size)
    return dict(status='CLOSED',counts=counts,review=dict(path=str(target),bytes=target.stat().st_size),return_to='CURRENT ChatGPT conversation')
