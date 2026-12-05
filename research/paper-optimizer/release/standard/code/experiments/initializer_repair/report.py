"""Detached post-seal initializer observations and compact full-evidence export."""
from pathlib import Path
from fractions import Fraction
from itertools import combinations
import zipfile,time,csv,io
from .contract import raw,decode,identity,sha,require
from .study import MODES,LIMITS,WIRE_PROFILE
from .usage import project as usage_project
from .handoff import rebind
from .downstream import observation_once
from experiments.boundary_planner.ledger import get,exact
from experiments.count_first.report import compact_archive,collect,delta
from steerdec.study_progress import notify

LIMITATIONS=[
    'Four exposed development projects, one newly shared A and one seed; no held-out generalization or service-count optimum claim.',
    'KEEP_FIXED versus BASE_V1 tests the repaired support-decision formulation; FLEX_FIXED versus KEEP_FIXED tests bounded edit permission. Neither is a pure per-field ablation.',
    'Across distinct S, Q and display-only Q/S are descriptive; no extra same-S FQN optimizer control or scalar best-S selection.',
    'Only AcmeAir has downstream trajectories. Initial metrics cannot establish endpoints on the other three projects.',
    'R2-UF6 changes the generation distribution. Historical frozen R2 remains a separate descriptive reference.',
    'Complete raw failures remain failures. Missing metrics remain unavailable, never zero; semantic quality and note completeness remain unmeasured.',
    'Last confirmed downstream endpoints and every charged malformed or ambiguous start are retained; unused allowance is not remaining work.']

def assess_initializers(study,prepared,planning,initializers,starts,root,progress):
    require(planning['sealed'] and all(p['sealed'] for p in planning['projects'].values()),'SCORING_AFTER_ALL_PROJECTS_SEALED')
    rows=[];physical={};tick=time.perf_counter()
    for name in study['project_order']:
        plan=study['projects'][name];project=planning['projects'][name]
        cat=get(Path(root)/'planning',project['catalog']) if project['catalog'] else None
        roles=list(MODES)+[r for r in starts[name] if r.startswith('FQN_S')]
        for role in roles:
            start=starts[name].get(role);initial=initializers[name].get(role);pipe=project['pipelines'].get(role)
            row=dict(project=name,role=role,phase='INITIAL_ONLY',status=pipe['status'] if pipe else start['status'],
                S_A=cat['service_count'] if cat else None,S_final=start['service_count'] if start else None,focus_k=6,
                action=((initial or {}).get('catalog_decision') or {}).get('action','KEEP' if initial else None),
                model_initializer=role in MODES,full_response_available=any(s.get('completion') for s in planning['steps'].values() if s['project']==name and s['mode']==role and s['stage']=='B') if role in MODES else None,
                A_correction_used=project['A_correction_used'],B_correction_used=pipe['correction_used'] if pipe else False,
                source_availability=plan['evidence'],evidence_identity=plan['evidence_identity'],
                observation=dict(status='UNAVAILABLE_INVALID_OR_UNDELIVERED'),assignment=initial['response']['assignment'] if initial else None)
            if start and start['status']=='VALID_START':
                key=identity(dict(project=name,S=start['service_count'],state=start['state'],view=prepared[name]['metric_view']['evaluation_view_id']))
                if key not in physical:
                    notify(progress,'reporting',phase=name+' / '+role+' / P0',task='Detached exact Q and four diagnostic observation')
                    d=rebind(prepared[name],start['service_count'],start['state']['assignments'])
                    physical[key]=observation_once(d,start['state'],root)
                row.update(observation=physical[key],observation_key=key,state=start['state'],reference_baseline_verified=start.get('registered_baseline_verified'))
            elif start:row['observation']=dict(status=start['status'],reason=start.get('reason'))
            obs=row['observation'];q=obs.get('Q')
            row.update(Q_exact=q,Q_decimal=float(Fraction(q)) if q is not None else None,
                Q_over_S_display_only=obs.get('Q_per_service'),metrics=obs.get('metrics'),accounting=obs.get('accounting'),services=obs.get('services'))
            rows.append(row)
    return dict(schema='four-project-initializer-comparison-v1',sealed_before_scoring=True,optimizer_candidate_scans=0,rows=rows,
        physical_state_view_observations=len(physical),seconds=time.perf_counter()-tick,limits=LIMITATIONS)

