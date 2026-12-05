"""Single six-member composition result; frozen claims once, all new attempts retained."""
from pathlib import Path
import csv,io,zipfile
from experiments.semantic_feasible_hybrid.contract import raw,decode,sha,identity
from experiments.semantic_feasible_hybrid.profile import PROFILE
from experiments.boundary_planner.ledger import get,read
from .composition_requests import R,H

def compact(value):
    if isinstance(value,list):return [compact(v) for v in value]
    if not isinstance(value,dict):return value
    result={}
    for k,v in value.items():
        if k=='context' and isinstance(v,list):result['context_token_receipt']=dict(count=len(v),sha256=identity(v))
        elif k=='response' and 'done_reason' in value:result['visible_response_duplicate_omitted']=True
        else:result[k]=compact(v)
    return result

def group_diagnostics(plan,candidate,adapter,report):
    atoms=report.get('atoms',[]);rows=[]
    for label,sid in adapter['label_to_constructor'].items():
        top=[k for k,v in candidate['preferences'].items() if v and v[0]==sid]
        members=[a for a in atoms if a['destination']==sid]
        rows.append(dict(service_name=label,service_id=sid,ghost_no_primary_used_alternative_support=label in adapter['ghost_service_labels'],
            top1_components=len(top),top1_mass=sum(len(plan['components'][k]['entity_ids']) for k in top),
            final_components=len(members),final_mass=sum(a['entity_mass'] for a in members),
            fills=[dict(alias=a['alias'],origin=a['origin'],listed_owners=a['listed_owners']) for a in members]))
    return rows

