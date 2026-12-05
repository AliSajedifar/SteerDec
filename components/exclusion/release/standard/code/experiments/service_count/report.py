"""Detached result bank: all scheduled endpoints, never a selected checkpoint."""
from pathlib import Path
from fractions import Fraction
from collections import Counter
from itertools import combinations
import csv,io,json,html,time,zipfile
from steerdec.weighted_pair_export import raw_json,sha
from steerdec.v3_turbomq import fingerprint
from steerdec.weighted_representation import measure_weighted,require
from steerdec.weighted_episode_protocol import load_input
from steerdec.pilot_journal import state_from_dict
from steerdec.frozen_six_report import view_for,unavailable
from steerdec.postrun_evaluation import evaluate,raw_delta
from steerdec.postrun_lexical_report import site_accounting
from steerdec.vgr_delivery import export as export_arm
from steerdec import verifier_refinement as v
from steerdec.study_progress import event,operation
from experiments.focus_k.runner import exact

METRICS=('SM','ICP','IFN','NED')

def observation(prepared,state,metric=None):
    c,_=load_input(prepared['snapshot']['input']);view=view_for(prepared['metric_view'])
    checked=state_from_dict(state,c.graph.config,c.graph.preparation_id)
    weighted=measure_weighted(c.graph,checked)
    metric=metric if metric is not None else evaluate(view,state)
    owners={a['entity_id']:a['service_id'] for a in state['assignments']}
    services=[];membership=[owners[e] for e in view.config.entity_ids];sizes=Counter(membership)
    for s in c.graph.config.service_ids:
        entities=sorted(e for e in owners if owners[e]==s)
        components=[x.component_id for x in c.graph.config.components if owners[x.entity_ids[0]]==s]
        calls=view.calls
        services.append(dict(service=s,entity_ids=entities,component_ids=components,entity_count=len(entities),component_count=len(components),
            weighted={k:str(x) if isinstance(x,Fraction) else x for k,x in weighted['services'][s].items()},
            directed_internal_sites=None if calls is None else sum(membership[i]==membership[j]==s for i,j in calls),
            directed_outgoing_sites=None if calls is None else sum(membership[i]==s and membership[j]!=s for i,j in calls),
            directed_incoming_sites=None if calls is None else sum(membership[j]==s and membership[i]!=s for i,j in calls),
            interface_targets=None if calls is None else sorted({view.config.entity_ids[j] for i,j in calls if membership[j]==s and membership[i]!=s})))
    accounting=site_accounting(view,state)
    accounting.pop('added_sites',None) # no unauthenticated source-origin zeros
    accounting.update(IFN_numerator=None if view.calls is None else len({(membership[j],j) for i,j in view.calls if membership[i]!=membership[j]}),
        actual_nonempty_services=len(sizes),NED_in_band_entities=sum(n for n in sizes.values() if 5<=n<=20),
        NED_out_of_band_entities=sum(n for n in sizes.values() if not 5<=n<=20),total_entities=len(owners))
    return dict(state=state,Q=str(weighted['q']),Q_per_service=str(weighted['q']/c.graph.config.k),
        metrics=metric,services=services,accounting=accounting,view_id=view.identity)