def summary(study,flow,root):
    state=get(root,flow['planning']);proot=Path(root)/'planning';steps=[];projects={}
    for n,p in state['projects'].items():
        projects[n]={**p,'catalog':get(proot,p['catalog']) if p['catalog'] else None,
            'pipelines':{m:{**b,'initializer':get(proot,b['initializer']) if b['initializer'] else None} for m,b in p['pipelines'].items()}}
    for st in state['steps'].values():
        row={k:st.get(k) for k in ('id','project','mode','stage','is_repair','status','reserved','physical_starts','reason','host_seconds','provider_seconds')}
        if st.get('completion'):
            c=get(proot,st['completion']);d=c['details'];row.update(completion=st['completion'],raw_response=c['text'],provider_status=c['status'],provider_details=d,
                usage=d.get('usage'),http_seconds=d.get('elapsed_generation_transport_seconds'))
        for f in ('request','validation','native'):
            if st.get(f):row[f]=get(proot,st[f])
        steps.append(row)
    r2=get(root,flow['r2_result']) if flow.get('r2_result') else dict(status='NOT_DISPATCHED',reason=flow.get('failure') or state['shared_integrity_failure'] or 'NO_VALID_ACMEAIR_BRANCH',rows=[],logical_arms={},actual=dict(starts=0,scans=0,movements=0,commits=0))
    costs=dict(planner_starts=sum(bool(s['reserved']) for s in steps),physical_planner_starts=sum(s['physical_starts'] or 0 for s in steps),
        correction_starts=sum(bool(s['reserved']) for s in steps if s['is_repair']),planner_projection=usage_project(steps),downstream=r2['actual'],
        common_A={},standalone_policy_costs={},planner_by_project={},registration=dict(charged=flow['registration_reserved'],seconds=flow.get('registration_seconds')),
        P0_construction_seconds=flow.get('start_construction_seconds'),r2_by_role={})
    costs['diagnostic_reservations']=len(list((Path(root)/'display-diagnostics').glob('*.reserved.json')))
    costs['diagnostic_scope']='One physical charge per exact state/view, shared across initial-only references, R2 P0s and confirmed endpoints'
    for n in study['project_order']:
        chosen=[s for s in steps if s['project']==n];aa=[s for s in chosen if s['stage']=='A']
        costs['planner_by_project'][n]=dict(starts=sum(bool(s['reserved']) for s in chosen),projection=usage_project(chosen))
        costs['common_A'][n]=dict(physically_charged_once=True,starts=sum(bool(s['reserved']) for s in aa),projection=usage_project(aa))
        costs['standalone_policy_costs'][n]={m:dict(attributed_shared_A_starts=sum(bool(s['reserved']) for s in aa),
            B_starts=sum(bool(s['reserved']) for s in chosen if s['mode']==m),
            standalone_total=sum(bool(s['reserved']) for s in chosen if s['stage']=='A' or s['mode']==m),
            projection=usage_project([s for s in chosen if s['stage']=='A' or s['mode']==m])) for m in MODES}
    for role,ref in r2.get('logical_arms',{}).items():
        row=next(r for r in r2['rows'] if r['id']==ref['physical']);costs['r2_by_role'][role]={**ref,**{k:row.get(k) for k in ('starts','scans','movements','input_tokens','output_tokens','usage_projection','timing_scopes')}}
    costs['combined_reserved_starts']=costs['planner_starts']+r2['actual']['starts']
    costs['unused_allowance']=dict(planner_starts=28-costs['planner_starts'],r2_starts=180-r2['actual']['starts'],scans=180-r2['actual']['scans'],movements=60-r2['actual']['movements'])
    costs['timing_policy']='HTTP is nested in provider and host. Native, setup, scoring, persistence and export retain their own scopes; do not add overlapping timers. Method-attributed A costs are not extra physical calls.'
    require(costs['planner_starts']<=28 and costs['combined_reserved_starts']<=208 and r2['actual']['scans']<=180 and r2['actual']['movements']<=60,'STUDY_CEILINGS')
    comparisons=[]
    for (a,ra),(b,rb) in combinations(r2.get('logical_arms',{}).items(),2):
        aa=next(r for r in r2['rows'] if r['id']==ra['physical']);bb=next(r for r in r2['rows'] if r['id']==rb['physical'])
        same=aa['service_count']==bb['service_count'];initial_delta=delta(aa['initial'],bb['initial']);final_delta=delta(aa['final'],bb['final'])
        if not same:
            initial_delta.pop('Q_difference',None);final_delta.pop('Q_difference',None)
        comparisons.append(dict(left=a,right=b,same_S=same,shared_physical=ra['physical']==rb['physical'],
            initial_difference=initial_delta,final_difference=final_delta,
            interpretation='Same-S descriptive initializer comparison' if aa['service_count']==bb['service_count'] else 'Cross-S descriptive values only; no count-quality ranking'))
    return dict(schema='initializer-repair-owner-report-v1',study_id=study['study_id'],status='CLOSED',focus_wire_profile=WIRE_PROFILE,
        shared_integrity_failure=state['shared_integrity_failure'],downstream_eligible=state['downstream_eligible'],projects=projects,steps=steps,
        initializer_comparison=get(root,flow['initial_report']),r2=r2,costs=costs,comparisons=comparisons,
        within_arm_changes=[dict(arm=r['id'],change=delta(r['initial'],r['final'])) for r in r2['rows']],
        historical_panel=dict(status='SEPARATE_HISTORICAL_ONLY',source='preparation/HISTORICAL_PANEL.json',promoted=False),
        limitations=LIMITATIONS,return_to='CURRENT ChatGPT conversation')

