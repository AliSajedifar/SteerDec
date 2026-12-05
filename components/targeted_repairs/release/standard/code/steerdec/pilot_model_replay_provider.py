"""Isolated alternate identity adapter for the frozen native Ollama transport.

The complete() transport tail follows PilotOllamaClient with replay-only timeout
and diagnostic receipt additions. An AST parity test guards all other transport
behavior; identity, retry, decode and input-integrity helpers are shared.
No model loading, pulling, prompt building or content repair is performed here.
"""
import base64
import math
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from .pilot_ollama import (PilotOllamaClient, HTTPResult, TransportFailure,
    decode_provider, ProviderNumberError, Completion)
from .pilot_integrity import assess_request, assess_response, context_error, valid_prompt_count
from .pilot_runtime import PilotRuntime, canonical_json, fingerprint


TIMEOUT_VERSION = 'replay-generation-http-timeout-v1'


def positive_timeout(value):
    """Validate a CLI/API override before any provider work or output creation."""
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError('Transport timeout must be a positive finite number') from None
    if isinstance(value, bool) or not math.isfinite(number) or number <= 0:
        raise ValueError('Transport timeout must be a positive finite number')
    return number


def transport_failure_kind(exc):
    """Prefer the frozen transport's exception chain; legacy receipts have text only."""
    pending, seen = [exc], set()
    while pending:
        error = pending.pop()
        if id(error) in seen:
            continue
        seen.add(id(error))
        if isinstance(error, TimeoutError):
            return 'transport_timeout'
        pending.extend(e for e in (getattr(error, '__cause__', None),
            getattr(error, '__context__', None), getattr(error, 'reason', None)) if isinstance(e, BaseException))
    # Narrow fallback for archived TransportFailure messages, not arbitrary prose.
    if str(exc).strip().lower() in ('timed out', 'timeout', 'connection timed out',
                                     'read timed out', 'the read operation timed out'):
        return 'transport_timeout'
    return 'transport_failure'


def readiness_failure_status(reason):
    if reason in ('metadata_transport_failure', 'metadata_http_failure'):
        return 'transport_failure'
    if reason in ('metadata_protocol_error', 'metadata_malformed_response'):
        return 'provider_integrity_failure'
    return 'alternate_model_incompatible'


def completion_failure_status(completion):
    """Classify a stopped exposure without inferring capability from missing output."""
    details = completion.details
    if details.get('identity_failure'):
        reason = details['identity_failure']
        for prefix in ('identity_before_', 'identity_after_'):
            reason = reason.removeprefix(prefix)
        return readiness_failure_status(reason)
    if completion.status == 'reported_model_mismatch':
        return 'alternate_model_incompatible'
    attempts = details.get('physical_requests', [])
    if not details['response_received']:
        if attempts and all(a.get('status') is None and
                a.get('failure_kind', transport_failure_kind(TransportFailure(a.get('error') or '')))
                == 'transport_timeout' for a in attempts):
            return 'transport_timeout'
        return 'transport_failure'
    if completion.status in ('transport_failure', 'malformed_transport'):
        # A previous HTTP error followed by transport exhaustion is still infrastructure.
        return 'transport_failure'
    provider = details.get('provider_object') or {}
    message = str(provider.get('error', '')).lower()
    if details.get('http_status') != 200 and details.get('raw_body_base64') is not None:
        message = base64.b64decode(details['raw_body_base64']).decode('utf-8', errors='replace').lower()
    if (details.get('input_integrity_status') == 'failed_context_overflow' or
            completion.status == 'missing_model' or
            ((details.get('http_status') != 200 or 'error' in provider) and any(
                marker in message for marker in ('out of memory', 'insufficient memory',
                    'context length', 'invalid format', 'schema', 'model not found', 'does not support')))):
        return 'alternate_model_incompatible'
    if completion.status == 'provider_error':
        return 'transport_failure'
    return 'provider_integrity_failure'


