"""Explicit saved-prefix completion: zero repeated catalog/batch dispatches."""
import time
from pathlib import Path
from .common import raw,sha,read,save,exact,require,decode
from . import staged,initializer as init,catalog_anchor as anchor,oneway,oneway_tree as tree
CONDITION='VA-SD-SAVED-PREFIX-REPAIR-1'
REVISION='bound-staged-prefix-single-correction-v1'

def validate(path,e,binding):
    from .report import archive_members
    from .codec import read_outer
    path=Path(path);require(sha(path.read_bytes())==binding['archive_sha256'],'PREFIX_ARCHIVE_BINDING')
    body,audit=archive_members(path)
    records=[decode(line) for line in body['STATES.jsonl'].splitlines()]
    old=next(x['record'] for x in records if x['record_type']=='INITIALIZER_STATE')
    old_e=next(x['record'] for x in records if x['record_type']=='MODEL_EVIDENCE_AND_EXPOSURE')
    require(old_e==e and sha(raw(e))==binding['evidence_sha256'],'PREFIX_EXACT_EVIDENCE')
    spec=audit['state']['spec'];require(spec['condition']==staged.CONDITION and spec['descriptor_sha256']==e['descriptor_sha256'],'PREFIX_INPUT_CONDITION')
    require(old['status']=='CAPACITY_BLOCKED' and old['P0'] is None and not audit['accepted_P0'] and not audit['accepted_model_decision'],'PREFIX_NOT_ACCEPTED')
    require(not audit['state']['r2_entry_started'] and audit['counts']['R2_starts']==0,'PREFIX_R2_NOT_STARTED')
    calls=read_outer(body['CALLS.jsonl']);p=old['stage_plan'];staged.validate_plan(p,e)
    require(len(calls)==p['B']+1==binding['historical_starts']==audit['counts']['initializer_starts']==audit['counts']['total_starts'],'PREFIX_CHARGED_COUNT')
    require(all(x['kind']=='INITIALIZER' for x in calls),'PREFIX_ONLY_NORMAL_INITIALIZER')
    calls=[x['record'] for x in calls];catalog=None;ledger={};hashes=[]
    for i,row in enumerate(calls):
        stage='I1' if i==0 else 'B'+str(i)
        require(row['label']==row['stage']==stage and row['ordinal']==i+1,'PREFIX_STAGE_SEQUENCE')
        require(row['status']=='RESPONSE_SAVED' and row['physical_starts']==row['charged_starts']==1 and row['usable'],'PREFIX_AMBIGUOUS_OR_UNUSABLE')
        payload=staged.request(e,p,stage,catalog,ledger)
        require(row['request']==payload and sha(raw(payload))==row['capacity']['request_sha256'],'PREFIX_REQUEST_BINDING')
        starts=[x for x in row['events'] if x['kind']=='transport_start']
        require(len(starts)==1 and starts[0]['data']['payload']==payload,'PREFIX_DISPATCH_EVIDENCE')
        completion=decode(row['completion']) if isinstance(row['completion'],str) else row['completion']
        import base64
        provider=decode(base64.b64decode(completion['raw_body_base64'],validate=True))
        require(completion['usable'] and completion['response_received'] and completion['input_integrity_status']=='verified'
            and not completion['identity_failure'] and completion['payload']==payload,'PREFIX_PROVIDER_INTEGRITY')
        require(provider==completion['provider_object'] and provider['response']==row['raw_response']
            and provider['done'] and provider['done_reason']=='stop','PREFIX_RAW_PROVIDER_RESPONSE')
        ends=[x['data'] for x in row['events'] if x['kind']=='transport_result']
        require(len(ends)==1 and not ends[0]['ambiguous_generation'] and ends[0]['error'] is None
            and ends[0]['raw_body_base64']==completion['raw_body_base64'],'PREFIX_NO_AMBIGUOUS_DISPATCH')
        value=decode(row['raw_response']);hashes.append(sha(row['raw_response'].encode()))
        if i==0:catalog=anchor.bind(value,e)
        else:
            require(not staged.partial_errors(value,e,catalog,p['batches'][i-1]),'PREFIX_BATCH_INVALID')
            require(not set(ledger)&set(value['owners']),'PREFIX_DUPLICATE_OWNER');ledger.update(value['owners'])
    base={'owners':ledger};proof=oneway.prove(base,e,catalog)
    require(catalog==old['catalog'] and ledger==old['partial_owners'],'PREFIX_CATALOG_UNION_CHANGED')
    require(proof is not None and proof==old['correction']['proof'] and sha(raw(proof))==binding['proof_sha256'],'PREFIX_PROOF_CHANGED')
    require(old['correction_stage']=='COMPLETE' and old['correction_used'] and 'ONEWAY_NATIVE_UNAVAILABLE' in old['failure'],'PREFIX_LOCAL_PRE_DISPATCH_FAILURE')
    require(hashes==binding['raw_response_hashes'] and len(hashes)==len(set(hashes)),'PREFIX_RAW_REPLY_BINDINGS')
    require(not any(x['record_type']=='SEALED_NATIVE_MODEL_P0' for x in records),'PREFIX_NO_P0')
    return dict(old=old,calls=calls,catalog=catalog,base=base,proof=proof,stage_plan=p)

