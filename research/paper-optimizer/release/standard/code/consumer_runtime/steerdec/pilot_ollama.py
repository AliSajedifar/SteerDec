"""Instrumented native /api/generate wrapper; construction never contacts Ollama.

Legacy OllamaClient.generate remains unchanged. The pilot uses complete() with
an explicit durable event sink and either a fake transport or live opt-in.
"""
from dataclasses import dataclass
import base64
import json
import math
import socket
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from .llm import OllamaClient
from .pilot_runtime import PilotRuntime, canonical_json, fingerprint, MOCK_MODEL_MODE, LIVE_MODEL_MODE, COMPARATOR_MODE
from .pilot_integrity import assess_request, assess_response, context_error, valid_prompt_count


@dataclass(frozen=True)
class HTTPResult:
    status: int
    body: bytes
    provider_request_id: str | None = None


class TransportFailure(OSError):
    def __init__(self, message, *, transient=False, ambiguous=False):
        super().__init__(message)
        self.transient = transient
        self.ambiguous = ambiguous


class LocalHTTPTransport:
    """One native HTTP request, no SDK retries, redirects, proxies, or model pulls."""
    origin = 'live_ollama'

    def request(self, method, url, body, timeout):
        from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
        class _NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        req = Request(url, data=body, method=method, headers={'Content-Type': 'application/json'})
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        try:
            with opener.open(req, timeout=timeout) as response:
                return HTTPResult(response.status, response.read(), response.headers.get('X-Request-ID'))
        except HTTPError as exc:
            return HTTPResult(exc.code, exc.read(), exc.headers.get('X-Request-ID'))
        except (TimeoutError, socket.timeout) as exc:
            raise TransportFailure(str(exc), transient=True, ambiguous=True) from exc
        except URLError as exc:
            raise TransportFailure(str(exc.reason), transient=True, ambiguous=True) from exc


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate provider key: '+key)
        result[key] = value
    return result


class ProviderNumberError(ValueError):
    def __init__(self, path):
        self.path = path
        super().__init__('Nonfinite provider JSON at '+'.'.join(map(str, path)))


def decode_provider(body):
    # Validate every number before returning any parsed provider object. The
    # path distinguishes malformed token evidence without relaxing the decoder.
    def finite(value, path=()):
        if type(value) is float and not math.isfinite(value):
            raise ProviderNumberError(path)
        if type(value) is dict:
            for key, child in value.items():
                finite(child, path+(key,))
        elif type(value) is list:
            for index, child in enumerate(value):
                finite(child, path+(index,))
    value = json.loads(body.decode('utf-8'), object_pairs_hook=_unique)
    finite(value)
    return value


@dataclass(frozen=True)
class Completion:
    content: str | None
    status: str
    usable: bool
    terminal_failure: bool
    details_json: str

    @property
    def details(self):
        return json.loads(self.details_json)

    @property
    def usage(self):
        return self.details.get('usage')

    @property
    def response_received(self):
        return self.details['response_received']


class PilotOllamaClient(OllamaClient):
    def __init__(self, settings=None, *, base_url='http://localhost:11434', transport=None,
                 allow_live=False, sleep=time.sleep, clock=time.perf_counter):
        settings = PilotRuntime() if settings is None else settings
        if type(settings) is not PilotRuntime:
            raise TypeError('PilotRuntime settings are required')
        url = urlsplit(base_url)
        if url.scheme != 'http' or url.hostname not in ('localhost', '127.0.0.1', '::1') or url.username or url.password or url.query or url.fragment or url.path not in ('', '/'):
            raise ValueError('Pilot Ollama must use a credential-free HTTP loopback URL')
        if transport is None:
            if not allow_live:
                raise ValueError('Actual local HTTP requires explicit live opt-in')
            transport = LocalHTTPTransport()
        if type(transport) is LocalHTTPTransport and not allow_live:
            raise ValueError('Live transport requires opt-in')
        if type(transport) is not LocalHTTPTransport and getattr(transport, 'origin', None) != 'mock_transport':
            raise ValueError('Injected transports must identify themselves as mock_transport')
        super().__init__(settings.model, base_url, settings.timeout_seconds)
        self.settings, self.transport = settings, transport
        self.origin = 'live_ollama' if type(transport) is LocalHTTPTransport else 'mock_transport'
        self.sleep, self.clock = sleep, clock

    def generate(self, prompt, max_tokens=1024):
        raise RuntimeError('Pilot calls require complete() and durable instrumentation; use legacy OllamaClient for legacy generate()')

    def complete(self, rendered, logical_request_id, record, *, expected_digest=None):
        payload = rendered.payload
        if payload.get('model') != self.settings.model or payload.get('stream') is not False or 'messages' in payload or 'context' in payload or 'tools' in payload:
            raise ValueError('Not a stateless native pilot generation request')
        if (payload.get('truncate') is not False or payload.get('shift') is not False or
                any(key in payload['options'] for key in ('truncate', 'shift'))):
            raise ValueError('Scientific generation requires top-level truncate=false and shift=false')
        from .pilot_treatment import verify_rendered
        verify_rendered(rendered)
        if rendered.preview['blocked']:
            raise ValueError('Request budget is blocked before transport')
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
                           'started_at': datetime.now(timezone.utc).isoformat(),
                           'prompt_budget': assess_request(payload, dispatched=True).to_dict()}
            # Sink exceptions are never caught as transport failures or retried.
            record('transport_start', **start_event)
            start = self.clock()
            try:
                final = self.transport.request('POST', self.base_url+'/api/generate', body, self.timeout)
            except TransportFailure as exc:
                event = {**start_event, 'status': None, 'error': str(exc), 'transient': exc.transient,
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
        details.update(status=status, usable=status=='complete', terminal_failure=terminal)
        return Completion(content, status, status=='complete', terminal, canonical_json(details))

    def preflight(self, record):
        """Metadata only. Cold installed models are distinct, never loaded here."""
        from .pilot_readiness import observe_identity
        return observe_identity(self, record, observation_id='preflight', include_capability=True)
