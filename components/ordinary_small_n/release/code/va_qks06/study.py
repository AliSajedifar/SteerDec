"""Bounded diagnostics and post-selection evaluation, separate from requests."""
import copy
import time
import traceback
from pathlib import Path
from va.common import read,raw,sha,require
from va import external_eval
from va_struct_core import core,storage
from va_struct_core import metric_contract
from . import CONDITION,policy,artifacts
from .baseline import event


def metric_context(ev,p0,parent):
    """Expected identities from the caller's bound evidence and sealed endpoint."""
    require(p0['arm'] in policy.PROFILES,'METRIC_PROFILE')
    require(p0['lineage']['method_sha256']==parent and p0['lineage']['descriptor_sha256']==ev['descriptor_sha256'],'METRIC_ENDPOINT_LINEAGE')
    require(p0['lineage']['condition']==CONDITION,'METRIC_ENDPOINT_CONDITION')
    return metric_contract.from_membership(ev,p0['validated_state']['assignments'],state_id=p0['validated_state']['state_id'],
        parent=parent,condition=CONDITION+'/'+p0['arm'],code_closure=external_eval.code_closure(),K=p0['k'])


def capture_metric(folder,ev,p0,parent):
    """No replay; preserve the return before metric checks or table assembly."""
    folder=Path(folder);require(not folder.exists(),'FRESH_EVALUATION_OCCURRENCE_REQUIRED');folder.mkdir(parents=True)
    condition=CONDITION+'/'+p0['arm']
    context=metric_context(ev,p0,parent)
    request=dict(state_id=p0['validated_state']['state_id'],condition=condition,parent=parent,
        evidence_id=ev['evidence_id'],assignment_sha256=sha(raw(p0['validated_state']['assignments'])))
    storage.publish(folder/'REQUEST.json',request);event(folder,kind='EVALUATOR_START',outcome='UNKNOWN_UNTIL_RETURN')
    state=dict(entered=False,returned=False,raw_preserved=False,accepted=False);start=time.monotonic()
    try:
        state['entered']=True
        payload=external_eval.measure(ev,p0['validated_state']['assignments'],state_id=request['state_id'],condition=condition,parent=parent)
        state['returned']=True
        storage.publish(folder/'RAW.json',payload)
        state['raw_preserved']=True
        # No payload fields are accessed until the raw return is committed.
        metric_contract.validate(payload,context)
        state['accepted']=True;state['evaluation_id']=payload['evaluation_id'];event(folder,kind='EVALUATOR_FINISH',status='ACCEPTED')
    except BaseException as exc:
        state['error']=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc());traceback.print_exc()
    state['wall_seconds']=time.monotonic()-start;storage.publish(folder/'RESULT.json',state)
    return state


def capture_metric_batch(plan):
    """Successor dispatch route: stop after the first capture/acceptance failure.

    This is distinct from the frozen Task06 launcher. Saved processing does not
    use this dispatch route and may inspect every already charged occurrence.
    """
    rows=[];stopped=False
    for item in plan:
        row=dict(occurrence_id=item['occurrence_id'],output=str(item['folder']))
        if stopped:
            row.update(status='UNSTARTED_DUE_TO_PRIOR_FAILURE',entered=False,returned=False,accepted=False)
        else:
            try:
                state=capture_metric(item['folder'],item['ev'],item['p0'],item['parent'])
                row.update(state,status='ACCEPTED' if state['accepted'] else 'FAILED')
            except Exception as exc:
                # If publication itself escaped, do not invent a known call count.
                row.update(status='FAILED',entered=None,returned=None,accepted=False,
                    error=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc()))
            stopped=not row['accepted']
        rows.append(row)
    return rows


def perturb(folder,source_root,pair):
    """One independent one-count decrement, one hierarchy; no consumer bind."""
    folder=Path(folder);require(not folder.exists(),'FRESH_DIAGNOSTIC_REQUIRED');folder.mkdir(parents=True)
    scoring_start=policy.COUNTS['pure_modularity_evaluations']
    source_root=Path(source_root);m=read(source_root/'METHOD.json')
    artifacts.authenticate(artifacts.source_files(source_root),True)
    graph=read(source_root/'GRAPH_INPUT.json');data=read(source_root/'DATA_CONTEXT.json')
    original_graph=core.affinity(graph['nodes'],graph['pairs']);changed=copy.deepcopy(graph)
    changed['pairs']=policy.decrement(graph['pairs'],pair)
    current=core.affinity(changed['nodes'],changed['pairs'])
    before_active={u for u,d in original_graph['degree'].items() if d>0};after_active={u for u,d in current['degree'].items() if d>0}
    state=dict(kind='DIAGNOSTIC_NOT_PUBLISHED_INPUT_P0',pair=list(pair[:2]),old_count=pair[2],new_count=pair[2]-1,
        removed_site_count=1,removed_affinity_weight=original_graph['W']-current['W'],old_W=original_graph['W'],new_W=current['W'],
        edge_topology_changed=set(original_graph['edges'])!=set(current['edges']),active_TYPEs_changed=sorted(before_active^after_active),
        original_graph_sha256=sha(raw(graph)),perturbed_graph_sha256=sha(raw(changed)),source_method_sha256=sha(raw(m)),
        entered=False,returned=False,validated=False,views={},status='STARTED')
    storage.publish(folder/'INPUT.json',dict(state,graph=changed));event(folder,kind='DIAGNOSTIC_BUILD_START',outcome='UNKNOWN_UNTIL_RETURN')
    start=time.monotonic()
    try:
        state['entered']=True
        bank=core.build(changed['nodes'],changed['pairs'],changed['typed'],changed['cap'],timeout_seconds=120)
        state['returned']=True;storage.publish(folder/'RAW_BANK.json',bank)
        for profile in policy.PROFILES:
            view=policy.derive(bank,changed,profile)
            for cut in view['cuts']:storage.host_validate(data,cut)
            storage.publish(folder/(profile+'.json'),view);state['views'][profile]=dict(K=view['selected']['K'],partition_identity=view['selected']['partition_identity'],view_sha256=sha(raw(view)))
        state['validated']=True;state['status']='COMPLETE';event(folder,kind='DIAGNOSTIC_BUILD_FINISH',status='PASS')
    except BaseException as exc:
        state['status']='UNSUPPORTED' if 'UNSUPPORTED' in str(exc) else 'FAILED'
        state['error']=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc());traceback.print_exc()
    state['pure_policy_and_saved_validation_modularity_evaluations']=policy.COUNTS['pure_modularity_evaluations']-scoring_start
    state['core_cut_modularity_evaluations']=10 if state['returned'] else None
    state['wall_seconds']=time.monotonic()-start;storage.publish(folder/'RESULT.json',state)
    return state