class ReplayOllamaClient(PilotOllamaClient):
    def __init__(self, source_settings, alternate_model, *, transport_timeout_seconds=None, **kwargs):
        override = None if transport_timeout_seconds is None else positive_timeout(transport_timeout_seconds)
        # Validate the original registered runtime before adapting only identity.
        super().__init__(PilotRuntime(**source_settings), **kwargs)
        if type(alternate_model) is not str or not alternate_model.strip() or alternate_model != alternate_model.strip():
            raise ValueError('An explicit alternate model tag is required')
        if alternate_model == self.model:
            raise ValueError('Alternate model must differ from source model')
        self.settings = SimpleNamespace(**{**source_settings, 'model':alternate_model})
        self.model = alternate_model
        # self.timeout remains the source timeout for shared metadata/identity checks.
        self.transport_timeout = self.timeout if override is None else override
        self.timeout_diagnostic = {
            'version': TIMEOUT_VERSION, 'source_registered_timeout_seconds': self.timeout,
            'effective_replay_transport_timeout_seconds': self.transport_timeout,
            'explicit_override_supplied': override is not None,
            'provenance': 'explicit_replay_cli_or_api' if override is not None else 'source_registered_timeout',
            'scope': 'alternate_replay_generation_http_wait_only', 'provider_payload_field': False}

    def complete(self, rendered, logical_request_id, record, *, expected_digest=None):
        # FrozenRequest performs exact model-only equality, never prompt building.
        rendered.verify(self.model)
        payload = rendered.payload
        if not hasattr(rendered, 'reconcile') and assess_request(payload).heuristic_precheck_status == 'blocked':
            raise ValueError('alternate_model_incompatible')
        if not callable(record):
            raise TypeError('A durable event sink is required')
        from .pilot_readiness import usable_digest, observe_identity
        if not usable_digest(expected_digest):
            raise ValueError('Generation requires an explicitly bound observed model digest')
        body = canonical_json(payload).encode('utf-8')
        attempts = []; final = None; error = None; identity_checks = []
        identity_failure = None
        for index in range(self.settings.max_retries+1):
            physical = logical_request_id+':http:'+str(index)
            before = observe_identity(self, record, observation_id=physical+':before',
                                      expected_digest=expected_digest, boundary='before',
                                      generation_request_id=physical)
            identity_checks.append(before)
            if not before['ready']:
                identity_failure = 'identity_before_'+before['reason']
                break
            start_event = {'logical_request_id': logical_request_id, 'physical_request_id': physical,
                           'request_id_origin': 'local', 'physical_index': index, 'proposal_origin': self.origin,
                           'payload_sha256': fingerprint(payload), 'payload': payload,
                           'transport_timeout': self.timeout_diagnostic,
                           'started_at': datetime.now(timezone.utc).isoformat(),
                           'prompt_budget': assess_request(payload, dispatched=True).to_dict()}
            # Sink exceptions are never caught as transport failures or retried.
            record('transport_start', **start_event)
            start = self.clock()
            try:
                final = self.transport.request('POST', self.base_url+'/api/generate', body, self.transport_timeout)
            except TransportFailure as exc:
                event = {**start_event, 'status': None, 'error': str(exc), 'transient': exc.transient,
                         'failure_kind': transport_failure_kind(exc),
                         'ambiguous_generation': exc.ambiguous, 'duration_seconds': self.clock()-start,
                         'raw_body_base64': None, 'provider_request_id': None,
                         'finished_at': datetime.now(timezone.utc).isoformat()}
                record('transport_result', **event); attempts.append(event)
                error = 'transport_failure'
                if exc.transient and index < self.settings.max_retries:
                    self.sleep(self.settings.retry_delay_seconds); continue
                break
            if type(final) is not HTTPResult or type(final.status) is not int or type(final.body) is not bytes:
                event = {**start_event, 'status': None, 'error': 'Invalid transport result type',
                         'ambiguous_generation': True, 'duration_seconds': self.clock()-start, 'raw_body_base64': None,
                         'provider_request_id': None, 'finished_at': datetime.now(timezone.utc).isoformat()}
                record('transport_result', **event); attempts.append(event)
                final = None; error = 'malformed_transport'; break
            event = {**start_event, 'status': final.status, 'error': None, 'ambiguous_generation': False,
                     'duration_seconds': self.clock()-start, 'raw_body_base64': base64.b64encode(final.body).decode('ascii'),
                     'provider_request_id': final.provider_request_id,
                     'finished_at': datetime.now(timezone.utc).isoformat()}
            record('transport_result', **event); attempts.append(event)
            after = observe_identity(self, record, observation_id=physical+':after',
                                     expected_digest=expected_digest, boundary='after',
                                     generation_request_id=physical)
            identity_checks.append(after)
            if not after['ready']:
                identity_failure = 'identity_after_'+after['reason']
                break
            # Raw body is durable before parsing, retry classification or scoring.
            lower = final.body.decode('utf-8', errors='replace').lower()
            deterministic = context_error(final.status, final.body) or any(s in lower for s in ('out of memory', 'insufficient memory', 'context length', 'invalid format', 'schema', 'model not found', 'does not support'))
            transient = final.status in (408,429,500,502,503,504) and not deterministic
            if transient and index < self.settings.max_retries:
                self.sleep(self.settings.retry_delay_seconds); final = None; continue
            break
        details = {'requested_model': self.settings.model, 'reported_model': None, 'model_digest': expected_digest,
                   'transport_timeout': self.timeout_diagnostic,
                   'elapsed_generation_transport_seconds': sum(a['duration_seconds'] for a in attempts),
                   'model_identity_note': 'Boundary-observed consistency under a controlled local runtime; not atomic per-generation attestation',
                   'identity_checks': identity_checks, 'identity_failure': identity_failure,
                   'response_received': any(type(a.get('status')) is int for a in attempts),
                   'payload': payload, 'payload_sha256': fingerprint(payload), 'logical_request_id': logical_request_id,
                   'request_id_origin': 'local', 'proposal_origin': self.origin, 'physical_requests': attempts,
                   'requested_settings': payload['options'], 'effective_settings_observed': None,
                   'raw_body_base64': None if final is None else base64.b64encode(final.body).decode('ascii'),
                   'provider_object': None, 'usage': None, 'diagnostics': [],
                   'http_status': None if final is None else final.status}
        status, terminal, content = error or 'transport_failure', True, None
        token_protocol_error = False
        if final is not None:
            # HTTP failure has priority even if its body cannot be decoded.
            if final.status != 200:
                status = 'missing_model' if final.status == 404 else 'provider_error'
            try:
                provider = decode_provider(final.body)
                if type(provider) is not dict:
                    raise ValueError('Provider envelope must be an object')
                details['provider_object'] = provider
                details['reported_model'] = provider.get('model')
                content = provider.get('response') if type(provider.get('response')) is str else None
                usage = {'origin': 'mock' if self.origin == 'mock_transport' else 'provider', 'duration_unit': 'nanoseconds'}
                for key in ('prompt_eval_count','prompt_eval_cached_count','eval_count','total_duration','load_duration','prompt_eval_duration','eval_duration'):
                    value = provider.get(key)
                    usage[key] = value if type(value) is int and value >= 0 else None
                    if key == 'prompt_eval_count' and not valid_prompt_count(value):
                        usage[key] = None
                    if value is not None and usage[key] is None:
                        details['diagnostics'].append('invalid_usage_field:'+key)
                details['usage'] = usage
                if final.status != 200 or 'error' in provider:
                    message = str(provider.get('error', 'HTTP '+str(final.status)))
                    if final.status == 200:
                        status = 'missing_model' if 'model' in message.lower() and 'not found' in message.lower() else 'provider_error'
                    details['diagnostics'].append(message)
                elif provider.get('model') != self.settings.model:
                    status = 'reported_model_mismatch'
                elif provider.get('done_reason') == 'refusal' or provider.get('refusal'):
                    status, terminal = 'explicit_refusal', False
                elif provider.get('done_reason') == 'length':
                    status, terminal = 'truncated', False
                elif provider.get('done') is not True or provider.get('done_reason') != 'stop':
                    status, terminal = 'completion_unverified', False
                elif content is None:
                    status, terminal = 'malformed_provider_envelope', False
                elif not content.strip():
                    status, terminal = 'empty_output', False
                else:
                    status, terminal = 'complete', False
            except (ValueError, UnicodeError, TypeError, RecursionError) as exc:
                token_protocol_error = isinstance(exc, ProviderNumberError) and exc.path == ('prompt_eval_count',)
                # A malformed 200 consumes its logical slot, without a repair
                # retry. A malformed HTTP error remains terminal infrastructure.
                if final.status == 200:
                    status, terminal = 'malformed_provider_envelope', False
                details['diagnostics'].append(str(exc))
        if identity_failure is not None:
            status, terminal = identity_failure, True
        assessment = assess_response(payload, details['provider_object'],
            http_status=None if final is None else final.status, body=b'' if final is None else final.body,
            identity_ok=bool(identity_checks) and identity_failure is None,
            dispatched=bool(attempts), token_protocol_error=token_protocol_error)
        details['prompt_budget'] = assessment.to_dict()
        details['input_integrity_status'] = assessment.input_integrity_status
        details['input_integrity_reason'] = assessment.input_integrity_reason
        # Preserve existing transport/identity classifications, but never treat
        # provider input-integrity evidence as a rejected architecture proposal.
        if (assessment.input_integrity_status.startswith('failed_') and
                (identity_failure is None and status != 'reported_model_mismatch' or
                 assessment.input_integrity_status == 'failed_context_overflow')):
            status, terminal = 'input_integrity_failure', True
        if hasattr(rendered, 'reconcile') and details['provider_object'] is not None:
            try:
                details['matched_token_accounting'] = rendered.reconcile(details['provider_object'])
            except ValueError as exc:
                details['matched_token_accounting'] = {'status':'INPUT_TOKEN_ACCOUNTING_FAILURE','reason':str(exc)}
                status, terminal = 'input_integrity_failure', True
        details.update(status=status, usable=status=='complete', terminal_failure=terminal)
        return Completion(content, status, status=='complete', terminal, canonical_json(details))
