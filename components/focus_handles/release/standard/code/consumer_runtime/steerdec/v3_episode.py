"""One writer, explicit focused authority, durable slots and verified state recovery.

No reference table, graph/random policy or full-G1 enumerator is used here.
An unfinished invocation is closed on recovery, never silently re-dispatched.
"""
import gzip
import hashlib
import os
from pathlib import Path
from fractions import Fraction

from .v3_journal import JournalWriter, writer_lock, _decode, _envelope, ZERO_HASH
from .v3_turbomq import canonical_json, fingerprint
from .pilot_proposals import state_dict
from .pilot_readiness import usable_digest
from .v3_focus_public import parse_response
from .v3_episode_protocol import (VERSION, PROJECTS, DECLARATION, source_identity, load_input,
    public_current, render_episode, domain, evaluate, verify_scan, endpoint)
from .v3_episode_provider import verify_completion

TERMINAL = {'provider_failure', 'malformed', 'incomplete_focus'}


def equal(actual, expected, message):
    if canonical_json(actual) != canonical_json(expected): raise ValueError(message)


def durable_file(path, raw):
    with Path(path).open('xb') as stream:
        if stream.write(raw) != len(raw): raise OSError('Short artifact write')
        stream.flush(); os.fsync(stream.fileno())


def genesis(inputs, digest, binding):
    if set(inputs) != set(PROJECTS) or not usable_digest(digest): raise ValueError('Episode inputs/digest missing')
    for value in inputs.values(): load_input(value)
    return {'protocol': VERSION, 'declaration': DECLARATION, 'source': source_identity(),
            'input_hashes': {p:fingerprint(inputs[p]) for p in PROJECTS},
            'input_binding': binding, 'model_digest': digest}


def history(project):
    return [{'attempt':a['reservation']['project_attempt'], 'parent_state_id':a['reservation']['parent_state_id'],
             'focus':a.get('focus'), 'outcome':a['outcome'],
             'committed_operation':a.get('endpoint', {}).get('operation') if a['outcome']=='committed' else None,
             'exact_gain':str(a['endpoint']['gain']) if a['outcome']=='committed' else None}
            for a in project['attempts'] if a.get('outcome') is not None][-2:]


def next_project(state):
    if state['closed'] is not None or any(a.get('outcome') in TERMINAL for a in state['attempts']): return None
    for p in PROJECTS:
        info = state['projects'][p]
        if len(info['attempts']) < 3 and info['edits'] < 15 and len(info['commits']) < 3: return p
    return None


def reservation(state, project, inputs):
    info = state['projects'][project]
    public = public_current(info['contract'], info['state'], info['edits'], inputs[project]['source_cards'])
    own = history(info)
    rendered = render_episode(public, own)
    n = len(state['attempts']) + 1
    record = {'protocol': VERSION, 'slot': n, 'project': project, 'project_attempt': len(info['attempts'])+1,
              'logical_id': 'focused-episode:'+fingerprint(state['header'])+':'+str(n),
              'parent_state_id': info['state'].state_id, 'own_history': own,
              'public': public.data, 'payload': rendered.payload,
              'payload_sha256': fingerprint(rendered.payload)}
    return record, public, rendered


def response_outcome(completion, public):
    if not completion.usable: return 'provider_failure', None
    try: proposal = parse_response(completion.content, public)
    except (ValueError, TypeError, RecursionError): return 'malformed', None
    return ('abstention' if proposal.abstain else 'valid'), proposal


def repeat(attempt, info):
    return any(a is not attempt and a.get('focus') == attempt.get('focus') and
               a['reservation']['parent_state_id'] == attempt['reservation']['parent_state_id']
               and a.get('classification') == 'valid' for a in info['attempts'])


def no_commit_outcome(attempt, info):
    classification = attempt.get('classification')
    if classification in ('provider_failure','malformed','abstention'): return classification
    if classification == 'valid' and repeat(attempt, info): return 'repeated_focus_same_parent'
    table = attempt.get('table')
    if table is not None:
        if not table['complete']: return 'incomplete_focus'
        if table['selected'] is None: return 'no_positive_in_focus'
    return None


