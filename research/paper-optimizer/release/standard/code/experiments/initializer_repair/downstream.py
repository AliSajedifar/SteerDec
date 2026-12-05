"""Reuse the ordinary R2 runner, with detached charged start/endpoint diagnostics."""
from pathlib import Path
from time import perf_counter
from .contract import raw,identity,decode,require
from experiments.boundary_planner.ledger import exact
from steerdec.v3_turbomq import canonical_json
from . import handoff
from .usage import project as usage_project
from .runner import integrity_failure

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
        # One shared state/view cache covers P0, aliases and confirmed rounds.
        common_root=Path(ar).parent.parent
        observed={s['state_id']:observation_once(prepared,s,common_root) for s in retained}
        initial=observed[retained[0]['state_id']];final=observed[retained[-1]['state_id']]
        rounds=p.get('rounds',[]);stages=[s for r in rounds for s in r['stages']]
        tables=v.load_tables(ar,state,{}) if state else {}
        # Final recovery state is exported once; redundant checkpoints stay in Drive.
        exact(Path(ar)/'R2_TERMINAL_STATE.json',canonical_json(dict(state=state,failure=item['failure'])).encode())
        projection=usage_project(stages)
        points=[dict(round=0,state_id=retained[0]['state_id'],observation=initial,movements=0,entity_movements=[])]
        for r in rounds:
            commit=r.get('commit');sid=commit['child']['state_id'] if commit else points[-1]['state_id']
            previous=observed[points[-1]['state_id']];current=observed[sid]
            before={a['entity_id']:a['service_id'] for a in previous.get('state',{}).get('assignments',[])}
            moved=[dict(entity=a['entity_id'],source=before[a['entity_id']],target=a['service_id']) for a in current.get('state',{}).get('assignments',[]) if a['entity_id'] in before and before[a['entity_id']]!=a['service_id']]
            points.append(dict(round=r['number'],state_id=sid,observation=current,entity_movements=moved,
                movements=commit['receipt']['verification']['edit_count'] if commit else points[-1]['movements'],operation=commit))
        rows.append(dict(id=arm['id'],role=arm['role'],generation_profile='R2-UF6',service_count=arm['service_count'],focus_k=6,seed=2718,
            status=p.get('status',(item['failure'] or {}).get('status','UNISSUED')),workflow_status=(state or {}).get('status'),failure=item['failure'],
            stop=(state or {}).get('stop') or p.get('status'),initial=initial,final=final,
            initial_state=retained[0],last_confirmed_state=retained[-1],endpoint_policy='last confirmed, never best',
            starts=p.get('new_starts',0),scans=p.get('fresh_scans',0),movements=p.get('edits',0),commits=p.get('commits',0),rounds=len(rounds),
            generated_rows=sum(t['domain_size'] for t in tables.values()),evaluated_rows=sum(len(t['candidates']) for t in tables.values()),
            rounds_evidence=rounds,confirmed_trajectory=points,
            input_tokens=projection['tokens']['input_tokens']['total'],
            output_tokens=projection['tokens']['output_tokens']['total'],usage_projection=projection,
            timing_scopes={k:sum(s[k] for s in stages) if stages and all(s.get(k) is not None for s in stages) else None for k in ('provider_seconds','preparation_seconds','scan_seconds','validation_seconds')},
            timing_notice='provider, preparation, scan and validation stage scopes are separate; grammar/HTTP nested details must not be summed again'))
    result=dict(status='R2_RETURNED',rows=rows,logical_arms=registry['logical_arms'],ceilings=registry['totals'],
        actual={k:sum(r[k] for r in rows) for k in ('starts','scans','movements','commits')},
        diagnostic_reservations=sum(len(list((r/'display-diagnostics').glob('*.reserved.json'))) for r in {Path(i['root']).parent.parent for i in results}),
        diagnostic_reservation_scope='Shared study state/view cache, including already charged initializer P0 observations; do not add again')
    return decode(canonical_json(result).encode())

def execute(registry,root,output,resources,progress):
    from experiments.focus_k.runner import run_or_resume
    return run_or_resume(registry,root,output,resources=resources.r2,authorization=handoff.authorization(registry),progress=progress,
        adapter=handoff,reporter=report_results,global_failure=lambda state,failure: shared_failure(state,failure,root))


def shared_failure(state,failure,root):
    """Coordinator-only scope classification; no change to R2's acceptance.

    A completed local HTTP/provider error does not suppress an independent
    sibling. Missing charged completions, identity contradictions, setup and
    unknown failures remain blocking. Original stage statuses are preserved.
    """
    if failure:return True
    if not state:return False
    stages=[s for p in state.get('projects',{}).values() for r in p.get('rounds',[]) for s in r.get('stages',[])]
    for s in stages:
        if s.get('status') in ('AMBIGUOUS_NOT_REISSUED','RESERVED','SCANNING'):return True
        if s.get('reservation_status')=='RESERVED' and not s.get('completion'):return True
    stop=state.get('stop')
    if not stop:return False
    if stop=='NATIVE_ENFORCEMENT_FAILURE':
        reasons=[r.get('failure','') for p in state['projects'].values() for r in p.get('rounds',[]) if r.get('failure')]
        return not reasons or not all(x.startswith(('context_memory_exclusion_horizon_exceeded','NATIVE_SCOPE_LIMIT','TRANSPORT_GRAMMAR_JSON_CAP_BEFORE_RESERVATION:')) for x in reasons)
    if stop=='INFRASTRUCTURE_FAILURE':
        from steerdec import verifier_refinement as v
        blocked=[s for s in stages if s.get('status')=='PROVIDER_FAILURE']
        if not blocked:return True
        ar=Path(root)/state['binding']['arm']['id']
        for s in blocked:
            if not s.get('completion'):return True
            details=v.get(ar,s['completion'])
            completion=dict(status=s.get('provider_status',''),details=details)
            if integrity_failure(completion):return True
            if not (details.get('response_received') is True or details.get('http_status') is not None):return True
        return False
    if stop=='RECOVERED_NO_REDISPATCH':return False # charged ambiguity was checked above
    return True
