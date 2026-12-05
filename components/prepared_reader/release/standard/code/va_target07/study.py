"""Task07 metric capture, fail-fast dispatch and saved-only processing."""
import time
import traceback
from pathlib import Path
from va.common import raw,read,sha,require
from va import external_eval
from va_struct_core import metric_contract,storage
from . import CONDITION,PROFILE
from .baseline import event


def metric_context(ev,p0,parent):
    require(p0['arm']==PROFILE and p0['lineage']['condition']==CONDITION,'TARGET_METRIC_CONDITION')
    require(p0['lineage']['method_sha256']==parent and p0['lineage']['descriptor_sha256']==ev['descriptor_sha256'],'TARGET_METRIC_LINEAGE')
    return metric_contract.from_membership(ev,p0['validated_state']['assignments'],state_id=p0['validated_state']['state_id'],
        parent=parent,condition=CONDITION+'/'+PROFILE,code_closure=external_eval.code_closure(),K=p0['k'])


def capture(folder,ev,p0,parent):
    folder=Path(folder);require(not folder.exists(),'FRESH_EVALUATION_OCCURRENCE_REQUIRED')
    context=metric_context(ev,p0,parent);folder.mkdir(parents=True)
    storage.publish(folder/'REQUEST.json',dict(context=context,parent=parent,condition=CONDITION+'/'+PROFILE,
        assignment_sha256=sha(raw(p0['validated_state']['assignments'])),P0_sha256=sha(raw(p0))))
    state=dict(entered=False,returned=False,raw_preserved=False,accepted=False)
    start=time.monotonic();cpu=time.process_time()
    try:
        event(folder,kind='EVALUATOR_START',outcome='UNKNOWN_UNTIL_RETURN');state['entered']=True
        payload=external_eval.measure(ev,p0['validated_state']['assignments'],state_id=context['binding']['state_id'],
            condition=CONDITION+'/'+PROFILE,parent=parent)
        state['returned']=True;event(folder,kind='EVALUATOR_RETURN')
        storage.publish(folder/'RAW.json',payload);state['raw_preserved']=True
        event(folder,kind='RAW_CAPTURED',sha256=sha(raw(payload)))
        accepted=metric_contract.validate(payload,context)
        storage.publish(folder/'ACCEPTED.json',accepted);state.update(accepted=True,evaluation_id=payload['evaluation_id'])
        event(folder,kind='EVALUATOR_ACCEPTED',evaluation_id=payload['evaluation_id'])
    except BaseException as exc:
        state['error']=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc());traceback.print_exc()
    state.update(wall_seconds=time.monotonic()-start,process_cpu_seconds=time.process_time()-cpu)
    storage.publish(folder/'RESULT.json',state)
    return state


def saved(folder,ev,p0,parent,successor=None):
    """Validate captured bytes without dispatch; never replace live status."""
    folder=Path(folder);context=metric_context(ev,p0,parent)
    request=read(folder/'REQUEST.json');require(request['context']==context and request['P0_sha256']==sha(raw(p0)),'SAVED_EXPECTED_REQUEST')
    payload=read(folder/'RAW.json');receipt=metric_contract.validate(payload,context)
    live=read(folder/'RESULT.json')
    require(live['returned'] and live['raw_preserved'],'SAVED_CAPTURE_REQUIRED')
    if live['accepted']:
        require(read(folder/'ACCEPTED.json')==receipt,'SAVED_ACCEPTANCE_IDENTITY')
    else:
        require(successor is not None,'DETACHED_SUCCESSOR_REQUIRED')
        storage.publish(Path(successor)/'RESULT.json',dict(original_live=live,saved_acceptance=receipt,new_evaluator_calls=0))
    return dict(live_accepted=live['accepted'],saved_accepted=True,evaluation_id=payload['evaluation_id'],new_evaluator_calls=0)


def capture_batch(plan):
    rows=[];stopped=False;seen={}
    for item in plan:
        row=dict(occurrence_id=item['occurrence_id'],role=item.get('role'),output=str(item['folder']))
        key=(item['parent'],sha(raw(item['p0']['validated_state']['assignments'])))
        if stopped:
            row.update(status='UNSTARTED_DUE_TO_PRIOR_FAILURE',entered=False,accepted=False)
        else:
            try:
                if key in seen:
                    row.update(status='SAME_ENDPOINT_CROSS_REFERENCE',reference=seen[key],entered=False,accepted=True)
                elif Path(item['folder']).exists():
                    r=saved(item['folder'],item['ev'],item['p0'],item['parent'])
                    row.update(r,status='ACCEPTED_SAVED_REUSE',entered=False,accepted=True)
                else:
                    r=capture(item['folder'],item['ev'],item['p0'],item['parent'])
                    row.update(r,status='ACCEPTED' if r['accepted'] else 'FAILED')
                if row['accepted']:seen[key]=item['occurrence_id']
            except BaseException as exc:
                row.update(status='FAILED',entered=None,accepted=False,error=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc()))
            stopped=not row['accepted']
        rows.append(row)
    return rows