def reconstruct(path, inputs, binding):
    """Read-only semantic replay of this protocol, including provider and focused domain.

    External artifacts are identified by exact names and hashes. Inputs are the
    immutable source-bound P0 bundle, not arbitrary final assignment files.
    """
    path = Path(path); raw = path.read_bytes(); boundary = raw.rfind(b'\n')+1
    events=[]; previous=ZERO_HASH
    for line in raw[:boundary].splitlines(keepends=True):
        record = _decode(line)
        expected = _envelope(record['event'], record['payload'], len(events), previous)
        if line != (canonical_json(expected)+'\n').encode(): raise ValueError('Episode journal chain/encoding mismatch')
        events.append(record); previous=record['event_hash']
    if not events or events[0]['event'] != 'episode_genesis': raise ValueError('Not a focused episode journal')
    header=events[0]['payload']
    equal(header, genesis(inputs, header['model_digest'], binding), 'Episode genesis/source/input binding mismatch')
    state={'header':header, 'projects':{}, 'attempts':[], 'generation_starts':0, 'closed':None,
           'events':events,'valid_bytes':boundary,'torn_tail':raw[boundary:],
           'journal_hash':hashlib.sha256(raw[:boundary]).hexdigest()}
    for p in PROJECTS:
        c, parent=load_input(inputs[p])
        state['projects'][p]={'contract':c,'p0':parent,'state':parent,'states':[parent],
                              'attempts':[],'commits':[],'edits':0}
    pending=None
    for record in events[1:]:
        if state['closed'] is not None: raise ValueError('Event after episode close')
        event, value=record['event'], record['payload']
        if event == 'reserve':
            project=next_project(state)
            if pending is not None or project is None: raise ValueError('No scheduled proposal slot')
            expected, public, rendered=reservation(state,project,inputs)
            equal(value,expected,'Reservation slot, parent, own-history or public payload mismatch')
            pending={'reservation':value,'public':public,'rendered':rendered,'provider_events':[],
                     'starts':0,'outcome':None}
            state['attempts'].append(pending); state['projects'][project]['attempts'].append(pending)
        elif event == 'provider':
            if pending is None or 'classification' in pending: raise ValueError('Provider evidence outside reserved slot')
            if value['kind'] not in ('metadata_start','metadata_result','identity_check','transport_start','transport_result'):
                raise ValueError('Unregistered provider event')
            if value['kind'] == 'transport_start':
                pending['starts']+=1; state['generation_starts']+=1
                data=value['data']; reserved=pending['reservation']
                if pending['starts']>1 or state['generation_starts']>6: raise ValueError('Generation ceiling exceeded')
                if data['logical_request_id'] != reserved['logical_id'] or data['physical_index'] != 0:
                    raise ValueError('Provider slot identity mismatch')
                equal(data['payload'],reserved['payload'],'Provider dispatched a different request')
                if data['payload_sha256'] != reserved['payload_sha256']: raise ValueError('Dispatch hash mismatch')
            pending['provider_events'].append(value)
        elif event == 'completion':
            if pending is None or 'classification' in pending: raise ValueError('Unexpected completion')
            completed=verify_completion(pending['rendered'],pending['reservation']['logical_id'],
                header['model_digest'],pending['provider_events'],value)
            classification, proposal=response_outcome(completed,pending['public'])
            pending.update(classification=classification, proposal=proposal, completion=value,
                           focus=None if proposal is None else list(proposal.focus_components))
        elif event == 'domain':
            if pending is None or pending.get('classification')!='valid' or 'lock' in pending:
                raise ValueError('Domain requires one valid focus')
            info=state['projects'][pending['reservation']['project']]
            if repeat(pending,info): raise ValueError('Repeated same-parent domain cannot be rescored')
            _, expected=domain(info['contract'],info['state'],pending['proposal'])
            equal(value,expected,'Focused domain membership/order/parent mismatch')
            pending['lock']=value
        elif event == 'scan':
            if pending is None or 'lock' not in pending or 'table' in pending: raise ValueError('Scan without locked domain')
            filename=f"attempt-{pending['reservation']['slot']}.scan.json.gz"
            if set(value)!={'file','sha256'} or value['file']!=filename: raise ValueError('Unsafe/wrong scan artifact')
            data=(path.parent/filename).read_bytes()
            if hashlib.sha256(data).hexdigest()!=value['sha256']: raise ValueError('Scan artifact checksum mismatch')
            table=_decode(gzip.decompress(data)); info=state['projects'][pending['reservation']['project']]
            lock, expected=evaluate(info['contract'],info['state'],pending['proposal'],
                                   [s.state_id for s in info['states']],info['edits'])
            equal(lock,pending['lock'],'Regenerated focus domain differs')
            verify_scan(table,expected); pending['table']=table
        elif event == 'endpoint':
            if pending is None or 'table' not in pending or 'endpoint' in pending: raise ValueError('Endpoint without scan')
            info=state['projects'][pending['reservation']['project']]
            expected, child=endpoint(info['contract'],info['state'],pending['table'],pending['lock'],
                                     len(info['commits'])+1,info['edits'])
            equal(value,expected,'Independent endpoint verification failed')
            pending.update(endpoint=value,child=child)
        elif event == 'commit':
            if pending is None or 'endpoint' not in pending: raise ValueError('Commit lacks verified endpoint')
            expected={'protocol':VERSION,'slot':pending['reservation']['slot'],
                      'endpoint_hash':fingerprint(pending['endpoint'])}
            equal(value,expected,'Commit endpoint binding mismatch')
            info=state['projects'][pending['reservation']['project']]
            info['state']=pending['child']; info['states'].append(info['state'])
            info['edits']=pending['endpoint']['edit_count']; info['commits'].append(pending['endpoint'])
            pending['outcome']='committed'; pending=None
        elif event == 'outcome':
            if pending is None: raise ValueError('Outcome without attempt')
            info=state['projects'][pending['reservation']['project']]
            expected=no_commit_outcome(pending,info)
            if expected is None or value!={'slot':pending['reservation']['slot'],'outcome':expected}:
                raise ValueError('No-commit outcome lacks evidence')
            pending['outcome']=expected; pending=None
        elif event == 'close':
            reason=value.get('reason')
            if set(value)!={'reason'} or reason not in ('schedule_complete','terminal_failure','interrupted','controller_failure'):
                raise ValueError('Invalid close')
            if reason=='schedule_complete' and (pending is not None or next_project(state) is not None):
                raise ValueError('Premature schedule close')
            if reason=='terminal_failure' and not any(a.get('outcome') in TERMINAL for a in state['attempts']):
                raise ValueError('Terminal close without terminal outcome')
            state['closed']=reason
        else: raise ValueError('Unknown focused episode event')
    for info in state['projects'].values():
        gain=sum((e['gain'] for e in info['commits']),Fraction(0))
        if gain != info['contract'].progress_order(info['state'])-info['contract'].progress_order(info['p0']):
            raise ValueError('Committed exact gains do not telescope')
    return state


