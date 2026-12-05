"""One compact, reconstructable result ZIP, exactly five files."""
from pathlib import Path
import csv,io,zipfile
from .contract import raw,decode,sha,identity,require,index
from .profile import PROFILE
from .study import LIMITS
from .solver import immutable
from experiments.boundary_planner.ledger import get,read,exact

FILES=('REPORT.md','PROJECTS.csv','CALLS.jsonl','CANDIDATES.jsonl','AUDIT.json')

def compact(value):
    if isinstance(value,dict):
        return {k:dict(omitted_token_id_array=True,count=len(v),sha256=identity(v)) if
            k in ('context','token_ids','input_ids') and isinstance(v,list) and all(type(t) is int for t in v)
            else compact(v) for k,v in value.items()}
    if isinstance(value,list):return [compact(v) for v in value]
    return value

def csv_bytes(rows):
    fields=list(dict.fromkeys(k for r in rows for k in r)) or ['project','status']
    out=io.StringIO(newline='');w=csv.DictWriter(out,fieldnames=fields);w.writeheader()
    for row in rows:w.writerow({k:__import__('json').dumps(v,ensure_ascii=False,sort_keys=True) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    return out.getvalue().encode()

def export(study, state, root, output, *, bindings, diagnostics=None, failure=None):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True);proot=root/'planning'
    calls=[];records=[];rows=[];projects={};selected_p0={};observations={}
    for r in (diagnostics or {}).get('rows',[]):observations[(r['project'],r['role'])]=r
    steps=(state or {}).get('steps',{})
    for st in steps.values():
        row=dict(st)
        for k in ('request','transaction','native','evidence_selection','binding','validation','completion'):
            if st.get(k):row[k]=get(proot,st[k])
        row['record_kind']='PROJECT_CALL'
        row['raw_completion']=(row.get('completion') or {}).get('text')
        row['usage']=(row.get('completion') or {}).get('details',{}).get('usage')
        row['response_reference']=st.get('completion')
        calls.append(compact(row))
    infra_path=root/'profile-preflight.jsonl';infra={}
    if infra_path.exists():
        infra=read(infra_path)[1]
        for i,st in enumerate(infra.get('steps',[])):
            row=dict(record_kind='INFRASTRUCTURE_PREFLIGHT',ordinal=i+1,**st)
            for k in ('request','native','completion'):
                if st.get(k):row[k]=get(root,st[k])
            calls.append(compact(row))
    lines=['# HYB-SF1 owner result','',
        'New hybrid arm: HOST_FROM_MODEL_PREFERENCES. Original hard validity, model-listed support, model count choice and independent semantic review are separate. Independent semantic review is NOT_RUN; R2 authority and all R2 counters are zero.',
        '', 'All primary/control maps and selections seal before any diagnostics. A listed owner is model compatibility, not independent architectural validation. U>0 witnesses remain LEGAL_WITH_UNSUPPORTED_ASSIGNMENTS. Ordinal totals are never compared across catalogs.',
        '', '| Project | Legal / supported candidates | Selection | S | Unsupported atoms / mass |',
        '|---|---:|---|---:|---:|']
    for name in study['project_order']:
        plan=study['projects'][name];p=(state or {}).get('projects',{}).get(name,{})
        selection=get(proot,p['selection']) if p.get('selection') else dict(selection_status='UNDELIVERED',candidate_id=None,selected_count=None,hard_valid=False,model_supported=False,selected_by_model=False,selector_complete=False,independent_semantic_review='NOT_RUN',r2_authority=False)
        counts=p.get('count_diversity',{});candidates={}
        registry=dict(record_kind='PROJECT_REGISTRY',project=name,registry=plan['components'],alias_map=index(plan),
            original_configuration=plan['configuration'],occupancy=plan['occupancy'],preparation_id=plan['preparation_id'],
            plan_identity=identity(plan),prepared_sha256=plan['prepared_sha256'],evidence_identity=plan['joint_evidence']['identity'],
            prepared_evidence=plan['joint_evidence'],source_identity=plan['source_identity'],
            evidence_locators=plan['dossier'],selection=selection,count_diversity=counts)
        records.append(registry)
        for cid,r in p.get('records',{}).items():
            rec=dict(record_kind='CATALOG_RECORD',project=name,catalog_id=cid,record=r)
            for k in ('catalog','preferences','candidate'):
                if r.get(k):rec[k]=get(proot,r[k])
            if rec.get('candidate'):
                c=rec['candidate'];immutable(c);candidates[cid]=c
                rec['postseal_metrics']={role:observations.get((name,cid+'/'+role)) for role in ('SEMANTIC','TOP1','CONTROL')}
            records.append(rec)
        candidate=candidates.get(selection['candidate_id']);info=(candidate or {}).get('support',{})
        for callrow in calls:
            if callrow.get('project')==name:callrow['solver_references']={cid:c['immutable_identity'] for cid,c in candidates.items()}
        chosen=selection['candidate_id'];obs=observations.get((name,str(chosen)+'/SEMANTIC'),{}).get('observation',{})
        ref=observations.get((name,'FQN_S'+str(selection['selected_count'])),{}).get('observation',{})
        ss=[s for s in calls if s.get('project')==name];usage=[s.get('usage') for s in ss if s.get('reserved')]
        solver_rows=[c['solver'] for c in candidates.values()]+[c['control']['solver'] for c in candidates.values() if c['control'].get('solver')]
        charged=[s for s in ss if s.get('reserved')]
        unknown_solver_cost=any(r.get('solver_reserved') and not r.get('solver_completed_at') for r in p.get('records',{}).values())
        row=dict(project=name,**{k:selection.get(k) for k in ('selection_status','selection_author','selected_count','hard_valid','model_supported','selected_by_model','selector_complete','independent_semantic_review','supported_success','selected_status')},
            **counts,U=info.get('U'),U_E=info.get('U_E'),R=info.get('R'),
            reserved_calls=sum(s.get('reserved',False) for s in ss),physical_calls=sum(s.get('physical_starts',0) for s in ss),
            corrections=sum(s.get('reserved',False) and s.get('is_correction',False) for s in ss),
            input_tokens=sum(u['input_tokens'] for u in usage) if usage and all(u and type(u.get('input_tokens')) is int for u in usage) else None,
            output_tokens=sum(u['output_tokens'] for u in usage) if usage and all(u and type(u.get('output_tokens')) is int for u in usage) else None,
            provider_seconds=sum(s['provider_seconds'] for s in charged) if all('provider_seconds' in s for s in charged) else None,
            solver_wall_seconds=None if unknown_solver_cost else sum(s.get('solver_wall_seconds',0) for s in solver_rows),
            solver_cpu_seconds=None if unknown_solver_cost else sum(s.get('solver_cpu_seconds',0) for s in solver_rows),
            Q_exact=obs.get('Q_exact'),same_S_FQN_Q_exact=ref.get('Q_exact'),metric_status=obs.get('status','NOT_RUN'),
            failure=p.get('failure') or failure)
        for metric in ('SM','ICP','IFN','NED'):
            row[metric]=obs.get('metrics',{}).get(metric,{}).get('value')
            row['same_S_FQN_'+metric]=ref.get('metrics',{}).get(metric,{}).get('value')
        rows.append(row)
        projects[name]=dict(sealed=p.get('sealed',False),selection=selection,count_diversity=counts,
            correction_used=p.get('correction_used',False),correction_route=p.get('correction_route'),
            pool=get(proot,p['pool']) if p.get('pool') else None,failure=p.get('failure'))
        if candidate:
            p0=dict(project=name,candidate_identity=candidate['immutable_identity'],candidate_id=chosen,
                state=candidate['validation']['state'],label_bijection=candidate['validation']['label_bijection'],
                configuration=candidate['validation']['configuration'],selection=selection,
                ownership_author='HOST_FROM_MODEL_PREFERENCES',r2_authority=False)
            exact(root/'selected-p0'/(name+'.json'),raw(p0))
            selected_p0[name]=dict(path='selected-p0/'+name+'.json',sha256=sha(raw(p0)),value=p0)
        lines.append(f"| {name} | {counts.get('legal_candidate_count',0)} / {counts.get('supported_candidate_count',0)} | {selection['selection_status']} | {selection['selected_count']} | {info.get('U')} / {info.get('U_E')} |")
    for name,p in projects.items():
        lines += ['', '## '+name, '', 'Selection and unresolved concerns: '+raw(p['selection']).decode().strip()]
        for r in records:
            if r.get('project')!=name or not r.get('candidate'):continue
            c=r['candidate'];control=c['control'];lines += ['',
                f"{c['candidate_id']} S={c['catalog']['service_count']}: {c['status']}; solver={c['solver']['status']}; U={c['support']['U']}, U_E={c['support']['U_E']}, R={c['support']['R']}. Control={control['status']}.",
                'Exact unsupported placements: '+raw(c['support']['unsupported']).decode().strip(),
                'Control unsupported placements (HOST_MIN_CHANGE): '+raw(control.get('support',{}).get('unsupported',[])).decode().strip(),
                'Chosen rank distribution: '+raw(c['support']['rank_distribution']).decode().strip(),
                'Model limitations: '+c['catalog']['authored_catalog']['limitations'],
                'Responsibility/member coherence, thin/phantom services and shared/support/variant ownership require human review; no automatic semantic certificate.']
    if failure:lines += ['', 'Execution failure: '+failure]
    lines += ['', 'Four exposed development inputs, one fixed seed, at most three catalogs. No generalization or globally optimal count claim. All immutable candidates and raw outcomes are retained for a later blind view; no second ZIP is emitted. Missing measurements remain missing.']
    audit=dict(schema='HYB-SF1-RESULT',bindings=bindings,profile=PROFILE,limits=LIMITS,
        sealed=bool(state and state.get('sealed')),preseal_identity=(state or {}).get('preseal_identity'),
        seal_chronology={k:(state or {}).get(k) for k in ('created_at','sealed_at')},
        planning_state_reference=identity(state) if state else None,projects=projects,
        selected_P0_lookup=selected_p0,postseal=diagnostics or dict(status='NOT_RUN'),
        infrastructure_preflight=compact(infra),global_failure=failure or (state or {}).get('shared_integrity_failure'),
        planner_reserved_calls=sum(s.get('reserved',False) for s in steps.values()),
        planner_physical_calls=sum(s.get('physical_starts',0) for s in steps.values()),
        r2=dict(authority=False,starts=0,scans=0,commits=0,movements=0),independent_semantic_review='NOT_RUN')
    payload={'REPORT.md':'\n'.join(lines).encode(),'PROJECTS.csv':csv_bytes(rows),
        'CALLS.jsonl':b''.join(raw(r) for r in calls),'CANDIDATES.jsonl':b''.join(raw(r) for r in records),'AUDIT.json':raw(audit)}
    require(set(payload)==set(FILES),'RESULT_EXACT_FIVE_FILES')
    target=output/'hyb_result.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name in FILES:z.writestr(name,payload[name])
    return dict(status='CLOSED' if state and state.get('sealed') else 'BLOCKED',
        review=dict(path=str(target),sha256=sha(target.read_bytes()),bytes=target.stat().st_size),
        independent_semantic_review='NOT_RUN',r2_authority=False)
