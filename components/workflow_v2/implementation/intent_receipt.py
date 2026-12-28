"""Attribution of one accepted translation to one submitted edit.

Only a published edit can supply the reference. A directory name is never
evidence of an operation and a raw reply is never an acceptance record.
"""
import base64
from pathlib import Path

from global_k54.common import read, sha
from steerdec.user_intent import decode, digest, require, validate_plan

VERSION = 'steerdec-accepted-edit-translation-v1'
MEMBERS = ('SUBMISSION.json', 'REQUEST.json', 'TRANSPORTED_REQUEST.json',
           'RESERVATION.json', 'RAW_RESPONSE.json', 'RESPONSE.json', 'EVENTS.jsonl')


def submission(parent, text, namespace, producer):
    import user_intent_adapter as a
    from prepared_input import check_pair
    from workflow_calibration import load
    key = dict(source=check_pair(parent['auth']), calibration=load(a.RELEASE/'code').binding,
               selected_revision=parent['revision_id'], intent_sha256=sha(text.encode()),
               producer_sha256=producer, submission_namespace=str(namespace))
    return dict(key, request_id=digest(key))


def reservation_path(submitted):
    out = Path(submitted['submission_namespace'])
    return out.with_name(out.name + '.intent-reservation.json')


def reserve(submitted, directory, reservation):
    from global_k54.common import exact
    from workflow_operations import sync_directory
    path = reservation_path(submitted)
    require(not path.exists(), 'UNKNOWN_NOT_REISSUED', 'Translation was already reserved')
    exact(path, dict(submission=submitted, directory=str(directory.resolve()), reservation=reservation))
    sync_directory(path.parent)
    exact(directory/'RESERVATION.json', reservation)


def verify_occurrence(directory, request, details, physical):
    """The provider records its ordered generation and both model checks durably."""
    from steerdec.medium_capacity import MODEL_DIGEST
    from steerdec.pilot_ollama import decode_provider
    from workflow_usage import METRICS, nonnegative
    pid = physical['physical_request_id']
    events = [decode(line) for line in (directory/'EVENTS.jsonl').read_bytes().splitlines()]
    events = [row for row in events if row['event'] in ('identity_check', 'transport_start', 'transport_result')]
    require([row['event'] for row in events] ==
            ['identity_check', 'transport_start', 'transport_result', 'identity_check'],
            'BINDING_ERROR', 'Expected one translation between two identity checks')
    before, start, result, after = events
    require(result == dict(physical, event='transport_result') and
            start['physical_request_id'] == pid and start['payload'] == physical['payload'] and
            all(physical[k] == v for k, v in start.items() if k != 'event') and
            physical['physical_index'] == 0 and not physical['ambiguous_generation'] and
            physical['error'] is None and nonnegative(physical['duration_seconds']) and
            details['elapsed_generation_transport_seconds'] == physical['duration_seconds'] and
            details['http_status'] == 200 and details['raw_body_base64'] == physical['raw_body_base64'],
            'BINDING_ERROR', 'Translation event and transport evidence disagree')
    require(details['identity_checks'] == [before['decision'], after['decision']] and
            details['model_digest'] == MODEL_DIGEST, 'BINDING_ERROR', 'Translation identity records')
    for boundary, event in (('before', before), ('after', after)):
        decision = event['decision']
        require(event['boundary'] == boundary and event['generation_request_id'] == pid and
                decision['ready'] is True and decision['identity_verified'] is True and
                decision['model_digest'] == decision['expected_digest'] == MODEL_DIGEST,
                'BINDING_ERROR', 'Translation model identity at ' + boundary)
    provider = decode_provider(base64.b64decode(physical['raw_body_base64'], validate=True))
    require(provider == details['provider_object'] and provider['done_reason'] == 'stop' and
            provider['model'] == details['reported_model'] == details['requested_model'] == request['request']['model'],
            'BINDING_ERROR', 'Translation provider response')
    capacity = request['verification']['matched_token_accounting']
    matched = details['matched_token_accounting']
    require(matched['status'] == 'MATCHED' and matched['context_ids_equal'] is True and
            capacity['input_tokens'] == matched['input_tokens'] == provider['prompt_eval_count'] and
            capacity['tokenizer_identity'] == matched['tokenizer_identity'] and
            provider.get('prompt_eval_cached_count') == matched['cached_tokens_included'],
            'BINDING_ERROR', 'Translation token accounting')
    # Preserve missing counters. Only present, valid provider fields can carry usage.
    usage = details['usage']
    require(usage['origin'] == 'provider' and usage['duration_unit'] == 'nanoseconds' and
            all(usage.get(k) == (provider[k] if type(provider.get(k)) is int and provider[k] >= 0 else None)
                for k in METRICS), 'BINDING_ERROR', 'Translation provider counters')


