"""Read-only outer projection. No scientific loader, provider, scoring or setup import."""
import csv,io,json,zipfile
from pathlib import Path
from .common import read,raw,sha,require,decode
from .codec import VERSION,encoded,encode_call,decode_call,read_outer
REQUIRED={'REPORT.md','RESULTS.csv','TRAJECTORY.csv','STATES.jsonl','CALLS.jsonl','AUDIT.json'}

def csv_read(body):
    old=csv.field_size_limit()
    try:
        csv.field_size_limit(max(old,len(body)));return list(csv.DictReader(io.StringIO(body.decode())))
    finally:csv.field_size_limit(old)
def csv_write(rows):
    out=io.StringIO(newline='');keys=list(dict.fromkeys(k for row in rows for k in row))
    if keys:
        writer=csv.DictWriter(out,fieldnames=keys);writer.writeheader();writer.writerows(rows)
    return out.getvalue().encode()
def count(value):
    if value in (None,'','null','None'):return None
    if type(value) is bool:raise ValueError('Boolean work count')
    n=int(value);require(n>=0 and str(n)==str(value),'Invalid work count');return n
def archive_members(path, *, evidence_root=None, expected_root_identity=None):
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len(set(names)) and REQUIRED<=set(names),'RESULT_ROLES_OR_DUPLICATE_PATH')
        require(all('/' not in n and '\\' not in n for n in names),'RESULT_UNSAFE_PATH')
        body={n:z.read(n) for n in names};audit=decode(body['AUDIT.json'])
        for name,digest in audit['archive_member_hashes'].items():require(name in body and sha(body[name])==digest,'RESULT_MEMBER_BINDING')
        require(REQUIRED-{'AUDIT.json'}<=set(audit['archive_member_hashes']),'UNBOUND_REQUIRED_RESULT_ROLE')
        native=audit.get('R2_audit',audit)
        if native and native.get('export_contract') is not None:
            from r2_pair.native_export import verify_evidence
            verify_evidence(native,evidence_root=evidence_root,expected_root_identity=expected_root_identity)
        return body,audit
def durable_count(study):
    """Validate journal hash envelope only, not scientific recovery or replay."""
    receipts=[]
    for path in (Path(study)/'r2/arms').glob('*/campaign.jsonl'):
        previous='0'*64;state=None;seq=0;partial=False
        with path.open('rb') as f:
            for line in f:
                if not line.endswith(b'\n'):partial=True;break
                event=decode(line);core={k:event[k] for k in ('seq','previous_hash','event','payload')}
                require(event['seq']==seq and event['previous_hash']==previous and event['event_hash']==sha(encoded(core)),'JOURNAL_ENVELOPE_INTEGRITY')
                previous=event['event_hash'];seq+=1;state=event['payload']
        if state is not None:receipts.append(dict(path=str(path),prefix_hash=previous,records=seq,partial_tail=partial,known_reserved=count(state.get('new_starts'))))
    return receipts
def work(state,child_rows,receipts):
    if child_rows is not None:
        values=[count(r.get('starts')) for r in child_rows];known=sum(v for v in values if v is not None)
        return dict(status='KNOWN' if all(v is not None for v in values) else 'UNKNOWN',exact=sum(values) if all(v is not None for v in values) else None,lower_bound=known,source='CHILD_RESULT')
    if not state.get('r2_entry_started'):return dict(status='PROVEN_NOT_STARTED',exact=0,lower_bound=0,source='NO_ENTRY')
    lower=max([r['known_reserved'] or 0 for r in receipts]+[0])
    return dict(status='UNKNOWN',exact=None,lower_bound=lower,source='POST_ENTRY_NO_CHILD_ARCHIVE',journal_receipts=receipts)
def scalars(row,details,scope):
    small={};large={}
    for k,v in row.items():
        if isinstance(v,str) and v[:1] in ('{','['):
            try:v=decode(v)
            except ValueError:pass
        if isinstance(v,(dict,list)) or isinstance(v,str) and len(v)>512:large[k]=v
        else:small[k]=v
    if large:
        index=len(details);details.append(dict(record_type='SUMMARY_DETAILS',scope=scope,record=large));small['details_ref']='STATES.jsonl#'+str(index)
    return small
