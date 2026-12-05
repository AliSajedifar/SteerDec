"""Bounded, operation-owned memoization of exact immutable values.

This is an implementation detail, never a scientific evidence store. Keys are
the complete authoritative bytes, not caller-declared hashes or file mtimes.
"""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar


def exact_raw_json(value):
    """Same reference JSON bytes without recursively copying owned containers.

    The stdlib encoder handles plain containers; only exact Fraction values
    need the reference wire conversion. Unsupported/nonfinite/cyclic inputs
    fall back to the original encoder and its established failure behavior.
    """
    import json
    from fractions import Fraction
    def default(obj):
        if type(obj) is Fraction:
            return dict(type='steerdec-exact-rational-v1',
                        numerator=obj.numerator, denominator=obj.denominator)
        raise TypeError('Unsupported reference wire value')
    try:
        return (json.dumps(value, default=default, sort_keys=True,
            separators=(',', ':'), ensure_ascii=False, allow_nan=False)+'\n').encode('utf-8')
    except (TypeError, ValueError, RecursionError):
        from .weighted_pair_export import raw_json
        return raw_json(value)


class ExactMemo:
    def __init__(self, entries=8, byte_limit=16*1024*1024):
        self.entries = entries
        self.byte_limit = byte_limit
        self.values = OrderedDict()
        self.bytes = 0
        self.hits = self.misses = self.evictions = 0

    def clear(self):
        self.values.clear()
        self.bytes = 0

    def get(self, key):
        if key not in self.values:
            self.misses += 1
            return None
        value, cost = self.values.pop(key)
        self.values[key] = (value, cost)
        self.hits += 1
        return value

    def put(self, key, value, cost):
        if key in self.values:
            self.bytes -= self.values.pop(key)[1]
        if cost > self.byte_limit:
            return
        while self.values and (len(self.values) >= self.entries or self.bytes+cost > self.byte_limit):
            self.bytes -= self.values.popitem(last=False)[1][1]
            self.evictions += 1
        self.values[key] = (value, cost)
        self.bytes += cost


_operation = ContextVar('steerdec_exact_validation_operation', default=None)


@contextmanager
def operation_scope():
    """One controller invocation; nested users share its bounded memo."""
    existing = _operation.get()
    if existing is not None:
        yield existing
        return
    memo = ExactMemo(entries=64, byte_limit=512*1024*1024)
    token = _operation.set(memo)
    try:
        yield memo
    finally:
        memo.clear()
        _operation.reset(token)


def validated_success(table, context, validate, *, validator):
    """Cache only True; all live context/exclusion checks remain with caller.

    Source bytes are included on every lookup, so a source edit cannot bless
    a previously validated table. Mutable table objects are never retained.
    """
    memo = _operation.get()
    if memo is None:
        return validate()
    from pathlib import Path
    root = Path(__file__).parent
    sources = tuple((root/name).read_bytes() for name in (
        'negative_focus.py', 'vgr_assessment.py', 'exact_owned_cache.py',
        'v3_focus.py', 'pilot_v2_protocol.py', 'v3_shadow.py',
        'weighted_pilot.py', 'weighted_representation.py', 'v3_engine.py',
        'v3_journal.py', 'v3_contract.py', 'pilot_contracts.py',
        'pilot_proposals.py', 'pilot_metrics.py', 'pilot_v2_opportunity.py',
        'pilot_runtime.py', 'pilot_journal.py', 'v3_turbomq.py',
        'v3_legacy_fingerprints.json', 'user_intent.py', 'search_profile.py'))
    namespace = exact_raw_json(context)
    if getattr(memo, 'namespace', None) != namespace:
        memo.clear()
        memo.namespace = namespace
    key = (namespace, exact_raw_json(table), sources, validator)
    if memo.get(key) is True:
        return True
    result = validate()
    if result is True:
        memo.put(key, True, sum(len(x) for x in key[:2])+sum(map(len, sources))+1024)
    return result
