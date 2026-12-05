"""Read final source exposure; never construct requests or infer it from sizing."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json

VERSION = 'steerdec-source-exposure-v1'
COUNTS = ('shown', 'source_bearing', 'focus_shown', 'focus_source_bearing',
          'budget_omitted', 'source_unavailable')
PROFILES = dict(PACKED='mandatory_plus_packed_whole_source',
                LEGACY_FULL='mandatory_plus_entire_source_appendix',
                LEGACY_NO_SOURCE='mandatory_without_source_appendix')


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def section(prompt, marker):
    need(prompt.count(marker) == 1, 'EXPOSURE_SECTION_MISSING_OR_AMBIGUOUS:' + marker.strip())
    return json.JSONDecoder().raw_decode(prompt.split(marker, 1)[1].lstrip())[0]


def interpret(audit, request):
    """Requires authenticated audit/request operands. Returns no guessed counts."""
    from steerdec.v3_turbomq import fingerprint
    need(audit.get('request_sha256') == fingerprint(request), 'EXPOSURE_FINAL_REQUEST_MISMATCH')
    mode = (audit.get('effective_source_policy') or {}).get('mode')
    # Older exact requests can establish mode via audit plus actual disclosure.
    if mode is None:
        mode = next((k for k, v in PROFILES.items() if v == audit.get('source_profile')), None)
    need(mode in PROFILES, 'EXPOSURE_UNSUPPORTED_MODE')
    need(audit.get('source_profile') == PROFILES[mode], 'EXPOSURE_PROFILE_MODE_CONFLICT')
    disclosure = section(request['prompt'], '\nSOURCE_APPENDIX_POLICY\n')
    counts = dict.fromkeys(COUNTS)
    availability = dict.fromkeys(COUNTS, 'UNAVAILABLE_NOT_RECORDED_FOR_THIS_MODE')
    if mode == 'PACKED':
        packed = audit['bounded_source']
        need(packed['mode'] == 'PACKED' and packed['coverage'] == disclosure, 'EXPOSURE_PACKED_DISCLOSURE')
        shown = packed['selected_order']
        need(len(shown) == len(set(shown)) and shown == disclosure['citations'], 'EXPOSURE_SELECTED_AXIS')
        stable = section(request['prompt'], '\nSTABLE_SOURCE_CARDS\n')
        detail = section(request['prompt'], '\nREFINEMENT_SOURCE_CARDS\n')
        need(type(stable) is dict and type(detail) is dict and not set(stable) & set(detail), 'EXPOSURE_CARD_SECTIONS')
        cards = {**stable, **detail}
        need(set(cards) == set(shown) == set(packed['provenance']), 'EXPOSURE_SHOWN_PAYLOAD')
        for handle, card in cards.items():
            need(type(card) is str and hashlib.sha256(card.encode()).hexdigest() == packed['provenance'][handle]['card_sha256'], 'EXPOSURE_CARD_HASH')
        for key in COUNTS:
            value = disclosure[key]
            need(type(value) is int and value >= 0, 'EXPOSURE_COUNT:' + key)
            counts[key] = value
            availability[key] = 'RECORDED_AND_PAYLOAD_BOUND'
        need(counts['shown'] == len(shown) and counts['source_bearing'] == counts['shown'] + counts['budget_omitted'], 'EXPOSURE_SOURCE_COUNTS')
        focus = packed['focus']
        omitted = packed['omitted']
        need(len(focus) == len(set(focus)) and len(omitted) == len({r['handle'] for r in omitted}), 'EXPOSURE_DUPLICATE_HANDLE')
        need(not set(shown) & {r['handle'] for r in omitted}, 'EXPOSURE_OMITTED_SHOWN_CONFLICT')
        need(all(r['reason'] in ('SOURCE_PRESENT_BUDGET_OMITTED', 'SOURCE_UNAVAILABLE_OR_LABEL_ONLY') for r in omitted), 'EXPOSURE_OMISSION_REASON')
        available = set(shown) | {r['handle'] for r in omitted if r['reason'] == 'SOURCE_PRESENT_BUDGET_OMITTED'}
        need(counts['budget_omitted'] == sum(r['reason'] == 'SOURCE_PRESENT_BUDGET_OMITTED' for r in omitted) and
             counts['source_unavailable'] == sum(r['reason'] == 'SOURCE_UNAVAILABLE_OR_LABEL_ONLY' for r in omitted), 'EXPOSURE_OMISSION_COUNTS')
        need(counts['focus_shown'] == len(set(focus) & set(shown)) and
             counts['focus_source_bearing'] == len(set(focus) & available), 'EXPOSURE_FOCUS_COUNTS')
    elif mode == 'LEGACY_FULL':
        need(disclosure.get('status') in ('DISPLAYED_BOUNDED_MODEL_CARDS', 'DISPLAYED_ENTIRE_ORIGINAL_APPENDIX'), 'EXPOSURE_FULL_DISCLOSURE')
        count = disclosure.get('card_count')
        need(type(count) is int and count >= 0, 'EXPOSURE_FULL_COUNT')
        marker = ('\nBOUNDED_MODEL_CARDS\n' if disclosure['status'] == 'DISPLAYED_BOUNDED_MODEL_CARDS'
                  else '\nSOURCE_CARD_APPENDIX (canonical_ids index, unchanged excerpt or null)\n')
        cards = section(request['prompt'], marker)
        need(isinstance(cards, (dict, list)) and len(cards) == count, 'EXPOSURE_FULL_CARD_COUNT')
        counts.update(shown=count, budget_omitted=0)
        availability.update(shown='RECORDED_AND_PAYLOAD_BOUND', budget_omitted='ENTIRE_APPENDIX_DISPLAYED')
    else:
        need(disclosure.get('status') == 'NOT_DISPLAYED' and not audit.get('bounded_source'), 'EXPOSURE_NO_SOURCE_DISCLOSURE')
        need(not any(marker in request['prompt'] for marker in ('\nBOUNDED_MODEL_CARDS\n', '\nSTABLE_SOURCE_CARDS\n', '\nSOURCE_CARD_APPENDIX (canonical_ids index, unchanged excerpt or null)\n')), 'EXPOSURE_UNEXPECTED_CARDS')
        counts.update(shown=0, focus_shown=0)
        availability.update(shown='RECORDED_NO_APPENDIX', focus_shown='RECORDED_NO_APPENDIX')
    return dict(profile=PROFILES[mode], effective_mode=mode, counts=counts,
                field_availability=availability, exposure_complete=True,
                count_scope='Per final request; repeated cards across stages are not unique TYPEs.',
                shown_definition='Selected source-bearing cards in PACKED; all appendix entries, including label-only entries, in LEGACY_FULL.')


def summarize_stage(folder, project, round_, stage, *, arm=None, arm_id=None):
    """Stage is supplied by the journal reader. Reference/owner failures stay null."""
    from steerdec import verifier_refinement as engine
    from steerdec.v3_turbomq import fingerprint
    row = dict(schema=VERSION, project=project, arm=arm, arm_id=arm_id,
               round=round_['number'], stage=stage['name'], round_id=round_.get('id'),
               legacy_sizing_profile=(stage.get('sizing') or {}).get('profile'),
               projection_reference=stage.get('projection_audit'), request_reference=stage.get('request'),
               profile=None, effective_mode=None, counts=dict.fromkeys(COUNTS),
               exposure_complete=False, authentication='UNAVAILABLE', final_request_sha256=None)
    try:
        need(stage.get('projection_audit') and stage.get('request'), 'EXPOSURE_REQUIRED_REFERENCE_MISSING')
        request = engine.get(folder, stage['request'])
        audit = engine.get(folder, stage['projection_audit'])
        name = 'pre-reservation/projection/' + project + '/' + str(round_['number']) + '/' + stage['name'] + '.json'
        path = (Path(folder) / name).resolve()
        need(path.is_relative_to(Path(folder).resolve()), 'EXPOSURE_BINDING_PATH')
        body = path.read_bytes()
        binding = engine._decode(body)
        logical = deepcopy(audit)
        logical.pop('timing_spans', None)
        need(binding == dict(revision='b4-pre-reservation-v1', context=round_['context'],
                             round_id=round_['id'], stage=stage['name'], request=request, logical=logical), 'EXPOSURE_PREPARATION_OWNER')
        if stage.get('logical_id') is not None:
            need(stage['logical_id'] == round_['id'] + ':' + stage['name'], 'EXPOSURE_LOGICAL_OWNER')
        row.update(interpret(audit, request), authentication='VERIFIED_STAGE_REFERENCES_AND_PREPARATION_OWNER',
                   preparation_binding=dict(member=name, sha256=hashlib.sha256(body).hexdigest()),
                   final_request_sha256=fingerprint(request))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        row['unavailable_reason'] = type(exc).__name__ + ': ' + str(exc)
    return row