def export(study,output):
    study=Path(study);output=Path(output);state=read(study/'STUDY.json') if (study/'STUDY.json').exists() else dict(status='NOT_STARTED')
    structural=state.get('spec',{}).get('P0_origin')=='CPU_STRUCTURAL'
    init_exists=(study/'initializer/INIT.json').exists()
    init=read(study/'initializer/INIT.json') if init_exists else dict(status='UNKNOWN_AFTER_ENTRY' if state.get('initializer_entry_started') else 'NOT_STARTED',P0=None,chosen_k=None,calls=[])
    states=[dict(record_type='INITIALIZER_STATE',record={k:v for k,v in init.items() if k!='calls'})]
    native_p0=study/'prepared/pair_data/P0.jsonl';native_seal=study/'prepared/P0_SEAL.json'
    accepted_native=False
    if native_p0.exists() and native_seal.exists():
        seal=read(native_seal);require(sha(native_p0.read_bytes())==seal['P0_sha256'],'NATIVE_P0_EXPORT_SEAL')
        states.append(dict(record_type='SEALED_NATIVE_STRUCTURAL_P0' if structural else 'SEALED_NATIVE_MODEL_P0',record=read(native_p0),seal=seal));accepted_native=True
    metrics=study/'prepared/pair_data/METRICS.jsonl'
    if metrics.exists():states.append(dict(record_type='INITIAL_FIXED_STATE_METRICS',record=read(metrics)))
    if (study/'initializer/evidence.json').exists():states.append(dict(record_type='MODEL_EVIDENCE_AND_EXPOSURE',record=read(study/'initializer/evidence.json')))
    if structural and (study/'MODEL_EVIDENCE.json').exists():states.append(dict(record_type='MODEL_EVIDENCE_AND_EXPOSURE',record=read(study/'MODEL_EVIDENCE.json')))
    calls=[dict(codec='va-outer-calls-v1',kind='INITIALIZER',inner_codec=VERSION,record_id=i,record=encode_call(c,i)) for i,c in enumerate(init.get('calls',[]))]
    calls += [dict(codec='va-outer-calls-v1',kind='HISTORICAL_INITIALIZER',inner_codec=VERSION,record_id=i,record=encode_call(c,i)) for i,c in enumerate(init.get('historical_calls',[]))]
    rows=[];trajectory=[];child_audit=None;child_rows=None;report_errors=[]
    child=study/'r2/tm_b_result.zip'
    if child.exists():
        body,child_audit=archive_members(child)
        child_rows=[r for r in csv_read(body['RESULTS.csv']) if r.get('namespace')=='B_R2_ARM']
        require(len(child_rows)==1,'ONE_FRESH_R2_RESULT')
        for line in body['STATES.jsonl'].splitlines():states.append(dict(record_type='R2_STATE',record=decode(line)))
        for i,line in enumerate(body['CALLS.jsonl'].splitlines()):
            record=decode(line);decode_call(record,child_audit.get('calls_format'),i)
            calls.append(dict(codec='va-outer-calls-v1',kind='R2',inner_codec=child_audit.get('calls_format'),record_id=i,record=record))
        rows=[scalars(dict(r,namespace='FRESH_B_MODEL_R2'),states,'RESULTS') for r in child_rows]
        trajectory=[scalars(r,states,'TRAJECTORY') for r in csv_read(body['TRAJECTORY.csv'])]
    try:receipts=durable_count(study)
    except Exception as exc:receipts=[];report_errors.append(dict(scope='JOURNAL_ACCOUNTING',status='UNAVAILABLE',error=type(exc).__name__+': '+str(exc)))
    r2=work(state,child_rows,receipts)
    initial=None if not init_exists and state.get('initializer_entry_started') else len(init.get('calls',[]))
    require(initial is None or initial<=state.get('spec',{}).get('initializer_starts',3),'INITIALIZER_BUDGET_INTEGRITY')
    if r2['exact'] is not None:require(r2['exact']<=state.get('spec',{}).get('R2_starts',45),'R2_BUDGET_INTEGRITY')
    counts=dict(initializer_starts=initial,R2_starts=r2['exact'],total_starts=None if initial is None or r2['exact'] is None else initial+r2['exact'],
        known_total_lower_bound=(initial if initial is not None else 0)+r2['lower_bound'],R2_accounting=r2,
        initializer_accounting='UNKNOWN_AFTER_ENTRY' if initial is None else 'KNOWN')
    if init.get('historical_starts'):
        counts.update(historical_initializer_starts=init['historical_starts'],lineage_total_starts=None if counts['total_starts'] is None else init['historical_starts']+counts['total_starts'],new_ceiling=46,lineage_ceiling=55)
    if not rows:rows=[dict(namespace='FRESH_B_MODEL_R2',status='UNKNOWN_AFTER_ENTRY' if state.get('r2_entry_started') else 'NOT_RUN',starts=r2['exact'],scientifically_closed=False)]
    rows[0].update(initializer_status=init['status'],initializer_starts=initial,total_starts=counts['total_starts'],known_total_lower_bound=counts['known_total_lower_bound'])
    report=('Fresh Parser-B model initialization and one conditional R2 arm.\n\nStatus: '+state.get('status','UNKNOWN')+
        '\nInitializer: '+init['status']+'; accepted k: '+str(init.get('chosen_k'))+'; R2 accounting: '+r2['status']+
        '\nNew charged starts: '+str(counts['total_starts'])+'; known lower bound: '+str(counts['known_total_lower_bound'])+
        '\nHistorical imported starts: '+str(init.get('historical_starts',0))+'; cumulative lineage ceiling: '+str(state.get('spec',{}).get('lineage_ceiling','not applicable'))+
        '\nInitializer condition: '+str(init.get('condition'))+'; correction branch: '+str((init.get('correction') or {}).get('kind'))+
        '\n\nOnly the target model chooses catalog and owners. A valid weak architecture remains a result. Catalog labels describe initial responsibilities, not necessarily endpoint membership. No historical control is scheduled.\n'
        'No child archive after entry means unknown work, not zero. Technical closure is not architectural success or convergence.\n'
        'Exact requests occur once per call with validated same-record references. Large details and source exposure are in STATES.jsonl.\n'
        'Durable study: '+str(study)+'\n')
    if state.get('spec',{}).get('pilot_scope')=='INITIALIZER_ONLY':
        require(r2['exact']==0 and not state.get('r2_entry_started') and not child.exists(),'QUALITY_NO_R2_AUTHORITY')
        rows[0].update(namespace='RESPONSIBILITY_INITIALIZER_PILOT',status='P0_SEALED' if accepted_native else init['status'],R2_status='NOT_SCHEDULED',scientifically_closed=state.get('status') in ('COMPLETE','INITIALIZER_FAILED','CAPACITY_BLOCKED'),commits=0,movements=0,scan_entries=0)
        maximum=state.get('spec',{}).get('initializer_starts',3)
        report=report.replace('Fresh Parser-B model initialization and one conditional R2 arm.','New responsibility-catalog initializer-only pilot. R2 is NOT SCHEDULED; maximum '+('three' if maximum==3 else str(maximum))+' model starts.')
        report+='\nSource witnesses verify existence only and impose no ownership locks. Catalog/ownership may change together in the single shared mechanical correction. No metric chooses an option or triggers a retry.\n'
    if structural:
        require(initial==0 and not state.get('initializer_entry_started') and not init_exists,'STRUCTURAL_ZERO_INITIALIZER')
        from va_core_r2.contract import packet
        provenance=packet(state['spec']['subject'])
        states.append(dict(record_type='STRUCTURAL_P0_PROVENANCE',record=provenance))
        rows[0].update(namespace='CPU_STRUCTURAL_P0_R2',initializer_status='NOT_SCHEDULED',P0_origin='CPU_STRUCTURAL',fixed_k=state['spec']['fixed_k'])
        report=('Exact saved VA-B6-STRUCT-CORE-1 MOD_PEAK P0 followed by unchanged R2.\n\n'
            'Status: '+state['status']+'; origin CPU_STRUCTURAL; initializer calls 0; new starts '+str(counts['total_starts'])+
            '; known lower bound '+str(counts['known_total_lower_bound'])+'.\n'
            'No new baseline, catalog or ownership decision. Inherited construction, source caveats and charges remain in STRUCTURAL_P0_PROVENANCE.\n'
            'Model exposure: '+str(state.get('spec',{}).get('view','UNRECORDED'))+'; all host history remains. Q is the search objective only.\n'
            'Current external SM/Static ICP/IFN and background metrics are evaluated separately after closure; legacy observations are not renamed.\n'
            'The last confirmed endpoint is retained, including unchanged/abstained results. Unknown work is not zero and is not retried. No promotion or advice.\n'
            'Durable study: '+str(study)+'\n')
    if child_audit and child_audit.get('disconnected_diagnostics'):
        from r2_pair.saved_diagnostics import messages
        report+='\nSaved R2 exceptions:\n'+'\n'.join(messages(child_audit['disconnected_diagnostics']))+'\n'
        report+='Exact durable journal/checkpoint/table/request/provider bytes: AUDIT.json.R2_audit.disconnected_diagnostics.\n'
    members={'REPORT.md':report.encode(),'RESULTS.csv':csv_write(rows),'TRAJECTORY.csv':csv_write(trajectory),
             'STATES.jsonl':b''.join(raw(s) for s in states),'CALLS.jsonl':b''.join(raw(c) for c in calls)}
    audit=dict(version='va-result-v1',required_roles=sorted(REQUIRED),optional_roles=[],calls_format='va-outer-calls-v1',state=state,counts=counts,
        initializer_status=init['status'],accepted_model_decision=init.get('P0') is not None,accepted_P0=accepted_native,R2_audit=child_audit,report_errors=report_errors,
        archive_member_hashes={n:sha(b) for n,b in members.items()})
    members['AUDIT.json']=raw(audit);output.mkdir(parents=True,exist_ok=True);target=output/'va_result.zip';part=output/'va_result.zip.part'
    with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in members.items():z.writestr(n,b)
    archive_members(part);read_outer(members['CALLS.jsonl']);part.replace(target)
    result=dict(status=state.get('status','NOT_STARTED'),study_root=str(study),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=counts)
    print('SAVED RESULT PATH:',str(target),flush=True);return result