def compare(rows):
    groups={}
    for r in rows:groups.setdefault((r['project'],r['block'],r['seed'],r['replicate']),[]).append(r)
    result=[]
    for key,arms in groups.items():
        pairs=[]
        for a,b in combinations(arms,2):
            rel={}
            for m in METRICS:
                x,y=a['diagnostics'][m]['value'],b['diagnostics'][m]['value']
                rel[m]=dict(raw_b_minus_a=None if x is None or y is None else y-x,
                    relation='unavailable' if x is None or y is None else 'tie' if x==y else
                    'b_better' if (y>x if m=='SM' else y<x) else 'a_better')
            labels=[v['relation'] for v in rel.values()]
            pairs.append(dict(a=a['id'],b=b['id'],metrics=rel,
                dominance='unavailable' if 'unavailable' in labels else 'tie' if set(labels)=={'tie'} else
                'b_dominates' if 'a_better' not in labels else 'a_dominates' if 'b_better' not in labels else 'tradeoff'))
        complete=[a for a in arms if all(a['diagnostics'][m]['value'] is not None for m in METRICS)]
        dominated={p['a'] if p['dominance']=='b_dominates' else p['b'] for p in pairs if p['dominance'] in ('a_dominates','b_dominates')}
        best={}
        for m in METRICS:
            eligible=[a for a in arms if a['diagnostics'][m]['value'] is not None]
            val=(max if m=='SM' else min)((a['diagnostics'][m]['value'] for a in eligible),default=None)
            best[m]=dict(value=val,arm_ids=[a['id'] for a in eligible if a['diagnostics'][m]['value']==val])
        result.append(dict(group=key,pairs=pairs,observed_nondominated=[a['id'] for a in complete if a['id'] not in dominated],
            incomplete_metric_arms=[a['id'] for a in arms if a not in complete],metric_specific_best=best))
    return result

def csv_body(rows):
    columns=list(dict.fromkeys(k for r in rows for k in r));stream=io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader()
    writer.writerows({k:json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in rows)
    return stream.getvalue().encode()

def compact(payload,target):
    unique={};aliases={};seen={}
    for n,b in sorted(payload.items()):
        h=sha(b)
        if h in seen:aliases[n]=seen[h]
        else:unique[n]=b;seen[h]=n
    manifest=dict(schema='steerdec-service-response-report-v1',aliases=aliases,
        files={n:dict(bytes=len(b),sha256=sha(b)) for n,b in unique.items()})
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for n,b in unique.items():z.writestr(n,b)
        z.writestr('MANIFEST.json',raw_json(manifest))
    return dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target.read_bytes()))

def read_bank(path):
    with zipfile.ZipFile(path) as z:
        mf=json.loads(z.read('MANIFEST.json'))
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'RESULT_BANK_MEMBER_IDENTITY')
        return json.loads(z.read(mf.get('aliases',{}).get('RESULT_BANK.json','RESULT_BANK.json')))

def figures(rows,trajectories):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out={}
    for metric in (*METRICS,'Q','Q_per_service'):
        fig,ax=plt.subplots(figsize=(7,3.5))
        for phase,style in [('P0','o--'),('final','s-')]:
            values=[]
            for r in rows:
                value=r[phase+'_metrics'][metric]['value'] if metric in METRICS else r[phase+'_'+metric]
                values.append(float('nan') if value is None else float(Fraction(str(value))))
            ax.plot([r['service_count'] for r in rows],values,style,label=phase)
        ax.set_xlabel('Service count S (focus F held fixed)');ax.set_ylabel(metric)
        ax.set_title(metric+(' (higher is better)' if metric=='SM' else ' (lower is better)' if metric in METRICS else ' (descriptive; no count selection)'))
        ax.set_xticks([r['service_count'] for r in rows]);ax.grid(alpha=.25);ax.legend()
        for r in rows:
            if r['technical_stop'] or any(r['final_metrics'][m]['value'] is None for m in METRICS):
                ax.text(r['service_count'],.02,'technical / unavailable',rotation=90,fontsize=6,transform=ax.get_xaxis_transform())
        buf=io.BytesIO();fig.savefig(buf,format='png',dpi=120,bbox_inches='tight');plt.close(fig);out['plots/'+metric+'.png']=buf.getvalue()
    for metric in ('Q',*METRICS):
        fig,axes=plt.subplots(1,2,figsize=(9,3))
        for aid,points in trajectories.items():
            for ax,key in zip(axes,('movements','round')):
                ax.step([p[key] for p in points],[float(Fraction(p['Q'])) if metric=='Q' else p['metrics'][metric]['value'] for p in points],where='post',label=aid)
                ax.set_xlabel('Confirmed '+key);ax.set_ylabel(metric);ax.grid(alpha=.2)
        axes[-1].legend(fontsize=5);buf=io.BytesIO();fig.savefig(buf,format='png',dpi=120,bbox_inches='tight');plt.close(fig);out['plots/trajectory_'+metric+'.png']=buf.getvalue()
    return out

