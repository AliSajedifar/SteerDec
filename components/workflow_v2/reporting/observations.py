"""Additive saved observations from authenticated native members and occurrences."""
from pathlib import Path
import hashlib, math
from bundle_runtime import HERE, PINS, atomic_create, need, read, ref, sha, raw

VERSION = 'steerdec-saved-observations-v1'
METRICS = ('prompt_eval_count','eval_count','prompt_eval_cached_count',
           'total_duration','load_duration','prompt_eval_duration','eval_duration')


def unavailable(reason):
    return dict(status='UNAVAILABLE',complete=False,value=None,reason=reason)


def nonnegative(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def calls_from_member(members, audit, hint=None):
    """A hint can locate exact already-bound bytes, never create ownership."""
    from r2_pair.call_codec import read_calls
    body=members['CALLS.jsonl']
    if hint is not None:
        body=Path(hint).read_bytes()
        need(hashlib.sha256(body).hexdigest()==audit['archive_member_hashes']['CALLS.jsonl'],
             'INVALID_OBSERVATION_CALLS_HINT')
    return read_calls(body,audit)


def _native_usage(rows, reserved_logical_calls, *, counts_known, all_responded):
    """Reduce already authenticated occurrences; counts and measurements stay distinct."""
    starts=sum(r['physical_starts'] for r in rows) if counts_known else None
    responses=sum(r['response_received'] for r in rows)
    counts_complete=counts_known and all_responded
    metric_values={}
    for key in METRICS:
        values=[r['provider_usage'][key] for r in rows if r['response_received'] and r['provider_usage'] is not None and r['provider_usage'].get(key) is not None]
        full=counts_complete and len(values)==responses
        # A verified zero-start ledger establishes zero; missing rows do not.
        subtotal=sum(values) if values or starts==0 else None
        metric_values[key]=dict(status='RECORDED' if full else 'PARTIAL' if values else 'UNAVAILABLE',
            total=subtotal if full else None,retained_subtotal=subtotal,observations=len(values),complete=full,
            unit='nanoseconds' if key.endswith('duration') else 'provider_reported_tokens',
            reason=None if full else 'MISSING_OR_INCOMPLETE_COMPLETED_RESPONSE_USAGE')
    times=[r['generation_transport_seconds'] for r in rows if r['physical_starts'] and r['generation_transport_seconds'] is not None]
    timed=counts_complete and len(times)==starts
    provider_complete=all(value['complete'] for value in metric_values.values())
    complete=counts_complete and provider_complete and timed
    reason=(None if complete else
        'INCOMPLETE_RETAINED_NATIVE_RESPONSES_OR_COUNTERS' if not counts_complete else
        'MISSING_OR_INCOMPLETE_COMPLETED_RESPONSE_USAGE_AND_TRANSPORT_SPANS' if not provider_complete and not timed else
        'MISSING_OR_INCOMPLETE_COMPLETED_RESPONSE_USAGE' if not provider_complete else
        'MISSING_OR_INCOMPLETE_TRANSPORT_SPANS')
    usage=dict(status='RECORDED' if complete else 'PARTIAL',complete=complete,
        reason=reason,
        scope='This authenticated native arm only; reserved logical calls, physical starts and responses are distinct.',
        reserved_logical_calls=reserved_logical_calls,physical_starts=starts if counts_complete else None,
        completed_responses=responses if counts_complete else None,
        observed_physical_starts=starts,observed_completed_responses=responses,
        counts_complete=counts_complete,provider_usage=metric_values,
        generation_transport_seconds=dict(total=sum(times) if timed else None,
            retained_subtotal=sum(times) if times or starts==0 else None,complete=timed,
            reason=None if timed else 'MISSING_OR_INCOMPLETE_TRANSPORT_SPANS',unit='seconds',
            additive_to_native_wall=False),occurrences=rows,token_billing=None)
    return usage


def native_observations(result, archive, evidence_root, record, calls_hint=None):
    from r2_pair.native_export import read_native
    from r2_pair.report import compact
    from va.codec import encoded
    from steerdec import verifier_refinement as engine
    review=dict(result['review'],path=str(archive))
    need(review['sha256']==record['native_archive']['sha256'], 'OBSERVATION_ARCHIVE_BINDING')
    members,audit,verified=read_native(review,evidence_root=evidence_root,
        expected_root_identity=record['evidence_root_identity'])
    manifest=audit['campaign_manifest']
    need(len(manifest['arms'])==len(result['arms'])==1, 'OBSERVATION_SINGLE_ARM_REQUIRED')
    arm=manifest['arms'][0];aid=arm['arm_id'];folder=evidence_root/'arms'/aid
    chain,journal=engine.read_journal(folder/'campaign.jsonl')
    need(not chain['torn_tail'], 'OBSERVATION_TORN_JOURNAL')
    project=journal['projects'][arm['project']]
    expected={}
    for round_ in project['rounds']:
        for stage in round_['stages']:
            key=(arm['project'],arm['arm'],round_['number'],stage['name'])
            need(key not in expected,'OBSERVATION_DUPLICATE_STAGE')
            expected[key]=(round_,stage)
    calls=calls_from_member(members,audit,calls_hint)
    seen=set();logical=set();physical_ids=set();rows=[];counts_known=True;all_responded=True
    for index,call in enumerate(calls):
        key=tuple(call[k] for k in ('project','arm','round','stage'))
        need(key in expected and key not in seen,'OBSERVATION_FOREIGN_OR_DUPLICATE_OCCURRENCE')
        seen.add(key);round_,stage=expected[key]
        need(encoded(call['receipt'])==encoded(compact(stage)), 'OBSERVATION_STAGE_RECEIPT_CONFLICT')
        for kind in ('request','completion'):
            if stage.get(kind):
                need(encoded(call.get(kind))==encoded(compact(engine.get(folder,stage[kind]))),
                     'OBSERVATION_'+kind.upper()+'_CONFLICT')
            else:need(kind not in call, 'OBSERVATION_UNBOUND_'+kind.upper())
        reserved=stage.get('reservation_status',stage.get('reservation'))
        lid=stage.get('logical_id');starts=stage.get('physical_starts')
        counts_known &= type(starts) is int and starts>=0 and reserved in ('RESERVED','NOT_RESERVED')
        if reserved=='RESERVED':
            need(lid==round_['id']+':'+stage['name'] and lid not in logical,'OBSERVATION_LOGICAL_OWNER')
            logical.add(lid)
        elif reserved=='NOT_RESERVED':
            need(starts==0 and not stage.get('completion'),'OBSERVATION_UNISSUED_CONFLICT')
        completion=call.get('completion')
        received=False;usage=None;seconds=None;requests=[]
        if completion is not None:
            need(isinstance(completion,dict) and completion.get('logical_request_id')==lid,
                 'OBSERVATION_COMPLETION_OWNER')
            requests=completion.get('physical_requests',[])
            need(isinstance(requests,list),'OBSERVATION_PHYSICAL_RECORDS')
            for physical in requests:
                pid=physical.get('physical_request_id')
                need(physical.get('logical_request_id')==lid and isinstance(pid,str) and pid not in physical_ids,
                     'OBSERVATION_PHYSICAL_OWNER')
                physical_ids.add(pid)
                need(physical.get('payload_sha256')==hashlib.sha256(encoded(call['request'])).hexdigest(),
                     'OBSERVATION_PHYSICAL_PAYLOAD')
            need(type(completion.get('response_received')) is bool,'OBSERVATION_RESPONSE_STATUS')
            received=completion['response_received']
            usage=completion.get('usage')
            need(usage is None or isinstance(usage,dict),'OBSERVATION_USAGE_TYPE')
            if usage is not None:
                need(usage.get('origin')=='provider' and usage.get('duration_unit')=='nanoseconds',
                     'OBSERVATION_USAGE_UNITS')
                need(all(usage.get(k) is None or nonnegative(usage[k]) for k in METRICS),
                     'OBSERVATION_USAGE_VALUE')
            seconds=completion.get('elapsed_generation_transport_seconds')
            need(seconds is None or nonnegative(seconds),'OBSERVATION_TRANSPORT_TIME')
        all_responded &= (reserved=='NOT_RESERVED' and starts==0) or (received and starts==len(requests)==1)
        rows.append(dict(member_record=index,project=key[0],arm=key[1],round=key[2],stage=key[3],
            logical_id=lid,reservation_status=reserved,physical_starts=starts,
            response_received=received,physical_request_ids=[p['physical_request_id'] for p in requests],
            request_reference=stage.get('request'),completion_reference=stage.get('completion'),
            provider_usage=usage,generation_transport_seconds=seconds))
    need(seen==set(expected),'OBSERVATION_STAGE_COVERAGE')
    need(len(logical)==project['new_starts']==result['arms'][0]['starts'],'OBSERVATION_RESERVATION_COUNT')
    usage=_native_usage(rows,len(logical),counts_known=counts_known,all_responded=all_responded)
    timings=[];timing_ids=set()
    for span in audit.get('timings',[]):
        identity=(span.get('invocation_id'),span.get('segment'))
        need(isinstance(identity[0],str) and type(identity[1]) is int and identity not in timing_ids,
             'OBSERVATION_TIMING_OCCURRENCE')
        timing_ids.add(identity)
        need(span.get('arm') in (None,aid),'OBSERVATION_TIMING_ARM')
        need(all(span.get(k) is None or nonnegative(span[k]) for k in ('wall_seconds','cpu_seconds')),
             'OBSERVATION_TIMING_VALUE')
        observed=span.get('duration_status')=='OBSERVED' and bool(span.get('ended_at'))
        timings.append(dict(span,wall_seconds=span.get('wall_seconds') if observed else None,
                            cpu_seconds=span.get('cpu_seconds') if observed else None,additive=False))
    timing_complete=bool(timings) and all(t.get('duration_status')=='OBSERVED' and t.get('ended_at') and
        t.get('wall_seconds') is not None and t.get('cpu_seconds') is not None for t in timings)
    timing=dict(status='RECORDED' if timing_complete else 'PARTIAL' if timings else 'UNAVAILABLE',
        complete=timing_complete,
        scope='Retained native invocation segments; nested scopes are not additive. Not whole public invocation time.',
        unit='seconds',total=None,spans=timings,
        reason=None if timing_complete else 'INCOMPLETE_NATIVE_TIMING_SPANS' if timings else 'NO_AUTHENTICATED_NATIVE_TIMING_SPANS')
    provenance=dict(archive_sha256=review['sha256'],audit_member_sha256=hashlib.sha256(members['AUDIT.json']).hexdigest(),
        calls_member=dict(name='CALLS.jsonl',sha256=audit['archive_member_hashes']['CALLS.jsonl'],codec=audit.get('calls_format')),
        evidence_root_identity=record['evidence_root_identity'],native_reader_verification=verified,
        campaign=journal['campaign'],arm_id=aid,project=arm['project'],
        journal=dict(member='arms/'+aid+'/campaign.jsonl',sha256=sha(folder/'campaign.jsonl')),
        ownership='Result references -> native archive/member hashes -> verified journal -> exact stage/request/completion and physical logical owner.')
    return usage,timing,provenance


def publish(from_state,out,*,calls_hint=None):
    import user_intent_adapter as a
    import user_intent_state as s
    path=Path(from_state).resolve();destination=Path(out).resolve()/'OBSERVATIONS.v1.json'
    with s.validation_scope():
        final=a.load_parent(path)
        need(final['kind']==s.RESULT_ORIGIN,'VERIFIED_RESULT_STATE_REQUIRED')
        record=final['record']
        result_path=a.checked_reference(record['native_result'],path)
        archive=a.checked_reference(record['native_archive'],path)
        result=read(result_path)
        usage,timing,provenance=native_observations(result,archive,result_path.parent/'r2',record,calls_hint)
        related={}
        for name in ('RESULTS.json','RESULTS.presentation-v1.json','REPORT_FINALIZATION.json'):
            candidate=path.parent/name
            if candidate.exists():related[name]=dict(reference=ref(candidate,destination),role='Preserved adjacent artifact; not observation ownership authority')
        value=dict(schema=VERSION,result_state=ref(path,destination),
            identity={k:record[k] for k in ('revision_id','base_snapshot_id','producer_sha256','evidence_root_identity')},
            recorded_scientific_status=dict(result=result['status'],native_arm=result['arms'][0]['status'],closure=record['closure']),
            native_result=ref(result_path,destination),native_archive=ref(archive,destination),
            provenance=provenance,related_artifacts=related,
            observations=dict(native_usage=usage,native_timings=timing,
                translation_usage=unavailable('NO_RETAINED_OWNERSHIP_CHAIN_FOR_TRANSLATION_USAGE'),
                public_invocation_timing=unavailable('NO_RETAINED_OWNERSHIP_CHAIN_FOR_PUBLIC_TIMING')),
            reader=dict(feature_manifest_sha256=sha(HERE/'metadata/FEATURE_IDENTITIES.json'),
                pins_sha256=sha(HERE/'PINS.json'),standard_producer=PINS['dependencies']['standard']['sha256']),
            delivery_complete=False,new_calls=dict(model_calls=0,provider_setups=0,translations=0,native_episodes=0,candidate_scans=0))
        atomic_create(destination,value)
    return dict(status='OBSERVATION_SUPPLEMENT_COMPLETE',observation_report=str(destination),
        observation_report_sha256=sha(destination),result_state=str(path),revision_id=record['revision_id'],
        component_status={k:v['status'] for k,v in value['observations'].items()},
        delivery_complete=False,new_model_calls=0)
