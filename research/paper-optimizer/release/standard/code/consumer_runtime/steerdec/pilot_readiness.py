"""Bounded metadata identity checks and explicit, separately accounted preload.

No service is contacted on import. Metadata never loads a model. Boundary
observations are not atomic attestations of model contents during inference.
"""
import base64
import os
from pathlib import Path

from .pilot_runtime import canonical_json

IDENTITY_POLICY = 'pilot-boundary-observed-model-digest-v1'


def usable_digest(value):
    return type(value) is str and bool(value.strip()) and value == value.strip()


def identity_assessment(observations, model, num_ctx, expected_digest=None, *, include_capability=False):
    result = {'ready':False, 'bootstrap_eligible':False, 'state':'unverified',
              'reason':'metadata_protocol_error', 'model_digest':None, 'expected_digest':expected_digest,
              'allocated_context':None, 'requested_context':num_ctx, 'identity_verified':False,
              'schema_support_verified':False, 'exact_tokenizer_verified':False,
              'context_adequacy_verified':False, 'authoritative_context_status':'unverified',
              'readiness_scope':'model_identity_and_allocation_only',
              'identity_policy':IDENTITY_POLICY, 'observations':observations}
    def stop(reason):
        result['reason'] = reason
        return result
    def matching(endpoint):
        value = observations.get(endpoint)
        if type(value) is not dict or type(value.get('models')) is not list or any(type(m) is not dict for m in value['models']):
            raise ValueError('Invalid model list')
        return [m for m in value['models'] if m.get('name') == model or m.get('model') == model]
    try:
        installed = matching('tags')
        if not installed:
            result['state'] = 'absent'
            return stop('model_not_installed')
        if len(installed) != 1:
            return stop('ambiguous_model_identity')
        digest = installed[0].get('digest')
        if not usable_digest(digest):
            return stop('installed_digest_unverified')
        result['model_digest'] = digest
        if expected_digest is not None and digest != expected_digest:
            return stop('model_identity_changed')
        loaded = matching('ps')
        if len(loaded) > 1:
            return stop('ambiguous_model_identity')
        if loaded:
            loaded_digest = loaded[0].get('digest')
            if not usable_digest(loaded_digest):
                return stop('loaded_digest_unverified')
            if loaded_digest != digest:
                return stop('model_identity_conflict')
        if include_capability:
            show = observations.get('show')
            if type(show) is not dict or type(show.get('capabilities')) is not list:
                return stop('completion_capability_unverified')
            if 'completion' not in show['capabilities']:
                result['state'] = 'incompatible'
                return stop('completion_unsupported')
        result['identity_verified'] = True
        if not loaded:
            result.update(state='installed_unloaded', bootstrap_eligible=include_capability)
            return stop('model_unloaded')
        result['state'] = 'loaded'
        allocation = loaded[0].get('context_length')
        result['allocated_context'] = allocation if type(allocation) is int and allocation > 0 else None
        if result['allocated_context'] is None or result['allocated_context'] < num_ctx:
            return stop('allocated_context_unverified')
        result['ready'] = True
        return stop('metadata_ready_context_still_estimated')
    except (ValueError, TypeError):
        return stop('metadata_protocol_error')


def observed_request(client, record, *, request_id, endpoint, payload=None, category='metadata', **linkage):
    """One HTTP attempt. Every start/result is durable; no metadata/load retries."""
    from .pilot_ollama import HTTPResult, decode_provider
    method = 'GET' if payload is None else 'POST'
    facts = dict(physical_request_id=request_id, request_category=category, endpoint=endpoint,
                 method=method, payload=payload, proposal_origin=client.origin, **linkage)
    record(category+'_start', **facts)
    start = client.clock()
    try:
        response = client.transport.request(method, client.base_url+'/api/'+endpoint,
                    None if payload is None else canonical_json(payload).encode('utf-8'), client.timeout)
    except Exception as exc:
        # Only transport is inside this try: durable sink errors propagate.
        # Unexpected metadata I/O failure after generation still returns an
        # identity failure decision, preserving that received HTTP envelope.
        record(category+'_result', **facts, http_status=None, raw_body_base64=None,
               provider_request_id=None, error=type(exc).__name__+': '+str(exc),
               ambiguous_work=getattr(exc,'ambiguous',True),
               duration_seconds=client.clock()-start)
        return None, category+'_transport_failure'
    if type(response) is not HTTPResult or type(response.status) is not int or type(response.body) is not bytes:
        record(category+'_result', **facts, http_status=None, raw_body_base64=None,
               provider_request_id=None, error='Invalid transport result', ambiguous_work=True,
               duration_seconds=client.clock()-start)
        return None, category+'_protocol_error'
    record(category+'_result', **facts, http_status=response.status,
           raw_body_base64=base64.b64encode(response.body).decode('ascii'),
           provider_request_id=response.provider_request_id, error=None, ambiguous_work=False,
           duration_seconds=client.clock()-start)
    # HTTP errors stay HTTP errors even if their body is malformed/overflowing.
    if response.status != 200:
        return None, category+'_http_failure'
    try:
        obj = decode_provider(response.body)
        if type(obj) is not dict or 'error' in obj:
            return None, category+'_protocol_error'
        return obj, None
    except (ValueError, UnicodeError, TypeError, RecursionError):
        return None, category+'_malformed_response'


