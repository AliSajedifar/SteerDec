"""Ollama prompt integrity: heuristic diagnostics and provider observations only."""
from dataclasses import asdict, dataclass, replace
import re


REQUEST_POLICY = 'ollama-no-truncate-no-shift-observed-input-v1'
MAX_PROMPT_TOKENS = 2**31 - 1


@dataclass(frozen=True)
class PromptBudgetAssessment:
    character_count: int
    heuristic_input_tokens: int
    num_ctx: int
    reserved_output_tokens: int
    input_capacity_tokens: int
    heuristic_headroom_tokens: int
    heuristic_precheck_status: str
    requested_truncate: bool | None
    requested_shift: bool | None
    input_integrity_status: str = 'not_dispatched'
    input_integrity_reason: str = 'authoritative_provider_fit_not_yet_verified'
    observed_prompt_tokens: int | None = None
    observed_headroom_tokens: int | None = None
    context_adequacy_verified: bool = False
    heuristic_method: str = 'ceil(characters/4)'
    heuristic_only: bool = True
    authoritative_preflight_kind: str = 'unavailable'
    exact_preflight_tokens: int | None = None
    request_policy: str = REQUEST_POLICY
    assessment_version: int = 1

    def to_dict(self):
        return asdict(self)


def assess_request(payload, *, dispatched=False):
    characters = len(payload['system']) + len(payload['prompt'])
    estimate = (characters + 3) // 4
    options = payload['options']
    capacity = options['num_ctx'] - options['num_predict']
    over = capacity <= 0 or estimate > capacity
    return PromptBudgetAssessment(characters, estimate, options['num_ctx'], options['num_predict'],
        capacity, capacity-estimate, 'blocked' if over else 'passed',
        payload.get('truncate'), payload.get('shift'),
        'heuristic_over_budget' if over else 'provider_enforced_pending' if dispatched else 'not_dispatched',
        'heuristic_over_budget' if over else 'authoritative_provider_fit_not_yet_verified')


def valid_prompt_count(value):
    # Numeric observation validity only: preserve an observed zero for audit.
    # Scientific retention additionally requires a positive total below.
    return type(value) is int and 0 <= value <= MAX_PROMPT_TOKENS


def context_error(http_status, body, provider=None):
    """Require provider error evidence; unrelated 4xx/5xx are not context errors."""
    if http_status == 200 and not (type(provider) is dict and 'error' in provider):
        return False
    text = body.decode('utf-8', errors='replace').lower()
    text = re.sub(r'[_-]+', ' ', text)
    known = ('context length', 'context window', 'context limit', 'context size',
             'input length exceeds', 'input too long', 'prompt too long',
             'input is too long', 'prompt is too long', 'prompt exceeds',
             'input size exceeds', 'input too large', 'prompt too large',
             'input is too large', 'prompt is too large', 'truncating input',
             'truncation', 'context shift')
    return any(word in text for word in known) or (http_status == 413 and
        any(word in text for word in ('request entity too large', 'payload too large', 'content too large')))


def assess_response(payload, provider, *, http_status, body, identity_ok, dispatched=True,
                    token_protocol_error=False):
    assessment = assess_request(payload, dispatched=dispatched)
    count = provider.get('prompt_eval_count') if type(provider) is dict else None
    if valid_prompt_count(count):
        assessment = replace(assessment, observed_prompt_tokens=count,
            observed_headroom_tokens=assessment.input_capacity_tokens-count)
    status, reason = assessment.input_integrity_status, assessment.input_integrity_reason
    if context_error(http_status, body, provider):
        status, reason = 'failed_context_overflow', 'provider_context_overflow'
    elif payload.get('truncate') is not False or payload.get('shift') is not False:
        status, reason = 'failed_provider_protocol', 'no_truncation_policy_missing'
    elif not identity_ok:
        status, reason = 'failed_provider_protocol', 'frozen_identity_unverified'
    elif token_protocol_error:
        status, reason = 'failed_provider_protocol', 'invalid_prompt_eval_count'
    elif http_status == 200 and type(provider) is dict and 'error' not in provider:
        if 'prompt_eval_count' not in provider:
            status, reason = 'failed_missing_token_count', 'missing_prompt_eval_count'
        elif not valid_prompt_count(count):
            status, reason = 'failed_provider_protocol', 'invalid_prompt_eval_count'
        elif count == 0 and assessment.character_count > 0:
            status, reason = 'failed_provider_protocol', 'zero_prompt_eval_count'
        elif count > assessment.input_capacity_tokens:
            status, reason = 'failed_reserved_output_capacity', 'reserved_context_violation'
        elif provider.get('model') != payload['model']:
            status, reason = 'failed_provider_protocol', 'reported_model_mismatch'
        elif provider.get('done') is True:
            status, reason = 'verified', 'provider_enforced_and_observed_within_reserved_capacity'
    return replace(assessment, input_integrity_status=status, input_integrity_reason=reason,
                   context_adequacy_verified=status == 'verified')


def integrity_summary(events):
    """Bounded numeric/status records; no prompt text or provider output."""
    records = [dict(logical_request_id=e['attempt_id'], **e['completion']['prompt_budget'])
        for e in events if e.get('event_type') == 'raw_response' and
        type(e.get('completion', {}).get('prompt_budget')) is dict]
    failed = any(r['input_integrity_status'].startswith('failed_') for r in records)
    return {'request_policy': REQUEST_POLICY, 'records': records,
        'status': 'failed' if failed else 'verified' if records and all(
            r['input_integrity_status'] == 'verified' for r in records) else 'unverified',
        'exact_pre_dispatch_counting': 'unavailable'}
