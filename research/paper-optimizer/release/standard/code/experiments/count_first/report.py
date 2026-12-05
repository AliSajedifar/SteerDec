"""Compact factual export; full durable evidence stays at its indexed Drive path."""
from pathlib import Path
from fractions import Fraction
import zipfile,time
from .contract import *
from experiments.boundary_planner.ledger import get,exact
from experiments.boundary_planner.report import compact_bodies
from steerdec.study_progress import notify

def pair_distance(a,b):
    kk=list(a);total=len(kk)*(len(kk)-1)//2
    changed=sum((a[x]==a[y])!=(b[x]==b[y]) for i,x in enumerate(kk) for y in kk[i+1:])
    return dict(disagreeing_pairs=changed,total_pairs=total,fraction=changed/total if total else 0,hard_gate=False)

def delta(x,y):
    if x.get('status')!='AVAILABLE' or y.get('status')!='AVAILABLE':return dict(status='UNAVAILABLE')
    return dict(Q_difference=str(Fraction(y['Q'])-Fraction(x['Q'])),metrics={m:None if x['metrics'][m]['value'] is None or y['metrics'][m]['value'] is None else y['metrics'][m]['value']-x['metrics'][m]['value'] for m in ('SM','ICP','IFN','NED')})

def summary(plan,flow,root):
    state=get(root,flow['planning']);proot=Path(root)/'planning';steps=[];pipelines={}
    for name,p in state['pipelines'].items():
        pipelines[name]={**p,'catalog':get(proot,p['catalog']) if p['catalog'] else None,'initializer':get(proot,p['initializer']) if p['initializer'] else None}
    for s in sorted(state['steps'].values(),key=lambda s:(s['pipeline']!='PRIMARY',s['stage'],s['is_repair'])):
        row={k:s.get(k) for k in ('id','pipeline','stage','audit','is_repair','status','reserved','physical_starts','reason','host_seconds')}
        if s.get('completion'):
            c=get(proot,s['completion']);d=c['details'];row.update(raw_response=c['text'],provider_status=c['status'],provider_details=d,usage=d.get('usage'),http_seconds=d.get('elapsed_generation_transport_seconds'))
        for field in ('request','validation','native'):
            if s.get(field):row[field]=get(proot,s[field])
        steps.append(row)
    primary=pipelines['PRIMARY'];audit=pipelines['PRESENTATION'];initial=primary['initializer'];ac=audit['catalog'];pc=primary['catalog']
    sensitivity=dict(primary_count=pc['service_count'] if pc else None,audit_count=ac['service_count'] if ac else None,audit_status=audit['status'],
        count_equal=pc['service_count']==ac['service_count'] if pc and ac else None,catalog_identical=pc['catalog_identity']==ac['catalog_identity'] if pc and ac else None,
        pair_comembership=pair_distance(initial['canonical_assignment'],audit['initializer']['canonical_assignment']) if initial and audit['initializer'] else None,
        raw_first=[s['id'] for s in steps if not s['is_repair']],corrections=[s['id'] for s in steps if s['is_repair']],replacement_authority=False)
    r2=get(root,flow['r2_result']) if flow.get('r2_result') else dict(status='NOT_DISPATCHED',reason=flow.get('failure') or state['shared_integrity_failure'] or state['primary_status'],rows=[],logical_arms={},actual=dict(starts=0,scans=0,movements=0,commits=0))
    costs=dict(primary_initializer_starts=sum(bool(s['reserved']) for s in steps if not s['audit']),presentation_starts=sum(bool(s['reserved']) for s in steps if s['audit']),
        physical_planner_starts=sum(s['physical_starts'] or 0 for s in steps),correction_starts=sum(bool(s['reserved']) for s in steps if s['is_repair']),
        downstream=r2['actual'],diagnostic_reservations=r2.get('diagnostic_reservations',0),
        registration=dict(charged=bool(flow['registration_reserved']),seconds=flow.get('registration_seconds'),scope='sealed-start construction/validation and P0 Q, not scan or inference; nested checks included'))
    costs['combined_reserved_starts']=costs['primary_initializer_starts']+costs['presentation_starts']+r2['actual']['starts']
    costs['planner_by_pipeline']={}
    for name in pipelines:
        selected=[s for s in steps if s['pipeline']==name and s['reserved']]
        costs['planner_by_pipeline'][name]=dict(starts=len(selected),tokens={k:sum(s['usage'][k] for s in selected) if all(isinstance(s.get('usage'),dict) and s['usage'].get(k) is not None for s in selected) else None for k in ('prompt_eval_count','eval_count')},
            host_seconds=sum(s['host_seconds'] for s in selected) if all(s.get('host_seconds') is not None for s in selected) else None)
    require(costs['combined_reserved_starts']<=96 and r2['actual']['scans']<=90 and r2['actual']['movements']<=30,'COMBINED_CEILINGS')
    costs['r2_by_role']={}
    for role,ref in r2.get('logical_arms',{}).items():
        row=next(r for r in r2['rows'] if r['id']==ref['physical']);costs['r2_by_role'][role]={**ref,**{k:row.get(k) for k in ('starts','scans','movements','input_tokens','output_tokens','timing_scopes')}}
    costs['timing_policy']='Planner host_seconds includes HTTP; native preflight separate. Do not add nested provider/grammar times twice. R2 stage timing scopes separate; setup/export separate.'
    contrasts=[]
    if r2.get('logical_arms'):
        a,b=[next(r for r in r2['rows'] if r['id']==r2['logical_arms'][role]['physical']) for role in ('JOINT','SAME_S_FQN')]
        contrasts=[dict(left='JOINT',right='SAME_S_FQN',shared_physical=a['id']==b['id'],initial_control_minus_joint=delta(a['initial'],b['initial']),final_control_minus_joint=delta(a['final'],b['final']))]
    return dict(schema='catalog-map-owner-report-v1',procedure_revision=plan['revision'],study_id=plan['study_id'],status='CLOSED',primary_status=state['primary_status'],
        shared_integrity_failure=state['shared_integrity_failure'],downstream_eligible=state['downstream_eligible'],pipelines=pipelines,steps=steps,initializer=initial,sensitivity=sensitivity,r2=r2,costs=costs,contrasts=contrasts,
        within_arm_changes=[dict(arm=r['id'],change=delta(r['initial'],r['final'])) for r in r2['rows']],
        source_scope=plan['evidence'],evidence_identity=plan['evidence_identity'],semantic_support='UNASSESSED, not a dispatch gate',
        limitations=['Exposed AcmeAir, one seed; no optimal count or new-project accuracy claim.',
        'Same-S comparison concerns initializer choice; no fresh different-S control or isolated count-freedom effect.',
        'Catalog responsibilities are hypotheses. Valid JSON and assignment do not establish their truth.',
        'Audit disagreement, periodic patterns and mixed diagnostics do not veto a lawful primary.',
        'Endpoints are last confirmed. Q improvement does not imply all-metric improvement. Scripted checks are not model efficacy.'],
        return_to='CURRENT ChatGPT conversation')

