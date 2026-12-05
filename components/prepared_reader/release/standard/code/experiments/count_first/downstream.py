"""Reuse the ordinary R2 runner, with detached charged start/endpoint diagnostics."""
from pathlib import Path
from time import perf_counter
from .contract import raw,identity,decode,require
from experiments.boundary_planner.ledger import exact
from steerdec.v3_turbomq import canonical_json
from . import handoff

def observation_once(prepared,state,root):
    from experiments.service_count.report import observation
    key=identity(dict(state=state,view=prepared['metric_view']['evaluation_view_id'],observer='count-first-initial-final-v1'))
    directory=Path(root)/'display-diagnostics';directory.mkdir(parents=True,exist_ok=True)
    target=directory/(key+'.json');reservation=directory/(key+'.reserved.json')
    if target.exists():return decode(target.read_bytes())
    if reservation.exists():
        value=dict(status='UNAVAILABLE_INTERRUPTED_CHARGED',evaluation_charge=1)
    else:
        exact(reservation,raw(dict(state_id=state['state_id'],view_id=prepared['metric_view']['evaluation_view_id'],charge=1)))
        tick=perf_counter()
        try:
            value=observation(prepared,state);value.update(status='AVAILABLE',evaluation_charge=1)
            from fractions import Fraction
            value['Q_per_service']=str(Fraction(value['Q'])/len(prepared['snapshot']['input']['original']['context']['configuration']['service_ids']))
            incident={e for edge in prepared['snapshot']['input']['weighted_graph']['edges'] for e in (edge['a'],edge['b'])}
            value['isolate_owners']={a['entity_id']:a['service_id'] for a in state['assignments'] if a['entity_id'] not in incident}
        except Exception as exc:value=dict(status='UNAVAILABLE_EVALUATOR_FAILURE',reason=str(exc),evaluation_charge=1)
        value['seconds']=perf_counter()-tick
    exact(target,raw(value));return value

def report_results(registry,results,output):
    from steerdec import verifier_refinement as v
    rows=[]
    for item in results:
        bundle=item['bundle'];arm=bundle['settings']['arm'];name=arm['project'];state=item['state'];ar=item['root']
        # The acknowledged checkpoint is authoritative, including its timing scopes.
        if (Path(ar)/'campaign.jsonl').exists():_,state=v.read_journal(Path(ar)/'campaign.jsonl')
        prepared=registry['variants'][arm['variant_key']];p=state['projects'][name] if state else {};retained=p.get('states',[prepared['snapshot']['input']['original']['parent']])
        initial=observation_once(prepared,retained[0],ar);final=observation_once(prepared,retained[-1],ar)
        rounds=p.get('rounds',[]);stages=[s for r in rounds for s in r['stages']]
        tables=v.load_tables(ar,state,{}) if state else {}
        # Final recovery state is exported once; redundant checkpoints stay in Drive.
        exact(Path(ar)/'R2_TERMINAL_STATE.json',canonical_json(dict(state=state,failure=item['failure'])).encode())
        rows.append(dict(id=arm['id'],service_count=arm['service_count'],focus_k=6,seed=2718,
            status=p.get('status',(item['failure'] or {}).get('status','UNISSUED')),workflow_status=(state or {}).get('status'),failure=item['failure'],
            stop=(state or {}).get('stop') or p.get('status'),initial=initial,final=final,
            initial_state=retained[0],last_confirmed_state=retained[-1],endpoint_policy='last confirmed, never best',
            starts=p.get('new_starts',0),scans=p.get('fresh_scans',0),movements=p.get('edits',0),commits=p.get('commits',0),rounds=len(rounds),
            generated_rows=sum(t['domain_size'] for t in tables.values()),evaluated_rows=sum(len(t['candidates']) for t in tables.values()),
            rounds_evidence=rounds,
            input_tokens=sum(s['usage']['prompt_eval_count'] for s in stages) if all((s.get('usage') or {}).get('prompt_eval_count') is not None for s in stages) else None,
            output_tokens=sum(s['usage']['eval_count'] for s in stages) if all((s.get('usage') or {}).get('eval_count') is not None for s in stages) else None,
            timing_scopes={k:sum(s[k] for s in stages) if stages and all(s.get(k) is not None for s in stages) else None for k in ('provider_seconds','preparation_seconds','scan_seconds','validation_seconds')},
            timing_notice='provider, preparation, scan and validation stage scopes are separate; grammar/HTTP nested details must not be summed again'))
    result=dict(status='R2_RETURNED',rows=rows,logical_arms=registry['logical_arms'],ceilings=registry['totals'],
        actual={k:sum(r[k] for r in rows) for k in ('starts','scans','movements','commits')},
        diagnostic_reservations=sum(len(list((Path(i['root'])/'display-diagnostics').glob('*.reserved.json'))) for i in results))
    return decode(canonical_json(result).encode())

def execute(registry,root,output,resources,progress):
    from experiments.focus_k.runner import run_or_resume
    from experiments.service_count.runner import global_failure
    return run_or_resume(registry,root,output,resources=resources.r2,authorization=handoff.authorization(registry),progress=progress,
        adapter=handoff,reporter=report_results,global_failure=global_failure)
