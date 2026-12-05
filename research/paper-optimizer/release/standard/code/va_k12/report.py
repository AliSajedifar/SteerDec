"""Read-only aggregate with unchanged raw child archives and explicit failures."""
import zipfile
from pathlib import Path
from collections import Counter
from va.common import read,raw,sha,save,require,decode
from va.report import archive_members,csv_write
from va.codec import read_outer

def metric_row(r):
    vals={k:(v.get('value') if v['status']=='VALUE' else None) for k,v in r['metrics'].items()}
    supports={k:v.get('support',{}) for k,v in r['metrics'].items()}
    # Retain complete named supports; no approximate reconstruction of formulas.
    return dict(label=r['label'],K=r.get('K'),**vals,metric_status={k:v['status'] for k,v in r['metrics'].items()},support=supports,primary_support=r.get('primary_support'),coverage=r.get('coverage'))

def collect(root,output):
    root=Path(root);output=Path(output);plan=read(root/'BATCH_PLAN.json');state=read(root/'BATCH.json');require(state['plan_sha256']==sha(raw(plan)),'K12_EXPORT_PLAN')
    evaluation=read(root/'EVALUATION.json') if (root/'EVALUATION.json').exists() else None
    members={};rows=[];cellrecords=[];total=0;physical=0;unknown=False;known_costs=[]
    for cell in plan['cells']:
        key=cell['id'];entry=state['cells'].get(key);path=root/'_results'/key/'va_result.zip';rec=dict(cell=cell,entry=entry,status=(entry or {}).get('child_status','NOT_STARTED'))
        calls=[];audit=None
        if path.exists():
            body,audit=archive_members(path);b=path.read_bytes()
            if entry and entry.get('result_sha256'):require(sha(b)==entry['result_sha256'],'K12_RAW_CHILD_UNCHANGED')
            members[key+'/va_result.zip']=b;rec.update(archive_sha256=sha(b),audit=audit)
            calls=[x['record'] for x in read_outer(body['CALLS.jsonl']) if x['kind']=='INITIALIZER']
        else:
            init=root/key/'initializer/INIT.json'
            if init.exists():calls=read(init)['calls'];rec['unexported_initializer_state']=read(init)
            elif entry:unknown=True
        charged=len(calls);starts=sum(c.get('physical_starts',0) for c in calls);total+=charged;physical+=starts
        if charged!=starts or any(c.get('status')=='RESERVED' for c in calls):unknown=True
        tokens=[];outputs=[];seconds=[];prompt_time=[];cache=[]
        for c in calls:
            d=c.get('completion') or {};d=decode(d) if isinstance(d,str) else d;u=d.get('usage') or {};p=d.get('provider_object') or {}
            tokens.append(u.get('prompt_tokens',u.get('prompt_eval_count',p.get('prompt_eval_count'))));outputs.append(u.get('completion_tokens',u.get('eval_count',p.get('eval_count'))));seconds.append(d.get('elapsed_generation_transport_seconds'))
            prompt_time.append(u.get('prompt_eval_duration',p.get('prompt_eval_duration')));cache.append(u.get('prompt_eval_cached_count',p.get('prompt_eval_cached_count')))
        def subtotal(v):return dict(known_subtotal=sum(x for x in v if type(x) in (int,float)),complete=all(type(x) in (int,float) for x in v),recorded_calls=sum(type(x) in (int,float) for x in v))
        costs={k:subtotal(v) for k,v in [('input_tokens',tokens),('output_tokens',outputs),('provider_seconds',seconds),('prompt_eval_duration',prompt_time),('cache_tokens',cache)]};known_costs.append(dict(cell=key,**costs))
        rec.update(charged_starts=charged,known_physical_starts=starts,costs=costs,stage_counts=dict(Counter(c['stage'] for c in calls)),failure=(entry or {}).get('failure'))
        e=next((r for s in evaluation['subjects'] if s['subject']==cell['subject'] for r in s['rows'] if r['label']==key),None) if evaluation else None
        row=dict(cell=key,subject=cell['subject'],arm=cell['arm'],status=rec['status'],valid_P0=bool(audit and audit['accepted_P0']),starts=charged,physical_starts=starts,maximum_starts=cell['maximum_starts'],R2_starts=0,
            input_tokens=costs['input_tokens']['known_subtotal'] if costs['input_tokens']['complete'] else None,output_tokens=costs['output_tokens']['known_subtotal'] if costs['output_tokens']['complete'] else None,
            provider_seconds=costs['provider_seconds']['known_subtotal'] if costs['provider_seconds']['complete'] else None,metrics=metric_row(e) if e else None)
        rows.append(row);cellrecords.append(rec)
    return plan,state,evaluation,members,rows,cellrecords,total,physical,unknown,known_costs

