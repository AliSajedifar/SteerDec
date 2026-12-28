"""Shared observation reducer over sealed native members, never adjacent logs."""
from datetime import datetime, timedelta
from pathlib import Path
import hashlib
import math
from global_k54.common import require as need


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


METRICS = ('prompt_eval_count','eval_count','prompt_eval_cached_count',
           'total_duration','load_duration','prompt_eval_duration','eval_duration')


def unavailable(reason):
    return dict(status='UNAVAILABLE',complete=False,value=None,reason=reason)


def nonnegative(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def utc(value):
    need(isinstance(value, str), 'INVALID_OBSERVATION_TIMESTAMP')
    stamp = datetime.fromisoformat(value)
    need(stamp.utcoffset() == timedelta(0), 'INVALID_OBSERVATION_UTC')
    return stamp


def calls_from_member(members, audit, hint=None):
    """A hint can locate exact already-bound bytes, never create ownership."""
    from r2_pair.call_codec import read_calls
    body=members['CALLS.jsonl']
    if hint is not None:
        body=Path(hint).read_bytes()
        need(hashlib.sha256(body).hexdigest()==audit['archive_member_hashes']['CALLS.jsonl'],
             'INVALID_OBSERVATION_CALLS_HINT')
    return read_calls(body,audit)


def reduce_usage(rows, reserved_logical_calls, *, counts_known, all_responded, scope):
    """Reduce already authenticated occurrences; counts and measurements stay distinct."""
    known_starts = [r['physical_starts'] for r in rows if type(r['physical_starts']) is int]
    starts = sum(known_starts) if counts_known else None
    received = sum(r['response_received'] for r in rows)
    # A transport response (including a provider error) does not by itself
    # establish provider completion. Unknown completion stays distinct from 0.
    done = sum(r['provider_done'] is True for r in rows)
    completion_known = counts_known and all(
        r['physical_starts'] == 0 or type(r['provider_done']) is bool for r in rows)
    counts_complete = completion_known and all_responded and done == starts
    metric_values={}
    for key in METRICS:
        values=[r['provider_usage'][key] for r in rows if r['response_received'] and r['provider_usage'] is not None and r['provider_usage'].get(key) is not None]
        full=counts_complete and len(values)==starts
        # A verified zero-start ledger establishes zero; missing rows do not.
        subtotal=sum(values) if values or starts==0 else None
        metric_values[key]=dict(status='RECORDED' if full else 'PARTIAL' if values else 'UNAVAILABLE',
            total=subtotal if full else None,retained_subtotal=subtotal,observations=len(values),complete=full,
            expected_physical_starts=starts, unit='nanoseconds' if key.endswith('duration') else 'provider_reported_tokens',
            reason=None if full else 'MISSING_OR_INCOMPLETE_COMPLETED_RESPONSE_USAGE')
    times=[r['generation_transport_seconds'] for r in rows if r['physical_starts'] and r['generation_transport_seconds'] is not None]
    timed=counts_complete and len(times)==starts
    provider_complete=all(value['complete'] for value in metric_values.values())
    complete=counts_complete and provider_complete and timed
    reason=(None if complete else
        'INCOMPLETE_RETAINED_RESPONSES_OR_COUNTERS' if not counts_complete else
        'MISSING_OR_INCOMPLETE_COMPLETED_RESPONSE_USAGE_AND_TRANSPORT_SPANS' if not provider_complete and not timed else
        'MISSING_OR_INCOMPLETE_COMPLETED_RESPONSE_USAGE' if not provider_complete else
        'MISSING_OR_INCOMPLETE_TRANSPORT_SPANS')
    usage=dict(status='RECORDED' if complete else 'PARTIAL',complete=complete,
        reason=reason,
        scope=scope,
        reserved_logical_calls=reserved_logical_calls,physical_starts=starts,
        completed_responses=done if completion_known else None,
        observed_physical_starts=sum(known_starts) if known_starts or counts_known else None,
        observed_transport_responses=received, observed_completed_responses=done,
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
        counts_known &= type(starts) is int and starts in (0,1) and reserved in ('RESERVED','NOT_RESERVED')
        if reserved=='RESERVED':
            need(lid==round_['id']+':'+stage['name'] and lid not in logical,'OBSERVATION_LOGICAL_OWNER')
            logical.add(lid)
        elif reserved=='NOT_RESERVED':
            need(starts==0 and not stage.get('completion'),'OBSERVATION_UNISSUED_CONFLICT')
        completion=call.get('completion')
        received=False;usage=None;seconds=None;requests=[];done=None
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
            need((starts is None or starts == len(requests)) and
                 type(completion.get('response_received')) is bool and
                 (not completion['response_received'] or len(requests) == 1), 'OBSERVATION_RESPONSE_STATUS')
            received=completion['response_received']
            provider = completion.get('provider_object')
            # The replay client also decodes JSON on HTTP failures. A done
            # flag in an error envelope cannot prove a completed generation.
            http = completion.get('http_status')
            if requests and 'status' in requests[0]:
                status = requests[0]['status']
                need((type(status) is int) == received and (http is None or http == status),
                     'OBSERVATION_HTTP_STATUS')
                http = status
            if (received and http == 200 and isinstance(provider, dict) and 'error' not in provider
                    and type(provider.get('done')) is bool):
                done = provider['done']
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
            context_input_tokens=(stage.get('sizing') or {}).get('input_tokens'),
            options=(call.get('request') or {}).get('options'),
            logical_id=lid,reservation_status=reserved,physical_starts=starts,
            response_received=received,provider_done=done,physical_request_ids=[p['physical_request_id'] for p in requests],
            request_reference=stage.get('request'),completion_reference=stage.get('completion'),
            provider_usage=usage,generation_transport_seconds=seconds))
    need(seen==set(expected),'OBSERVATION_STAGE_COVERAGE')
    need(len(logical)==project['new_starts']==result['arms'][0]['starts'],'OBSERVATION_RESERVATION_COUNT')
    usage=reduce_usage(rows,len(logical),counts_known=counts_known,all_responded=all_responded,scope='NATIVE_OPTIMIZER_ARM')
    timings=[];timing_ids=set()
    for span in audit.get('timings',[]):
        # saved_timings and runner also retain unreadable spans and cleanup
        # diagnostics. Neither is a measured duration or a reason to lose a report.
        if span.get('status') == 'UNAVAILABLE' or span.get('scope') == 'cleanup_error':
            timings.append(dict(span, duration_status='UNAVAILABLE', wall_seconds=None,
                                cpu_seconds=None, additive=False))
            continue
        identity=(span.get('invocation_id'),span.get('segment'))
        need(isinstance(identity[0],str) and type(identity[1]) is int and identity not in timing_ids,
             'OBSERVATION_TIMING_OCCURRENCE')
        timing_ids.add(identity)
        need(span.get('arm') in (None,aid),'OBSERVATION_TIMING_ARM')
        need(all(span.get(k) is None or nonnegative(span[k]) for k in ('wall_seconds','cpu_seconds')),
             'OBSERVATION_TIMING_VALUE')
        start = utc(span['started_at']) if span.get('started_at') is not None else None
        end = utc(span['ended_at']) if span.get('ended_at') is not None else None
        need(start is None or end is None or start <= end, 'OBSERVATION_TIMING_ORDER')
        observed = span.get('duration_status') == 'OBSERVED' and start is not None and end is not None
        timings.append(dict(span,wall_seconds=span.get('wall_seconds') if observed else None,
                            cpu_seconds=span.get('cpu_seconds') if observed else None,additive=False))
    cutoff = [t for t in timings if t.get('duration_status') == 'OPEN_AT_ARCHIVE_CUTOFF']
    need(len(cutoff) <= 1, 'AMBIGUOUS_TIMING_CUTOFF')
    measured = [t for t in timings if t.get('duration_status') != 'OPEN_AT_ARCHIVE_CUTOFF']
    contiguous = True
    if cutoff:
        active = cutoff[0]
        need(active['scope'] == 'aggregate_export' and active['status'] == 'PACKAGING_IN_PROGRESS'
             and active['started_at'] and not active.get('ended_at'), 'INVALID_TIMING_CUTOFF')
        prior = {span.get('segment') for span in measured if span.get('invocation_id') == active['invocation_id']}
        contiguous = len(prior) == active['segment'] and all(i in prior for i in range(len(prior)))
    scopes = {t.get('scope') for t in measured}
    required = {'import_setup', 'shared_setup', 'arm_wall_including_CPU_IO_provider', 'cleanup', 'arm_projection'}
    timing_complete = contiguous and required <= scopes and all(
        t.get('duration_status') == 'OBSERVED' and t.get('ended_at') and
        t.get('wall_seconds') is not None and t.get('cpu_seconds') is not None for t in measured)
    timing = dict(status='RECORDED' if timing_complete else 'PARTIAL' if timings else 'UNAVAILABLE',
        complete=timing_complete,
        scope='Native execution and arm projection. Nested intervals are nonadditive. Public wall time is separate.',
        cutoff='EXCLUDES_ACTIVE_AGGREGATE_EXPORT' if cutoff else 'ARCHIVED_SPANS_ONLY',
        excluded_open_packaging=cutoff, unit='seconds', total=None, spans=measured,
        reason=None if timing_complete else 'INCOMPLETE_NATIVE_TIMING_SPANS' if timings else 'NO_AUTHENTICATED_NATIVE_TIMING_SPANS')
    provenance=dict(archive_sha256=review['sha256'],audit_member_sha256=hashlib.sha256(members['AUDIT.json']).hexdigest(),
        calls_member=dict(name='CALLS.jsonl',sha256=audit['archive_member_hashes']['CALLS.jsonl'],codec=audit.get('calls_format')),
        evidence_root_identity=record['evidence_root_identity'],native_reader_verification=verified,
        campaign=journal['campaign'],arm_id=aid,project=arm['project'],
        journal=dict(member='arms/'+aid+'/campaign.jsonl',sha256=sha(folder/'campaign.jsonl')),
        ownership='Result references -> native archive/member hashes -> verified journal -> exact stage/request/completion and physical logical owner.')
    return usage,timing,provenance


