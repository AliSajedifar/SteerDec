"""Nine-cell outcomes and immutable children; completion is not P0 success."""
import zipfile
from pathlib import Path
from va.common import read,raw,sha,save,require,decode
from va.report import csv_write
from va_k12.report import collect,metric_row
from .protocol import PROBE_KS,NAMES

def failure_categories(row,e,k):
    errors=(row.get('validation') or {}).get('errors',[]);text=' '.join(errors);categories=[]
    if any(s in text for s in ('Missing','Unknown exact owner keys','Duplicate key')):categories.append('coverage')
    try:
        value=decode(row.get('raw_response',''));owners=value.get('owners',{})
        if type(owners) is dict:
            sizes={f'S{i:02d}':sum(e['masses'][h] for t,h in e['owner_aliases'].items() if owners.get(t)==f'S{i:02d}') for i in range(1,k+1)}
            if any(n==0 for n in sizes.values()):categories.append('occupancy')
            if any(n>e['constraints']['max_mass'] or 0<n<e['constraints']['min_mass'] for n in sizes.values()):categories.append('mass')
    except (ValueError,TypeError,KeyError):pass
    if row.get('status')=='RESERVED' or not row.get('usable',True) or row.get('failure'):categories.append('transport')
    if errors and not categories:categories.append('other')
    return categories

def cell_diagnostics(root,cell):
    path=root/cell['id']/'initializer/INIT.json'
    if not path.exists():return dict(final_failure_categories=[],attempts=[],initializer_status='NOT_STARTED')
    state=read(path);e=read(path.parent/'evidence.json');attempts=[]
    for r in state['calls']:
        attempts.append(dict(ordinal=r['ordinal'],label=r['label'],status=r['status'],validation=r.get('validation'),failure=r.get('failure'),categories=failure_categories(r,e,cell['fixed_k'])))
    categories=[] if state['status']=='SEALED' else (attempts[-1]['categories'] if attempts else [])
    if state['status']=='CAPACITY_BLOCKED':categories=['native_capacity']
    if state['status'] not in ('SEALED','NOT_RUN') and not categories:categories=['other']
    return dict(final_failure_categories=categories,attempts=attempts,initializer_status=state['status'],failure=state.get('failure'))

