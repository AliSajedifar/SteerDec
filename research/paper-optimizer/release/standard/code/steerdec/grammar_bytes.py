"""The single byte contract for fresh converter output and portable identity."""
import hashlib

POLICY = 'gbnf-lf-v1'


def canonical_grammar(raw):
    if not isinstance(raw, bytes):
        raise ValueError('grammar_bytes_required')
    text = raw.decode('utf-8', errors='strict')
    if any(ord(c) < 32 and c not in '\r\n\t' for c in text) or '\ufeff' in text:
        raise ValueError('grammar_unsupported_control_or_bom')
    canonical = raw.replace(b'\r\n', b'\n')
    if b'\r' in canonical:
        raise ValueError('grammar_unsupported_carriage_return')
    if not canonical.strip() or b'%llguidance' in canonical:
        raise ValueError('native_gbnf_required')
    return canonical


def grammar_identity(raw):
    canonical = canonical_grammar(raw)
    return canonical, {
        'grammar_text_policy': POLICY,
        'grammar_sha256': hashlib.sha256(canonical).hexdigest(),
        'grammar_bytes': len(canonical),
        'raw_converter_sha256': hashlib.sha256(raw).hexdigest(),
        'raw_converter_bytes': len(raw),
    }


def require_grammar_identity(receipt, expected, saved):
    canonical, actual = grammar_identity(saved)
    if (saved != canonical or receipt.get('grammar_text_policy') != POLICY
            or expected.get('grammar_text_policy') != POLICY
            or any(receipt.get(k) != actual[k] or expected.get(k) != actual[k]
                   for k in ('grammar_sha256', 'grammar_bytes'))):
        raise ValueError('cross_platform_grammar_identity')
