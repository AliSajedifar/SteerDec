"""Exact failed-attempt binding; replacement is never a patch."""
import re
from .contract import raw,sha,identity,require,validate_joint

def diagnostics(validation):
    """Lossless factoring of repeated error messages; order and exact paths survive."""
    messages=[];positions={};occurrences=[]
    for error in validation.get('errors',[]):
        message={k:v for k,v in error.items() if k!='path'};key=identity(message)
        if key not in positions:positions[key]=len(messages);messages.append(message)
        match=re.fullmatch(r'\$\.services\[(\d+)\]\.members\[(\d+)\]',error['path'])
        path=[int(x) for x in match.groups()] if match else error['path']
        occurrences.append([positions[key],path])
    result=dict(error_encoding='Each [message_index,path] reconstructs one error in original order. A path [s,m] means $.services[s].members[m]; otherwise path is exact text. Merge message with reconstructed path.',
        error_messages=messages,error_occurrences=occurrences,
        **{k:validation.get(k) for k in ('not_checked','load_view','missing','duplicates')})
    require([dict(messages[i],path=f'$.services[{p[0]}].members[{p[1]}]' if isinstance(p,list) else p)
             for i,p in occurrences]==validation.get('errors',[]),'LOSSLESS_EXACT_ERRORS')
    return result

def bind(plan,source,prior_request,raw_response,validation):
    require(validation==validate_joint(raw_response,plan) and validation['repairable'] and not validation['mechanically_valid'],'FAILED_VALIDATION_REQUIRED')
    value=dict(project=plan['project'],plan_identity=identity(plan),evidence_identity=plan['joint_evidence']['identity'],
        source_identity=source,prior_request_identity=identity(prior_request),raw_plan_sha256=sha(raw_response.encode()),
        parsed_plan_identity=identity(validation.get('joint_response')),validation_identity=identity(validation),
        raw_plan=raw_response,parsed_plan=validation.get('joint_response'),
        diagnostics=diagnostics(validation))
    value['identity']=identity(value);return value

def verify(tx,plan,source,prior_request,raw_response,validation):
    require(tx==bind(plan,source,prior_request,raw_response,validation),'STALE_REPLACEMENT_BINDING')
    return tx

def apply(body,plan,tx,source,prior_request,raw_response,validation):
    verify(tx,plan,source,prior_request,raw_response,validation)
    result=validate_joint(body,plan);before=validation.get('derived_assignment',{});after=result.get('derived_assignment',{})
    changed=[k for k in plan['components'] if before.get(k)!=after.get(k)]
    result.update(replacement_receipt=dict(transaction_identity=tx['identity'],prior_raw_sha256=tx['raw_plan_sha256'],
        replacement_raw_sha256=sha(body.encode()),no_effect=validation.get('joint_response')==result.get('joint_response'),
        atomic=True,partial_patch_applied=False,accepted=result['mechanically_valid']),
        initializer_changed_components=len(changed),initializer_changed_entities=sum(len(plan['components'][k]['entity_ids']) for k in changed),
        future_R2_movements_debited=0)
    return result