def run_episode(inputs, root, client, digest, binding):
    """Controller entrypoint. The caller must explicitly supply a native client.

    A stable directory (on Drive in Colab) is the attempt ledger across reruns.
    Locks prevent concurrent writers. fsync requests filesystem durability; it
    does not attest remote Drive replication or hardware persistence.
    """
    root=Path(root); root.mkdir(parents=True,exist_ok=True); path=root/'episode.jsonl'
    if client is not None and (client.model!=DECLARATION['model'] or client.settings.max_retries!=0 or
                               client.transport_timeout!=900): raise ValueError('Provider settings changed')
    with writer_lock(path):
        if path.exists():
            recovered=reconstruct(path,inputs,binding)
            if recovered['closed'] is None:
                with JournalWriter(path,recovered=recovered) as writer: writer.append('close',{'reason':'interrupted'})
            return reconstruct(path,inputs,binding)
        if client is None: raise ValueError('Fresh episode requires an explicitly supplied provider')
        with JournalWriter(path) as writer:
            writer.append('episode_genesis',genesis(inputs,digest,binding))
            try:
                while True:
                    state=reconstruct(path,inputs,binding)  # actual durable confirmed state each time
                    project=next_project(state)
                    if project is None:
                        reason='terminal_failure' if any(a.get('outcome') in TERMINAL for a in state['attempts']) else 'schedule_complete'
                        writer.append('close',{'reason':reason}); break
                    reserve, public, rendered=reservation(state,project,inputs)
                    writer.append('reserve',reserve)  # no dispatch until this fsync returns
                    provider_events=[]; starts=0
                    def record(kind,**data):
                        nonlocal starts
                        if kind=='transport_start':
                            if starts or state['generation_starts']>=6: raise ValueError('Generation ceiling')
                            starts+=1
                        event={'kind':kind,'data':data}
                        writer.append('provider',event); provider_events.append(event)
                    completion=client.complete(rendered,reserve['logical_id'],record,expected_digest=digest)
                    writer.append('completion',completion.details)
                    # Offline native-provider replay checks raw identity/input integrity before domain authority.
                    verified=verify_completion(rendered,reserve['logical_id'],digest,provider_events,completion.details)
                    classification,proposal=response_outcome(verified,public)
                    info=state['projects'][project]
                    attempt={'reservation':reserve,'classification':classification,
                             'focus':None if proposal is None else list(proposal.focus_components)}
                    outcome=no_commit_outcome(attempt,info)
                    if outcome is None:
                        _,locked=domain(info['contract'],info['state'],proposal)
                        writer.append('domain',locked)
                        lock,table=evaluate(info['contract'],info['state'],proposal,
                            [s.state_id for s in info['states']],info['edits'])
                        equal(lock,locked,'Focus domain changed during scoring')
                        filename=f"attempt-{reserve['slot']}.scan.json.gz"
                        data=gzip.compress(canonical_json(table).encode(),mtime=0)
                        durable_file(root/filename,data)
                        writer.append('scan',{'file':filename,'sha256':hashlib.sha256(data).hexdigest()})
                        attempt['table']=table; outcome=no_commit_outcome(attempt,info)
                        if outcome is None:
                            # Replay the persisted table before deriving commit authority.
                            checked=reconstruct(path,inputs,binding)['attempts'][-1]
                            verified_endpoint,_=endpoint(info['contract'],info['state'],checked['table'],checked['lock'],
                                                         len(info['commits'])+1,info['edits'])
                            writer.append('endpoint',verified_endpoint)
                            writer.append('commit',{'protocol':VERSION,'slot':reserve['slot'],
                                                    'endpoint_hash':fingerprint(verified_endpoint)})
                    if outcome is not None: writer.append('outcome',{'slot':reserve['slot'],'outcome':outcome})
            except Exception:
                if not writer.failed: writer.append('close',{'reason':'controller_failure'})
                raise
        return reconstruct(path,inputs,binding)