def report(plan,results,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True);started=time.perf_counter()
    event('reporting',phase='REPORTING',task='All-arm endpoint and trajectory bank',report_state='BUILDING')
    payload={};rows=[];trajectories={};states_bank={};metric_seconds=0
    for item in results:
        b=item['bundle'];a=b['settings']['arm'];ar=item['root'];state=item['state'];failure=item['failure'];name=a['project']
        d=plan['variants'][a['variant_key']];p=state['projects'][name] if state else {};rounds=p.get('rounds',[])
        event('arm_report',current=a['id'],task='Reporting P0 and last confirmed endpoint')
        # Reuse the explicitly permitted preparation P0 measurement; never score
        # it again merely because an arm closed or the notebook was reopened.
        initial=plan.get('initial_observations',{}).get(a['variant_key'])
        if initial:
            key=fingerprint(dict(project=name,state=initial['state'],view=d['metric_view']['evaluation_view_id'],implementation=d['metric_view']['implementation']))
            target=ar/'metrics'/(key+'.json')
            target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists():exact(target,raw_json(initial['metrics']))
        part=export_arm(b,ar,output/a['id'],state,failure,collect=True)
        payload.update({'arms/'+a['id']+'/'+n:raw for n,raw in part.items()})
        for path in ar.rglob('*'):
            rel=path.relative_to(ar).as_posix()
            if path.is_file() and (rel.startswith('checkpoints/') or rel in ('campaign.jsonl','claim.json','STARTED.json','UNAVAILABLE.json','runtime.json')):
                payload['arms/'+a['id']+'/durable/'+rel]=path.read_bytes()
        mp=json.loads(part['METRICS.json'])['projects'][name];records={}
        retained=p.get('states',[d['snapshot']['input']['original']['parent']])
        for s in retained:
            sid=s['state_id'];cache=ar/'response-observations'/(fingerprint(dict(state=s,view=d['metric_view']['evaluation_view_id'],reporter=sha(Path(__file__).read_bytes())))+'.json')
            cache.parent.mkdir(parents=True,exist_ok=True)
            tick=time.perf_counter()
            if cache.exists():rec=json.loads(cache.read_bytes())
            elif sid==d['original_P0_id'] and a['variant_key'] in plan.get('initial_observations',{}):rec=plan['initial_observations'][a['variant_key']]
            else:rec=observation(d,s,mp['rows'].get(sid) if state and state['status']=='COMPLETE' else None)
            if not cache.exists():exact(cache,raw_json(rec))
            metric_seconds+=time.perf_counter()-tick;records[sid]=rec
        first,last=records[retained[0]['state_id']],records[retained[-1]['state_id']]
        stages=[s for r in rounds for s in r['stages']];tables=v.load_tables(ar,state,{}) if state else {}
        stop=(state or {}).get('stop') or p.get('status') or (failure or {}).get('status','UNISSUED')
        from steerdec.study_progress import NORMAL
        technical=bool(failure or stop not in NORMAL)
        row=dict(**a,status=p.get('status',(failure or {}).get('status','UNISSUED')),technical_stop=technical,stop_reason=stop,failure=failure,
            endpoint_policy='last_confirmed_state',actual_nonempty_services=last['accounting']['actual_nonempty_services'],
            P0_state_id=retained[0]['state_id'],last_confirmed_state_id=retained[-1]['state_id'],validity=last['metrics']['validity'],
            P0_Q=first['Q'],final_Q=last['Q'],exact_gain=str(Fraction(last['Q'])-Fraction(first['Q'])),
            P0_Q_per_service=first['Q_per_service'],final_Q_per_service=last['Q_per_service'],
            P0_metrics={m:first['metrics'][m] for m in METRICS},final_metrics={m:last['metrics'][m] for m in METRICS},
            diagnostics={m:last['metrics'][m] for m in METRICS},raw_changes=raw_delta(first['metrics'],last['metrics']),
            rounds=len(rounds),commits=p.get('commits',0),movements=p.get('edits',0),starts=p.get('new_starts',0),scans=p.get('fresh_scans',0),
            raw_rows=sum(t['domain_size'] for t in tables.values()),evaluated_rows=sum(len(t['candidates']) for t in tables.values()),
            admissible_rows=sum(sum(bool(x.get('admissible')) for x in t['candidates']) for t in tables.values()),
            source_native_statuses=[{k:s.get(k) for k in ('name','status','sizing','ordinary_schema_status','provider_status','capacity','output_contract')} for s in stages])
        for field in ('round_seconds','provider_seconds','preparation_seconds','grammar_seconds','scan_seconds','validation_seconds'):
            scope=rounds if field=='round_seconds' else stages
            row[field]=sum(s[field] for s in scope) if scope and all(s.get(field) is not None for s in scope) else None
        for field,key in (('input_tokens','prompt_eval_count'),('output_tokens','eval_count')):
            row[field]=sum(s['usage'][key] for s in stages) if stages and all(isinstance(s.get('usage'),dict) and s['usage'].get(key) is not None for s in stages) else None
        completions=[json.loads(part[s['completion']['member']]) for s in stages if s.get('completion')]
        http=[c.get('elapsed_generation_transport_seconds') for c in completions]
        row['http_seconds']=sum(http) if http and len(http)==len(stages) and all(x is not None for x in http) else None
        points=[dict(round=0,movements=0,starts=0,state_id=retained[0]['state_id'],Q=first['Q'],metrics=first['metrics'],operation=None)]
        moves=starts=0
        for r in rounds:
            starts+=sum(s.get('reservation_status')=='RESERVED' for s in r['stages']);commit=r.get('commit')
            sid=commit['child']['state_id'] if commit else points[-1]['state_id']
            if commit:moves=commit['receipt']['verification']['edit_count']
            point=dict(round=r['number'],movements=moves,starts=starts,state_id=sid,Q=records[sid]['Q'],metrics=records[sid]['metrics'],
                operation=commit,stage_statuses=[s['status'] for s in r['stages']])
            if commit:
                before=records[points[-1]['state_id']];after=records[sid]
                oldowners={x['entity_id']:x['service_id'] for x in before['state']['assignments']}
                point['verified_entity_movements']=[dict(entity=x['entity_id'],source=oldowners[x['entity_id']],target=x['service_id']) for x in after['state']['assignments'] if oldowners[x['entity_id']]!=x['service_id']]
                point['per_service_effects']=[dict(service=x['service'],before=before['services'][i]['weighted'],after=x['weighted']) for i,x in enumerate(after['services'])]
                point['raw_metric_changes']=raw_delta(before['metrics'],after['metrics'])
            points.append(point)
        key=dict(project=name,data_identity=plan['projects'][name]['source_identity'],P0_recipe=a['P0_recipe'],
            service_count=a['service_count'],focus_k=a['focus_k'],P0=first['state']['state_id'],model=a['model_profile_identity'],
            runtime=fingerprint(plan['blocks'][a['block']]['runtime_profile']),algorithm=plan['blocks'][a['block']]['algorithm'],
            seed=a['seed'],replicate=a['replicate'],budgets=plan['spec']['limits'],evidence_policy=plan['blocks'][a['block']]['source_semantics'])
        row.update(result_bank_key=fingerprint(key),result_bank_dimensions=key,raw_evidence_prefix='arms/'+a['id']+'/')
        rows.append(row);trajectories[a['id']]=points;states_bank[a['id']]=records
    analysis=compare(rows)
    bank=dict(schema='steerdec-service-count-result-bank-v1',run_id=plan['run_id'],arms=rows,states=states_bank,trajectories=trajectories,relations=analysis,
        interpretation='One-project/single-seed development response surface. No best-S truth, selector validation, automatic promotion or causal LLM explanation. Future methods need separate confirmation.',
        cost_scopes='Sequential ascending arm order and shared runtime/warm caches. Provider includes metadata/transport; HTTP is nested. Preparation includes native; timers must not be summed across nesting.',
        actual=dict(starts=sum(r['starts'] for r in rows),scans=sum(r['scans'] for r in rows),movements=sum(r['movements'] for r in rows)))
    payload.update({'RESULT_BANK.json':raw_json(bank),'ENDPOINTS.csv':csv_body(rows),'PAIRWISE.json':raw_json(analysis),'PLAN.json':raw_json(plan),
        'TRAJECTORIES.json':raw_json(trajectories),'MEMBERSHIPS_AND_STATISTICS.json':raw_json(states_bank)})
    try:payload.update(figures(rows,trajectories))
    except Exception as exc:payload['PLOTS_UNAVAILABLE.json']=raw_json(dict(status='PLOT_EXPORT_FAILED',error=type(exc).__name__+': '+str(exc)))
    cols=['service_count','focus_k','seed','actual_nonempty_services','status','stop_reason','P0_Q','final_Q','exact_gain','final_Q_per_service','rounds','commits','movements','starts','scans']
    md='# Service-count empirical response surface\n\n'+bank['interpretation']+'\n\n'+bank['cost_scopes']+'\n\n'
    md+='| '+' | '.join(cols)+' |\n| '+' | '.join('---' for _ in cols)+' |\n'
    md+=''.join('| '+' | '.join(str(r[c]) for c in cols)+' |\n' for r in rows)
    md+='\nAll P0/final metrics, raw changes, metric-specific best values, observed nondominated sets, memberships, operations, source/native outcomes and unavailable values are in RESULT_BANK.json and the CSV. Differences describe verified movements and static boundary accounting; no counterfactual endpoint or causal model reasoning is inferred.\n'
    payload['REPORT.md']=md.encode()
    table='<table><tr>'+''.join('<th>'+html.escape(c)+'</th>' for c in cols)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(r[c]))+'</td>' for c in cols)+'</tr>' for r in rows)+'</table>'
    payload['REPORT.html']=('<!doctype html><html lang="en"><meta charset="utf-8"><title>Service-count response surface</title><style>body{font-family:Arial;margin:2em}td,th{padding:.4em;border:1px solid #ddd}table{border-collapse:collapse}img{max-width:100%}</style><h1>Service-count empirical response surface</h1><p>'+bank['interpretation']+'</p>'+table+'<p>'+bank['cost_scopes']+'</p>'+''.join('<img src="'+n+'" alt="'+n+'">' for n in payload if n.startswith('plots/'))+'</html>').encode()
    for n,b in payload.items():
        if n in ('REPORT.md','REPORT.html','RESULT_BANK.json','ENDPOINTS.csv','PAIRWISE.json','TRAJECTORIES.json','MEMBERSHIPS_AND_STATISTICS.json') or n.startswith('plots/'):
            p=output/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
    payload['REPORT_TIMING.json']=raw_json(dict(report_before_packaging_seconds=time.perf_counter()-started,observation_projection_seconds=metric_seconds,
        nested_scopes=True,packaging_seconds_location='PACKAGING_RECEIPT.json beside archive'))
    # Setup is shared by identity, never by scientific state. Preserve its actual
    # runtime, readiness and accounting observations once in the returned bank.
    for p in output.rglob('*'):
        if p.is_file() and (p.parent==output or p.is_relative_to(output/'tokenizer') or p.is_relative_to(output/'readiness')) and p.suffix in ('.json','.jsonl','.log') and p.name not in payload:
            payload['shared-setup/'+p.relative_to(output).as_posix()]=p.read_bytes()
    tick=time.perf_counter();target=output/'report_for_chatgpt.zip'
    with operation('Content-addressing and exporting all-arm evidence',phase='ARCHIVE EXPORT'):
        result=compact(payload,target)
    (output/'PACKAGING_RECEIPT.json').write_bytes(raw_json(dict(seconds=time.perf_counter()-tick,**result)))
    event('report_saved',task='All-arm response surface saved',phase='REPORTING',report_state='SAVED',artifact_path=result['path'],artifact_bytes=result['bytes'])
    return dict(status='SERVICE_COUNT_STUDY_RETURNED',actual=bank['actual'],arms=rows,review=result)
