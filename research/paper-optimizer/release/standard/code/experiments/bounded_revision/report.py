"""Closed factual export; no candidate search, semantic gate or best endpoint."""
from pathlib import Path
from fractions import Fraction
import zipfile,time
from .contract import *
from .usage import project as usage_project
from experiments.boundary_planner.ledger import get,exact
from experiments.count_first.report import compact_archive,collect,pair_distance,delta
from steerdec.study_progress import notify

def summary(plan,flow,root):
    state=get(root,flow['planning']);proot=Path(root)/'planning';steps=[];pipelines={}
    for mode,pipe in state['pipelines'].items():
        pipelines[mode]={**pipe,'catalog':get(proot,pipe['catalog']) if pipe['catalog'] else None,'initializer':get(proot,pipe['initializer']) if pipe['initializer'] else None}
    for s in sorted(state['steps'].values(),key=lambda s:(plan['mode_order'].index(s['pipeline']),s['stage'],s['is_repair'])):
        row={k:s.get(k) for k in ('id','pipeline','stage','audit','is_repair','status','reserved','physical_starts','reason','host_seconds')}
        if s.get('completion'):
            c=get(proot,s['completion']);d=c['details'];row.update(raw_response=c['text'],provider_status=c['status'],provider_details=d,usage=d.get('usage'),http_seconds=d.get('elapsed_generation_transport_seconds'))
        for field in ('request','validation','native'):
            if s.get(field):row[field]=get(proot,s[field])
        steps.append(row)
    r2=get(root,flow['r2_result']) if flow.get('r2_result') else dict(status='NOT_DISPATCHED',reason=flow.get('failure') or state['shared_integrity_failure'] or 'NO_VALID_BRANCH',rows=[],logical_arms={},actual=dict(starts=0,scans=0,movements=0,commits=0))
    costs=dict(planner_starts=sum(bool(s['reserved']) for s in steps),physical_planner_starts=sum(s['physical_starts'] or 0 for s in steps),
        correction_starts=sum(bool(s['reserved']) for s in steps if s['is_repair']),downstream=r2['actual'],diagnostic_reservations=r2.get('diagnostic_reservations',0),
        historical_A=dict(reused=plan['execution_mode']=='FROZEN_A_PAIR',new_calls=sum(bool(s['reserved']) for s in steps if s['stage']=='A'),usage=(plan.get('common_A') or {}).get('usage'),http_seconds=(plan.get('common_A') or {}).get('http_seconds'),raw_sha256=(plan.get('common_A') or {}).get('raw_sha256')),
        registration=dict(charged=bool(flow['registration_reserved']),seconds=flow.get('registration_seconds'),scope='Post-seal S/P0 validation and Q, no optimizer scan'),planner_by_mode={},r2_by_role={})
    for mode in plan['mode_order']:
        chosen=[s for s in steps if s['pipeline']==mode];projection=usage_project(chosen)
        charged=[s for s in chosen if s['reserved']]
        costs['planner_by_mode'][mode]=dict(starts=len(charged),projection=projection,
            http_seconds=sum(s['http_seconds'] for s in charged) if all(s.get('http_seconds') is not None for s in charged) else None)
    for role,ref in r2.get('logical_arms',{}).items():
        row=next(r for r in r2['rows'] if r['id']==ref['physical']);costs['r2_by_role'][role]={**ref,**{k:row.get(k) for k in ('starts','scans','movements','input_tokens','output_tokens','usage_projection','timing_scopes')}}
    costs['combined_reserved_starts']=costs['planner_starts']+r2['actual']['starts']
    costs['timing_policy']='HTTP nested in host/provider. Separate native/setup/registration/export; never add nested scopes. Research KEEP cost separate from production A+B.'
    require(costs['combined_reserved_starts']<=94 and r2['actual']['scans']<=90 and r2['actual']['movements']<=30,'STUDY_CEILINGS')
    initials={m:p['initializer'] for m,p in pipelines.items() if p['initializer']}
    comparison=dict(status='UNAVAILABLE_BOTH_VALID_REQUIRED',replacement_authority=False)
    if set(initials)==set(MODES):
        a,b=(initials[m] for m in MODES);am=a['response']['assignment'];bm=b['response']['assignment']
        comparison=dict(status='AVAILABLE_DESCRIPTIVE',S_FLEX=a['service_count'],S_KEEP=b['service_count'],count_equal=a['service_count']==b['service_count'],
            all_assignment_differences=[dict(component=k,FLEX=am[k],KEEP_ONLY=bm[k]) for k in keys(plan) if am[k]!=bm[k]],
            pair_comembership=pair_distance(am,bm),replacement_authority=False)
        prepared=decode((Path(root)/'BOUND_PREPARED.json').read_bytes());edges=prepared['snapshot']['input']['weighted_graph']['edges']
        crossing=[]
        for initial in (a,b):
            own={x['entity_id']:x['service_id'] for x in initial['state']['assignments']}
            crossing.append({tuple(sorted((e['a'],e['b']))) for e in edges if own[e['a']]!=own[e['b']]})
        comparison['same_observed_weighted_crossing_pairs']=crossing[0]==crossing[1]
        comparison['crossing_pair_notice']='Descriptive on sealed starts only; unchanged crossing pairs or an increased IFN denominator is not count quality.'
    contrasts=[]
    if set(r2.get('logical_arms',{}))==set(MODES):
        a,b=[next(r for r in r2['rows'] if r['id']==r2['logical_arms'][m]['physical']) for m in MODES]
        contrasts=[dict(left='FLEX',right='KEEP_ONLY',shared_physical=a['id']==b['id'],same_S=a['service_count']==b['service_count'],
            initial_KEEP_minus_FLEX=contrast(a['initial'],b['initial'],a['service_count']==b['service_count']),
            final_KEEP_minus_FLEX=contrast(a['final'],b['final'],a['service_count']==b['service_count']))]
    cards=[]
    for mode,initial in initials.items():
        for note in initial['response']['support_ownership']:
            cards.append(dict(mode=mode,owner=note['service_id'],model_basis=note['basis'],components=note['components'],
                selected_observations={k:plan['dossier'][k] for k in note['components']},
                assessment=dict(direct_evidence='Exact selected observations attached, not inferred behavior',provisional_stewardship='Model basis above; unverified design judgment',
                    contradiction='NOT_AUTOMATICALLY_ASSESSED',unresolved_evidence='Missing/omitted observations retained; note completeness unverified'),dispatch_gate=False))
    return dict(schema='bounded-revision-owner-report-v1',procedure_revision=REVISION,study_id=plan['study_id'],status='CLOSED',primary_status=state['primary_status'],
        shared_integrity_failure=state['shared_integrity_failure'],downstream_eligible=state['downstream_eligible'],valid_modes=state['valid_modes'],pipelines=pipelines,steps=steps,
        common_A=plan.get('common_A'),comparison=comparison,r2=r2,costs=costs,contrasts=contrasts,
        within_arm_changes=[dict(arm=r['id'],change=delta(r['initial'],r['final'])) for r in r2['rows']],semantic_review_cards=cards,
        source_scope=plan['evidence'],evidence_identity=plan['evidence_identity'],semantic_support='UNASSESSED; notes and complete source cards are postrun review evidence, never a gate',
        limitations=['Exposed AcmeAir, one fixed catalog and seed; local catalog-edit comparison, no globally best count claim.',
            'Full maps/failed outputs preserved. Neither sibling nor historical result replaces FLEX.',
            'R2 fixes S and F=6; exact Q can improve while individual diagnostics/charter alignment worsen.',
            'Across S, raw Q and Q/S are descriptive only. IFN numerator/S and NED out-of-band mass remain explicit.',
            'Notes are model hypotheses; source provenance and consistency do not certify semantic truth or completeness.',
            'Last-confirmed endpoints, all no-gain costs and native-scope limits are retained.'],return_to='CURRENT ChatGPT conversation')