def invocation(mode, native=None, *, translations=0, maker=0):
    """Count generations during this command. Setup loads are separate."""
    starts = native['physical_starts'] if native is not None else 0
    responses = native['completed_responses'] if native is not None else 0
    return dict(mode=mode, translation_calls=translations, maker_calls=maker,
                optimizer_starts=starts, optimizer_reservations=native['reserved_logical_calls'] if native else 0,
                physical_starts=None if starts is None else starts + translations + maker,
                completed_responses=None if responses is None else responses + translations + maker,
                reused_endpoint=mode=='REUSED_COMPLETE', reused_translation=mode=='RECOVERED_TRANSLATION',
                scope='Scientific generation requests during this invocation, excluding setup loads')


def translation_usage(edited, selected):
    import user_intent_adapter as a
    from intent_receipt import check_edit
    if edited['kind'] == a.PARTITION_START:
        return dict(status='NOT_APPLICABLE', complete=True, physical_starts=0, completed_responses=0,
                    reserved_logical_calls=0, reason='PARTITION_START_HAS_NO_TRANSLATOR')
    if edited.get('historical_reader') or 'translation' not in edited['record']:
        return unavailable('NO_RETAINED_OWNERSHIP_CHAIN_FOR_TRANSLATION_USAGE')
    link = edited['record']['translation']
    raw = check_edit(edited['path'], edited['record'], selected)
    if raw is None:
        return dict(status='NOT_APPLICABLE', complete=True, physical_starts=0, completed_responses=0,
                    reserved_logical_calls=0, reason='STRUCTURED_EDIT_WITHOUT_TRANSLATOR')
    details = raw['details']
    usage = details.get('usage')
    seconds = details.get('elapsed_generation_transport_seconds')
    need(usage is None or (usage.get('origin') == 'provider' and usage.get('duration_unit') == 'nanoseconds'
         and all(usage.get(k) is None or nonnegative(usage[k]) for k in METRICS)), 'TRANSLATION_USAGE')
    need(seconds is None or nonnegative(seconds), 'TRANSLATION_TRANSPORT_SPAN')
    row = dict(stage='TRANSLATION', logical_id=details['logical_request_id'], response_received=True, provider_done=True,
               physical_starts=1, physical_request_ids=[details['physical_requests'][0]['physical_request_id']],
               provider_usage=usage, generation_transport_seconds=seconds, model_wall_seconds=raw['model_seconds'])
    return dict(reduce_usage([row], 1, counts_known=True, all_responded=True, scope='ACCEPTED_EDIT'),
                ownership=link, reference_base='EDITED_START.json')


