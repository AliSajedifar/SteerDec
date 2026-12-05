"""Exact replay of three semantic stages and at most two shared mechanical corrections."""
from .contract import NORMAL_STAGES, STAGES, base_stage, require, identity, sha, validate, bind_catalog, index
from .evidence import derived

def advance(plan,history):
    stage=NORMAL_STAGES[0];catalog=None;latest=None;closed=False;failure=None;used=0;rejected=None;approved=False
    for previous,h in history.items():
        require(not closed and previous==stage,'EXACT_CONDITIONAL_STAGE_PREFIX')
        c=h['completion'];v=h['validation'];kind=base_stage(previous)
        if not c['usable']:
            require(v==dict(status='PROVIDER_FAILURE',available=False,mechanically_valid=False),'PROVIDER_VALIDATION_BINDING')
            closed=True;failure='PROVIDER_FAILURE';break
        require(v==validate(c['text'],plan,previous,catalog,latest),'PRIOR_VALIDATION_IDENTITY')
        author=identity(dict(stage=previous,request=h['request'],completion=c))
        if not v['available']:
            rejected=dict(stage=previous,raw_response=c['text'],errors=v.get('errors',[]),
                request_identity=identity(h['request']),completion_identity=identity(c))
            if used==2:closed=True;failure='SHARED_CORRECTIONS_EXHAUSTED'
            else:used+=1;stage=kind+'_CORRECTION_'+str(used)
            continue
        rejected=None
        if kind==NORMAL_STAGES[0]:catalog=bind_catalog(v['response']['selected_catalog'],plan,author);stage=NORMAL_STAGES[1]
        elif kind==NORMAL_STAGES[1]:latest=v;stage=NORMAL_STAGES[2]
        else:latest=v;catalog=v['materialized_catalog'];closed=True;approved=True
    return dict(closed=closed,stage=None if closed else stage,catalog=catalog,latest=latest,latest_catalog=catalog,
        failure=failure,corrections_used=used,rejected=rejected,review_approved=approved)

def bind(plan,source,stage,history):
    route=advance(plan,history)
    require(not route['closed'] and route['stage']==stage,'STAGE_NOT_AUTHORIZED')
    artifacts={}
    for previous,h in history.items():
        v=h['validation'];c=h['completion']
        artifacts[previous]=dict(request_identity=identity(h['request']),completion_identity=identity(c),
            raw_sha256=sha(c['text'].encode()),validation_identity=identity(v),
            validation=dict(status=v['status'],hard_valid=v.get('mechanically_valid',False),errors=v.get('errors',[])))
    tx=dict(stage=stage,project=plan['project'],plan_identity=identity(plan),source_identity=source,
        evidence_identity=plan['joint_evidence']['identity'],alias_identity=index(plan)['identity'],
        catalog=route['catalog'],artifacts=artifacts,base_validation=route['latest'],
        corrections_used=route['corrections_used'],rejected=route['rejected'])
    if route['latest'] is not None:
        tx['complete_plan_view']=derived(plan,route['catalog'],route['latest'])
        tx['base_map_identity']=identity(route['latest']['derived_assignment'])
    tx['identity']=identity(tx);return tx

def verify(tx,plan,source,stage,history):
    require(tx==bind(plan,source,stage,history),'STALE_STAGE_BINDING');return tx
