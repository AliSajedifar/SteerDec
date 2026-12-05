"""Accepted-only post-seal diagnostics, exact role aliases, and compact evidence."""
from pathlib import Path
from fractions import Fraction
import zipfile,time,csv,io
from .contract import raw,decode,identity,sha,require
from .study import LIMITS
from .handoff import rebound_once
from experiments.initializer_repair.usage import project as usage_project
from experiments.boundary_planner.ledger import get,exact
from experiments.count_first.report import compact_archive,collect,delta
from steerdec.study_progress import notify

LIMITATIONS=[
    'This is one developmental whole-successor pilot on four exposed projects and seed 2718; no causal patch-versus-regeneration or new-project generalization claim.',
    'Hard-valid ownership is distinct from architectural quality and explanation status. NOT_REQUESTED is not verified semantics.',
    'Only accepted final model P0s and standard initial FQN references are observed, after all four attempts seal. Invalid drafts are never scored.',
    'Raw Q and IFN denominators depend on S. Only same-S comparisons are computed; no best-count or metric-based repair selection.',
    'No optimizer authority, starts, scans, commits, movements or new endpoints exist in this study. Future P0 export requires a separate authorization.',
    'Historical rejected responses/statuses and charges remain unchanged. Unused allowance does not buy another retry.']

def observation_once(prepared,state,root):
    from experiments.service_count.report import observation
    key=identity(dict(state=state,view=prepared['metric_view']['evaluation_view_id'],observer='count-first-initial-final-v1'))
    directory=Path(root)/'display-diagnostics';directory.mkdir(parents=True,exist_ok=True)
    target=directory/(key+'.json');reservation=directory/(key+'.reserved.json')
    if target.exists():return decode(target.read_bytes())
    if reservation.exists():value=dict(status='UNAVAILABLE_INTERRUPTED_CHARGED',evaluation_charge=1)
    else:
        require(len(list(directory.glob('*.reserved.json')))<12,'POSTSEAL_OBSERVATION_CAP')
        exact(reservation,raw(dict(state_id=state['state_id'],view_id=prepared['metric_view']['evaluation_view_id'],charge=1)))
        tick=time.perf_counter()
        try:value=observation(prepared,state);value.update(status='AVAILABLE',evaluation_charge=1)
        except Exception as exc:value=dict(status='UNAVAILABLE_EVALUATOR_FAILURE',reason=str(exc),evaluation_charge=1)
        value['seconds']=time.perf_counter()-tick
    exact(target,raw(value));return value

def assess_initializers(study,prepared,planning,initializers,catalogs,starts,root,progress):
    require(planning['sealed'] and all(p['sealed'] for p in planning['projects'].values()),'SCORING_AFTER_ALL_PROJECTS_SEALED')
    rows=[];physical={};tick=time.perf_counter()
    for name in study['project_order']:
        p=planning['projects'][name];cat=catalogs[name];initial=initializers[name]
        roles=['MODEL']+[r for r in starts[name]['role_order'] if r!='MODEL']
        for role in roles:
            start=starts[name]['roles'].get(role)
            row=dict(project=name,role=role,phase='INITIAL_ONLY',status=p['status'] if role=='MODEL' else start['status'],
                S_A=cat['service_count'] if cat else None,S_final=start['service_count'] if start else None,
                first_status=p.get('first_status') if role=='MODEL' else None,correction_route=p['correction_route'] if role=='MODEL' else None,
                explanation_status=(initial or {}).get('explanation_status','NOT_REQUESTED') if role=='MODEL' else 'NOT_REQUESTED',
                model_initializer=role=='MODEL',observation=dict(status='UNAVAILABLE_INVALID_OR_UNDELIVERED'),
                assignment=initial['response']['assignment'] if role=='MODEL' and initial else None,
                source_availability=study['projects'][name]['evidence'],evidence_identity=study['projects'][name]['evidence_identity'])
            if start and start['status']=='VALID_START':
                try:rebound=rebound_once(prepared[name],start['service_count'],start['state'],root)
                except ValueError as exc:
                    row.update(observation=dict(status='UNAVAILABLE_REBOUND',reason=str(exc)),Q_exact=None,Q_decimal=None,metrics=None,accounting=None,services=None);rows.append(row);continue
                d=rebound['prepared'];key=identity(dict(state=start['state'],view=d['metric_view']['evaluation_view_id'],input=d['snapshot']['input']))
                alias=key in physical
                if not alias:
                    notify(progress,'reporting',phase=name+' / '+role+' / P0',task='Accepted initial state and four detached diagnostics')
                    physical[key]=dict(role=role,project=name,observation=observation_once(d,start['state'],root))
                row.update(observation=physical[key]['observation'],observation_key=key,physical_role=physical[key]['role'],
                    observation_alias=alias,state=start['state'],reference_baseline_verified=start.get('registered_baseline_verified'),
                    rebound_construction_seconds=rebound['seconds'],rebound_scope=rebound['scope'])
            elif start:row['observation']=dict(status=start['status'],reason=start.get('reason'))
            obs=row['observation'];q=obs.get('Q');row.update(Q_exact=q,Q_decimal=float(Fraction(q)) if q is not None else None,
                metrics=obs.get('metrics'),accounting=obs.get('accounting'),services=obs.get('services'))
            rows.append(row)
    require(len(physical)<=12,'DISTINCT_STATE_VIEW_CAP')
    comparisons=[]
    for name in study['project_order']:
        model=next(r for r in rows if r['project']==name and r['role']=='MODEL')
        ref=next((r for r in rows if r['project']==name and r['role']=='FQN_A_S'),None)
        if ref and model['observation']['status']==ref['observation']['status']=='AVAILABLE':
            require(model['S_final']==ref['S_final'],'SAME_S_DIAGNOSTIC_ONLY')
            comparisons.append(dict(project=name,left='FQN_A_S',right='MODEL',service_count=model['S_final'],difference=delta(ref['observation'],model['observation']),interpretation='Same-S initial descriptive comparison; no causal control'))
    return dict(schema='single-map-patch-initial-observations-v1',sealed_before_scoring=True,rows=rows,
        physical_state_view_observations=len(physical),same_S_comparisons=comparisons,seconds=time.perf_counter()-tick,
        optimizer_candidate_scans=0,limits=LIMITATIONS)