def run(root,e,client,accounting,native,*,mode,condition,prefix_path,prefix_binding):
    require(mode=='live_model' and condition==CONDITION,'PREFIX_COMPLETION_CONDITION')
    adopted=validate(prefix_path,e,prefix_binding);root=Path(root);root.mkdir(parents=True,exist_ok=True);path=root/'INIT.json'
    exact(root/'evidence.json',e);exact(root/'IMPORTED_PREFIX.json',dict(binding=prefix_binding,old_status=adopted['old']['status'],old_failure=adopted['old']['failure']))
    if not (root/'ORIGINAL_RESULT.zip').exists():(root/'ORIGINAL_RESULT.zip').write_bytes(Path(prefix_path).read_bytes())
    require(sha((root/'ORIGINAL_RESULT.zip').read_bytes())==prefix_binding['archive_sha256'],'ARCHIVED_PREFIX_CHANGED')
    c=adopted['catalog'];base=adopted['base'];proof=adopted['proof']
    state=read(path) if path.exists() else dict(version=REVISION,condition=CONDITION,mode=mode,status='NOT_RUN',chosen_k=None,P0=None,
        catalog=c,candidate_k=c['k'],calls=[],historical_calls=adopted['calls'],historical_starts=len(adopted['calls']),prefix_binding=prefix_binding,
        historical_status=adopted['old']['status'],historical_failure=adopted['old']['failure'],
        candidate_maps=[dict(complete_map=base,valid=False,errors=init.validate_map(base,e,c),origin='IMPORTED_EXACT_MODEL_BATCH_UNION')],
        correction_used=False,correction_stage='COMPLETE',correction=dict(kind=tree.KIND,proof=proof),
        partial_owners=base['owners'],accepted_batches=adopted['old']['accepted_batches'],stage_plan=adopted['stage_plan'])
    require(state['prefix_binding']==prefix_binding and state['historical_calls']==adopted['calls'],'IMPORTED_PREFIX_CHANGED')
    if state['status'] in ('SEALED','FAILED','AMBIGUOUS','CAPACITY_BLOCKED'):return state
    try:
        require(not state['calls'],'AMBIGUOUS_RESERVED_CORRECTION_NO_REDISPATCH')
        req=init.Request(tree.request(e,c,base,proof),accounting,native,repair_proof=proof)
        row=dict(label='COMPLETE-correction',ordinal=1,lineage_ordinal=len(adopted['calls'])+1,stage='COMPLETE',status='RESERVED',
            request=req.payload,capacity=req.receipt,events=[],charged_starts=1,physical_starts=0,reserved_at=time.time())
        (root/'COMPLETE-correction.gbnf').write_bytes(req.grammar)
        state.update(status='RUNNING',calls=[row],correction_used=True);save(path,state)
        def record(kind,**data):
            if kind=='transport_start':
                require(row['physical_starts']==0 and data['payload']==req.payload,'ONE_EXACT_CORRECTION_DISPATCH');row['physical_starts']=1
            row['events'].append(dict(kind=kind,data=data));save(path,state)
        from steerdec.medium_capacity import MODEL_DIGEST
        completion=client.complete(req,'initializer:COMPLETE-correction',record,expected_digest=MODEL_DIGEST)
        row.update(status='RESPONSE_SAVED',raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status);save(path,state)
        require(row['usable'],'CORRECTION_PROVIDER_UNUSABLE')
        selection=decode(row['raw_response']);value=tree.apply(selection,base,e,c,proof)
        require(not init.validate_map(value,e,c),'CORRECTION_HARD_INVALID')
        row['validation']=dict(valid=True,errors=[]);row['applied_model_correction']=dict(raw_selection=selection,base_sha256=sha(raw(base)),overlay_sha256=sha(raw(value)))
        state['candidate_maps'].append(dict(complete_map=value,valid=True,errors=[],origin='MODEL_COUNT_TREE_ATOMIC_OVERLAY'))
        assignment=[dict(entity_id=entity,service_id=value['owners'][h]) for h,entities in e['component_entities'].items() for entity in entities]
        decision=dict(catalog=c,assignment=assignment,chosen_k=c['k'],owners=value['owners'],
            source='SCRIPTED_PROVIDER_FIXTURE' if getattr(client,'qualification_only',False) else 'ACTUAL_MODEL_RESPONSE',
            map_response_ordinal=1,map_response_sha256=sha(row['raw_response'].encode()),evidence_sha256=sha(raw(e)),
            transformation='Exact saved nine-reply union plus one model-authored outbound count-tree selection; no host-selected owner.',
            lineage=dict(condition=CONDITION,prefix=prefix_binding,base_sha256=sha(raw(base)),correction_language=tree.REVISION,
                historical_starts=len(adopted['calls']),new_initializer_starts=1,lineage_ceiling=55),request_hashes=[req.binding])
        exact(root/'MODEL_DECISION.json',decision)
        seal=dict(decision_sha256=sha(raw(decision)),sealed_at=time.time(),metric_scoring_started=False,R2_dispatch_started=False)
        exact(root/'MODEL_SEAL.json',seal);state.update(status='SEALED',chosen_k=c['k'],P0=decision,seal=seal);save(path,state)
    except Exception as exc:
        state.update(status='AMBIGUOUS' if any(r['status']=='RESERVED' for r in state['calls']) else 'CAPACITY_BLOCKED' if isinstance(exc,init.CapacityBlocked) else 'FAILED',failure=type(exc).__name__+': '+str(exc));save(path,state)
    return state