def accepted(directory, parent, submitted, *, publish=False):
    """Check the wire, provider occurrence, parsed reply and exact selected plan."""
    import jsonschema
    import user_intent_adapter as a
    from global_k54.common import exact
    directory = Path(directory)
    receipt = directory/'ACCEPTED.json'
    require(publish or receipt.is_file(), 'UNKNOWN_NOT_REISSUED',
            'Missing original translation acceptance')
    saved = read(directory/'SUBMISSION.json')
    request = read(directory/'REQUEST.json')
    text = request['submitted_text']
    producer = sha((a.RELEASE/'metadata/RELEASE_IDENTITIES.json').read_bytes())
    require(saved == submitted == submission(parent, text, saved['submission_namespace'], producer),
            'BINDING_ERROR', 'Translation submission and revision')
    rendered = a.translation_payload(text, parent)
    payload = rendered.payload
    facts = rendered.verify('qwen2.5:14b')
    require(request['base_snapshot_id'] == parent['base_snapshot_id'] and request['request'] == payload and
            {k: v for k, v in request['verification'].items() if k != 'matched_token_accounting'} == facts and
            isinstance(request['verification'].get('matched_token_accounting'), dict) and
            (directory/'TRANSPORTED_REQUEST.json').read_bytes() == a.translation_wire(payload),
            'BINDING_ERROR', 'Translation request, verification or wire')
    reservation = read(directory/'RESERVATION.json')
    outer = reservation_path(submitted)
    require(outer.is_file() and read(outer) ==
            dict(submission=submitted, directory=str(directory.resolve()), reservation=reservation),
            'UNKNOWN_NOT_REISSUED', 'Missing or inconsistent operation reservation')
    request_hash = digest(payload)
    logical = 'user-intent:' + request_hash
    require(reservation['logical_id'] == logical and reservation['request_sha256'] == request_hash and
            reservation['request_id'] == saved['request_id'] and
            reservation['max_calls'] == 1 and reservation['max_retries'] == 0,
            'BINDING_ERROR', 'Translation reservation')
    raw = read(directory/'RAW_RESPONSE.json')
    details = raw['details']
    require(raw['request_sha256'] == request_hash and raw['usable'] is True and
            raw['status'] == details['status'] == 'complete' and details['usable'] is True and
            details['logical_request_id'] == logical and details['response_received'] is True and
            details['payload'] == payload and details['payload_sha256'] == request_hash and
            details['provider_object']['response'] == raw['content'] and
            details['provider_object']['done'] is True and details['identity_failure'] is None,
            'BINDING_ERROR', 'Usable translation response required')
    physical = details['physical_requests']
    require(len(physical) == 1 and physical[0]['physical_request_id'] == logical + ':http:0' and
            physical[0]['logical_request_id'] == logical and physical[0]['payload_sha256'] == request_hash and
            physical[0]['status'] == 200 and physical[0]['payload'] == payload,
            'BINDING_ERROR', 'Translation transport occurrence')
    verify_occurrence(directory, request, details, physical[0])
    structured = decode(raw['content'])
    require(read(directory/'RESPONSE.json') == dict(raw, structured=structured),
            'BINDING_ERROR', 'Translation interpretation')
    jsonschema.validate(structured, a.command_schema(parent['base_snapshot_id']))
    require(structured['status'] == 'OK', structured['status'], structured.get('reason', ''))
    plan = structured['plan']
    validate_plan(plan, parent['base_snapshot_id'], parent['entities'], parent['catalog'])
    value = dict(schema=VERSION, request_id=saved['request_id'], selected_revision=parent['revision_id'],
                 producer_sha256=producer, plan_sha256=digest(plan),
                 operation_reservation_sha256=sha(outer.read_bytes()),
                 members={name: sha((directory/name).read_bytes()) for name in MEMBERS})
    if publish:
        exact(receipt, value)
    require(read(receipt) == value, 'BINDING_ERROR', 'Translation acceptance changed')
    return plan, raw


def check_edit(path, edit, parent):
    import user_intent_adapter as a
    link = edit['translation']
    if link is None:
        return None
    receipt = a.checked_reference(link['acceptance'], path)
    require(receipt.name == 'ACCEPTED.json' and link['revision_id'] == edit['revision_id'] and
            link['selected_revision'] == parent['revision_id'] and link['request_id'] == edit['request_id'],
            'BINDING_ERROR', 'Translation edit ownership')
    submitted = read(receipt.parent/'SUBMISSION.json')
    destination = Path(submitted['submission_namespace'])
    require(receipt.parent == destination.with_name(destination.name + '.translation') and
            Path(path).parent in (destination, destination.with_name(destination.name + '.staging')),
            'BINDING_ERROR', 'Translation cannot be assigned to a different edit location')
    plan, raw = accepted(receipt.parent, parent, submitted)
    require(submitted['request_id'] == edit['request_id'] and plan == edit['plan'] and
            submitted['producer_sha256'] == edit['producer_sha256'],
            'BINDING_ERROR', 'Published edit differs from accepted translation')
    return raw