def episode_work(edited, episode, native):
    from global_k54.common import read, digest
    from user_intent_adapter import checked_reference, ORIGIN, PARTITION_START
    from intent_receipt import reservation_path
    from workflow_staging import episode_reservation
    out = edited['path'].parent
    from uuid import UUID
    need(UUID(episode['invocation_id']).hex == episode['invocation_id'] and
         episode['namespace'] == str(out) and digest(read(episode_reservation(out))) == digest(episode),
         'NATIVE_EPISODE_RESERVATION')
    manifest = read(out/'optimizer/r2/PAIR.json')
    need(episode['manifest_sha256'] == digest(manifest) and episode['limits'] == manifest['budgets']
         and episode['edited_sha256'] == sha(edited['path']) and
         episode['edited_snapshot_id'] == edited['base_snapshot_id'] and
         episode['request_id'] == edited['record']['request_id'] and
         episode['revision_id'] == edited['revision_id'], 'ORIGINAL_EPISODE_BINDING')
    mode, translations = 'FRESH', 0
    if edited['kind'] == ORIGIN and edited['record']['translation']:
        link = edited['record']['translation']
        accepted = checked_reference(link['acceptance'], edited['path'])
        submission = read(accepted.parent/'SUBMISSION.json')
        reservation = read(reservation_path(submission))['reservation']
        if reservation['invocation_id'] == episode['invocation_id']:
            translations = 1
        else:
            mode = 'RECOVERED_TRANSLATION'
    else:
        need(edited['kind'] in (PARTITION_START, ORIGIN), 'INVALID_PUBLIC_START')
    need(episode['mode'] == mode, 'ORIGINAL_INVOCATION_MODE')
    return invocation(mode, native, translations=translations)


