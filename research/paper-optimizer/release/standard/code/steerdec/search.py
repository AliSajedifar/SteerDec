"""Bounded exhaustive component neighborhood; no proposal generation or fallback."""
from dataclasses import dataclass
from itertools import combinations
import math
import time

from .pilot_metrics import MetricEvidenceError, Metrics, measure, progress_checks
from .pilot_proposals import PilotPatch, TransferOperation, ExchangeOperation, materialize_patch


def canonical_patch_order(operation):
    """Lexical operation type, then IDs; exchange endpoints are unordered.

    Thus exchanges precede transfers. This order drives both enumeration and
    final comparator ties, and is independent of input/config iteration order.
    """
    if type(operation) is ExchangeOperation:
        return ('exchange', *sorted((operation.component_a, operation.component_b)))
    if type(operation) is TransferOperation:
        return ('transfer', operation.component_id, operation.to_service_id)
    raise TypeError('Unregistered operation')


def operations(config, parent):
    """Lazy canonical domain; invalid final results still get enumerated."""
    membership = {a.entity_id: a.service_id for a in parent.assignments}
    components = config.components
    services = {c.component_id: membership[c.entity_ids[0]] for c in components}
    for a, b in combinations(components, 2):
        if services[a.component_id] != services[b.component_id]:
            yield ExchangeOperation(a.component_id, b.component_id)
    for c in components:
        for service in config.service_ids:
            if services[c.component_id] != service:
                yield TransferOperation(c.component_id, service)


@dataclass(frozen=True)
class CandidateEvaluation:
    patch: PilotPatch
    candidate: object
    valid: bool
    metrics: Metrics | None
    feasible: bool
    gates: tuple = ()
    diagnostics: tuple = ()

    def to_dict(self):
        return {'patch': self.patch.to_dict(), 'candidate_id': None if self.candidate is None else self.candidate.state_id,
                'valid': self.valid, 'metrics': None if self.metrics is None else self.metrics.to_dict(),
                'feasible': self.feasible, 'gates': dict(self.gates), 'diagnostics': list(self.diagnostics)}


@dataclass(frozen=True)
class ScanResult:
    context_id: str
    parent_id: str
    p0_id: str
    complete: bool
    available: bool
    reason: str
    records: tuple
    target: str | None
    comparator: CandidateEvaluation | None
    target_compatible: tuple
    elapsed_seconds: float
    metric_evaluations: int
    pair_visits: int
    max_operations: int
    max_seconds: float
    error: str | None = None

    @property
    def feasible(self):
        return tuple(r for r in self.records if r.feasible)

    def to_dict(self):
        return {'context_id': self.context_id, 'parent_id': self.parent_id, 'p0_id': self.p0_id,
                'complete': self.complete, 'available': self.available, 'reason': self.reason,
                'proposed_count': len(self.records), 'valid_count': sum(r.valid for r in self.records),
                'assessable_count': sum(r.metrics is not None and r.metrics.available for r in self.records),
                'feasible_count': len(self.feasible),
                'target_compatible_count': len(self.target_compatible) if self.complete and self.available else None,
                'target': self.target, 'comparator': None if self.comparator is None else self.comparator.to_dict(),
                'elapsed_seconds': self.elapsed_seconds, 'metric_evaluations': self.metric_evaluations,
                'pair_visits': self.pair_visits, 'max_operations': self.max_operations, 'max_seconds': self.max_seconds,
                'error': self.error}


def select_target_and_comparator(parent_metrics, feasible):
    """Selection on F followed by ranking Ft, reusing evaluated candidates."""
    repaired = {entity for r in feasible for entity, count in parent_metrics.boundary_counts
                if r.metrics.boundary(entity) < count}
    if not repaired:
        if feasible:
            raise RuntimeError('Nonempty F has no repaired entity witness')
        return None, (), None
    target = min(repaired, key=lambda e: (-parent_metrics.boundary(e), e))
    compatible = tuple(r for r in feasible if r.metrics.boundary(target) < parent_metrics.boundary(target))
    best = min(compatible, key=lambda r: (r.metrics.c, -r.metrics.S, canonical_patch_order(r.patch.operation)))
    return target, compatible, best


def scan_neighborhood(context, parent, p0, *, max_operations=10000, max_seconds=30.0, clock=time.monotonic):
    """No cross-call cache. Every scan binds its own parent and ORIGINAL P0.

    The operation limit permits exactly N examinations if the domain ends there.
    If another operation exists, reaching N yields scan_incomplete. Time includes
    parent/P0 metrics, materialization and selection. Deadline >= limit stops;
    checks before/after candidate work and after selection are cooperative, not
    a preemptive timeout. Any partial feasible prefix has no target/comparator.
    Lower limits are injectable for tests; defaults cannot be raised.
    """
    if type(max_operations) is not int or not 0 <= max_operations <= 10000:
        raise ValueError('max_operations must be in 0..10000')
    if type(max_seconds) not in (int, float) or not math.isfinite(max_seconds) or not 0 <= max_seconds <= 30:
        raise ValueError('max_seconds must be in 0..30')
    start = clock()
    records = []
    evaluations = visits = 0

    def result(complete, available, reason, target=None, compatible=(), comparator=None, error=None):
        return ScanResult(context.context_id, parent.state_id, p0.state_id, complete, available, reason,
                          tuple(records), target, comparator, compatible, max(0.0, clock()-start),
                          evaluations, visits, max_operations, max_seconds, error)

    def metrics(state):
        nonlocal evaluations, visits
        evaluations += 1
        value = measure(context, state)
        visits += value.pair_visits
        if not value.available:
            raise MetricEvidenceError('no_within_service_pairs', 'No assessable within-service pairs')
        return value

    try:
        if clock() - start >= max_seconds:
            return result(False, True, 'scan_incomplete')
        a, original = metrics(parent), metrics(p0)
        for operation in operations(context.config, parent):
            if len(records) >= max_operations or clock() - start >= max_seconds:
                return result(False, True, 'scan_incomplete')
            patch = PilotPatch(context.preparation_id, parent.state_id, operation)
            built = materialize_patch(patch, parent, context.config, context.preparation_id)
            record = CandidateEvaluation(patch, built.candidate, built.valid, None, False,
                                         diagnostics=tuple(d.code for d in built.diagnostics))
            records.append(record)  # An attempted evaluation counts even if evidence fails.
            if built.valid:
                c = metrics(built.candidate)
                gates = progress_checks(a, c, original)
                records[-1] = CandidateEvaluation(patch, built.candidate, True, c, all(gates.values()), tuple(gates.items()))
            if clock() - start >= max_seconds:
                return result(False, True, 'scan_incomplete')
        target, compatible, best = select_target_and_comparator(a, tuple(r for r in records if r.feasible))
        if clock() - start >= max_seconds:
            return result(False, True, 'scan_incomplete')
        return result(True, True, 'context_ready' if target is not None else 'neighborhood_exhausted', target, compatible, best)
    except MetricEvidenceError as exc:
        return result(False, False, 'evidence_failure', error=exc.code + ': ' + str(exc))

