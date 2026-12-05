"""Bind each stage to exact source, evidence and complete preceding artifacts."""
from .contract import identity,sha,require,index,STAGES,ADVISORY,validate_joint
from . import advisory,evidence

def diagnostics(v):
    # Losslessly factor identical diagnostic values; preserve exact paths/order.
    messages=[];lookup={};occurrences=[]
    for e in v.get('errors',[]):
        item={k:x for k,x in e.items() if k!='path'};key=identity(item)
        if key not in lookup:lookup[key]=len(messages);messages.append(item)
        occurrences.append([lookup[key],e['path']])
    require([dict(messages[i],path=p) for i,p in occurrences]==v.get('errors',[]),'EXACT_DIAGNOSTICS')
    return dict(status=v['status'],mechanically_valid=v.get('mechanically_valid',False),
        messages=messages,occurrences=occurrences,encoding='Each [message_index,path] reconstructs one exact error.',not_checked=v.get('not_checked',[]))

def bind(plan,source,stage,history):
    require(stage in STAGES,'V4_STAGE')
    expected=list(STAGES[:STAGES.index(stage)])
    require(list(history)==expected,'EXACT_STAGE_PREFIX')
    artifacts={}
    draft=None
    for previous,h in history.items():
        c=h['completion'];v=h['validation'];req=h['request']
        if c['usable']:
            expected_v=advisory.validate(c['text'],plan,previous,draft) if previous in ADVISORY else validate_joint(c['text'],plan)
            require(v==expected_v,'PRIOR_VALIDATION_IDENTITY:'+previous)
        if previous=='DRAFT_INDEXED_PLAN':draft=v.get('joint_response')
        artifacts[previous]=dict(request_identity=identity(req),completion_identity=identity(c),raw_sha256=sha(c['text'].encode('utf-8')),
            parse_identity=identity(v.get('response') if previous in ADVISORY else v.get('joint_response')),
            validation_identity=identity(v),raw_response=c['text'],
            availability='AVAILABLE' if (c['usable'] and (previous not in ADVISORY or v.get('available'))) else 'UNAVAILABLE',
            validation=diagnostics(v))
    if stage=='FINAL_MECHANICAL_REPAIR':
        final=history['FINAL_INDEXED_PLAN']['validation']
        require(final.get('repairable') and not final.get('mechanically_valid'),'FINAL_MECHANICAL_FAILURE_REQUIRED')
    value=dict(stage=stage,project=plan['project'],plan_identity=identity(plan),source_identity=source,
        evidence_identity=plan['joint_evidence']['identity'],index_identity=index(plan)['identity'],artifacts=artifacts)
    if 'DRAFT_INDEXED_PLAN' in history:value['draft_view']=evidence.derived(plan,history['DRAFT_INDEXED_PLAN']['validation'])
    if 'FINAL_INDEXED_PLAN' in history:value['final_view']=evidence.derived(plan,history['FINAL_INDEXED_PLAN']['validation'])
    value['identity']=identity(value);return value

def verify(tx,plan,source,stage,history):
    require(tx==bind(plan,source,stage,history),'STALE_STAGE_BINDING');return tx
