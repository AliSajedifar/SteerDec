"""One five-file result; historical work is never charged as fresh work."""
import csv,io,tempfile,zipfile
from pathlib import Path
from experiments.semantic_feasible_hybrid import export as base
from experiments.semantic_feasible_hybrid.contract import raw,decode,identity,sha,index
from experiments.semantic_feasible_hybrid.profile import ROOT
from experiments.boundary_planner.ledger import get
from .study import LIMITS
from .protocol import CHALLENGE,feedback,service_translation

def export(study,state,root,output,*,bindings,diagnostics=None,failure=None,records=None,historical_calls=None):
    from .host import frozen_records
    records=records if records is not None else frozen_records()
    historical_calls=historical_calls if historical_calls is not None else [decode(l) for l in (ROOT/'probe/HISTORICAL_CALLS.jsonl').read_bytes().splitlines()]
    output=Path(output);output.mkdir(parents=True,exist_ok=True);root=Path(root);proot=root/'planning'
    # Reuse the exact ledger/reference/metric export in a private temporary directory.
    # Only the transformed five-file archive is published to the owner output directory.
    with tempfile.TemporaryDirectory(prefix='hyb-probe-export-') as temporary:
        result=base.export(study,state,root,temporary,bindings=bindings,diagnostics=diagnostics,failure=failure)
        with zipfile.ZipFile(result['review']['path']) as z:data={n:z.read(n) for n in z.namelist()}
    calls=[decode(l) for l in data['CALLS.jsonl'].splitlines()]
    for call in calls:call['work_origin']='FRESH_PROBE';call['fresh_charge']=int(bool(call.get('reserved')))
    old_calls=[dict(c,work_origin='HISTORICAL_HYB_SF1_REUSE',fresh_charge=0,
        source_result_sha256=study['protocol'].get('historical_result_sha256')) for c in historical_calls]
    candidates=[decode(l) for l in data['CANDIDATES.jsonl'].splitlines()]
    audit=decode(data['AUDIT.json']);audit.update(schema='HYB-CATALOG-PROBE-RESULT',limits=LIMITS,
        historical_project_calls=sum(c.get('record_kind')=='PROJECT_CALL' for c in old_calls),
        historical_infrastructure_calls=sum(c.get('record_kind')=='INFRASTRUCTURE_PREFLIGHT' for c in old_calls),
        frozen_input_identity=study['protocol'].get('frozen_records_sha256'),
        historical_metrics_policy='Old observations absent from task input. Same-context diagnostic observations computed after this probe seal in its new root; never written into HYB-SF1.',
        architectural_quality='NOT_ASSESSED_INDEPENDENTLY; model-list support is not architecture quality',
        fresh_call_ceiling=16,probe_not_held_out=True)
    csv_rows=[];lines=['# Bounded frozen-catalog challenge probe','',
        'Prospective adaptive diagnostic on four exposed development projects. The four original c01 candidates and historical calls/costs are reused unchanged. Fresh allowance: one challenge, one independent preferences call, one selector and at most one shared contract correction per project (16 total ceiling); infrastructure capability calls are separately charged.',
        '', 'Hard validity, model-list support, model comparison of different counts and architectural quality are distinct. Lower U, especially after broadening lists, is not a quality certificate. No quality PASS, global optimal-count, SOTA or independent benchmark claim. No R2.',
        '', 'New diagnostic observations use unchanged evaluators only after all candidates/choices seal. Historical candidate observations here are newly labeled diagnostic observations, not modifications of old ledgers.',
        '', '| Project | c01 U / U_E | c02 outcome | c02 U / U_E | Selection |',
        '|---|---:|---|---:|---|']
    for name in study['project_order']:
        plan=study['projects'][name];frozen=records[name];old=frozen['candidate']
        p=(state or {}).get('projects',{}).get(name,{})
        selection=get(proot,p['selection']) if p.get('selection') else audit['projects'][name]['selection']
        r=p.get('records',{}).get('c02',{});new=get(proot,r['candidate']) if r.get('candidate') else None
        fresh=[v for v in calls if v.get('project')==name];history=[v for v in old_calls if v.get('project')==name]
        challenge=[v for v in fresh if v.get('stage')==CHALLENGE]
        last=(challenge[-1].get('validation') or {}) if challenge else {}
        outcome=new['status'] if new else last.get('outcome') if last.get('outcome')=='EXPLICIT_ABSTENTION' else r.get('status') or p.get('failure') or 'NOT_ATTEMPTED'
        all_cats=[old['catalog']]+([get(proot,r['catalog'])] if r.get('catalog') else [])
        eligible=get(proot,p['pool'])['eligible'] if p.get('pool') else []
        counts=dict(proposed_counts=sorted({v['service_count'] for v in all_cats}),
            proposal_count=len(all_cats),historical_catalogs=1,fresh_catalogs=len(all_cats)-1,
            eligible_count=len(eligible),compared_distinct_counts=bool(selection.get('selected_by_model') and
                len({v['catalog']['service_count'] for v in (old,new) if v and v['candidate_id'] in eligible})>1),
            count_search_success_claim=False)
        before_full=sum(len(v)==old['catalog']['service_count'] for v in old['preferences'].values())
        after_full=sum(len(v)==new['catalog']['service_count'] for v in new['preferences'].values()) if new else None
        translation=service_translation(old['catalog'],new['catalog']) if new else None
        ownership=None if not new or not new['mapping'] else dict(
            comparison='LOCAL_ID_TRANSLATED_SAME_SERVICE_DESCRIPTORS' if translation else 'SERVICE_DESCRIPTOR_IDENTITY_CHANGED; local IDs not comparable',
            changed_aliases=[a for a,k in index(plan)['aliases'].items() if
                (translation[new['mapping'][k]]!=old['mapping'][k] if translation else
                 identity(next(s for s in new['catalog']['response']['services'] if s['service_id']==new['mapping'][k]) | {'service_id':None}) !=
                 identity(next(s for s in old['catalog']['response']['services'] if s['service_id']==old['mapping'][k]) | {'service_id':None}))])
        def cost(rows):
            charged=[v for v in rows if v.get('reserved')];usage=[v.get('usage') for v in charged]
            return dict(calls=len(charged),input_tokens=sum(v['input_tokens'] for v in usage) if all(v and v.get('input_tokens') is not None for v in usage) else None,
                output_tokens=sum(v['output_tokens'] for v in usage) if all(v and v.get('output_tokens') is not None for v in usage) else None,
                provider_seconds=sum(v['provider_seconds'] for v in charged) if all(v.get('provider_seconds') is not None for v in charged) else None)
        repeated=bool(new and new.get('reused_solver_evidence'))
        new_solves=[new['solver'],new['control'].get('solver')] if new and not repeated else []
        disclosure=dict(c01_full_domain_lists=before_full,c02_full_domain_lists=after_full,
            c01_average_list_length=sum(map(len,old['preferences'].values()))/len(old['preferences']),
            c02_average_list_length=sum(map(len,new['preferences'].values()))/len(new['preferences']) if new else None,
            lower_U=bool(new and new['support']['U'] is not None and new['support']['U']<old['support']['U']),
            broadening_coincides_with_lower_U=bool(new and new['support']['U'] is not None and new['support']['U']<old['support']['U'] and
                (after_full>before_full or sum(map(len,new['preferences'].values()))>sum(map(len,old['preferences'].values())))),
            architectural_quality='NOT_ESTABLISHED',named_responsibility_member_contradictions='Unadjudicated; exact service names, responsibilities and every member are retained; inspect selector diagnostic_response/reason/concerns. No heuristic semantic PASS.')
        candidates.append(dict(record_kind='FROZEN_BASELINE_PROVENANCE',project=name,
            source_records=frozen['source_records'],source_result_sha256=frozen['source_result_sha256'],
            source_input_sha256=frozen['source_input_sha256'],source_scientific_root=frozen['source_scientific_root'],
            original_candidate_identity=frozen['original_candidate_identity'],fresh_solver_charge=0))
        candidates.append(dict(record_kind='PROBE_OUTCOME',project=name,c02_outcome=outcome,
            challenge_diagnostic_response=last.get('response',{}).get('diagnostic_response'),
            mechanical_feedback=feedback(plan,frozen),counts=counts,ownership_change=ownership,list_disclosure=disclosure,
            selection=selection,historical_cost=cost(history),fresh_cost=cost(fresh),
            fresh_solver_calls=sum(v.get('solver_calls',0) for v in new_solves if v),
            fresh_solver_seconds=sum(v.get('solver_wall_seconds',0) for v in new_solves if v),
            unresolved_solver_cost=bool(r.get('solver_reserved') and not r.get('solver_completed_at')),
            c02_attempt_retained=True))
        for rec in candidates:
            if rec.get('project')!=name:continue
            if rec['record_kind']=='PROJECT_REGISTRY':rec['count_diversity']=counts
            if rec['record_kind']=='CATALOG_RECORD':
                rec['work_origin']='HISTORICAL_REUSE' if rec['catalog_id']=='c01' else 'FRESH_PROBE'
                rec['postseal_observation_origin']='NEW_DIAGNOSTIC_AFTER_PROBE_SEAL'
        audit['projects'][name].update(count_diversity=counts,c02_outcome=outcome,list_disclosure=disclosure,
            historical_cost=cost(history),fresh_cost=cost(fresh))
        row=dict(project=name,c01_U=old['support']['U'],c01_U_E=old['support']['U_E'],c01_S=old['catalog']['service_count'],
            c02_outcome=outcome,c02_U=new['support']['U'] if new else None,c02_U_E=new['support']['U_E'] if new else None,
            c02_S=new['catalog']['service_count'] if new else None,c01_original_identity=old['immutable_identity'],
            selection=selection,counts=counts,list_disclosure=disclosure,historical_cost=cost(history),fresh_cost=cost(fresh))
        csv_rows.append(row)
        lines.append(f"| {name} | {row['c01_U']} / {row['c01_U_E']} | {outcome} | {row['c02_U']} / {row['c02_U_E']} | {selection['selection_status']} |")
        lines += ['',name+': '+raw(dict(counts=counts,list_disclosure=disclosure,ownership_change=ownership)).decode().strip(),
            'Model diagnostic: '+str(last.get('response',{}).get('diagnostic_response')),
            'Selection reason/concerns and failure: '+raw(selection).decode().strip()]
    if failure:lines+=['','Execution failure: '+failure]
    data.update({'REPORT.md':'\n'.join(lines).encode(),'PROJECTS.csv':base.csv_bytes(csv_rows),
        'CALLS.jsonl':b''.join(raw(v) for v in old_calls+calls),
        'CANDIDATES.jsonl':b''.join(raw(v) for v in candidates),'AUDIT.json':raw(audit)})
    target=output/'hyb_probe_result.zip'
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for name in base.FILES:z.writestr(name,data[name])
    return dict(status=result['status'],review=dict(path=str(target),sha256=sha(target.read_bytes()),bytes=target.stat().st_size),
        independent_semantic_review='NOT_RUN',r2_authority=False)
