"""One compact saved-only Task32 report, with every literal return and reconstructable prompt."""
import collections
import csv
import io
import json
import zipfile
from pathlib import Path
from .binding import HERE,raw,read,sha,require
from . import decision32 as d,decision32_runner as runner,occupied31 as o,practical30 as p
from .occupied31_export import verify_archive,relation,FIELDS

def export(work,destination=None):
    work=Path(work);destination=Path(destination or work);destination.mkdir(parents=True,exist_ok=True)
    path=destination/'report for chatgpt.zip';require(not path.exists(),'REPORT_ALREADY_EXISTS_REUSE_VERIFIED_FILE')
    state=read(work/'CAMPAIGN.json');activity=runner.inspect(work);bindings=read(HERE/'DECISION32_INPUTS.json')
    files={};rows=[];ledger=[];decisions={};newrows={};controlrows={};examples=[]
    def put(n,v):files[n]=raw(v)
    def copy(src,n=None):
        if src.is_file():files[n or src.relative_to(work).as_posix()]=src.read_bytes()
    for name in runner.SUBJECTS:
        inp=work/'inputs'/name;view=read(inp/'VIEW.json') if (inp/'VIEW.json').exists() else None
        for fn in ('AUTHENTICATED.json','VIEW.json'):copy(inp/fn)
        if (inp/'SIDECAR.json').exists():
            side=read(inp/'SIDECAR.json')
            put('inputs/'+name+'/SIDECAR_REFERENCE.json',dict(bytes=(inp/'SIDECAR.json').stat().st_size,
                sha256=sha((inp/'SIDECAR.json').read_bytes()),input_sha256=side['input_sha256'],projection_sha256=side['projection_sha256'],
                private_path='inputs/'+name+'/SIDECAR.json',original_inventory_sha256=sha(raw(side['original_view']['inventory'])),
                identity_mapping=side['identity_mapping']))
        for candidate,seed in p.SEEDS.items():
            cid=name+'__'+candidate;root=work/'candidates'/cid
            old=bindings['controls'][cid];put('controls/'+cid+'.json',old)
            historical=bindings['historical_costs'][cid]
            base=dict(subject=name,candidate=candidate,seed=seed)
            cr=dict(base,role='TASK31_CONTROL',status='HISTORICAL_COMPLETE',K_catalog=old['K_catalog'],**{k:old['score'].get(k) for k in FIELDS},
                    historical_Task31_new_starts=historical['new_starts'],historical_reused_calls=historical['reused_calls'],
                    new_starts=0,input_tokens=historical['input_tokens'],output_tokens=historical['output_tokens'],
                    request_wall_seconds=historical['request_wall_seconds'],cost_scope='HISTORICAL_TASK31_LIVE_SUFFIX_ONLY')
            rows.append(cr);controlrows[cid]=cr
            init=read(root/'INIT.json') if (root/'INIT.json').exists() else {}
            final=init.get('final') if init.get('final_valid') else None
            if final:
                o.checked_final(final,read(inp/'EVIDENCE.json'))
                put('candidates/'+cid+'/MAP.json',final)
            else:copy(root/'CHECKPOINT.json')
            for fn in ('CATALOG.json','COMPACTION.json','FINAL_VALIDATION.json','EXPOSURE_UNION.json','EXPOSURE_PARTIAL.json'):
                copy(root/fn)
            put('candidates/'+cid+'/STATUS.json',{k:v for k,v in init.items() if k not in ('final','calls','batch_validity')})
            parent=o.initial(bindings['catalogs'][cid]['catalog'],read(inp/'EVIDENCE.json')) if view else None
            calls=[]
            for call in sorted(root.glob('calls/*')):
                events=[read(f) for f in sorted((call/'events').glob('*.json'))]
                received=read(call/'RECEIVED.json') if (call/'RECEIVED.json').exists() else None
                req=read(call/'REQUEST.json') if (call/'REQUEST.json').exists() else None
                q=read(call/'QUESTION.json') if (call/'QUESTION.json').exists() else None
                commit=read(call/'COMMIT.json') if (call/'COMMIT.json').exists() else None
                cap=read(call/'CAPACITY.json') if (call/'CAPACITY.json').exists() else {}
                if req and q:
                    require(parent==read(call/'PARENT.json'),'EXPORT_PARENT_RECONSTRUCTION')
                    rebuilt,_=d.owner_request(view,parent,q,seed)
                    require(rebuilt==req,'EXPORT_PROMPT_RECONSTRUCTION')
                row=dict(subject=name,candidate=candidate,call=call.name,parameters=req['options'] if req else None,
                    request_sha256=sha(raw(req)) if req else None,parent_sha256=sha(raw(parent)),
                    input_sha256=sha(raw(read(inp/'EVIDENCE.json'))),question=q,commit=commit,
                    status=received['status'] if received else 'UNKNOWN_OR_UNSTARTED',
                    literal_model_response=received['content'] if received else None,
                    usable=received.get('usable') if received else None,terminal_failure=received.get('terminal_failure') if received else None,
                    usage=received['details'].get('usage') if received else None,
                    starts=sum(e['kind']=='transport_start' for e in events),input_tokens=cap.get('input_tokens'),input_bytes=cap.get('input_bytes'),
                    request_wall_seconds=sum(e['data']['duration_seconds'] for e in events if e['kind']=='transport_result')
                        if any(e['kind']=='transport_result' for e in events) else None,
                    original_files={f.name:dict(bytes=f.stat().st_size,sha256=sha(f.read_bytes())) for f in call.iterdir() if f.is_file()})
                ledger.append(row);calls.append(row)
                if req:examples.append((cap.get('input_tokens',0),cid,call,not received or not commit))
                if commit:parent=o.apply(parent,read(inp/'EVIDENCE.json'),q,commit['action'],commit['parent_sha256'])
            score=final['score'] if final else {}
            delta={k:score[k]-old['score'][k] for k in o.PRIMARY+('R','K','B','T')} if final else None
            def total(key):
                return sum((c['usage'] or {})[key] for c in calls) if calls and all((c['usage'] or {}).get(key) is not None for c in calls) else 0 if not calls else None
            nr=dict(base,role='TASK32_FRESH_OWNERS',status=init.get('status','UNSTARTED'),
                K_catalog=final['K_catalog'] if final else init.get('K'),**{k:score.get(k) for k in FIELDS},
                new_starts=sum(c['starts'] for c in calls),input_tokens=total('prompt_eval_count'),output_tokens=total('eval_count'),
                request_wall_seconds=sum(c['request_wall_seconds'] for c in calls) if all(c['request_wall_seconds'] is not None for c in calls) else None,
                construction_wall_seconds=init.get('construction_wall_seconds'),cost_scope='TASK32_OWNERS_ONLY',
                paired_delta=delta,paired_relation=relation(delta),agreement=p.agreement(final,old),failure=init.get('failure'),
                delivered=state['cells'].get(cid,{}).get('delivered',False))
            rows.append(nr);newrows[cid]=nr
            cell=work/'cells'/cid
            for fn in ('P0.json','SEAL.json','evaluation/RAW.json','evaluation/ACCEPTED.json','evaluation/SUPPORT.json','evaluation/CAPTURE.json','evaluation/REQUEST.json'):
                copy(cell/fn)
            if (cell/'consumer/RAW_RETURN.json').exists():
                returned=read(cell/'consumer/RAW_RETURN.json')
                put('cells/'+cid+'/CONSUMER_RECEIPT.json',dict(receipt=returned['receipt'],original_sha256=sha((cell/'consumer/RAW_RETURN.json').read_bytes()),ownership_equality=(cell/'SEAL.json').exists()))
        oldsel=o.choose(bindings['controls'][name+'__A'],bindings['controls'][name+'__B'])
        newsel=state['selections'].get(name,{})
        decisions[name]=dict(control=oldsel,new=newsel)
        for role,sel,pool in [('TASK31_SELECTED_ENDPOINT',oldsel,controlrows),('TASK32_SELECTED_ENDPOINT',newsel,newrows)]:
            chosen=sel.get('selected')
            row=dict(pool[name+'__'+chosen]) if chosen else dict(subject=name,status='NO_ENDPOINT')
            row.update(role=role,selection_reason=sel.get('reason'),new_starts=0,
                       cost_scope='REFERENCE_TO_CANDIDATE_ROW_NOT_ADDITIONAL_COST')
            rows.append(row)
    selected_examples=[]
    if examples:selected_examples=[examples[0],max(examples,key=lambda x:x[0])]+[r for r in examples if r[3]]
    for _,cid,call,_ in selected_examples:
        for fn in ('REQUEST.json','PARENT.json','QUESTION.json','EXPOSURE.json'):
            copy(call/fn,'examples/'+cid+'-'+call.name+'/'+fn)
    files['CALLS.jsonl']=b''.join(raw(r) for r in ledger)
    fields=sorted(set().union(*(r.keys() for r in rows)));table=io.StringIO(newline='')
    writer=csv.DictWriter(table,fieldnames=fields);writer.writeheader()
    for row in rows:writer.writerow({k:json.dumps(v,separators=(',',':')) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    files['RESULTS.csv']=table.getvalue().encode()
    put('DECISION.json',decisions);put('ACTIVITY.json',activity)
    put('CAMPAIGN_STATUS.json',{k:v for k,v in state.items() if k not in ('candidates','selections')})
    for fn in ('METHOD.json','EDITION.json','TOKENIZER.json','PROMPT_DIAGNOSTICS.json','SEMANTIC_CONTRACT.json'):copy(work/fn)
    for src in (work/'runtime-starts').glob('*.json'):copy(src)
    for fn in ('DECISION32_METHOD.json','DECISION32_INPUTS.json','DECISION32_QUALIFICATION.json','DECISION32_SOURCE.patch','DECISION32_PREIMAGES.json','PAGED_MODEL_LOCK.json'):
        copy(HERE/fn,'checks/'+fn)
    for fn in read(HERE/'DECISION32_METHOD.json')['changed_modules']:copy(HERE/fn,'changed_source/b6_q25_rc1/'+fn)
    copy(HERE.parent.parent/'b6_q25_rc1.py','changed_source/b6_q25_rc1.py')
    # Existing integration modules are included once to make renderer/state reconstruction explicit.
    for fn in ('occupied31.py','paged_evidence.py','paged_io.py'):copy(HERE/fn,'unchanged_source/b6_q25_rc1/'+fn)
    files['PROMPTS.txt']=(d.SYSTEM+'\n\n'+d.INSTRUCTION).encode()
    counts=dict(collections.Counter(r['paired_relation'] for r in newrows.values()))
    costs=dict(new_model_starts=activity['actual_new_model_starts'],input_tokens=sum(r.get('input_tokens') or 0 for r in newrows.values()),
               output_tokens=sum(r.get('output_tokens') or 0 for r in newrows.values()),
               known_request_wall_seconds=sum(r.get('request_wall_seconds') or 0 for r in newrows.values()),
               missing_usage_cells=[k for k,r in newrows.items() if r.get('input_tokens') is None],
               campaign_wall_seconds=state.get('ended',state['started'])-state['started'],
               money_cost='Not reported by provider; no monetary estimate fabricated')
    put('SUMMARY.json',dict(paired_relations=counts,costs=costs,new_rows=list(newrows.values())))
    lines=['# Task32 decision-evidence correction','',
        f"Outcome: {activity['status']}; {activity['complete_candidates']}/6 complete fresh ownership maps, {activity['delivered']}/6 genuine bind/full-evaluation deliveries.",
        f"New model starts {activity['actual_new_model_starts']}/752; binds {activity['binds']}/6; evaluations {activity['evaluations']}/6. Six historical catalogs, zero new catalogs, zero historical owner-prefix replay, zero CPU ownership optimization or R2.",'',
        'Pinned Qwen2.5-14B Q4_K_M; A=1730, B=2718. Every ownership map starts empty. Occupied-K construction, original validator/consumer/scorer and five-column selector are unchanged. Defaults and historical results are preserved.',
        'This is a combined representation-and-instruction experiment; it does not isolate a single field causal effect. Optional catalog roles and both NED definitions are explicit. Final K is occupied roles; lower K alone is not success.','',
        '| Candidate | Status | K catalog / occupied | SM | Static ICP | IFN | NED-5-20 | NED-R | Versus control | Starts |',
        '|---|---|---|---|---|---|---|---|---|---|']
    for cid,r in newrows.items():
        values=['unavailable' if r[k] is None else '%.9g'%r[k] for k in o.PRIMARY]
        lines.append('| '+' | '.join([cid,r['status'],str(r['K_catalog'])+' / '+str(r['K'])]+values+[r['paired_relation'],str(r['new_starts'])])+' |')
    lines+=['','Paired outcomes: '+json.dumps(counts)+'.','New cost: '+json.dumps(costs)+'.','',
        'RESULTS.csv is the single comparison table: all six historical controls, six new candidates and old/new selected endpoints. Endpoint rows reference candidate costs and add no starts. Historical cost columns describe only Task31 live suffixes; inherited older calls remain separate. Every metric includes R/K, B/T, TYPE sizes, singleton/cap counts and both out-of-band masses.',
        'DECISION.json retains stable-A ambiguity on tradeoffs, canonical agreement and the unchanged IFN-only dilution safeguard. No historical control substitutes for a failed new candidate. This bounded pilot does not establish best K, architecture accuracy, a ten-project reliability claim or default promotion.','',
        'Projection is semantically typed, not byte-lossless reconstruction of the old prompt. Every inherited source_facts string and incident nonself edge is retained. The full original views, identities, hashes, raw records, spans and source bindings remain in the separately saved private audit and immutable input bundle. Local fact-reference mappings are reversible. Unknown remains unknown; no dependencies are inferred.',
        'Prompt reconstruction: start with each original CATALOG and an empty owners map, sorted global TYPE handles and version 0. For CALLS.jsonl in call order, use its question and seed with shared inputs/<subject>/VIEW.json and decision32.owner_request; verify request/parent hashes, then apply only its committed literal delta. Saved exact first/maximum/failure examples provide independent anchors. Export checked reconstruction of every saved request.',
        'Focused semantic/literal-state checks and actual pinned-tokenizer comparisons were required before inference. Counts are diagnostic, not quality tuning. Original full request/transport arrays remain private; no past ZIPs or weights are embedded.',
        'Model resource release: '+str(state.get('resources_released'))+'. Colab permanent runtime deletion is a separate UI action, not established by this archive. Browser transfer and landed-copy verification are reported separately; a local path is not an attachment.']
    if state.get('failure'):lines+=['','Campaign failure: '+state['failure'],state.get('traceback','')]
    for cid,r in newrows.items():
        if r.get('failure'):lines+=['',cid+': '+r['failure']]
    files['REPORT.md']=('\n'.join(lines)+'\n').encode()
    files['MANIFEST.json']=raw(dict(files={n:dict(bytes=len(b),sha256=sha(b)) for n,b in files.items()}))
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for n,b in sorted(files.items()):z.writestr(n,b)
    return verify_archive(path)
