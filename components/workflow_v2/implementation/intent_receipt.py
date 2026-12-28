"""Attribution of one accepted translation to one submitted edit.

Only a published edit can supply the reference. A directory name is never
evidence of an operation and a raw reply is never an acceptance record.
"""
from pathlib import Path

from global_k54.common import read, sha
from steerdec.user_intent import decode, digest, require, validate_plan

VERSION = 'steerdec-accepted-edit-translation-v1'
MEMBERS = ('SUBMISSION.json', 'REQUEST.json', 'TRANSPORTED_REQUEST.json',
           'RESERVATION.json', 'RAW_RESPONSE.json', 'RESPONSE.json', 'EVENTS.jsonl')


def submission(parent, text, namespace, producer):
    key = dict(selected_revision=parent['revision_id'], intent_sha256=sha(text.encode()),
               producer_sha256=producer, submission_namespace=str(namespace))
    return dict(key, request_id=digest(key))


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
    structured = decode(raw['content'])
    require(read(directory/'RESPONSE.json') == dict(raw, structured=structured),
            'BINDING_ERROR', 'Translation interpretation')
    jsonschema.validate(structured, a.command_schema(parent['base_snapshot_id']))
    require(structured['status'] == 'OK', structured['status'], structured.get('reason', ''))
    plan = structured['plan']
    validate_plan(plan, parent['base_snapshot_id'], parent['entities'], parent['catalog'])
    value = dict(schema=VERSION, request_id=saved['request_id'], selected_revision=parent['revision_id'],
                 producer_sha256=producer, plan_sha256=digest(plan),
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
    plan, raw = accepted(receipt.parent, parent, submitted)
    require(submitted['request_id'] == edit['request_id'] and plan == edit['plan'],
            'BINDING_ERROR', 'Published edit differs from accepted translation')
    return raw