def contrast(a,b,same_count):
    out=delta(a,b)
    if not same_count:out.pop('Q_difference',None);out['Q_comparison']='NOT_COMPARABLE_ACROSS_S_AS_COUNT_QUALITY'
    return out

def export(plan,flow,root,output,input_path,*,progress=None):
    require(flow['closed'],'CLOSED_EXPORT');tick=time.perf_counter();output=Path(output);output.mkdir(parents=True,exist_ok=True)
    record=summary(plan,flow,root);exact(output/'REPORT.json',raw(record));payload=collect(root)
    payload['REPORT.json']=raw(record);payload['PLAN.json']=raw(plan)
    lines=['# Catalog -> Map bounded revision: actual owner outcomes','',record['primary_status'],'',
        'FLEX is the prospective method; KEEP_ONLY is the matching research control. Both valid results independently enter ordinary R2.','',
        '| Role | S | Status | P0 Q | Last Q | Starts | Scans | Moves |','| --- | --- | --- | --- | --- | --- | --- | --- |']
    for role,ref in record['r2'].get('logical_arms',{}).items():
        r=next(r for r in record['r2']['rows'] if r['id']==ref['physical'])
        lines.append('| '+' | '.join(str(v) for v in (role+(' (physical alias)' if ref['alias'] else ''),r['service_count'],r['status'],r['initial'].get('Q','unavailable'),r['final'].get('Q','unavailable'),r['starts'],r['scans'],r['movements']))+' |')
    lines+=['','Complete decisions, support notes/source review cards, final charters, memberships, raw failures, individually reported metrics/numerators and accounting are in REPORT.json.',
        'Full durable evidence: '+str(Path(root).resolve()),*record['limitations'],'Return ACTUAL report_for_chatgpt.zip to the CURRENT ChatGPT conversation.']
    payload['REPORT.md']=('\n'.join(lines)+'\n').encode()
    bound=(Path(root)/'BOUND_PREPARED.json').read_bytes();require(sha(bound)==plan['prepared_sha256'],'EXPORT_PREPARED_IDENTITY')
    payload['preparation/AcmeAir.prepared.json']=bound
    payload['PREPARED_IDENTITY.json']=raw(dict(original_bytes=len(bound),sha256=sha(bound),content_identity=identity(decode(bound))))
    with zipfile.ZipFile(input_path) as z:
        for n in z.namelist():
            if n in ('READINESS.json','EVIDENCE_SCOPE.json','SELECTED_FACTS_SIDECAR.json','PROTOCOL.json','REUSE_GUIDE.md','bundle.json','SAVED_USAGE_PROJECTION.json') or n.startswith(('frozen/','source/experiments/bounded_revision/')) and not n.endswith('.pyc'):payload['preparation/'+n]=z.read(n)
    for p in output.rglob('*'):
        if p.is_file() and p.name!='REPORT.json' and p.suffix in ('.json','.jsonl','.log','.txt'):payload['setup/'+p.relative_to(output).as_posix()]=p.read_bytes()
    payload['EXPORT_LOCATIONS.json']=raw(dict(full_durable_root=str(Path(root).resolve()),full_setup_root=str(output.resolve()),input_pair=str(Path(input_path).resolve()),assembly_seconds=time.perf_counter()-tick,compression_seconds_not_in_assembly=True))
    review=compact_archive(payload,output/'report_for_chatgpt.zip')
    notify(progress,'report_saved',phase='EXPORT',task='Bounded revision report saved; return to CURRENT ChatGPT conversation',report_state='SAVED',artifact_path=review['path'],artifact_bytes=review['bytes'])
    return dict(status='CLOSED',primary_status=record['primary_status'],valid_modes=record['valid_modes'],costs=record['costs'],review=review)