def export(root,output):
    root=Path(root);output=Path(output)
    plan,state,evaluation,members,rows,cellrecords,total,physical,unknown,known_costs=collect(root,output)
    require(total<=60,'K12_AGGREGATE_CEILING')
    comparisons=[dict(subject=s['subject'],**x) for s in evaluation['subjects'] for x in s['comparisons']] if evaluation else []
    text=['# Fixed-K candidate bank and whole-candidate selection','', 'Status: '+state['status']+'. 30 ordinary /60 maximum initializer starts across30 independent fixed-K cells. ZERO R2. No follow-up is automatic.','',
        'Each K=3..12 receives one independent members-first request, with at most one hard-invalid correction. Subject order JPetStore, Plants, AcmeAir; ascending K. Same source evidence across K, no candidate or score feedback. Selection is in-sample metric-guided development, not independent validation or optimal K.', '',
        '| Cell | Status | Valid P0 | Starts | K | SM | Static ICP | IFN |', '|---|---|---|---:|---:|---:|---:|---:|']
    def show(v):return 'UNAVAILABLE' if v is None else str(v)
    for r in rows:
        m=r['metrics'] or {};text.append('| '+' | '.join(show(x) for x in [r['cell'],r['status'],r['valid_P0'],r['starts'],m.get('K',next(c['fixed_k'] for c in plan['cells'] if c['id']==r['cell'])),m.get('SM'),m.get('Static_ICP'),m.get('IFN')])+' |')
    if evaluation:
        text+=['','## Predesignated P0s and primary support','']
        for s in evaluation['subjects']:
            text+=['### '+s['subject'],'','| State | K | SM | Static ICP | IFN |','|---|---:|---:|---:|---:|']
            for r in s['rows']:
                m=metric_row(r);text.append('| '+' | '.join(show(x) for x in [r['label'],r.get('K'),m['SM'],m['Static_ICP'],m['IFN']])+' |')
                text+=['','Primary support for '+r['label']+':', '```json',raw(r.get('primary_support') or {k:r['metrics'][k].get('support',{}) for k in ('SM','Static_ICP','IFN')}).decode().strip(),'```','']
            text+=['','| Left / right | K comparison | Primary relation |','|---|---|---|']
            for c in s['comparisons']:text.append('| '+c['left']+' / '+c['right']+' | '+c['K_relation']+' | '+c['classification']+' |')
            text+=['',s['decision'],'', 'Selection status: '+s['selection']['status']+'; '+s['selection']['coverage_status']+'.',
                'Selected candidate: '+str(s['selection']['selected'])+'.', 'Full nondominated front, raw ranges, losses and tie trace:', '```json',raw(s['selection']).decode().strip(),'```','']
            for arm,a in s['boundary_observations'].items():
                if a.get('status')=='POST_SEAL':
                    from va.joint_audit import prose
                    text+=['Candidate '+arm,*prose(a),a.get('responsibility_citation_scope',''),'Granularity and helper/name review cues:', '```json',raw(a.get('granularity_observations',[])).decode().strip(),'```']
                else:text+=['Arm '+arm+' boundary observations unavailable: '+str(a.get('error'))]
    else:text+=['','External evaluation is deferred until all30 cells close. Unstarted and unsafe work is not a scored baseline.']
    text+=['','SM (up), Static ICP (down), IFN (down) are the only primary directions. Complete intra/inter, B/T, site/pair counts, R/K, per-service providers, sizes and coverage remain in the external support records. Background metrics are retained without gates and never enter selection. No projection is gold; old AcmeAir joint failure is not a numerical comparator.',
        '', 'Costs are recorded subtotals, with explicit missingness; provider prompt-duration units and raw cache fields remain in child call records. All30 raw child archives are copied unchanged when available. Unknown paid work halts unsafe repeats. No architectural accuracy percentage, optimal K or quality-success label is inferred. Members-first representation and fixed-K conditioning are joint changes, not isolated causal effects. K10..12 downstream R2 capacity is NOT qualified.',
        '', 'Saved result: '+str(output/'va_k12_result.zip')+'. No PDF. All historical results and charges remain unchanged.']
    flat=[]
    for row in rows:
        f={k:v for k,v in row.items() if k!='metrics'}
        if row['metrics']:f.update({k:v for k,v in row['metrics'].items() if k not in ('support','primary_support','metric_status','coverage')});f.update(primary_support=row['metrics']['primary_support'],background_and_full_support=row['metrics']['support'],metric_status=row['metrics']['metric_status'],coverage=row['metrics']['coverage'])
        flat.append(f)
    if evaluation:
        for subject in evaluation['subjects']:
            binding=subject['selection'].get('selected_output')
            if not binding:continue
            folder=root/'selected'/subject['subject']
            require(read(folder/'SELECTION_BINDING.json')==binding,'K12_SELECTED_EXPORT_BINDING')
            for n,h in binding['files'].items():
                p=folder/n;require(sha(p.read_bytes())==h,'K12_SELECTED_EXPORT_BYTES');members[p.relative_to(root).as_posix()]=p.read_bytes()
            members[(folder/'SELECTION_BINDING.json').relative_to(root).as_posix()]=(folder/'SELECTION_BINDING.json').read_bytes()
    members.update({'REPORT.md':('\n'.join(text)+'\n').encode(),'RESULTS.csv':csv_write(flat),'COMPARISONS.jsonl':b''.join(raw(x) for x in comparisons),
        'EVALUATIONS.jsonl':b''.join(raw(x) for x in (evaluation or {}).get('subjects',[])),'CELLS.jsonl':b''.join(raw(x) for x in cellrecords)})
    counts=dict(total_starts=None if unknown else total,reserved_starts=total,known_total_lower_bound=physical,unknown_work=unknown,ceiling=60,R2_starts=0)
    infra=root/'infrastructure/infrastructure.json'
    members['INDEX.json']=raw(dict(version='fixed-k-thirty-cell-result-v1',plan=plan,state=state,counts=counts,known_costs=known_costs,evaluation=evaluation,
        infrastructure=read(infra) if infra.exists() else None,archive_member_hashes={n:sha(b) for n,b in members.items()},automatic_followup=False))
    output.mkdir(parents=True,exist_ok=True);target=output/'va_k12_result.zip';part=output/'va_k12_result.zip.part'
    with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in members.items():z.writestr(n,b)
    with zipfile.ZipFile(part) as z:require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),'K12_RESULT_ARCHIVE')
    part.replace(target);result=dict(status=state['status'],study_root=str(root),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=counts)
    save(output/'OWNER_RESULT.json',result);print('SAVED RESULT PATH:',target,flush=True);return result
