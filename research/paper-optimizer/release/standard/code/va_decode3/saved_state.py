"""Report-only authentication. Work certainty is independent of output usability."""
import base64
from va.common import read,raw,sha,require,decode
from va.report import archive_members
from va.codec import read_outer
from .observations import diagnose

REVISION='decode3-independent-sealed-child-report-v1'

def eligibility(row,accepted,entry,init_status):
    d=row.get('completion') or {};d=decode(d) if isinstance(d,str) else d;p=d.get('provider_object') or {};attempts=d.get('physical_requests') or []
    ambiguous=any(x.get('ambiguous_generation') for x in attempts)
    terminal=(row.get('status')=='RESPONSE_SAVED' and row.get('physical_starts')==1 and d.get('http_status')==200 and d.get('response_received') is True and p.get('done') is True and not ambiguous)
    accounting=d.get('matched_token_accounting') or {}
    known_truncated=terminal and p.get('done_reason')=='length' and accounting.get('reason')=='INITIALIZER_TRUNCATION' and d.get('input_integrity_status')=='verified'
    integrity=(terminal and row.get('usable') is True and p.get('done_reason')=='stop' and d.get('input_integrity_status')=='verified' and accounting.get('status')=='MATCHED')
    return dict(generation_eligible=False,work_certainty='KNOWN_TERMINAL_RESPONSE' if terminal else 'UNKNOWN',known_physical_starts=row.get('physical_starts',0),
        charged_starts=row.get('charged_starts'),accepted_P0_available=accepted,output_usable=row.get('usable'),known_output_truncation=known_truncated,
        evaluation_eligible=bool(accepted and integrity and entry.get('status')=='FINISHED' and init_status=='SEALED'),
        generation_integrity_verified=integrity,raw_provider_status=row.get('provider_status'),input_integrity_status=d.get('input_integrity_status'),matched_token_accounting=accounting,
        reason='Known terminal output truncation; original integrity wrapper/status retained' if known_truncated else 'Verified completed generation' if integrity else 'Unknown work or unverified generation integrity; never rescued')

def authenticate_child(root,plan,s,source_root):
    """Read archive/descriptor bindings; never generate, bind a new P0, or score."""
    state=read(root/'BATCH.json');require(state['plan_sha256']==sha(raw(plan)),'DECODE_SAVED_PLAN_BINDING');name=s['subject'];key=name+'-K03';entry=state['cells'][key]
    child=root/'_results'/key/'va_result.zip';require(sha(child.read_bytes())==entry['result_sha256'],'DECODE_RAW_CHILD_UNCHANGED');body,audit=archive_members(child)
    require(audit['state']['status']==entry['child_status'] and audit['counts']['R2_starts']==0,'DECODE_CHILD_STATUS_BINDING')
    records=[decode(x) for x in body['STATES.jsonl'].splitlines()];calls=[x['record'] for x in read_outer(body['CALLS.jsonl']) if x['kind']=='INITIALIZER']
    require(len(calls)==1,'DECODE_SAVED_ONE_CALL');row=calls[0]
    def one(kind):
        xs=[x for x in records if x['record_type']==kind];require(len(xs)==1,'DECODE_SAVED_RECORD:'+kind);return xs[0]
    init=one('INITIALIZER_STATE')['record'];e=one('MODEL_EVIDENCE_AND_EXPOSURE')['record']
    saved_init=read(root/key/'initializer/INIT.json');require(saved_init==dict(init,calls=calls) and read(root/key/'initializer/evidence.json')==e,'DECODE_ARCHIVED_STATE_MIRROR')
    refs=read(root/'_bindings'/(name+'-references.json'));require(sha(raw(refs))==s['references']['sha256'],'DECODE_SAVED_REFERENCE_BYTES');control=refs['ordinary_total3']
    from .protocol import check_control
    check_control(control,e);require(sha(raw(control))==s['control']['sha256'] and sha(raw(e))==s['evidence']['sha256'],'DECODE_SAVED_EVIDENCE_CONTROL')
    require(row['request']=={k:v for k,v in control['request'].items() if k!='format'} and row['capacity']['request_sha256']==sha(raw(row['request'])),'DECODE_SAVED_EXACT_REQUEST')
    descriptor=source_root/s['descriptor_member'];require(sha(descriptor.read_bytes())==s['descriptor_sha256']==audit['state']['spec']['descriptor_sha256'],'DECODE_SAVED_DESCRIPTOR')
    manifest=read(descriptor.parent/'manifest.json')
    for n,h in manifest['members'].items():
        b=(descriptor.parent/n).read_bytes();require(h==dict(bytes=len(b),sha256=sha(b)),'DECODE_SAVED_FULL_INPUT')
    d=row.get('completion') or {};d=decode(d) if isinstance(d,str) else d
    if d.get('raw_body_base64'):
        provider=decode(base64.b64decode(d['raw_body_base64'],validate=True));require(provider==d['provider_object'] and provider.get('response')==row.get('raw_response'),'DECODE_RAW_PROVIDER_BODY')
    p0s=[x for x in records if x['record_type']=='SEALED_NATIVE_MODEL_P0'];require(len(p0s)<=1 and bool(p0s)==audit['accepted_P0'],'DECODE_P0_AVAILABILITY')
    accepted=bool(p0s);binding=dict(child_sha256=sha(child.read_bytes()),member_hashes=audit['archive_member_hashes'],evidence_sha256=sha(raw(e)),descriptor_sha256=s['descriptor_sha256'],
        manifest_sha256=sha((descriptor.parent/'manifest.json').read_bytes()),references_sha256=s['references']['sha256'],control_binding=control['binding'],raw_response_sha256=sha((row.get('raw_response') or '').encode()))
    if accepted:
        p=p0s[0]['record'];seal=p0s[0]['seal'];decision=init['P0'];require(p['record_hash']==sha(raw({k:v for k,v in p.items() if k!='record_hash'})) and seal['P0_sha256']==sha(raw(p)),'DECODE_P0_SEAL')
        require(sha(raw(decision))==init['seal']['decision_sha256']==seal['model_decision_sha256'] and p['lineage']['initializer_seal']==init['seal'],'DECODE_MODEL_SEAL')
        require(p['lineage']['descriptor_sha256']==s['descriptor_sha256'] and seal['state_id']==p['validated_state']['state_id'],'DECODE_NATIVE_STATE_BINDING')
        require(decision['map_response_ordinal']==1 and decision['map_response_sha256']==binding['raw_response_sha256'],'DECODE_EXACT_MODEL_RESPONSE')
        from va_total3.protocol import decoded_final
        owners=decoded_final(decode(row['raw_response']),e,3)['owners'];expected={entity:owners[h] for h,ids in e['component_entities'].items() for entity in ids}
        native=p['validated_state']['assignments'];require(len(native)==len(expected) and {x['entity_id']:x['service_id'] for x in native}==expected=={x['entity_id']:x['service_id'] for x in decision['assignment']},'DECODE_SAVED_OWNERS_EXACT')
        binding.update(P0_record_hash=p['record_hash'],P0_seal=seal,state_id=p['validated_state']['state_id'],assignments_sha256=sha(raw(native)))
    return dict(binding=binding,eligibility=eligibility(row,accepted,entry,init['status']))