def export(root,output):
    root=Path(root);output=Path(output)
    plan,state,evaluation,members,rows,cellrecords,total,physical,unknown,costs=collect(root,output)
    require(total<=18 and len(plan['cells'])==9,'TOTAL_EXPORT_CEILING')
    for cell,row,record in zip(plan['cells'],rows,cellrecords):
        diag=cell_diagnostics(root,cell);record['diagnostics']=diag;row['failure_categories']=diag['final_failure_categories'];row['initializer_status']=diag['initializer_status']
    coverage=[dict(subject=n,scheduled_Ks=PROBE_KS,accepted_Ks=[c['fixed_k'] for c,r in zip(plan['cells'],rows) if c['subject']==n and r['valid_P0']],
        scored_Ks=[c['fixed_k'] for c,r in zip(plan['cells'],rows) if c['subject']==n and r.get('metrics') and all(r['metrics']['metric_status'][x]=='VALUE' for x in ('SM','Static_ICP','IFN'))],
        interpretation='Coverage of three scheduled probe Ks only; no suitable or optimal K is inferred') for n in NAMES]
    closed=state['status']=='COMPLETE' and len(state['cells'])==9 and all(x['status']=='FINISHED' for x in state['cells'].values())
    summary=dict(workflow_status='COMPLETE_WORKFLOW' if closed else state['status'],raw_status=state['status'],scheduled_cells=9,
        accepted_P0s=sum(r['valid_P0'] for r in rows),P0_delivery='ALL_NINE' if all(r['valid_P0'] for r in rows) else 'PARTIAL' if any(r['valid_P0'] for r in rows) else 'NONE',
        K_comparison_coverage=coverage,selection='NOT_SCHEDULED',automatic_followup=False)
    comparisons=[dict(subject=s['subject'],**c) for s in (evaluation or {}).get('subjects',[]) for c in s['comparisons']]
    show=lambda v:'UNAVAILABLE' if v is None else str(v)
    text=['# Total owner slots coverage and ownership probe','',summary['workflow_status']+'; raw status '+state['status']+'. Accepted P0s '+str(summary['accepted_P0s'])+'/9; delivery '+summary['P0_delivery']+'.',
        '', '9 ordinary /18 maximum initializer starts. K3, K7, K12 on jpetstore, plants, acemair. ZERO R2. One hard-invalid replacement at the same K; no quality retry, K selection or automatic follow-up.',
        '', '| Cell | Raw status | P0 | Starts | Failure category | K | SM | Static ICP | IFN |','|---|---|---|---:|---|---:|---:|---:|---:|']
    for cell,row in zip(plan['cells'],rows):
        m=row['metrics'] or {};text.append('| '+' | '.join(show(x) for x in [row['cell'],row['status'],row['valid_P0'],row['starts'],','.join(row['failure_categories']),cell['fixed_k'],m.get('SM'),m.get('Static_ICP'),m.get('IFN')])+' |')
    text+=['','## K-comparison coverage','',raw(coverage).decode().strip(),'','A lone accepted K is a survivor, not an optimum or a recommendation. This output change does not imply identical sampling or architectural accuracy.']
    if evaluation:
        for s in evaluation['subjects']:
            text+=['','## '+s['subject'],'','| Saved state | Scope | K | SM | Static ICP | IFN |','|---|---|---:|---:|---:|---:|']
            for r in s['rows']:
                m=metric_row(r);text.append('| '+' | '.join(show(x) for x in [r['label'],r.get('comparison_scope','NEW_PROBE'),r.get('K'),m.get('SM'),m.get('Static_ICP'),m.get('IFN')])+' |')
            text+=['','Same-K K12 failures have no numerical baseline. Existing historical P0 references remain a separate comparison set. R/K, B/T, intra/inter and all seven metric-local statuses/support are retained in EVALUATIONS.jsonl and RESULTS.csv.',
                '', 'Comparison relations:', '```json',raw(s['comparisons']).decode().strip(),'```']
            for arm,a in s['boundary_observations'].items():
                if a.get('status')=='POST_SEAL':
                    from va.joint_audit import prose
                    text+=['',arm,*prose(a),a.get('responsibility_citation_scope','')]
                else:text+=['',arm+' boundary observations unavailable: '+str(a.get('error'))]
    else:text+=['','Evaluation waits until all nine scheduled cells close. Unstarted or invalid cells have no numeric metric.']
    text+=['','Primary: unchanged SM (up), Static ICP (down), IFN (down). NED-5-20, NED-R, CHD, CHM-E remain background, without gates. No host-selected owners, architectural gold, numerical accuracy claim, or automatic promotion.',
        '', 'Native required keys address coverage and uniqueness. Nonempty occupancy and general component mass remain host obligations and may fail. Every attempt, raw response, correction binding, work reservation and unknown cost is preserved in unchanged child archives. Provider duration is not whole-run wall time or a monetary bill.',
        '', 'Saved result: '+str(output/'va_total3_result.zip')+'. No PDF. Inspect/export/download never dispatch a model.']
    flat=[]
    for row in rows:
        f={k:v for k,v in row.items() if k!='metrics'}
        if row['metrics']:f.update(row['metrics'])
        flat.append(f)
    members.update({'REPORT.md':('\n'.join(text)+'\n').encode(),'RESULTS.csv':csv_write(flat),'COMPARISONS.jsonl':b''.join(raw(c) for c in comparisons),
        'EVALUATIONS.jsonl':b''.join(raw(s) for s in (evaluation or {}).get('subjects',[])),'CELLS.jsonl':b''.join(raw(c) for c in cellrecords)})
    counts=dict(total_starts=None if unknown else total,reserved_starts=total,known_total_lower_bound=physical,unknown_work=unknown,ceiling=18,R2_starts=0)
    infra=root/'infrastructure/infrastructure.json'
    members['INDEX.json']=raw(dict(version='total-owner-nine-cell-result-v1',plan=plan,state=state,summary=summary,counts=counts,known_costs=costs,evaluation=evaluation,
        infrastructure=read(infra) if infra.exists() else None,archive_member_hashes={n:sha(b) for n,b in members.items()},automatic_followup=False))
    output.mkdir(parents=True,exist_ok=True);target=output/'va_total3_result.zip';part=output/'va_total3_result.zip.part'
    with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in members.items():z.writestr(n,b)
    with zipfile.ZipFile(part) as z:require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),'TOTAL_RESULT_ARCHIVE')
    part.replace(target);result=dict(status=state['status'],summary=summary,study_root=str(root),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=counts)
    save(output/'OWNER_RESULT.json',result);print('SAVED RESULT PATH:',target,flush=True);return result
