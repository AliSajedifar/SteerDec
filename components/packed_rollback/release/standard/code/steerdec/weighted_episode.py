"""Durable weighted model episode, composed with existing provider/G1/verifiers.

This module has no graph-control, source extraction, diagnostic metric or model
setup path. Native requests are dispatched only after the slot reservation fsync.
"""
import gzip
import hashlib
from fractions import Fraction
from pathlib import Path
from time import perf_counter

from .v3_journal import JournalWriter, writer_lock, _decode, _envelope, ZERO_HASH
from .v3_turbomq import canonical_json, fingerprint
from .v3_episode import durable_file, equal
from .v3_episode_provider import verify_completion
from .v3_focus_public import parse_response
from .pilot_readiness import usable_digest
from .pilot_proposals import state_dict
from .weighted_representation import require
from . import weighted_episode_protocol as protocol
from .weighted_episode_public import public_current, parse_context, render

TERMINAL = {'provider_failure','malformed','incomplete_focus'}


def header(inputs, digest, binding, *, profile=None):
    if profile is not None: profile.verify()
    declaration = protocol.DECLARATION if profile is None else profile.declaration
    projects = declaration['project_order']
    require(set(inputs) == set(projects) and usable_digest(digest), 'weighted_episode_inputs_digest')
    result = {'protocol':protocol.VERSION,'declaration':protocol.DECLARATION if profile is None else profile.declaration,'source':protocol.source_identity(),
        'input_hashes':{p:fingerprint(inputs[p]) for p in projects},'binding':binding,'model_digest':digest,
        'contract_hashes':{p:protocol.load_input(inputs[p])[0].contract_hash for p in projects}}
    if profile is not None: result['replication'] = profile.identity
    return result


def own_history(info):
    return [{'attempt':a['reservation']['project_attempt'],'parent_state_id':a['reservation']['parent_state_id'],
        'focus':a.get('focus'),'outcome':a['outcome'],
        'committed_operation':a['endpoint']['verification']['operation'] if a['outcome']=='committed' else None,
        'exact_gain':str(a['endpoint']['verification']['gain_Q_w']) if a['outcome']=='committed' else None}
        for a in info['attempts'] if a.get('outcome')][-2:]


def next_project(state):
    if state['closed'] is not None or any(a.get('outcome') in TERMINAL for a in state['attempts']):return None
    for name in state['header']['declaration']['project_order']:
        p=state['projects'][name]
        if len(p['attempts'])<3 and len(p['commits'])<3 and p['edits']<15:return name
    return None


def reservation(state, name, inputs, *, profile=None):
    info=state['projects'][name]
    public=public_current(info['contract'],info['state'],info['edits'],inputs[name]['original']['source_cards'])
    if profile is not None and hasattr(profile, 'render_attempt'):
        rendered=profile.render_attempt(public, info)
    else:
        rendered=(render if profile is None else profile.render)(public,own_history(info))
    slot=len(state['attempts'])+1
    require(slot<=state['header']['declaration']['total_generation_starts'] and len(info['attempts'])<3, 'declared_generation_slots_only')
    record={'protocol':protocol.VERSION,'slot':slot,'project':name,'project_attempt':len(info['attempts'])+1,
        'logical_id':'weighted-episode:'+fingerprint(state['header'])+':'+str(slot),
        'parent_state_id':info['state'].state_id,'payload':rendered.payload,
        'payload_sha256':fingerprint(rendered.payload),'verification':rendered.verify(protocol.DECLARATION['model'])}
    return record,public,rendered


def classify(completion, public):
    if not completion.usable:return 'provider_failure',None
    try: proposal=parse_response(completion.content,parse_context(public))
    except (ValueError,TypeError,RecursionError):return 'malformed',None
    return ('abstention' if proposal.abstain else 'valid'),proposal


def no_commit(attempt, info):
    classification=attempt.get('classification')
    if classification in ('provider_failure','malformed','abstention'):return classification
    for prior in info['attempts']:
        if prior is attempt:continue
        if (prior.get('classification')=='valid' and prior.get('focus')==attempt.get('focus') and
            prior['reservation']['parent_state_id']==attempt['reservation']['parent_state_id'] and prior.get('table')):
            require(prior['table']['complete'] and prior['table']['selected'] is None, 'invalid_repeat_cache')
            attempt['cache_of_slot']=prior['reservation']['slot']
            return 'repeated_focus_same_parent'
    if 'table' in attempt:
        if not attempt['table']['complete']:return 'incomplete_focus'
        if attempt['table']['selected'] is None:return 'no_positive_in_focus'
    return None