def summary(study,flow,root):
    state=get(root,flow['planning']);proot=Path(root)/'planning';steps=[];projects={}
    for name in study['project_order']:
        p=state['projects'][name];projects[name]={**p}
        for k in ('catalog','initializer','first_validation','final_validation'):
            projects[name][k]=get(proot,p[k]) if p.get(k) else None
    for st in state['steps'].values():
        row={k:st.get(k) for k in ('id','project','stage','is_repair','status','reserved','physical_starts','reason','host_seconds','provider_seconds','validation_seconds','application_seconds')}
        if st.get('completion'):
            c=get(proot,st['completion']);d=c['details'];row.update(completion=st['completion'],raw_response=c['text'],provider_status=c['status'],provider_details=d,
                usage=d.get('usage'),http_seconds=d.get('elapsed_generation_transport_seconds'))
        for k in ('request','validation','native','transaction','application','binding'):
            if st.get(k):row[k]=get(proot,st[k])
        steps.append(row)
    costs=dict(planner_starts=sum(bool(s['reserved']) for s in steps),physical_planner_starts=sum(s['physical_starts'] or 0 for s in steps),
        correction_starts=sum(bool(s['reserved']) for s in steps if s['is_repair']),projection=usage_project(steps),by_project={},
        optimizer=dict(starts=0,scans=0,commits=0,movements=0),P0_construction_seconds=flow.get('start_construction_seconds'))
    for name in study['project_order']:
        ss=[s for s in steps if s['project']==name]
        costs['by_project'][name]=dict(starts=sum(bool(s['reserved']) for s in ss),projection=usage_project(ss),
            stages={role:usage_project([s for s in ss if ('REPAIR' if s['is_repair'] else s['stage'])==role]) for role in ('A','B','REPAIR')})
    costs.update(diagnostic_reservations=len(list((Path(root)/'display-diagnostics').glob('*.reserved.json'))),unused_starts=12-costs['planner_starts'],
        timing_policy='HTTP is nested in provider and host. Native/setup/scoring/persistence/export have separate scopes; overlapping scopes are not additive. Unknown usage remains unknown.')
    costs['rebound_constructions']=len(list((Path(root)/'rebound-inputs').glob('*.reserved.json')))
    costs['rebound_construction_seconds']=sum(decode(p.read_bytes())['seconds'] for p in (Path(root)/'rebound-inputs').glob('*.json') if not p.name.endswith('.reserved.json'))
    require(costs['planner_starts']<=12 and costs['diagnostic_reservations']<=12,'STUDY_CEILINGS')
    comparison=get(root,flow['initial_report']);outcomes=[]
    for name in study['project_order']:
        p=projects[name];stored=state['projects'][name];final=p['final_validation']
        observed=next(r for r in comparison['rows'] if r['project']==name and r['role']=='MODEL')
        for phase,field in (('FIRST_PASS','first_validation'),('FINAL','final_validation')):
            value=p[field] or {};valid=value.get('status')=='VALID_INITIALIZER'
            same_final=valid and final and value.get('state')==final.get('state')
            # These rows only project existing records. A valid first pass is
            # the unchanged final P0; an invalid first pass receives no score.
            use_observation=bool(same_final and observed['Q_exact'] is not None)
            sid=name+('/CORRECTION' if phase=='FINAL' and p['correction_route'] in ('DELTA','FULL') else '/B')
            outcomes.append(dict(project=name,phase=phase,status=value.get('status',p.get('first_status') if phase=='FIRST_PASS' else p['status']),
                hard_valid=valid,service_count=p['catalog']['service_count'] if p['catalog'] else None,
                correction_route=p['correction_route'] if phase=='FINAL' else None,A_correction_used=p['A_correction_used'],
                explanation_status=value.get('explanation_status','NOT_REQUESTED'),semantic_support=value.get('semantic_support','UNASSESSED'),
                validation_ref=stored.get(field),response_ref=state['steps'].get(sid,{}).get('completion'),
                changed_components=value.get('initializer_changed_components',0) if phase=='FINAL' else 0,
                changed_entities=value.get('initializer_changed_entities',0) if phase=='FINAL' else 0,
                observation_role='MODEL' if use_observation else None,observation_reused=use_observation,
                Q_exact=observed['Q_exact'] if use_observation else None,Q_decimal=observed['Q_decimal'] if use_observation else None,
                metrics=observed['metrics'] if use_observation else None,accounting=observed['accounting'] if use_observation else None,
                score_scope='Existing accepted final P0 observation only; no first-pass evaluation or extra observation'))
    return dict(schema='single-map-patch-owner-report-v1',study_id=study['study_id'],status='CLOSED',optimizer_authorized=False,
        shared_integrity_failure=state['shared_integrity_failure'],projects=projects,steps=steps,costs=costs,
        initializer_comparison=comparison,delivery_outcomes=outcomes,future_P0_handoff=get(root,flow['handoff']),
        historical_panel=dict(status='SEPARATE_HISTORICAL_ONLY',source='preparation/HISTORICAL_PANEL.json',promoted=False),
        limitations=LIMITATIONS,return_to='CURRENT ChatGPT conversation')