def export(study,flow,root,output,input_path,*,progress=None):
    require(flow['closed'],'CLOSED_EXPORT');tick=time.perf_counter();output=Path(output);output.mkdir(parents=True,exist_ok=True)
    record=summary(study,flow,root);exact(output/'REPORT.json',raw(record));payload=collect(root)
    payload.update({'REPORT.json':raw(record),'STUDY.json':raw(study)})
    lines=['# Four-project initializer comparison: actual owner evidence','',*LIMITATIONS,'',
        '| Project | Role | Status | S A | S final | Action | Initial exact Q |','| --- | --- | --- | --- | --- | --- | --- |']
    for r in record['initializer_comparison']['rows']:
        lines.append('| '+' | '.join(str(r.get(k,'unavailable')) for k in ('project','role','status','S_A','S_final','action','Q_exact'))+' |')
    for name in study['project_order']:
        lines+=['','## '+name+' initializer details','',
            '[Complete memberships, source availability, all costs and raw failures](projects/'+name+'.json).',
            'Physical planner starts: '+str(record['costs']['planner_by_project'][name]['starts'])+'. Common A starts: '+str(record['costs']['common_A'][name]['starts'])+'.','',
            '| Role | SM | ICP | IFN | NED | IFN numerator | NED out-of-band mass | Entity sizes |','| --- | --- | --- | --- | --- | --- | --- | --- |']
        for r in record['initializer_comparison']['rows']:
            if r['project']!=name:continue
            metrics=r['metrics'] or {};accounting=r['accounting'] or {}
            values=[r['role']]+[(metrics.get(m) or {}).get('value','unavailable') for m in ('SM','ICP','IFN','NED')]+[accounting.get('IFN_numerator','unavailable'),accounting.get('NED_out_of_band_entities','unavailable'),[s['entity_count'] for s in r['services']] if r['services'] else 'unavailable']
            lines.append('| '+' | '.join(map(str,values))+' |')
    lines+=['','## AcmeAir R2-UF6 start and last confirmed endpoint','','| Role | S | Status | P0 Q | Final Q | Starts | Scans | Moves |','| --- | --- | --- | --- | --- | --- | --- | --- |']
    for role,ref in record['r2'].get('logical_arms',{}).items():
        r=next(r for r in record['r2']['rows'] if r['id']==ref['physical'])
        lines.append('| '+' | '.join(str(v) for v in (role+(' (physical alias)' if ref['alias'] else ''),r['service_count'],r['status'],r['initial'].get('Q','unavailable'),r['final'].get('Q','unavailable'),r['starts'],r['scans'],r['movements']))+' |')
    lines+=['','REPORT.json includes all metrics and numerators, service/entity sizes, complete assignments, unavailable branches, raw replies, corrections, costs and round evidence.',
        'Full durable evidence: '+str(Path(root).resolve()),'Return this ACTUAL report_for_chatgpt.zip to the CURRENT ChatGPT conversation.']
    payload['REPORT.md']=('\n'.join(lines)+'\n').encode()
    columns=['project','role','status','full_response_available','S_A','S_final','focus_k','action','Q_exact','Q_decimal','Q_over_S_display_only','SM','ICP','IFN','NED','IFN_numerator','NED_out_of_band_entities','entity_sizes','A_correction_used','B_correction_used','common_A_starts','B_starts','standalone_AB_starts']
    stream=io.StringIO(newline='');csvout=csv.DictWriter(stream,fieldnames=columns);csvout.writeheader()
    for r in record['initializer_comparison']['rows']:
        values={k:r.get(k) for k in columns};metrics=r['metrics'] or {};accounting=r['accounting'] or {}
        values.update({m:(metrics.get(m) or {}).get('value') for m in ('SM','ICP','IFN','NED')})
        values.update({k:accounting.get(k) for k in ('IFN_numerator','NED_out_of_band_entities')})
        if r['role'] in MODES:
            attributed=record['costs']['standalone_policy_costs'][r['project']][r['role']]
            values.update(common_A_starts=attributed['attributed_shared_A_starts'],B_starts=attributed['B_starts'],standalone_AB_starts=attributed['standalone_total'])
        values['entity_sizes']=','.join(str(s['entity_count']) for s in r['services']) if r['services'] else None;csvout.writerow(values)
    payload['INITIALIZERS.csv']=stream.getvalue().encode()
    for n,p in study['projects'].items():
        body=(Path(root)/'bound-inputs'/(n+'.json')).read_bytes();require(sha(body)==p['prepared_sha256'],'EXPORT_INPUT_IDENTITY')
        payload['preparation/PROJECTS/'+n+'.prepared.json']=body
        payload['projects/'+n+'.json']=raw(dict(rows=[r for r in record['initializer_comparison']['rows'] if r['project']==n],planning=record['projects'][n],
            costs=dict(physical=record['costs']['planner_by_project'][n],standalone=record['costs']['standalone_policy_costs'][n]),steps=[s for s in record['steps'] if s['project']==n]))
    with zipfile.ZipFile(input_path) as z:
        for n in z.namelist():
            if n in ('READINESS.json','REPAIRS_READINESS.json','UF6_NATIVE_READINESS.json','PROTOCOL.json','REUSE_GUIDE.md','bundle.json','HISTORICAL_PANEL.json','DEFECT_DISPOSITIONS.json','SOURCE_PATCH.diff','REGISTERED_PROJECTS.json','PROJECT_PREPARATION.json','COMPACT_ENVELOPE_ATTEMPT_1.json','INITIAL_RAW_ENVELOPE.json') or n.startswith(('source/experiments/initializer_repair/','EVIDENCE_SCOPE_')):payload['preparation/'+n]=z.read(n)
    for p in output.rglob('*'):
        if p.is_file() and p.name!='REPORT.json' and p.suffix in ('.json','.jsonl','.log','.txt'):payload['setup/'+p.relative_to(output).as_posix()]=p.read_bytes()
    payload['EXPORT_LOCATIONS.json']=raw(dict(full_durable_root=str(Path(root).resolve()),full_setup_root=str(output.resolve()),input_pair=str(Path(input_path).resolve()),assembly_seconds=time.perf_counter()-tick,compression_seconds_not_in_assembly=True))
    review=compact_archive(payload,output/'report_for_chatgpt.zip')
    notify(progress,'report_saved',phase='EXPORT',task='Compact actual report saved',report_state='SAVED',artifact_path=review['path'],artifact_bytes=review['bytes'])
    return dict(status='CLOSED',valid_modes={n:p['valid_modes'] for n,p in record['projects'].items()},costs=record['costs'],review=review)
