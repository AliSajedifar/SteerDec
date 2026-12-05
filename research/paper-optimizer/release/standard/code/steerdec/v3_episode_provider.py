"""Offline semantic replay of the unchanged native provider evidence."""
import base64
from .v3_focus_provider import client_for_focus
from .pilot_ollama import HTTPResult, TransportFailure
from .v3_turbomq import canonical_json

VOLATILE = {'started_at', 'finished_at', 'duration_seconds', 'elapsed_generation_transport_seconds'}


def stable(value):
    if isinstance(value, dict):
        # Replay is explicitly offline. Keep original origin labels in the journal;
        # normalize only these provenance labels for semantic comparison.
        return {k: ('offline_replay' if k in ('origin','proposal_origin') and
                      v in ('mock','provider','mock_transport','live_ollama') else stable(v))
                for k,v in value.items() if k not in VOLATILE}
    if isinstance(value, (list, tuple)): return [stable(v) for v in value]
    return value


class RecordedTransport:
    """No networking: consume exactly the durable metadata/generation replies."""
    def __init__(self, events, origin):
        if origin not in ('mock_transport','live_ollama'): raise ValueError('Unknown recorded provider origin')
        self.origin = 'mock_transport'
        self.pairs = []
        pending = None
        for e in events:
            kind, data = e['kind'], e['data']
            if kind in ('metadata_start', 'transport_start'):
                if pending is not None: raise ValueError('Overlapping provider requests')
                pending = (kind, data)
            elif kind in ('metadata_result', 'transport_result'):
                if pending is None or kind != pending[0].replace('_start', '_result'):
                    raise ValueError('Provider reply without matching start')
                if data['physical_request_id'] != pending[1]['physical_request_id']:
                    raise ValueError('Provider reply identity mismatch')
                self.pairs.append((pending, data)); pending = None
        if pending is not None: raise ValueError('Ambiguous unfinished provider request')

    def request(self, method, url, body, timeout):
        if not self.pairs: raise ValueError('Replay has no recorded reply')
        (kind, start), result = self.pairs.pop(0)
        expected_method = 'POST' if kind == 'transport_start' else start['method']
        expected_endpoint = 'generate' if kind == 'transport_start' else start['endpoint']
        payload = start['payload']
        expected_body = None if payload is None else canonical_json(payload).encode()
        if (method != expected_method or url.rsplit('/',1)[-1] != expected_endpoint or body != expected_body):
            raise ValueError('Provider replay request/payload mismatch')
        status = result.get('status') if kind == 'transport_start' else result.get('http_status')
        if status is None:
            if result.get('error') in ('Invalid transport result type', 'Invalid transport result'): return None
            raise TransportFailure(result.get('error') or 'recorded transport failure',
                transient=result.get('transient', False),
                ambiguous=result.get('ambiguous_generation', result.get('ambiguous_work', True)))
        return HTTPResult(status, base64.b64decode(result['raw_body_base64'], validate=True),
                          result.get('provider_request_id'))


def verify_completion(rendered, logical_id, digest, events, details):
    transport = RecordedTransport(events, details['proposal_origin'])
    client = client_for_focus(transport=transport)
    replayed = []
    completion = client.complete(rendered, logical_id,
        lambda kind, **data: replayed.append({'kind':kind,'data':data}), expected_digest=digest)
    if transport.pairs: raise ValueError('Unconsumed provider evidence')
    # Failed metadata exceptions are observations, not authority. Their original
    # error class may not be available offline; successful evidence matches fully.
    if completion.usable or details.get('usable'):
        if (canonical_json(stable(replayed)) != canonical_json(stable(events)) or
                canonical_json(stable(completion.details)) != canonical_json(stable(details))):
            raise ValueError('Provider identity/input-integrity evidence does not reproduce')
    elif completion.status != details['status']:
        raise ValueError('Provider failure classification does not reproduce')
    return completion
