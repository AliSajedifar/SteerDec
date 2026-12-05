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
    'This is one developmental whole-successor pilot on four exposed projects and one pre-bound seed; catalog-bound keyed ownership plus atomic model edits and capacity-aware rendering of prepared detail strings; no isolated causal or new-project generalization claim.',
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
            if initial and start and start['status']=='VALID_START':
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
            elif not initial:row['observation']=dict(status='UNAVAILABLE_UNAPPROVED_MODEL_FINAL')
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
    return dict(schema='catalog-bound-keyed-v5-initial-observations',sealed_before_scoring=True,rows=rows,
        physical_state_view_observations=len(physical),same_S_comparisons=comparisons,seconds=time.perf_counter()-tick,
        optimizer_candidate_scans=0,limits=LIMITATIONS)

def summary(study,flow,root):
    state=get(root,flow['planning']);proot=Path(root)/'planning';steps=[];projects={}
    for name,p in state['projects'].items():
        projects[name]=dict(p)
        for key in ('catalog','initializer','first_validation','final_validation','retained_draft'):
            projects[name][key]=get(proot,p[key]) if p.get(key) else None
    for st in state['steps'].values():
        row=dict(st)
        for key in ('request','validation','native','transaction','binding','evidence_selection'):
            if st.get(key):row[key]=get(proot,st[key])
        if st.get('completion'):
            c=get(proot,st['completion']);d=c['details'];row.update(raw_response=c['text'],provider_status=c['status'],
                thinking=c.get('thinking'),provider_details=d,usage=d.get('usage'),http_seconds=d.get('elapsed_generation_transport_seconds'))
        steps.append(row)
    costs=dict(planner_starts=sum(bool(s['reserved']) for s in steps),physical_planner_starts=sum(s['physical_starts'] for s in steps),
        correction_starts=sum(bool(s['reserved']) for s in steps if s['is_repair']),projection=usage_project(steps),by_project={},
        optimizer=dict(starts=0,scans=0,commits=0,movements=0),P0_construction_seconds=flow.get('start_construction_seconds'))
    for name in study['project_order']:
        ss=[s for s in steps if s['project']==name]
        costs['by_project'][name]=dict(starts=sum(bool(s['reserved']) for s in ss),projection=usage_project(ss),
            stages={stage:usage_project([s for s in ss if s['stage']==stage]) for stage in __import__('experiments.catalog_bound_keyed_v5.contract',fromlist=['STAGES']).STAGES})
    costs.update(unused_starts=20-costs['planner_starts'],diagnostic_reservations=len(list((Path(root)/'display-diagnostics').glob('*.reserved.json'))),
        timing_policy='HTTP is nested in provider and host; overlapping scopes are not additive. Missing usage remains unknown.')
    require(costs['planner_starts']<=20 and costs['diagnostic_reservations']<=12,'V5_STUDY_CEILINGS')
    infrastructure=preflight_records(root)
    costs['infrastructure_preflight']=dict(reservations=infrastructure['state'].get('calls',0),project_starts=0,
        usage=[r.get('completion',{}).get('details',{}).get('usage') for r in infrastructure['steps']])
    return dict(status='CLOSED',projects=projects,steps=steps,costs=costs,infrastructure_preflight=infrastructure,shared_integrity_failure=state['shared_integrity_failure'],
        initializer_comparison=get(root,flow['initial_report']),future_P0_handoff=get(root,flow['handoff']))

def preflight_records(root):
    from experiments.boundary_planner.ledger import read
    path=Path(root)/'profile-preflight.jsonl'
    if not path.exists():return dict(state=dict(status='UNSTARTED',calls=0),steps=[])
    _,state=read(path);rows=[]
    for i,st in enumerate(state['steps']):
        row=dict(record_kind='INFRASTRUCTURE_PREFLIGHT',ordinal=i+1,project=None,**st)
        for k in ('request','native','completion'):
            if st.get(k):row[k]=get(root,st[k])
        rows.append(row)
    return dict(state=state,steps=rows)
