"""Read-only layered outcomes, exact controls and preserved raw child archives."""
import zipfile
from pathlib import Path
from va.common import read,raw,sha,save,require
from va.report import csv_write
from va_k12.report import collect,metric_row
from .observations import diagnose

def diagnostic(root,cell):
    path=root/cell['id']/'initializer/INIT.json'
    if not path.exists():return dict(initializer_status='NOT_STARTED',unknown_work=False)
    init=read(path);e=read(path.parent/'evidence.json');row=init['calls'][0] if init['calls'] else {}
    return dict(diagnose(row.get('raw_response'),e,3,row),initializer_status=init['status'],failure=init.get('failure'),reserved_starts=len(init['calls']))

def export(root,output,*,saved_evaluation=None):
    root=Path(root);output=Path(output);plan,state,evaluation,members,rows,records,total,physical,unknown,costs=collect(root,output)
    if saved_evaluation is not None:
        require(saved_evaluation['status']=='POST_RUN_SAVED_STATE_EVALUATION' and saved_evaluation['evaluation_sha256']==sha(raw({k:v for k,v in saved_evaluation.items() if k!='evaluation_sha256'})),'DECODE_SIDECAR_CONTENT_INTEGRITY')
        require(saved_evaluation['parents']=={k:v.get('result_sha256') for k,v in state['cells'].items()} and saved_evaluation['saved_state_binding']['batch_sha256']==sha((root/'BATCH.json').read_bytes()),'DECODE_SIDECAR_PARENT_BINDING')
        evaluation=saved_evaluation
        for row in rows:
            candidate=next(r for s in evaluation['subjects'] if s['subject']==row['subject'] for r in s['rows'] if r['label']==row['cell'])
            row['metrics']=metric_row(candidate)
    require(total<=3 and len(plan['cells'])==3,'DECODE_EXPORT_CEILING')
    controls=[]
    for cell,row,rec in zip(plan['cells'],rows,records):
        d=diagnostic(root,cell);rec['diagnostics']=d;row['layers']=d;unknown=unknown or d['unknown_work']
        refs=root/'_bindings'/(cell['subject']+'-references.json')
        if refs.exists():
            ref=read(refs);s=next(s for s in plan['subjects'] if s['subject']==cell['subject']);require(sha(raw(ref))==s['references']['sha256'],'DECODE_EXPORT_CONTROL_BINDING')
            controls.append(dict(subject=cell['subject'],control=ref['ordinary_total3'],historical_references=ref['records']))
    closed=state['status']=='COMPLETE' and len(state['cells'])==3 and all(x['status']=='FINISHED' for x in state['cells'].values())
    summary=dict(workflow_status='COMPLETE_WORKFLOW' if closed else state['status'],raw_status=state['status'],accepted_P0s=sum(r['valid_P0'] for r in rows),scheduled_cells=3,
        P0_delivery='ALL_THREE' if all(r['valid_P0'] for r in rows) else 'PARTIAL' if any(r['valid_P0'] for r in rows) else 'NONE',selection='NOT_SCHEDULED',automatic_followup=False)
    if saved_evaluation is not None:summary['evaluation_status']='POST_RUN_SAVED_STATE_EVALUATION'
    show=lambda v:'UNAVAILABLE' if v is None else str(v)
    text=['# Exact provider-format diagnostic','',summary['workflow_status']+'; raw status '+state['status']+'. P0 delivery '+summary['P0_delivery']+' ('+str(summary['accepted_P0s'])+'/3).',
        '', '3 ordinary /3 maximum new starts, zero corrections, zero R2. Each treatment copies its saved ordinary TOTAL3 K03 request and removes only provider format. The prompt still requests JSON. No hidden schema, JSON mode, extraction, repair or allocation is used.',
        '', '| Subject | Raw status | Starts | Usable | Strict JSON | Exact keys | Legal owners | Occupied K | Mass valid | Accepted P0 |',
        '|---|---|---:|---|---|---|---|---:|---|---|']
    if saved_evaluation is not None:text[3:3]=['','Separate POST_RUN_SAVED_STATE_EVALUATION, decode3-independent-sealed-child-report-v1. Original aggregate/child labels and empty original evaluation roles are unchanged. Zero new target starts or owner decisions; independently sealed children may be evaluated despite an unusable sibling.']
    for row in rows:
        d=row['layers'];text.append('| '+' | '.join(show(x) for x in [row['subject'],row['status'],row['starts'],d.get('usable'),d.get('strict_JSON'),d.get('coverage_unique_known_keys'),d.get('known_owner_values'),d.get('occupied_K'),d.get('mass_valid'),row['valid_P0']])+' |')
        text+=['','Masses for '+row['subject']+': '+str(d.get('service_masses'))+'. Parse/host errors: '+str(d.get('parse_error') or d.get('validation_errors') or d.get('failure') or 'none')+'.']
    text+=['','Output order is diagnostic, not an additional host gate. Patterns, descriptions versus actual members, first-K ordinal matches, tail length, repeated runs and every source-visible declared interaction are retained in the per-cell diagnostics. Code-derived names identify source facts; they are not ownership gold.']
    if evaluation:
        for s in evaluation['subjects']:
            text+=['','## '+s['subject'],'','| Saved state | Scope | Condition | K | SM | Static ICP | IFN |','|---|---|---|---:|---:|---:|---:|']
            for r in s['rows']:
                m=metric_row(r);condition=r.get('historical_condition') or r.get('condition') or r.get('binding',{}).get('condition')
                text.append('| '+' | '.join(show(x) for x in [r['label'],r['comparison_scope'],condition,r.get('K'),m.get('SM'),m.get('Static_ICP'),m.get('IFN')])+' |')
                text+=['','Primary support (intra/inter, B/T and R/K) for '+r['label']+':','```json',raw(r.get('primary_support') or {k:r['metrics'][k].get('support',{}) for k in ('SM','Static_ICP','IFN')}).decode().strip(),'```']
            text+=['',s['interpretation']+'. '+s['limitations'],'','Primary comparisons:', '```json',raw(s['comparisons']).decode().strip(),'```']
            for r in s['rows'][:2]:
                p=r['diagnostics'].get('patterns')
                if p:
                    text+=['',r['label']+': largest group share '+str(p['largest_group_share'])+'; last-group tail '+str(p['last_group_tail_components'])+'; adjacent repeats '+str(p['adjacent_equal_owner_pairs'])+'; longest identical run '+str(p['longest_identical_run'])+'.',
                        'Descriptions versus actual members:', '```json',raw(p['descriptions_and_actual_members']).decode().strip(),'```']
        text+=['','## Prespecified descriptive decision rules','']+[str(i)+'. '+r for i,r in enumerate(evaluation['decision_rules'],1)]
    else:text+=['','Fresh scientific evaluation waits for all three attempts to close. No scientific scores are assigned to invalid outputs. Exact saved ordinary controls and their original outcomes are retained in INDEX.json; corrected endpoints never replace them.']
    text+=['','Only SM (up), Static ICP (down), IFN (down) are primary, with R/K, B/T and intra/inter support. All seven metric-local results remain available; background metrics have no gate. Ordinary invalid JPetStore/AcmeAir controls have no numerical metrics; Plants has a valid ordinary K3 comparator. Historical P0s are a separate descriptive set, never treatment input.',
        '', 'Known costs and missingness remain explicit. Provider seconds are not total notebook wall time or a bill. All15 TOTAL3 and58 K12 historical starts remain separate. Requested settings are recorded; effective settings are not inferred when unobservable.',
        '', 'This is a one-seed generation-policy hypothesis diagnostic, not optimal K, architectural accuracy or a clean causal proof. No sweep, promotion or R2 follows automatically.',
        '', 'Saved result: '+str(output/'va_decode3_result.zip')+'. Inspect/export/download do not dispatch. No PDF.']
    flat=[]
    for r in rows:
        f={k:v for k,v in r.items() if k not in ('metrics','layers')};d=r['layers'];f.update({k:v for k,v in d.items() if k!='patterns'})
        if r['metrics']:f.update(r['metrics'])
        flat.append(f)
    comparisons=[dict(subject=s['subject'],**c) for s in (evaluation or {}).get('subjects',[]) for c in s['comparisons']]
    members.update({'REPORT.md':('\n'.join(text)+'\n').encode(),'RESULTS.csv':csv_write(flat),'COMPARISONS.jsonl':b''.join(raw(c) for c in comparisons),
        'EVALUATIONS.jsonl':b''.join(raw(s) for s in (evaluation or {}).get('subjects',[])),'CELLS.jsonl':b''.join(raw(c) for c in records)})
    counts=dict(total_starts=None if unknown else total,reserved_starts=total,known_total_lower_bound=physical,unknown_work=unknown,ceiling=3,correction_starts=0,R2_starts=0)
    infra=root/'infrastructure/infrastructure.json';members['INDEX.json']=raw(dict(version='decode3-three-cell-result-v1',plan=plan,state=state,summary=summary,counts=counts,known_costs=costs,evaluation=evaluation,
        saved_controls=controls,infrastructure=read(infra) if infra.exists() else None,archive_member_hashes={n:sha(b) for n,b in members.items()},automatic_followup=False))
    output.mkdir(parents=True,exist_ok=True);target=output/'va_decode3_result.zip';part=output/'va_decode3_result.zip.part'
    with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in members.items():z.writestr(n,b)
    with zipfile.ZipFile(part) as z:require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),'DECODE_RESULT_ARCHIVE')
    part.replace(target);result=dict(status=state['status'],summary=summary,study_root=str(root),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=counts)
    save(output/'OWNER_RESULT.json',result);print('SAVED RESULT PATH:',target,flush=True);return result