def compact_archive(payload,target):
    bodies={};encoded={}
    for name,body in payload.items():
        if name.endswith('.json'):
            try:body=raw(compact_bodies(decode(body),bodies,top=True))
            except (ValueError,UnicodeError):pass
        encoded[name]=body
    encoded.update({'bodies/'+h+'.json':body for h,body in bodies.items()})
    encoded['BODY_FORMAT.txt']=b'Expand {"$body":"hash"} recursively from bodies/hash.json. Verify every body SHA256. Journal records reconstruct with canonical JSON sorted keys, UTF8, separators comma/colon, plus LF; append uncommitted_tail_hex. Full omitted artifacts stay at indexed absolute paths.\n'
    encoded['MANIFEST.json']=raw(dict(files={n:dict(bytes=len(b),sha256=sha(b)) for n,b in encoded.items()}))
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for n,b in encoded.items():z.writestr(n,b)
    with zipfile.ZipFile(target) as z:require(z.testzip() is None,'REPORT_CRC')
    return dict(path=str(target),bytes=Path(target).stat().st_size,sha256=sha(Path(target).read_bytes()))

def collect(root):
    root=Path(root);payload={};inventory=[];terminal=set()
    for journal in root.rglob('campaign.jsonl'):
        complete=[x for x in journal.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')]
        if complete:
            last=decode(complete[-1])['payload']
            for ref in last.get('projects',{}).values():
                if type(ref) is dict and 'member' in ref:terminal.add((journal.parent/ref['member']).resolve())
    for p in sorted(root.rglob('*')):
        if not p.is_file():continue
        relative=p.relative_to(root).as_posix();reason=None
        if p.suffix=='.lock':
            inventory.append(dict(path=relative,full_path=str(p.resolve()),bytes=p.stat().st_size,sha256=None,included=False,omission='active lock, not read'));continue
        if 'checkpoints/' in relative and p.resolve() not in terminal:reason='superseded checkpoint; journal references preserved; terminal dependencies included'
        elif p.suffix in ('.gbnf','.zip','.gguf','.dll','.exe'):reason='reconstructible grammar or binary/archive; exact full evidence indexed'
        b=p.read_bytes();inventory.append(dict(path=relative,full_path=str(p.resolve()),bytes=len(b),sha256=sha(b),included=not reason,omission=reason))
        if reason:continue
        if p.suffix=='.jsonl':
            lines=b.splitlines(keepends=True);complete=[x for x in lines if x.endswith(b'\n')]
            payload['durable/'+relative+'.json']=raw(dict(original_sha256=sha(b),records=[decode(line) for line in complete],uncommitted_tail_hex=b''.join(lines[len(complete):]).hex()))
        elif p.parent.name=='objects':payload['durable/'+relative+'.json']=b
        else:payload['durable/'+relative]=b
    payload['DURABLE_INVENTORY.json']=raw(inventory);return payload

def export(plan,flow,root,output,input_path,*,progress=None):
    require(flow['closed'],'CLOSED_EXPORT');tick=time.perf_counter();output=Path(output);output.mkdir(parents=True,exist_ok=True)
    record=summary(plan,flow,root);exact(output/'REPORT.json',raw(record));payload=collect(root)
    payload['REPORT.json']=raw(record);payload['PLAN.json']=raw(plan)
    lines=['# Catalog -> Map: actual owner outcomes','',record['primary_status'],'','Costs: '+str(record['costs']),'',
        '| Physical R2 arm | S | Status | P0 Q | Last Q | Starts | Scans | Moves |','| --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in record['r2']['rows']:lines.append('| '+' | '.join(str(x) for x in (r['id'],r['service_count'],r['status'],r['initial'].get('Q','unavailable'),r['final'].get('Q','unavailable'),r['starts'],r['scans'],r['movements']))+' |')
    lines+=['','Exact mappings, raw-first/corrected outputs, Q/S, four metrics, coverage, memberships and stop reasons are in REPORT.json.',
        'Full durable evidence: '+str(Path(root).resolve()),*['\n'+x for x in record['limitations']],
        '\nReturn ACTUAL report_for_chatgpt.zip to the CURRENT ChatGPT conversation.']
    payload['REPORT.md']=('\n'.join(lines)+'\n').encode()
    if record['initializer']:payload['INITIALIZER_CANDIDATE.json']=raw(dict(authority='bound new two-role study only; no baseline promotion',initializer=record['initializer'],catalog=record['pipelines']['PRIMARY']['catalog'],evidence_identity=plan['evidence_identity'],model_profile=plan['model_profile']))
    bound=(Path(root)/'BOUND_PREPARED.json').read_bytes();require(sha(bound)==plan['prepared_sha256'],'EXPORT_PREPARED_IDENTITY')
    payload['preparation/AcmeAir.prepared.json']=bound
    payload['PREPARED_IDENTITY.json']=raw(dict(original_bytes=len(bound),sha256=sha(bound),content_identity=identity(decode(bound)),note='Content-addressed JSON restores exact numerical values; original byte hash/path indexed in durable evidence.'))
    with zipfile.ZipFile(input_path) as z:
        for n in z.namelist():
            if n in ('READINESS.json','EVIDENCE_SCOPE.json','SELECTED_FACTS_SIDECAR.json','PROTOCOL.json','REUSE_GUIDE.md','bundle.json') or n.startswith('source/experiments/count_first/') and n.endswith('.py'):payload['preparation/'+n]=z.read(n)
    for p in output.rglob('*'):
        if p.is_file() and p.name!='REPORT.json' and p.suffix in ('.json','.jsonl','.log','.txt'):payload['setup/'+p.relative_to(output).as_posix()]=p.read_bytes()
    payload['EXPORT_LOCATIONS.json']=raw(dict(full_durable_root=str(Path(root).resolve()),full_setup_root=str(output.resolve()),input_pair=str(Path(input_path).resolve()),assembly_seconds=time.perf_counter()-tick,compression_seconds_not_in_assembly=True))
    review=compact_archive(payload,output/'report_for_chatgpt.zip')
    notify(progress,'report_saved',phase='EXPORT',task='Compact report saved; return to CURRENT ChatGPT conversation',report_state='SAVED',artifact_path=review['path'],artifact_bytes=review['bytes'])
    return dict(status='CLOSED',primary_status=record['primary_status'],costs=record['costs'],review=review)