def summary(state):
    rows=[]; projects=[]
    for p in PROJECTS:
        info=state['projects'][p]
        for a in info['attempts']:
            table=a.get('table'); end=a.get('endpoint') if a.get('outcome')=='committed' else None
            rows.append({'project':p,'attempt':a['reservation']['project_attempt'],
                'parent_state_id':a['reservation']['parent_state_id'],'focus':a.get('focus'),
                'outcome':a.get('outcome') or 'interrupted_unconfirmed',
                'domain_size':None if table is None else table['domain_size'],
                'complete':None if table is None else table['complete'],
                'admissible':None if table is None else sum(r['admissible'] for r in table['candidates']),
                'admissible_not_selected':None if table is None else sum(r['admissible'] and r!=table['selected'] for r in table['candidates']),
                'child_state_id':None if end is None else end['child']['state_id'],
                'exact_gain':None if end is None else str(end['gain']),
                'operation':None if end is None else end['operation'],
                'generation_starts':a['starts'], 'usage':a.get('completion',{}).get('usage')})
        initial=info['contract'].progress_order(info['p0']); final=info['contract'].progress_order(info['state'])
        projects.append({'project':p,'attempts':len(info['attempts']),'commits':len(info['commits']),
            'confirmed_revision':len(info['commits']),'component_movements':info['edits'],
            'initial_Q':str(initial),'final_Q':str(final),'total_gain':str(final-initial),
            'final_confirmed':state_dict(info['state']),'telescoping_verified':True})
    return {'protocol':VERSION,'status':state['closed'] or 'OPEN_UNCONFIRMED_SUFFIX',
        'architecture_commits':sum(len(p['commits']) for p in state['projects'].values()),
        'logical_attempts':len(state['attempts']),'generation_starts':state['generation_starts'],
        'journal_hash':state['journal_hash'],'results':rows,'projects':projects,
        'claim':DECLARATION['claim'],'control_recomputations':0,'full_g1_oracle_scans':0}


def export_summary(state, root):
    import csv
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    result=summary(state)
    durable_file(root/'summary.json',canonical_json(result).encode())
    lines=['| Project | Attempt | Parent | Outcome | Domain | Admissible | Exact committed gain | Child |',
           '|---|---:|---|---|---:|---:|---|---|']
    for r in result['results']:
        lines.append('| '+' | '.join(str(r[k]) for k in ('project','attempt','parent_state_id','outcome','domain_size','admissible','exact_gain','child_state_id'))+' |')
    durable_file(root/'table.md',('\n'.join(lines)+'\n').encode())
    for p in result['projects']:
        durable_file(root/(p['project']+'-final-confirmed.json'),canonical_json(p).encode())
        with (root/(p['project']+'-final-assignments.csv')).open('x',newline='',encoding='utf-8') as stream:
            writer=csv.writer(stream);writer.writerow(['entity_id','service_id'])
            for a in state['projects'][p['project']]['state'].assignments: writer.writerow([a.entity_id,a.service_id])
    return result