def observe_identity(client, record, *, observation_id, expected_digest=None,
                     include_capability=False, boundary='preflight', generation_request_id=None):
    observations = {}
    links = dict(observation_id=observation_id, boundary=boundary, generation_request_id=generation_request_id)
    failure = None
    for endpoint in (('tags','show','ps') if include_capability else ('tags','ps')):
        obj, failure = observed_request(client, record, request_id=observation_id+':'+endpoint,
                    endpoint=endpoint, payload={'model':client.model} if endpoint=='show' else None, **links)
        if failure:
            break
        observations[endpoint] = obj
        if endpoint == 'tags':
            early = identity_assessment(observations, client.model, client.settings.num_ctx, expected_digest)
            if early['reason'] in ('model_not_installed','ambiguous_model_identity',
                                    'installed_digest_unverified','model_identity_changed'):
                break
    result = identity_assessment(observations, client.model, client.settings.num_ctx, expected_digest,
                                 include_capability=include_capability)
    if failure:
        result.update(ready=False, bootstrap_eligible=False, identity_verified=False, reason=failure)
    result['origin'] = client.origin
    record('identity_check', **links, decision=result)
    return result


def request_accounting(events):
    """Separate durable generation starts, metadata and explicit readiness loads.

    A start with no result is uncertain; it does not establish zero server work.
    Physical generation counts do not include metadata or bootstrap requests.
    """
    result = {}
    for label, prefix, status_key in (('architect_generation','transport','status'),
                                      ('metadata','metadata','http_status'), ('bootstrap','bootstrap','http_status')):
        starts = [e for e in events if e['event_type']==prefix+'_start']
        ends = [e for e in events if e['event_type']==prefix+'_result']
        result[label] = {'physical_requests':len(starts), 'durable_results':len(ends),
                         'returned_http_envelopes':sum(type(e.get(status_key)) is int for e in ends),
                         'starts_without_result':len(starts)-len(ends)}
    result['total_physical_requests'] = sum(v['physical_requests'] for v in result.values())
    result['physical_count_semantics'] = 'Recorded starts; a start without a result has uncertain dispatch/work, including a visible unacknowledged start after persistence failure.'
    result['logical_architect_slots'] = len({e['attempt_id'] for e in events if e['event_type']=='attempt_start' and 'rendered_request' in e})
    result['completed_architect_outcomes'] = sum(e['event_type']=='outcome' and e.get('completion_status') is not None for e in events)
    return result


def run_readiness(client, *, output_dir, allow_load=False):
    """Explicit opt-in: <=3 metadata +1 preload +2 post-load metadata requests.

    Ollama documents preload via /api/generate with the model and no prompt:
    https://docs.ollama.com/faq#how-can-i-preload-a-model-into-ollama-to-get-faster-response-times
    Context is requested, then observed via ps; no num_predict=0 assumption.
    Each request uses the existing timeout. No retries, pulls, or architecture.
    """
    from .pilot_paired import durable_json
    if type(allow_load) is not bool:
        raise TypeError('allow_load must be explicit boolean opt-in')
    root = Path(output_dir); root.mkdir(parents=True, exist_ok=False)
    events = []
    with (root/'readiness.jsonl').open('xb') as stream:
        def record(event, **data):
            value = {'event_type':event, **data}
            encoded = (canonical_json(value)+'\n').encode('utf-8')
            if stream.write(encoded) != len(encoded):
                raise OSError('Short readiness write')
            stream.flush(); os.fsync(stream.fileno())
            events.append(value)
        initial = client.preflight(record)
        final = initial
        bootstrap = None
        if initial['bootstrap_eligible'] and allow_load:
            # No prompt/system/schema/project input and no generation token cap
            # trick. This is the documented native preload request.
            payload = {'model':client.model, 'stream':False, 'keep_alive':'5m',
                       'options':{'num_ctx':client.settings.num_ctx}}
            obj, failure = observed_request(client, record, request_id='bootstrap:0', endpoint='generate',
                                             payload=payload, category='bootstrap')
            if failure is None and (obj.get('model') != client.model or obj.get('done') is not True or
                                    obj.get('response') != '' or obj.get('done_reason') not in (None,'load')):
                failure = 'bootstrap_completion_unverified'
            bootstrap = {'payload':payload, 'provider_object':obj, 'failure':failure}
            record('bootstrap_decision', **bootstrap)
            if failure:
                final = {**initial, 'ready':False, 'reason':failure, 'bootstrap_eligible':False}
            else:
                final = observe_identity(client, record, observation_id='post-bootstrap', boundary='post-bootstrap',
                                         expected_digest=initial['model_digest'])
        result = {'ready':final['ready'], 'reason':final['reason'], 'initial':initial, 'final':final,
                  'bootstrap':bootstrap, 'load_authorized':allow_load, 'origin':client.origin,
                  'request_accounting':request_accounting(events), 'architecture_generated':False,
                  'timeout_seconds_per_request':client.timeout, 'max_physical_requests':6,
                  'identity_limitation':'Boundary observations are not atomic per-generation attestation.'}
        record('readiness_outcome', result=result)
    durable_json(root/'readiness.json', result)
    return result