def reconstruct(path, inputs, binding, *, profile=None):
    """Verify chained events, raw native evidence, complete focused scans and commits."""
    path=Path(path);raw=path.read_bytes();boundary=raw.rfind(b'\n')+1
    events=[];previous=ZERO_HASH
    for line in raw[:boundary].splitlines(keepends=True):
        record=_decode(line);expected=_envelope(record['event'],record['payload'],len(events),previous)
        require(line==(canonical_json(expected)+'\n').encode(),'weighted_journal_chain')
        events.append(record);previous=record['event_hash']
    require(bool(events) and events[0]['event']=='weighted_episode_genesis','weighted_episode_dispatch_required')
    genesis=events[0]['payload'];equal(genesis,header(inputs,genesis['model_digest'],binding,profile=profile),'Weighted genesis/source/input changed')
    state={'header':genesis,'projects':{},'attempts':[],'generation_starts':0,'closed':None,
           'events':events,'valid_bytes':boundary,'torn_tail':raw[boundary:],
           'journal_hash':hashlib.sha256(raw[:boundary]).hexdigest()}
    for name in genesis['declaration']['project_order']:
        c,p0=protocol.load_input(inputs[name])
        state['projects'][name]={'contract':c,'p0':p0,'state':p0,'states':[p0],'attempts':[],'commits':[],'edits':0}
    pending=None
    for event in events[1:]:
        require(state['closed'] is None,'event_after_weighted_close');kind,value=event['event'],event['payload']
        if kind=='reserve':
            name=next_project(state);require(pending is None and name is not None,'no_weighted_slot')
            expected,public,rendered=reservation(state,name,inputs,profile=profile)
            equal(value,expected,'Weighted reservation/current input/history mutation')
            pending={'reservation':value,'public':public,'rendered':rendered,'provider_events':[],'starts':0,'outcome':None}
            state['attempts'].append(pending);state['projects'][name]['attempts'].append(pending)
        elif kind=='provider':
            require(pending is not None and 'classification' not in pending,'provider_without_reserved_slot')
            require(value['kind'] in ('metadata_start','metadata_result','identity_check','transport_start','transport_result'),'provider_event_kind')
            if value['kind']=='transport_start':
                pending['starts']+=1;state['generation_starts']+=1
                require(pending['starts']==1 and state['generation_starts']<=genesis['declaration']['total_generation_starts'],'generation_ceiling')
                data=value['data'];reserved=pending['reservation']
                require(data['logical_request_id']==reserved['logical_id'] and data['physical_index']==0,'transport_slot_mismatch')
                equal(data['payload'],reserved['payload'],'Actual dispatched weighted request changed')
                require(data['payload_sha256']==reserved['payload_sha256'],'actual_request_hash')
            pending['provider_events'].append(value)
        elif kind=='completion':
            require(pending is not None and 'classification' not in pending,'duplicate_completion')
            completed=verify_completion(pending['rendered'],pending['reservation']['logical_id'],genesis['model_digest'],pending['provider_events'],value)
            classification,proposal=classify(completed,pending['public'])
            pending.update(classification=classification,proposal=proposal,completion=value,focus=None if proposal is None else list(proposal.focus_components))
        elif kind=='domain':
            require(pending is not None and pending.get('classification')=='valid' and 'lock' not in pending,'domain_without_focus')
            info=state['projects'][pending['reservation']['project']]
            require(no_commit(pending,info) is None,'repeat_must_not_rescore')
            equal(value,protocol.domain(info['contract'],info['state'],pending['proposal']),'Frozen weighted domain changed')
            pending['lock']=value
        elif kind=='scan':
            require(pending is not None and 'lock' in pending and 'table' not in pending,'scan_without_domain')
            name=f"attempt-{pending['reservation']['slot']}.scan.json.gz"
            require(set(value)=={'file','sha256','seconds'} and value['file']==name and value['seconds']>=0,'scan_artifact_record')
            data=(path.parent/name).read_bytes();require(hashlib.sha256(data).hexdigest()==value['sha256'],'scan_artifact_hash')
            table=_decode(gzip.decompress(data));info=state['projects'][pending['reservation']['project']]
            lock,expected=protocol.evaluate(info['contract'],info['state'],pending['proposal'],[s.state_id for s in info['states']],info['edits'])
            equal(lock,pending['lock'],'Replay weighted domain changed');protocol.verify_scan(table,expected)
            pending.update(table=table,scan_receipt=value)
        elif kind=='endpoint':
            require(pending is not None and 'table' in pending and 'endpoint' not in pending,'endpoint_without_scan')
            info=state['projects'][pending['reservation']['project']]
            child,expected=protocol.endpoint(info['contract'],info['state'],pending['table'],pending['lock'],len(info['commits'])+1,info['edits'])
            equal(value,expected,'Weighted endpoint does not reproduce');pending.update(endpoint=value,child=child)
        elif kind=='commit':
            require(pending is not None and 'endpoint' in pending,'commit_without_endpoint')
            equal(value,{'protocol':protocol.VERSION,'slot':pending['reservation']['slot'],'endpoint_hash':fingerprint(pending['endpoint'])},'Commit binding changed')
            info=state['projects'][pending['reservation']['project']]
            info['state']=pending['child'];info['states'].append(info['state']);info['commits'].append(pending['endpoint'])
            info['edits']=pending['endpoint']['verification']['edit_count'];pending['commit_receipt']=value
            pending['outcome']='committed';pending=None
        elif kind=='outcome':
            require(pending is not None,'outcome_without_attempt');info=state['projects'][pending['reservation']['project']]
            outcome=no_commit(pending,info);require(outcome is not None,'unjustified_no_commit')
            equal(value,{'slot':pending['reservation']['slot'],'outcome':outcome,'cache_of_slot':pending.get('cache_of_slot')},'Outcome changed')
            pending['outcome']=outcome;pending=None
        elif kind=='close':
            require(set(value)=={'reason'} and value['reason'] in ('schedule_complete','terminal_failure','interrupted','controller_failure'),'close_reason')
            if value['reason']=='schedule_complete':require(pending is None and next_project(state) is None,'premature_weighted_close')
            if value['reason']=='terminal_failure':require(any(a.get('outcome') in TERMINAL for a in state['attempts']),'terminal_without_failure')
            state['closed']=value['reason']
        else:raise ValueError('Unknown weighted episode event')
    for info in state['projects'].values():
        gain=sum((c['verification']['gain_Q_w'] for c in info['commits']),Fraction(0))
        require(gain==info['contract'].progress_order(info['state'])-info['contract'].progress_order(info['p0']),'weighted_gain_telescope')
    return state


