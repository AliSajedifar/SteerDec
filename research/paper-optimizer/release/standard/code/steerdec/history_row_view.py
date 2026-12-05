"""Exact duplicate assessment rows share visible data, never scientific identity."""
from copy import deepcopy
from .v3_turbomq import canonical_json, fingerprint
from .weighted_representation import require

POLICY = 'context-memory-history-row-view-v1'
KEY = 'repeat_of_row'
NOTE = ('In CONTINUATION_OWN_ASSESSMENTS, {"repeat_of_row":i} is an exact copy of '
        'the earlier zero-based assessment row i and records another use, not a new '
        'evaluation. Resolve these references when reading H labels. Every distinct '
        'assessment is written in full in this same prompt.')


def expand(display):
    require(type(display.get('assessments')) is list, 'history_view_assessment_rows_required')
    result = deepcopy(display); rows = []
    for index, row in enumerate(display['assessments']):
        require(type(row) is dict, 'history_view_invalid_row')
        if KEY in row:
            require(set(row)=={KEY}, 'history_view_ambiguous_reference')
            target = row[KEY]
            require(type(target) is int and 0 <= target < index, 'history_view_backward_reference_required')
            rows.append(deepcopy(rows[target]))
        else: rows.append(deepcopy(row))
    result['assessments'] = rows
    return result


def project(prior):
    require(type(prior.get('assessments')) is list, 'history_view_assessment_rows_required')
    display = deepcopy(prior); first = {}; mapping = []
    for index, row in enumerate(prior['assessments']):
        require(type(row) is dict and KEY not in row, 'history_view_invalid_or_reserved_input_row')
        key = canonical_json(row)
        if key in first:
            display['assessments'][index] = {KEY:first[key]}
            mapping.append(dict(row=index, repeat_of_row=first[key]))
        else: first[key] = index
    require(expand(display)==prior, 'history_view_exact_inverse')
    if not mapping: return display, None
    return display, dict(policy=POLICY, original_prior_sha256=fingerprint(prior),
        displayed_prior_sha256=fingerprint(display), row_count=len(prior['assessments']),
        distinct_rows=len(first), references=mapping)
