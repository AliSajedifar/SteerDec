"""Read-only R2 closing audit. Reuses only pure projection/encoding helpers from
the prior terminal export audit; no R3 controller, policy or persistence imports.
"""
from pathlib import Path
from fractions import Fraction
from copy import deepcopy
import hashlib,json,os,io

REVISION="r2-final-reference-single-stream-terminal-v1"
ZERO="0"*64

def wire(value):
    if type(value) is Fraction:return dict(type='steerdec-exact-rational-v1',numerator=value.numerator,denominator=value.denominator)
    if isinstance(value,dict):return {k:wire(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [wire(v) for v in value]
    return value

def canonical(value):return json.dumps(wire(value),sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()

def digest(raw):return hashlib.sha256(raw).hexdigest()

def fingerprint(value):return digest(canonical(value))

def decode(raw):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('Duplicate JSON key')
            d[k]=v
        if d.get('type')=='steerdec-exact-rational-v1':
            if set(d)!={'type','numerator','denominator'} or type(d['numerator']) is not int or type(d['denominator']) is not int or d['denominator']<=0:
                raise ValueError('Invalid rational record')
            if wire(Fraction(d['numerator'],d['denominator']))!=d:raise ValueError('Noncanonical rational record')
        return d
    def invalid(_):raise ValueError('Nonfinite JSON number')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)

def stat_key(stat):return (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)

def pick(obj,keys):return {k:obj.get(k) for k in keys}

def scientific_projection(state,retained_states=None):
    """Compare scientific endpoints/history and stage evidence, not runtime timers.

    Accept the in-memory state or its compact SUMMARY plus RETAINED_STATES.
    This does not rescore candidates, recompute Q or replay recovery.
    """
    out=pick(state,('campaign','binding','status','stop','new_starts','fresh_scans','commits','origins','tables'))
    out['projects']={}
    for name,p in state['projects'].items():
        states=p.get('states') if retained_states is None else retained_states[name]
        if not states:raise ValueError('Missing confirmed assignments: '+name)
        ids=[s['state_id'] for s in states]
        if 'state_ids' in p and p['state_ids']!=ids:raise ValueError('Summary confirmed state IDs disagree: '+name)
        if p.get('retained_state_id',ids[-1])!=ids[-1]:raise ValueError('Summary final state ID disagrees: '+name)
        q=next((r['retained_Q'] for r in reversed(p['rounds']) if r.get('retained_Q') is not None),p['imported_Q'])
        if p.get('retained_Q',q)!=q:raise ValueError('Summary final Q disagrees: '+name)
        row=pick(p,('status','new_starts','fresh_scans','commits','edits','initial_Q','imported_Q','inherited_movements','inherited_attempts','inherited_revisions','inherited_history_events','inherited_scan_entries','completed_old_rounds'))
        row.update(states=states,retained_Q=q,rounds=[])
        for r in p['rounds']:
            rr=pick(r,('id','number','status','context_id','incumbent_table','retained_Q','committed_gain','terminal_reason','integrity_error','finalization'))
            rr['commit']=None if not r.get('commit') else pick(r['commit'],('reference','revision_id'))
            rr['pending']=None if not r.get('pending') else pick(r['pending'],('context_id','revision_id','table_hash'))
            rr['stages']=[fingerprint(pick(s,('name','status','logical_id','reservation_status','physical_starts','focus','table_hash','pool_gain',
                'actual_fresh_assessment','actual_reconstruction','duplicate_focus','new_information','metrics','assessment_source',
                'complete_assessment_use','coverage_occurrence','memory_occurrence_id','memory_plan_id','memory_plan','request','completion','provider_events'))) for s in r['stages']]
            row['rounds'].append(rr)
        out['projects'][name]=row
    return wire(out)

def final_bindings(projection):
    if projection is None:return None
    out=pick(projection,('campaign','status','stop','new_starts','fresh_scans','commits'))
    out['movements']=sum(p['edits'] for p in projection['projects'].values())
    out['projects']={}
    for n,p in projection['projects'].items():
        out['projects'][n]={**pick(p,('status','new_starts','fresh_scans','commits','edits','retained_Q')),
            'final_state_id':p['states'][-1]['state_id'],'final_assignments_sha256':fingerprint(p['states'][-1]['assignments']),
            'confirmed_states_sha256':fingerprint(p['states']),'confirmed_state_count':len(p['states']),
            'rounds':len(p['rounds']),'round_evidence_sha256':fingerprint(p['rounds'])}
    return out

def limit_checks(projection):
    projects=projection['projects']
    from .search_profile import from_record
    profile=from_record(projection['binding'].get('search_profile'))
    starts=45 if profile is None else profile.starts;rounds=15 if profile is None else profile.rounds
    total_starts=270 if profile is None else profile.starts;total_commits=90 if profile is None else profile.rounds
    totals=all(sum(p[k] for p in projects.values())==projection[k] for k in ('new_starts','fresh_scans','commits'))
    per_project={n:all(type(p[k]) is int and 0<=p[k]<=limit for k,limit in [('new_starts',starts),('fresh_scans',starts),('edits',rounds),('commits',rounds)]) and len(p['rounds'])<=rounds for n,p in projects.items()}
    return dict(project_totals_match=totals,per_project=per_project,cohort=projection['new_starts']<=total_starts and projection['fresh_scans']<=total_starts and projection['commits']<=total_commits,
        scope='Existing selected R2 six-project ceilings only, not new allowance or a replay of candidate validity.')


def audit_export(root, state, *, recovered_prefix_records=None):
    """Capture raw bytes, chain/count and final referenced objects in one read.

    The caller holds the campaign host lock and the scientific writer has closed.
    No historical checkpoint/project body is opened. Tail/conflict evidence is
    returned unchanged and never repaired or used to choose another endpoint.
    """
    root=Path(root).resolve();path=root/'campaign.jsonl';files={};errors=[]
    events=[];previous=ZERO;terminal=None;count=0;valid_bytes=0;invalid=False;tail=0
    expected=scientific_projection(state) if state is not None else None;observed=None;limits=None
    if expected is None:errors.append('No in-memory scientific state available for export reconciliation')
    index=dict(revision=REVISION,events=events,source_sha256=None,source_bytes=None)
    try:
        captured=io.BytesIO();digestor=hashlib.sha256();path_before=stat_key(path.stat())
        with path.open('rb') as stream:
            before=stat_key(os.fstat(stream.fileno()))
            for line in stream:
                captured.write(line);digestor.update(line)
                if not line.endswith(b'\n'):
                    tail+=len(line);errors.append('Incomplete trailing bytes preserved');continue
                count+=1
                if invalid:continue
                try:
                    event=decode(line)
                    core=dict(seq=len(events),previous_hash=previous,event='checkpoint',payload=event['payload'])
                    wanted={**core,'event_hash':fingerprint(core)}
                    if canonical(wanted)+b'\n'!=line:raise ValueError('Journal sequence/chain/canonical content mismatch')
                    terminal=event['payload'];previous=event['event_hash'];valid_bytes+=len(line)
                    events.append(dict(seq=event['seq'],event_hash=event['event_hash'],previous_hash=event['previous_hash'],
                                       checkpoint_sha256=fingerprint(terminal)))
                except (ValueError,KeyError,TypeError,UnicodeDecodeError) as exc:
                    invalid=True;errors.append('Invalid complete record '+str(count)+': '+str(exc))
            after=stat_key(os.fstat(stream.fileno()))
        raw=captured.getvalue();files['ledger/campaign.jsonl']=raw
        path_after=stat_key(path.stat())
        # On Windows, stat and fstat can expose different ctime meanings.
        # Compare each API with itself; cross-check device/inode/size/mtime.
        stable=before==after and path_before==path_after and before[:4]==path_after[:4] and len(raw)==before[2]
        if not stable:errors.append('Journal metadata changed during closing read')
        index.update(source_sha256=digestor.hexdigest(),source_bytes=len(raw),raw_member='ledger/campaign.jsonl',
            valid_bytes=valid_bytes,valid_record_count=len(events),complete_line_records=count,tail_bytes=tail,
            stable_metadata_observed=stable,terminal=events[-1] if events else None,final_project_references={})
        if terminal is None:errors.append('No valid terminal checkpoint')
        else:
            terminal=deepcopy(terminal)
            if terminal.pop('project_reference_encoding',False):
                projects={}
                for name,ref in terminal['projects'].items():
                    target=(root/ref['member']).resolve()
                    if not target.is_relative_to(root):raise ValueError('Final project reference escapes ledger')
                    target_before=stat_key(target.stat())
                    with target.open('rb') as stream:
                        a=stat_key(os.fstat(stream.fileno()));b=stream.read();c=stat_key(os.fstat(stream.fileno()))
                    target_after=stat_key(target.stat())
                    if a!=c or target_before!=target_after or a[:4]!=target_after[:4] or len(b)!=a[2] or digest(b)!=ref['sha256']:
                        raise ValueError('Final project reference identity or stability mismatch: '+name)
                    member='ledger/'+ref['member'];files[member]=b;projects[name]=decode(b)
                    index['final_project_references'][name]=dict(member=member,ledger_reference=ref,bytes=len(b))
                terminal['projects']=projects
            observed=scientific_projection(terminal);limits=limit_checks(observed)
            if not limits['project_totals_match'] or not limits['cohort'] or not all(limits['per_project'].values()):errors.append('Scientific counter/ceiling mismatch')
            if expected is not None and observed!=expected:errors.append('Terminal scientific projection differs from exported state')
            if terminal['status']!='COMPLETE':errors.append('Scientific workflow is not closed')
            if stat_key(path.stat())!=path_after:errors.append('Journal changed while reading final project references')
    except (OSError,ValueError,KeyError,TypeError) as exc:
        errors.append(type(exc).__name__+': '+str(exc))
    prefix=recovered_prefix_records
    valid_prefix=type(prefix) is int and 0<=prefix<=len(events)
    if prefix is not None and not valid_prefix:errors.append('Invocation prefix count is incompatible with current stream')
    mismatch=invalid or expected is not None and observed is not None and observed!=expected
    status='MISMATCH' if mismatch else 'INCOMPLETE' if errors else 'VERIFIED'
    audit=dict(revision=REVISION,status=status,errors=errors,read_only=True,
        journal=dict(source_sha256=index['source_sha256'],source_bytes=index['source_bytes'],raw_member=index.get('raw_member'),
                     complete_line_records=count,valid_record_count=len(events),tail_bytes=tail),
        scientific_projection_equal=None if observed is None or expected is None else observed==expected,
        expected_scientific_sha256=None if expected is None else fingerprint(expected),observed_scientific_sha256=None if observed is None else fingerprint(observed),
        observed_final_bindings=final_bindings(observed),limits=limits,
        count_scope=dict(total_journal_records=len(events),recovered_prefix_records=prefix if valid_prefix else None,
            records_appended_this_invocation=len(events)-prefix if valid_prefix else None,
            R2_persistence_work_counters='NOT_INSTRUMENTED; no equivalence to invocation-local R3 counters is asserted',
            checkpoint_timing='The final payload precedes its own append/fsync timing. In-memory timings can include that append; a reopened checkpoint exposes the prior timing snapshot. Timers are excluded from scientific equality.'),
        consistency='Journal identity, index and captured raw bytes derive from the same stream. Only final referenced project bodies are loaded. '
            'Metadata/hash checks establish an observed stable read, not remote-storage or power-loss attestation. Historical Integrated evidence remains unresolved.')
    index['terminal_audit_status']=status
    files['JOURNAL_INDEX.json']=canonical(index)+b'\n';files['TERMINAL_AUDIT.json']=canonical(audit)+b'\n'
    return files