def run_episode(inputs, root, client, digest, binding, *, enabled=False, profile=None):
    require(enabled is True,'weighted_episode_default_off')
    root=Path(root);root.mkdir(parents=True,exist_ok=True);path=root/'episode.jsonl'
    if client is not None:
        require(client.model==protocol.DECLARATION['model'] and client.settings.max_retries==0 and client.transport_timeout==900,'weighted_provider_settings')
    with writer_lock(path):
        if path.exists():
            recovered=reconstruct(path,inputs,binding,profile=profile)
            if recovered['closed'] is None:
                with JournalWriter(path,recovered=recovered) as writer:writer.append('close',{'reason':'interrupted'})
            return reconstruct(path,inputs,binding,profile=profile)
        require(client is not None,'fresh_weighted_episode_provider_required')
        with JournalWriter(path) as writer:
            writer.append('weighted_episode_genesis',header(inputs,digest,binding,profile=profile))
            try:
                while True:
                    state=reconstruct(path,inputs,binding,profile=profile);name=next_project(state)
                    if name is None:
                        writer.append('close',{'reason':'terminal_failure' if any(a.get('outcome') in TERMINAL for a in state['attempts']) else 'schedule_complete'});break
                    reserved,public,rendered=reservation(state,name,inputs,profile=profile)
                    writer.append('reserve',reserved)
                    events=[];starts=0
                    def record(kind,**data):
                        nonlocal starts
                        if kind=='transport_start':
                            require(starts==0 and state['generation_starts']<state['header']['declaration']['total_generation_starts'],'generation_ceiling')
                            equal(data['payload'],reserved['payload'],'Dispatch payload changed before transport')
                            starts+=1
                        event={'kind':kind,'data':data};writer.append('provider',event);events.append(event)
                    completion=client.complete(rendered,reserved['logical_id'],record,expected_digest=digest)
                    writer.append('completion',completion.details)
                    verified=verify_completion(rendered,reserved['logical_id'],digest,events,completion.details)
                    classification,proposal=classify(verified,public);info=state['projects'][name]
                    attempt={'reservation':reserved,'classification':classification,'focus':None if proposal is None else list(proposal.focus_components)}
                    outcome=no_commit(attempt,info)
                    if outcome is None:
                        lock=protocol.domain(info['contract'],info['state'],proposal);writer.append('domain',lock)
                        start=perf_counter()
                        locked,table=protocol.evaluate(info['contract'],info['state'],proposal,[s.state_id for s in info['states']],info['edits'])
                        seconds=perf_counter()-start;equal(locked,lock,'Domain changed during weighted scan')
                        data=gzip.compress(canonical_json(table).encode(),mtime=0);filename=f"attempt-{reserved['slot']}.scan.json.gz"
                        durable_file(root/filename,data)
                        writer.append('scan',{'file':filename,'sha256':hashlib.sha256(data).hexdigest(),'seconds':seconds})
                        attempt['table']=table;outcome=no_commit(attempt,info)
                        if outcome is None:
                            checked=reconstruct(path,inputs,binding,profile=profile)['attempts'][-1]
                            child,receipt=protocol.endpoint(info['contract'],info['state'],checked['table'],checked['lock'],len(info['commits'])+1,info['edits'])
                            writer.append('endpoint',receipt)
                            writer.append('commit',{'protocol':protocol.VERSION,'slot':reserved['slot'],'endpoint_hash':fingerprint(receipt)})
                    if outcome is not None:writer.append('outcome',{'slot':reserved['slot'],'outcome':outcome,'cache_of_slot':attempt.get('cache_of_slot')})
            except BaseException:
                if not writer.failed:writer.append('close',{'reason':'controller_failure'})
                raise
        return reconstruct(path,inputs,binding,profile=profile)
