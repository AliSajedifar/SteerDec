"""Eight fixed slots; inherited fsynced ledger, immutable objects and native transport."""
from pathlib import Path
import time
from experiments.semantic_feasible_hybrid.contract import identity,require
from experiments.boundary_planner.ledger import put,get,read,writer_lock,JournalWriter
from . import requests

def run(rows,root,resources,source_identity,*,slots=None,scripted=False,point=lambda _:None):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);path=root/'reading.jsonl'
    all_slots=requests.schedule(rows)
    require(slots is None or scripted,'OWNER_SCHEDULE_IMMUTABLE')
    schedule=all_slots if slots is None else [s for s in all_slots if s['slot'] in slots]
    claim=identity(dict(inputs=rows,source=source_identity,schedule=schedule,scripted=scripted))
    with writer_lock(path):
        recovered,state=read(path) if path.exists() else (None,None)
        if state:
            require(state['claim']==claim,'EXACT_REOPEN_BINDING')
            for s in state['steps'].values():
                for field in ('request','native','completion'):
                    if s.get(field):get(root,s[field])
            if state['closed']:return state
        with JournalWriter(path,recovered=recovered) as writer:
            if state is None:state=dict(claim=claim,steps={},closed=False,charges=0,preflight=None,failure=None,
                schedule=[s['slot'] for s in schedule],scripted=scripted,started=time.time())
            def save():writer.append('checkpoint',state)
            save()
            # A persisted reservation without completion is unknown and is never reissued.
            ambiguous=[sid for sid,s in state['steps'].items() if not s.get('completion')]
            if ambiguous:
                state.update(failure='UNKNOWN_AFTER_DISPATCH:'+','.join(ambiguous),closed=True,finished=time.time());save();return state
            try:
                state['preflight']=resources.preflight(dict(id='sem-read-2718',claim=claim),root,source_identity);save()
                for slot in schedule:
                    sid=slot['slot']
                    if sid in state['steps']:continue
                    req=slot['request'];receipt,grammar=resources.check(None,'SEM_READ_'+slot['condition'],req,None)
                    step=dict(project=slot['project'],condition=slot['condition'],request=put(root,req),native=put(root,receipt),
                        completion=None,dispatch_state='RESERVED_POSSIBLY_DISPATCHED',reserved_at=time.time())
                    state['steps'][sid]=step;state['charges']+=1;save();point('after_reservation')
                    completion=resources.complete(req,sid)
                    step.update(completion=put(root,completion),dispatch_state='RETURNED',finished_at=time.time());save();point('after_completion')
                    step['parse']=requests.parse(rows[slot['project']],completion);save()
                    if completion.get('integrity_failure'):
                        state['failure']='INFRASTRUCTURE_INTEGRITY_FAILURE:'+sid;break
                    # Invalid syntax or a non-stop response does not block independent healthy slots.
                state.update(closed=True,finished=time.time());save()
            except (Exception,KeyboardInterrupt) as exc:
                # Durable ambiguous reservation remains charged. Export can still read it.
                state.update(failure=type(exc).__name__+': '+str(exc));save();raise
    return state
