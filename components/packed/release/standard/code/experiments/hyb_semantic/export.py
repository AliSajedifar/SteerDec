"""One six-file owner archive; source facts and model interpretation remain separate."""
from pathlib import Path
import csv,io,zipfile
from experiments.semantic_feasible_hybrid.contract import raw,decode,sha,identity
from experiments.semantic_feasible_hybrid.profile import ROOT,PROFILE,INHERITED
from experiments.boundary_planner.ledger import get,read
from . import requests as q


def compact_record(value):
    if isinstance(value,list):return [compact_record(v) for v in value]
    if not isinstance(value,dict):return value
    result={}
    for k,v in value.items():
        if k=='context' and isinstance(v,list) and all(type(x) is int for x in v):
            result['context_token_receipt']=dict(count=len(v),sha256=identity(v),omitted_token_array=True)
        else:result[k]=compact_record(v)
    return result


def field_bounds(value):
    if not value:return None
    return dict(summary_at_600=len(value['summary'])==600,refs_at_6=len(value['fact_refs'])==6,
        uncertainties_at_2=len(value['uncertainties'])==2,
        uncertainty_at_400=[len(x)==400 for x in value['uncertainties']],clipping='NOT_PERFORMED')


def export(study,state,root,output,*,bindings,failure=None,observations=None,scripted=False):
    root=Path(root);proot=root/'planning';output=Path(output);output.mkdir(parents=True,exist_ok=True)
    steps=(state or {}).get('steps',{});calls=[];candidates=[];readings=[];projects=[];infra=None
    path=root/'profile-preflight.jsonl'
    if path.exists():
        infra=read(path)[1]
        for i,s in enumerate(infra['steps']):
            if s.get('reserved'):
                calls.append(dict(record_kind='INFRASTRUCTURE_CALL',slot='INFRASTRUCTURE_'+str(i+1),charge=1,
                    status='RETURNED' if s.get('completion') else 'UNKNOWN_AFTER_DISPATCH',
                    request=get(root,s['request']),native=get(root,s['native']),
                    completion=get(root,s['completion']) if s.get('completion') else None))
    for sid,s in steps.items():
        if not s.get('reserved'):continue
        completion=get(proot,s['completion']) if s.get('completion') else None
        provider=(completion or {}).get('details',{}).get('raw_provider_response',{})
        calls.append(dict(record_kind='PROJECT_CALL',slot=sid,project=s['project'],stage=s['stage'],
            batch=s['slot'],is_correction=s['is_correction'],charge=1,status=s['status'],
            request=get(proot,s['request']),native=get(proot,s['native']),completion=completion,
            binding=get(proot,s['binding']),completion_reason=provider.get('done_reason'),
            provider_usage=(completion or {}).get('details',{}).get('usage'),
            provider_seconds=s.get('provider_seconds'),evidence_selection=get(proot,s['evidence_selection'])))
    prov_path=ROOT/'sem_data/PROVENANCE.json'
    provenance={r['project']:r['provenance'] for r in decode(prov_path.read_bytes())} if prov_path.exists() else {}
    for name in study['project_order']:
        r=study['inputs'][name];reg=q.registry(r)
        p=(state or {}).get('projects',{}).get(name,{})
        rr=q.reading_rows(r,p.get('read_batches',{}));prov=provenance.get(name,{})
        for a,facts in reg.items():
            reading=rr[a];key=facts['key'];locators={}
            for field in ('methods','registry','locators'):
                values=prov.get(field,{})
                locators[field]=values.get(key) if isinstance(values,dict) else values
            readings.append(dict(project=name,alias=a,key=key,record_kind='COMPONENT_READING',
                source_facts=facts,source_locators=locators,source_identity=prov.get('source_identity'),
                original_prepared_sha256=r['prepared_sha256'],registry_identity=identity(reg),
                interpretation=reading,field_bounds=field_bounds(reading.get('response')),
                reference_validation='Local pointer validity only; no semantic entailment check.'))
        pool=get(proot,p['pool']) if p.get('pool') else None
        selection=get(proot,p['selection']) if p.get('selection') else None
        objects=[]
        for cid,record in p.get('records',{}).items():
            cat=get(proot,record['catalog']);candidate=get(proot,record['candidate']) if record.get('candidate') else None
            prefs=get(proot,record['preferences']) if record.get('preferences') else None
            if candidate:objects.append(candidate)
            candidates.append(dict(record_kind='CATALOG_CANDIDATE',project=name,catalog_id=cid,
                record=record,catalog=cat,assembled_preferences=prefs,candidate=candidate,
                full_memberships=next((v for v in (pool or {}).get('views',[]) if v['candidate_id']==cid),None),
                selection=selection,independent_semantic_review='NOT_RUN'))
        metrics=[x for x in (observations or {}).get('rows',[]) if x['project']==name]
        project_calls=[x for x in calls if x.get('project')==name]
        charges=len(project_calls)
        usage=[x['provider_usage'] for x in project_calls if x.get('provider_usage')]
        totals={k:sum(u[k] for u in usage if isinstance(u.get(k),int)) if usage else None for k in ('input_tokens','output_tokens')}
        selected=next((c for c in objects if selection and c['candidate_id']==selection['candidate_id']),None)
        projects.append(dict(project=name,sealed=p.get('sealed',False),failure=p.get('failure') or failure,
            legal_available=any(c['hard_valid'] for c in objects),U0_available=any(c['model_supported'] for c in objects),
            proposed_S=p.get('count_diversity',{}).get('proposed_counts',[]),
            constructed_S=sorted({c['catalog']['service_count'] for c in objects if c['mapping'] is not None}),
            eligible_S=p.get('count_diversity',{}).get('eligible_counts',[]),
            compared_S=p.get('count_diversity',{}).get('compared_counts',[]),
            count_comparison_exercised=len(p.get('count_diversity',{}).get('compared_counts',[]))>1,
            chosen_S=(selection or {}).get('selected_count'),author=(selection or {}).get('selection_author'),
            selected_by_model=(selection or {}).get('selected_by_model',False),selection_status=(selection or {}).get('selection_status'),
            reading_available=sum(x['status']=='AVAILABLE' for x in rr.values()),reading_total=len(reg),
            reading_layer_complete=all(x['status']=='AVAILABLE' for x in rr.values()),
            project_charges=charges,ordinary_allowance=2*len(q.batches(r))+2,correction_used=p.get('correction_used',False),
            provider_seconds=sum(x['provider_seconds'] for x in project_calls if x.get('provider_seconds') is not None),
            usage=totals,postseal_metrics=metrics,selected_support=selected['support'] if selected else None,
            independent_semantic_review='NOT_RUN',r2_authority=False))
    call_rows=[compact_record(x) for x in calls]
    audit=dict(experiment='HYB-SEM',scripted=scripted,bindings=bindings,profile=PROFILE,
        semantic_stage_profile=dict(INHERITED['options'],num_predict=8192),
        selection_profile=dict(INHERITED['options'],num_predict=4096),
        source_registry_identities={n:identity(q.registry(r)) for n,r in study['inputs'].items()},
        schedules={n:q.batches(r) for n,r in study['inputs'].items()},batch_size=32,
        cohort_ordinary_cap=28,cohort_with_corrections_cap=32,one_shared_contract_correction_per_project=True,
        actual_project_charges=sum(c['record_kind']=='PROJECT_CALL' for c in calls),
        infrastructure_charges=sum(c['record_kind']=='INFRASTRUCTURE_CALL' for c in calls),
        infrastructure=compact_record(infra),state=state,
        omissions={sid:get(proot,s['evidence_selection']) for sid,s in steps.items() if s.get('evidence_selection')},
        undispatched_capacity_requests={sid:get(proot,s['blocked_request']) for sid,s in steps.items() if s.get('blocked_request')},
        observations=observations,saved_metric_scope='Inherited postseal valid-only; no feedback to model stages',
        independent_semantic_review='NOT_RUN',r2_authority=False,r2_scans=0,
        source_fact_refs_are_entailment=False,model_input_history=False,
        failure=failure or (state or {}).get('shared_integrity_failure'),
        source_detail_policy='All own prepared observations in READ/PREF; synthesis/selector fill optional details to native capacity.')
    report=['# HYB-SEM observed execution',
        'SCRIPTED OFFLINE FIXTURE ONLY; no model measurement.' if scripted else 'Developmental owner run on exposed projects.',
        f"Project charges: {audit['actual_project_charges']}; infrastructure charges: {audit['infrastructure_charges']}.",
        'At most 28 ordinary project calls and four shared contract corrections; unused slots are not success or authority for more work.',
        'Independent semantic review: NOT_RUN. Legal partitions, U=0, fact pointers and selector completion do not establish architectural quality.',
        'Source observations and MODEL_INTERPRETATION are separate in READINGS.jsonl. Missing readings remain unavailable.',
        'Failure: '+str(audit['failure'])]
    for p in projects:
        report.append(f"{p['project']}: readings {p['reading_available']}/{p['reading_total']}; proposed S {p['proposed_S']}; "
            f"constructed {p['constructed_S']}; eligible {p['eligible_S']}; compared {p['compared_S']}; chosen {p['chosen_S']} "
            f"by {p['author']}, status {p['selection_status']}. Charges {p['project_charges']}. Failure {p['failure']}.")
    report += ['All catalogs, assembled preferences, unsupported assignments, exact U/U_E/rank and solver status/control receipts are retained in CANDIDATES.jsonl.',
        'No causal isolation, generalization or 4/4 semantic-success claim. R2 remained unauthorized.']
    csvout=io.StringIO(newline='');writer=csv.DictWriter(csvout,fieldnames=list(projects[0]) if projects else ['project','status']);writer.writeheader()
    for p in projects:writer.writerow({k:q.compact(v) if isinstance(v,(dict,list)) else '' if v is None else v for k,v in p.items()})
    data={'REPORT.md':('\n\n'.join(report)+'\n').encode(),'CALLS.jsonl':b''.join(raw(x) for x in call_rows),
        'READINGS.jsonl':b''.join(raw(x) for x in readings),'CANDIDATES.jsonl':b''.join(raw(x) for x in candidates),
        'PROJECTS.csv':csvout.getvalue().encode()}
    audit['file_hashes']={n:sha(b) for n,b in data.items()};data['AUDIT.json']=raw(compact_record(audit))
    target=output/'hyb_sem_result.zip'
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for n,b in data.items():z.writestr(n,b)
    return dict(status='EXPORTED',failure=audit['failure'],independent_semantic_review='NOT_RUN',
                review=dict(path=str(target),sha256=sha(target.read_bytes())))
