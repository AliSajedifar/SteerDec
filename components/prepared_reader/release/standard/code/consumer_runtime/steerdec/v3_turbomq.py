"""Candidate D v1: exact fixed-K TurboMQ over the frozen entity graph.

Fractions are authoritative; their decimal strings are display only. This
module supplies arithmetic/serialization, never a second progress controller.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib

from .pilot_runtime import canonical_json as _canonical_json

OBJECTIVE = 'fixed-k-unweighted-turbomq-v1'
SCHEMA = 'steerdec-v3-exact-turbomq-contract-v1'
RATIONAL = 'steerdec-exact-rational-v1'


def wire(value):
    if type(value) is Fraction:
        return {'type': RATIONAL, 'numerator': value.numerator, 'denominator': value.denominator}
    if isinstance(value, dict):
        return {k: wire(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [wire(v) for v in value]
    return value


def rational_object(value):
    if value.get('type') != RATIONAL:
        return value
    if (set(value) != {'type', 'numerator', 'denominator'} or
            type(value['numerator']) is not int or type(value['denominator']) is not int or
            value['denominator'] <= 0):
        raise ValueError('Invalid exact rational JSON record')
    result = Fraction(value['numerator'], value['denominator'])
    if wire(result) != value:
        raise ValueError('Exact rational must be reduced and canonical')
    return result


def canonical_json(value):
    return _canonical_json(wire(value))


def fingerprint(value):
    return hashlib.sha256(canonical_json(value).encode('utf-8')).hexdigest()


def decimal(value):
    if type(value) is not Fraction:
        raise ValueError('Display requires an exact rational')
    with localcontext() as ctx:
        ctx.prec = 18
        return str(Decimal(value.numerator) / Decimal(value.denominator))


def measure_d(context, state):
    """Full edge traversal; caller validates assignment ownership and identity."""
    if not context.edges:
        raise ValueError('NO_STRUCTURAL_SIGNAL: edgeless frozen graph is inapplicable')
    members = {a.entity_id: a.service_id for a in state.assignments}
    counts = {s: {'l': 0, 'b': 0, 'entities': 0} for s in context.config.service_ids}
    for s in members.values():
        counts[s]['entities'] += 1
    cut = 0
    for a, b in context.edges:
        sa, sb = members[a], members[b]
        if sa == sb:
            counts[sa]['l'] += 1
        else:
            counts[sa]['b'] += 1
            counts[sb]['b'] += 1
            cut += 1
    for row in counts.values():
        row['v'] = 2 * row['l'] + row['b']
        row['cf'] = Fraction(2 * row['l'], row['v']) if row['l'] else Fraction(0)
    m = len(context.edges)
    if (sum(r['l'] for r in counts.values()) + cut != m or
            sum(r['b'] for r in counts.values()) != 2 * cut or
            sum(r['v'] for r in counts.values()) != 2 * m):
        raise ValueError('TurboMQ edge bookkeeping failed')
    return {'objective_version': OBJECTIVE, 'm': m, 'K': len(counts), 'c': cut,
            'services': counts, 'q': sum((r['cf'] for r in counts.values()), Fraction(0))}


def verify_endpoint(context, state):
    """Independent selected-endpoint computation by service membership sets.

    This intentionally does not reuse the edge accumulator or its sufficient
    counts; every selected complete assignment is recomputed before commit.
    """
    score = Fraction(0)
    for service in context.config.service_ids:
        owned = {a.entity_id for a in state.assignments if a.service_id == service}
        inside = sum(a in owned and b in owned for a, b in context.edges)
        boundary = sum((a in owned) != (b in owned) for a, b in context.edges)
        if inside:
            score += Fraction(2 * inside, 2 * inside + boundary)
    return score