def original_invocation(edited, native):
    """The reservation owns the work even when publication stopped before TIMING.json."""
    if edited.get('historical_reader'):
        return unavailable('NO_BOUND_HISTORICAL_EPISODE')
    from global_k54.common import read
    episode = read(edited['path'].parent/'EPISODE.json')
    work = episode_work(edited, episode, native)
    known = work['physical_starts'] is not None and work['completed_responses'] is not None
    return dict(status='RECORDED' if known else 'PARTIAL', complete=known, value=work,
                invocation_id=episode['invocation_id'], reason=None if known else 'UNKNOWN_PHYSICAL_COUNTS')


def public_timing(edited, native):
    """Timing is observational. Its counts must describe the authenticated episode."""
    from global_k54.common import read, raw
    path = edited['path'].parent/'TIMING.json'
    if edited.get('historical_reader') or not path.is_file():
        return unavailable('NO_BOUND_ORIGINAL_TIMING')
    value = read(path)
    if value.get('request_id') != edited['record'].get('request_id') or value.get('revision_id') != edited['revision_id']:
        return unavailable('TIMING_DOES_NOT_BELONG_TO_EDITED_REVISION')
    seconds = value.get('invocation_seconds', value.get('seconds'))
    episode = read(path.parent/'EPISODE.json')
    need(nonnegative(seconds) and utc(episode['attempt_started_UTC']) <= utc(episode['started_UTC'])
         <= utc(value['completed_UTC']), 'INVALID_PUBLIC_TIMING')
    original = original_invocation(edited, native)
    work = original['value']
    need(value['invocation_id'] == original['invocation_id'] and raw(value['invocation']) == raw(work)
         and type(value['translation_calls']) is int and value['translation_calls'] == work['translation_calls'],
         'CONFLICTING_PUBLIC_INVOCATION')
    return dict(original, value=value, sha256=sha(path))