def export(study,flow,root,output,input_path,*,progress=None):
    require(flow['closed'] and flow['optimizer_authorized'] is False,'CLOSED_PLANNER_EXPORT')
    tick=time.perf_counter();output=Path(output);output.mkdir(parents=True,exist_ok=True);record=summary(study,flow,root)
    exact(output/'REPORT.json',raw(record));payload=collect(root);payload.update({'REPORT.json':raw(record),'STUDY.json':raw(study),'FUTURE_P0_HANDOFF.json':raw(record['future_P0_handoff'])})
    lines=['# Single-map patch: actual planner-only evidence','',*LIMITATIONS,'',
        '## First-pass and final delivery outcomes','',
        '| Project | Phase | Hard status | Correction | S | Existing final Q |','| --- | --- | --- | --- | --- | --- |']
    for r in record['delivery_outcomes']:
        lines.append('| '+' | '.join('' if r.get(k) is None else str(r[k]) for k in ('project','phase','status','correction_route','service_count','Q_exact'))+' |')
    lines+=['','These outcome rows reuse saved validations and the existing accepted-final observation. Blank scores on invalid drafts are intentional.','',
        '## Initial diagnostics and references','',
        '| Project | Role | First status | Final status | S A | S final | Repair | Q |','| --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in record['initializer_comparison']['rows']:
        lines.append('| '+' | '.join(str(r.get(k,'unavailable')) for k in ('project','role','first_status','status','S_A','S_final','correction_route','Q_exact'))+' |')
    for name in study['project_order']:
        p=record['projects'][name];v=p['final_validation'] or {};receipt=v.get('patch_receipt')
        lines+=['','## '+name,'','[Full mappings, loads, patch linkage, statuses and costs](projects/'+name+'.json).',
            'Planner starts: '+str(record['costs']['by_project'][name]['starts'])+'. Explanation: '+str(v.get('explanation_status','NOT_REQUESTED'))+'.',
            'Correction route: '+str(p['correction_route'])+'. Patch receipt: '+('retained in project JSON' if receipt else 'not applicable')+'.','',
            '| Role | SM | ICP | IFN | NED | IFN numerator | NED outside-band mass | Entity sizes |','| --- | --- | --- | --- | --- | --- | --- | --- |']
        for r in record['initializer_comparison']['rows']:
            if r['project']!=name:continue
            m=r['metrics'] or {};a=r['accounting'] or {}
            values=[r['role']]+[(m.get(k) or {}).get('value','unavailable') for k in ('SM','ICP','IFN','NED')]+[a.get('IFN_numerator','unavailable'),a.get('NED_out_of_band_entities','unavailable'),[s['entity_count'] for s in r['services']] if r['services'] else 'unavailable']
            lines.append('| '+' | '.join(map(str,values))+' |')
    lines+=['','Optimizer starts/scans/commits/movements: 0/0/0/0. No new downstream endpoints.',
        'Future S/P0 handoff is validated data only and grants no execution authority.',
        'Return this ACTUAL report_for_chatgpt.zip to the CURRENT ChatGPT conversation.']
    payload['REPORT.md']=('\n'.join(lines)+'\n').encode()
    columns=['project','role','first_status','status','S_A','S_final','correction_route','explanation_status','Q_exact','Q_decimal','observation_alias','physical_role','SM','ICP','IFN','NED','IFN_numerator','NED_out_of_band_entities','entity_sizes','planner_starts']
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader()
    for r in record['initializer_comparison']['rows']:
        values={k:r.get(k) for k in columns};m=r['metrics'] or {};a=r['accounting'] or {}
        values.update({k:(m.get(k) or {}).get('value') for k in ('SM','ICP','IFN','NED')});values.update({k:a.get(k) for k in ('IFN_numerator','NED_out_of_band_entities')})
        values['entity_sizes']=','.join(str(s['entity_count']) for s in r['services']) if r['services'] else None
        values['planner_starts']=record['costs']['by_project'][r['project']]['starts'] if r['role']=='MODEL' else 0;writer.writerow(values)
    payload['INITIALIZERS.csv']=stream.getvalue().encode()
    outcome_columns=['project','phase','status','hard_valid','service_count','correction_route','A_correction_used','explanation_status','semantic_support',
        'validation_ref','response_ref','changed_components','changed_entities','observation_role','observation_reused','Q_exact','Q_decimal','SM','ICP','IFN','NED','IFN_numerator','NED_out_of_band_entities']
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=outcome_columns);writer.writeheader()
    for r in record['delivery_outcomes']:
        values={k:r.get(k) for k in outcome_columns};m=r['metrics'] or {};a=r['accounting'] or {}
        values.update({k:(m.get(k) or {}).get('value') for k in ('SM','ICP','IFN','NED')});values.update({k:a.get(k) for k in ('IFN_numerator','NED_out_of_band_entities')});writer.writerow(values)
    payload['DELIVERY_OUTCOMES.csv']=stream.getvalue().encode()
    for name,p in study['projects'].items():
        body=(Path(root)/'bound-inputs'/(name+'.json')).read_bytes();require(sha(body)==p['prepared_sha256'],'EXPORT_INPUT_IDENTITY');payload['preparation/PROJECTS/'+name+'.prepared.json']=body
        payload['projects/'+name+'.json']=raw(dict(rows=[r for r in record['initializer_comparison']['rows'] if r['project']==name],outcomes=[r for r in record['delivery_outcomes'] if r['project']==name],planning=record['projects'][name],costs=record['costs']['by_project'][name],steps=[s for s in record['steps'] if s['project']==name]))
    with zipfile.ZipFile(input_path) as z:
        for n in z.namelist():
            if n.endswith('READINESS.json') or n in ('PROTOCOL.json','REUSE_GUIDE.md','bundle.json','HISTORICAL_PANEL.json','DEFECT_DISPOSITIONS.json','SOURCE_PATCH.diff','SOURCE_CHANGE_MANIFEST.json','REQUEST_BINDING.json','QUALIFIED_FILES.json','REGISTERED_PROJECTS.json','PROJECT_PREPARATION.json') or n.startswith(('source/experiments/single_map_patch/','EVIDENCE_SCOPE_')):payload['preparation/'+n]=z.read(n)
    for p in output.rglob('*'):
        if p.is_file() and p.name!='REPORT.json' and p.suffix in ('.json','.jsonl','.log','.txt'):payload['setup/'+p.relative_to(output).as_posix()]=p.read_bytes()
    payload['EXPORT_LOCATIONS.json']=raw(dict(full_durable_root=str(Path(root).resolve()),full_setup_root=str(output.resolve()),input_pair=str(Path(input_path).resolve()),assembly_seconds=time.perf_counter()-tick,compression_seconds_not_in_assembly=True))
    review=compact_archive(payload,output/'report_for_chatgpt.zip');notify(progress,'report_saved',phase='EXPORT',task='Compact actual planner report saved',report_state='SAVED',artifact_path=review['path'],artifact_bytes=review['bytes'])
    return dict(status='CLOSED',project_statuses={n:p['status'] for n,p in record['projects'].items()},costs=record['costs'],review=review)
