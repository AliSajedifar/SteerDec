"""Read-only reading-control export, without model, optimizer or evaluator."""
from pathlib import Path
from collections import Counter
import zipfile
from va.common import read,raw,sha,save,require,decode
from va.report import csv_write

def counts(state):
    calls=list(state['calls'].values());reserved=sum(x.get('charged_starts',0) for x in calls)
    lower=sum(x.get('physical_starts',0) for x in calls)
    exact=reserved if all(x.get('physical_starts')==x.get('charged_starts') for x in calls) else None
    return dict(total_starts=exact,known_total_lower_bound=lower,reserved_starts=reserved,ceiling=10,R2_starts=0,corrections=0)

def export(root,output):
    root=Path(root);output=Path(output);plan=read(root/'BATCH_PLAN.json');state=read(root/'BATCH.json');require(state['plan_sha256']==sha(raw(plan)),'READING_EXPORT_PLAN')
    metrics=[];questions=[];states=[];calls=[];text=['# Paired source-reading control','',
        'Status: '+state['status']+'. This measures evidence-reading correctness only. It cannot establish architectural accuracy or a causal explanation of partition failures. No baseline, corrections or R2 are scheduled.','',
        '| Subject / view | Exposure | Correct / assessed | Incorrect | Unknown | Malformed | Unscorable | Unavailable | Starts | Input / output tokens | Seconds |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|']
    for subject in plan['subjects']:
        name=subject['subject'];g=read(root/name/'GOLD.json');p=read(root/name/'PROBE.json');answers={}
        states.append(dict(subject=name,gold=g,probe=p,qualification=read(root/name/'QUALIFICATION.json')))
        for view in ('A','B'):
            key=name+':'+view;c=state['calls'].get(key);score=(c or {}).get('score')
            if not score:
                from .probe import parse_and_score
                score=parse_and_score('',g,p['requests'][view]['format'],usable=False)
            rows=score['rows'];answers[view]={x['question']:x for x in rows};n=Counter(x['status'] for x in rows)
            for r in rows:questions.append(dict(subject=name,view=view,scope=p['pair']['scope'],**r))
            detail=(c or {}).get('completion');detail=decode(detail) if isinstance(detail,str) else detail or {};usage=detail.get('usage') or {};provider=detail.get('provider_object') or {}
            valid=bool(c and c.get('usable') and not score['malformed'])
            row=dict(subject=name,view=view,order=subject['view_order'].index(view)+1,scope=p['pair']['scope'],TYPEs=p['pair']['full_population'],exposed_TYPEs=p['pair']['exposed'],
                request_status=(c or {}).get('status','NOT_STARTED'),correct=n['CORRECT'] if valid else None,assessed=(n['CORRECT']+n['INCORRECT']+n['UNKNOWN']) if valid else None,
                scorable_gold=sum(q['status']=='SCORABLE' for q in g['questions']),incorrect=n['INCORRECT'],unknown=n['UNKNOWN'],malformed=n['MALFORMED'],unscorable=n['UNSCORABLE'],unavailable=n['UNAVAILABLE'],
                charged_starts=(c or {}).get('charged_starts',0),physical_starts=(c or {}).get('physical_starts',0),
                native_input_tokens=(c or {}).get('capacity',{}).get('input_tokens'),provider_input_tokens=usage.get('prompt_eval_count',usage.get('prompt_tokens',provider.get('prompt_eval_count'))),
                provider_output_tokens=usage.get('eval_count',usage.get('completion_tokens',provider.get('eval_count'))),
                provider_seconds=detail.get('elapsed_generation_transport_seconds'),provider_prompt_eval_duration=usage.get('prompt_eval_duration',provider.get('prompt_eval_duration')),provider_duration_unit=usage.get('duration_unit','UNKNOWN'),
                provider_cache_tokens=usage.get('prompt_eval_cached_count',provider.get('prompt_eval_cached_count',usage.get('cached_tokens',provider.get('cache_read_input_tokens')))),
                observed_host_dispatch_wait_seconds=(c or {}).get('elapsed_host_seconds'),cache_status='AS_REPORTED_ONLY_UNKNOWN_IF_ABSENT',request_sha256=p['request_hashes'][view],gold_sha256=g['ledger_sha256'],
                failure=(c or {}).get('failure'))
            metrics.append(row)
            if c:calls.append(dict(subject=name,view=view,record=c))
            show=lambda v:'UNAVAILABLE' if v is None else str(v)
            text.append('| '+' | '.join(map(show,[name+' / '+view,row['scope']+' '+str(row['exposed_TYPEs'])+'/'+str(row['TYPEs']),str(row['correct'])+'/'+str(row['assessed']) if valid else 'UNAVAILABLE',row['incorrect'],row['unknown'],row['malformed'],row['unscorable'],row['unavailable'],row['charged_starts'],str(row['provider_input_tokens'])+' / '+str(row['provider_output_tokens']),row['provider_seconds']]))+' |')
        paired=[]
        for q in g['questions']:
            a,b=answers['A'][q['id']],answers['B'][q['id']];comparable=all(x['status'] in ('CORRECT','INCORRECT','UNKNOWN') for x in (a,b))
            paired.append(dict(question=q['id'],A=a['status'],B=b['status'],A_answer=a['answer'],B_answer=b['answer'],comparable=comparable,
                answer_disagreement=a['answer']!=b['answer'] if comparable else None,correctness_disagreement=(a['status']=='CORRECT')!=(b['status']=='CORRECT') if comparable else None))
        states[-1]['paired_disagreements']=paired
        text+=['',name+': '+str(sum(x['comparable'] for x in paired))+' comparable question pairs; '+str(sum(x['correctness_disagreement'] is True for x in paired))+' correctness disagreements. View order '+ '/'.join(subject['view_order'])+'.']
    text+=['','Costs: absent provider time/cache fields remain unknown. Recorded dispatch wait includes local/transport overhead and is not an invoice or full notebook wall time. Cache reuse is not response reuse.',
        '', 'Interpretation: B stronger supports a readability contribution only on these questions. Both strong means tested basic reading alone is insufficient to explain the architecture failures. Both weak warrants examining evidence, question validity and task capability. Mixed remains mixed. A fixed slice cannot certify whole-project reading. None of these outcomes launches another experiment.',
        '', 'All prior results and13 joint-run charges remain unchanged. Core subjects are inactive. No PDFs. Gold/source bindings and paired disagreements are retained in STATES.jsonl; request/raw response/usage/events in CALLS.jsonl.']
    totals=counts(state);known_tokens={}
    for field in ('provider_input_tokens','provider_output_tokens','provider_seconds','provider_prompt_eval_duration','provider_cache_tokens'):
        vals=[r[field] for r in metrics if r['charged_starts']];known_tokens[field]=dict(known_subtotal=sum(x for x in vals if type(x) in (int,float)),complete=all(type(x) in (int,float) for x in vals),recorded_calls=sum(type(x) in (int,float) for x in vals))
    files={'REPORT.md':('\n'.join(text)+'\n').encode(),'RESULTS.csv':csv_write(metrics),'QUESTIONS.jsonl':b''.join(raw(x) for x in questions),'CALLS.jsonl':b''.join(raw(x) for x in calls),'STATES.jsonl':b''.join(raw(x) for x in states)}
    infrastructure=root/'infrastructure/infrastructure.json'
    admissions={s['subject']:read(root/s['subject']/'admission/load-receipt.json') for s in plan['subjects'] if (root/s['subject']/'admission/load-receipt.json').is_file()}
    index=dict(version='va-reading-result-v1',plan=plan,state=state,counts=totals,known_costs=known_tokens,durable_root=str(root),archive_member_hashes={n:sha(b) for n,b in files.items()},architecture_accuracy=False,automatic_followup=False,
        infrastructure_receipt=read(infrastructure) if infrastructure.exists() else None,data_only_admissions=admissions,
        cost_units='Provider prompt_eval_duration is in its per-call declared units (nanoseconds for the pinned provider). Cache tokens are only included when explicitly reported. Infrastructure empty-prompt load requests are separate from the ten project-generation starts.')
    files['INDEX.json']=raw(index);output.mkdir(parents=True,exist_ok=True);target=output/'va_read5_result.zip';part=output/'va_read5_result.zip.part'
    with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in files.items():z.writestr(n,b)
    with zipfile.ZipFile(part) as z:require(z.testzip() is None and len(z.namelist())==6,'READING_RESULT_ARCHIVE')
    part.replace(target);result=dict(status=state['status'],study_root=str(root),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=totals)
    save(output/'OWNER_RESULT.json',result);print('SAVED RESULT PATH:',target,flush=True);return result