def export(study,state,root,output,*,bindings,failure=None,observations=None,scripted=False):
    root=Path(root);proot=root/'planning';output=Path(output);output.mkdir(parents=True,exist_ok=True)
    calls=[];candidates=[];projects=[];steps=(state or {}).get('steps',{});infrastructure=None
    preflight=root/'profile-preflight.jsonl'
    if preflight.exists():
        infrastructure=read(preflight)[1]
        for i,s in enumerate(infrastructure['steps']):
            if s.get('reserved'):calls.append(dict(kind='INFRASTRUCTURE_CALL',slot=str(i+1),charge=1,request=get(root,s['request']),
                completion=get(root,s['completion']) if s.get('completion') else None,native=get(root,s['native'])))
    for sid,s in steps.items():
        row=dict(kind='PROJECT_SLOT',slot=sid,project=s['project'],stage=s['stage'],charge=int(s.get('reserved',False)),
            physical_starts=s.get('physical_starts',0),is_correction=s.get('is_correction',False),status=s['status'],error=s.get('error'),provider_seconds=s.get('provider_seconds'))
        for field in ('completion','validation','native','evidence_selection','binding'):
            row[field]=get(proot,s[field]) if s.get(field) else None
        request_ref=s.get('request') or s.get('blocked_request')
        row['request']=get(proot,request_ref) if request_ref else None
        calls.append(row)
    for name in study['project_order']:
        p=(state or {}).get('projects',{}).get(name,{});f=study['frozen'][name]
        selection=get(proot,p['selection']) if p.get('selection') else dict(selection_status='INCOMPLETE',count_status='COUNT_COMPARISON_NOT_RUN')
        roster=get(proot,p['roster']) if p.get('roster') else None
        home=get(proot,p['home_map']) if p.get('home_map') else None
        for cid,r in p.get('records',{}).items():
            row=dict(project=name,candidate_id=cid,status=r.get('status'),error=r.get('error'),frozen_case_sha256=f['case_sha256'],frozen_payload_identity=f['payload_identity'])
            for field in ('catalog','candidate','adapter','preferences','report'):
                if r.get(field):row[field]=get(proot,r[field])
            row.update(roster_identity=roster['roster']['identity'] if roster and roster['status']=='VALID' else None,
                map_response_sha256=home.get('raw_sha256') if home else None,
                composition=home.get('response') if home and home['status']=='VALID' else None,
                count_status='COUNT_COMPARISON_NOT_RUN',semantic_review='INDEPENDENT_SEMANTIC_REVIEW_NOT_RUN')
            if row.get('candidate'):
                row['groups']=group_diagnostics(study['projects'][name],row['candidate'],row['adapter'],row.get('report',{}))
            candidates.append(row)
        charged=[x for x in calls if x.get('project')==name and x['charge']]
        stage_costs={stage:dict(calls=sum(x['stage']==stage for x in charged),
            input_tokens=sum(((x.get('completion') or {}).get('details',{}).get('usage',{}).get('input_tokens') or 0) for x in charged if x['stage']==stage),
            output_tokens=sum(((x.get('completion') or {}).get('details',{}).get('usage',{}).get('output_tokens') or 0) for x in charged if x['stage']==stage),
            provider_seconds=sum((x.get('provider_seconds') or 0) for x in charged if x['stage']==stage)) for stage in (R,H)}
        own=[x for x in candidates if x['project']==name]
        projects.append(dict(project=name,status='SEALED' if p.get('sealed') else 'INCOMPLETE',failure=p.get('failure') or (state or {}).get('shared_integrity_failure'),
            frozen_case_sha256=f['case_sha256'],frozen_atoms=len(f['payload']['tags']),frozen_concerns=len(f['payload']['registry']),
            ordinary_cap=2,maximum_cap=3,new_project_charges=len(charged),correction_charges=sum(x['is_correction'] for x in charged),
            skipped_slots=p.get('skipped_slots',[]),stage_costs=stage_costs,roster_status=(roster or {}).get('status','NOT_DISPATCHED'),
            home_status=(home or {}).get('status','NOT_DISPATCHED'),roster_size=len(roster['response']['services']) if roster and roster['status']=='VALID' else None,
            active_S=home['coverage']['S'] if home and home['status']=='VALID' else None,
            unused_roster_proposals=home.get('unused_proposals',[]) if home else [],selection=selection,
            witnesses=[dict(candidate_id=x['candidate_id'],hard_valid=x['candidate']['hard_valid'],U=x['candidate']['support']['U'],U_E=x['candidate']['support']['U_E'],R=x['candidate']['support']['R'],
                solver=x['candidate']['solver']['status'],unsupported_concentration=(x.get('report') or {}).get('residual_destinations'),origins=(x.get('report') or {}).get('origin_counts')) for x in own if x.get('candidate')],
            observations=[x for x in (observations or {}).get('rows',[]) if x['project']==name],
            count_status='COUNT_COMPARISON_NOT_RUN',independent_semantic_review='INDEPENDENT_SEMANTIC_REVIEW_NOT_RUN'))
    upstream=dict(scope='REUSED_UPSTREAM_MODEL_CLAIMS_NOT_GOLD',discovery_calls=4,tag_calls=24,total_reused_upstream_calls=28,
        upstream_token_cost='NOT_SEPARATELY_AVAILABLE_IN_SUPPLIED_FROZEN_CASES',
        historical_CF_CORE_total_project_calls=36,historical_failed_composition_calls=8,historical_infrastructure_calls=2,
        attribution='Supplied evidence/REVIEW.md; not new charges and not rerun',full_initializer_cost_included=False) if not scripted else dict(scope='SYNTHETIC_FIXTURE_NO_INHERITED_REAL_COST')
    audit=dict(study_id=study['study_id'],bindings=bindings,profile=PROFILE,scripted=scripted,sealed=(state or {}).get('sealed',False),failure=failure,
        new_ordinary_project_cap=2*len(study['project_order']),new_maximum_project_cap=3*len(study['project_order']),infrastructure_cap=2,
        actual_new_project_charges=sum(s.get('reserved',False) for s in steps.values()),actual_correction_charges=sum(s.get('reserved',False) and s.get('is_correction',False) for s in steps.values()),
        actual_infrastructure_charges=(infrastructure or {}).get('calls',0),inherited_upstream_work=upstream,
        reservations=[{k:s.get(k) for k in ('id','stage','reserved','physical_starts','status','error')} for s in steps.values()],
        preseal_identity=(state or {}).get('preseal_identity'),observations=observations,
        reference_policy='New observations in this root; reuse only exact evaluator-context identity. No prior CF-CORE FQN observations imported or revised.',
        count_status='COUNT_COMPARISON_NOT_RUN',independent_semantic_review='INDEPENDENT_SEMANTIC_REVIEW_NOT_RUN',
        r2=dict(authority=False,starts=0,scans=0,commits=0,movements=0),historical_failed_maps_model_input=False,upstream_regenerated=False)
    report=['# Bounded-roster downstream composition','',
        'SCRIPTED OFFLINE FIXTURE; no inference or real-project solving/scoring.' if scripted else 'One separately identified downstream study on frozen CF-CORE claims.',
        '',f'New project charges: {audit["actual_new_project_charges"]}; corrections: {audit["actual_correction_charges"]}; ordinary/max envelope: {audit["new_ordinary_project_cap"]}/{audit["new_maximum_project_cap"]}, plus two inherited infrastructure calls.',
        'Inherited upstream work is separate: '+raw(upstream).decode().strip(),
        '','A bounded vocabulary is not proof of good boundaries, useful responsibilities, feasibility or optimal S. At most one candidate per project; COUNT_COMPARISON_NOT_RUN; INDEPENDENT_SEMANTIC_REVIEW_NOT_RUN. Legal and U=0 are not semantic certificates.','']
    for p in projects:
        report.append(f'- {p["project"]}: {p["status"]}; roster {p["roster_status"]}, homes {p["home_status"]}; proposed roster size {p["roster_size"]}, active S {p["active_S"]}; new calls {p["new_project_charges"]}; corrections {p["correction_charges"]}; failure {p["failure"]}.')
        report.append('  Unused proposals: '+raw(p['unused_roster_proposals']).decode().strip()+'. Witness support: '+raw(p['witnesses']).decode().strip())
    report+=['','FROZEN.jsonl contains the source-bound original registries/tags/context and receipt/control locators once. CALLS retains exact dispatched payloads, raw replies, validations, failures and charges. CANDIDATES retains complete member-concern responsibilities separately from roster claims, policy origins, unsupported concentration and ghost/zero-primary fills. Skipped slots remain visible. Source claims are not repaired or independently verified here.',
        '','All attempts seal before unchanged valid-only diagnostics and permitted same-S/S6 references. Prior failures/references are not revised. R2 is unauthorized and zero. No contrast, selector, semantic retry, automatic next study, extra seed or blind ZIP.']
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=list(projects[0]) if projects else ['project','status']);writer.writeheader()
    for p in projects:writer.writerow({k:raw(v).decode().strip() if isinstance(v,(dict,list)) else v for k,v in p.items()})
    frozen=[dict(kind='FROZEN_UPSTREAM',**study['frozen'][name],control_locator='Original failed compositions: evidence/FAILED_CONTROLS.jsonl in comp_task.zip; analysis-only, not imported as assignments') for name in study['project_order']]
    files={'REPORT.md':'\n'.join(report).encode(),'PROJECTS.csv':stream.getvalue().encode(),'CALLS.jsonl':b''.join(raw(compact(x)) for x in calls),
        'FROZEN.jsonl':b''.join(raw(x) for x in frozen),'CANDIDATES.jsonl':b''.join(raw(x) for x in candidates),'AUDIT.json':raw(compact(audit))}
    path=output/'comp_result.zip'
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for name,body in files.items():z.writestr(name,body)
    return dict(failure=failure,review=dict(path=str(path),sha256=sha(path.read_bytes())),sealed=audit['sealed'],r2_authority=False)
