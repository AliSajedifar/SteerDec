"""Frozen, teacher-free pilot metrics. No model, parser, or legacy scorer imports."""

from dataclasses import dataclass
import hashlib
from itertools import combinations
import json
import math

import numpy as np

from .pilot_contracts import PilotConfig, PilotState, validate_pilot_candidate
from .pilot_proposals import PilotPatch, materialize_patch


METRIC_POLICY = "pilot-cut-all-within-pair-cosine-v1"
EPSILON = 1e-10


class MetricEvidenceError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, init=False)
class MetricContext:
    """Validated immutable evidence with an explicit input row mapping.

    Canonical pair cosines are computed once with float64 Python floats and
    math.fsum, independently of BLAS reduction order. Input vectors are copied,
    never normalized in place. Scaling before normalization avoids overflow for
    otherwise usable finite rows. Negative cosines retain their sign.
    """
    preparation_id: str
    config: PilotConfig
    row_ids: tuple
    edges: tuple
    pair_cosines: tuple
    context_id: str
    policy: str = METRIC_POLICY

    def __init__(self, preparation_id, config, row_ids, vectors, edges):
        if type(preparation_id) is not str or not preparation_id.strip() or type(config) is not PilotConfig:
            raise MetricEvidenceError("invalid_context", "Preparation identity and PilotConfig are required")
        rows = tuple(row_ids)
        if any(type(x) is not str for x in rows) or len(set(rows)) != len(rows) or set(rows) != set(config.entity_ids):
            raise MetricEvidenceError("row_alignment", "Every configured entity requires exactly one named vector row")
        raw = np.asarray(vectors)
        if raw.dtype.kind not in "fiu" or raw.ndim != 2 or raw.shape[0] != len(rows) or raw.shape[1] == 0:
            raise MetricEvidenceError("vector_shape", "Vectors must be a real numeric N by D array with D > 0")
        data = np.array(raw, dtype=np.float64, copy=True, order="C")
        if not np.isfinite(data).all():
            raise MetricEvidenceError("nonfinite_vectors", "Every vector value must be finite")
        units = {}
        for entity, row in zip(rows, data):
            scale = float(np.max(np.abs(row)))
            if scale == 0:
                raise MetricEvidenceError("zero_vector", "Zero vector row: " + entity)
            scaled = tuple(float(x) / scale for x in row)
            norm = math.sqrt(math.fsum(x * x for x in scaled))
            units[entity] = tuple(x / norm for x in scaled)
        canonical_edges = set()
        for edge in edges:
            if not isinstance(edge, (tuple, list)) or len(edge) != 2 or any(type(x) is not str or x not in units for x in edge):
                raise MetricEvidenceError("edge_endpoint", "Edges require two known entity IDs")
            if edge[0] != edge[1]:
                canonical_edges.add(tuple(sorted(edge)))
        canonical_edges = tuple(sorted(canonical_edges))
        if not canonical_edges:
            raise MetricEvidenceError("empty_edges", "B and the complete policy require nonempty E")
        pairs = tuple((a, b, math.fsum(x * y for x, y in zip(units[a], units[b])))
                      for a, b in combinations(config.entity_ids, 2))
        if any(not math.isfinite(value) for _, _, value in pairs):
            raise MetricEvidenceError("nonfinite_cosine", "Cosine arithmetic is not finite")
        identity = {"preparation_id": preparation_id, "config": config.to_dict(), "row_ids": rows,
                    "edges": canonical_edges, "policy": METRIC_POLICY, "epsilon": EPSILON,
                    "shape": list(data.shape), "vectors_sha256": hashlib.sha256(data.astype("<f8").tobytes()).hexdigest()}
        values = dict(preparation_id=preparation_id, config=PilotConfig.from_dict(config.to_dict()),
                      row_ids=rows, edges=canonical_edges, pair_cosines=pairs, policy=METRIC_POLICY,
                      context_id=hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        for key, value in values.items():
            object.__setattr__(self, key, value)

    @classmethod
    def from_prepared(cls, prepared):
        # The prepared entrypoint performs bundle integrity/freshness validation.
        return cls(prepared.preparation_id, prepared.config, prepared.entity_ids, prepared.vectors, prepared.edges)


@dataclass(frozen=True)
class Metrics:
    context_id: str
    state_id: str
    c: int
    B: float
    S: float | None
    pair_count: int
    boundary_counts: tuple
    service_sizes: tuple
    edge_count: int
    pair_visits: int

    @property
    def available(self):
        return self.S is not None

    def boundary(self, entity):
        return dict(self.boundary_counts)[entity]

    def to_dict(self):
        return {"policy": METRIC_POLICY, "context_id": self.context_id, "state_id": self.state_id,
                "available": self.available, "reason": "assessable" if self.available else "no_within_service_pairs",
                "c": self.c, "B": self.B, "S": self.S, "pair_count": self.pair_count,
                "boundary_counts": dict(self.boundary_counts), "service_sizes": dict(self.service_sizes),
                "edge_count": self.edge_count, "pair_visits": self.pair_visits}


def measure(context, state):
    if type(context) is not MetricContext or type(state) is not PilotState:
        raise MetricEvidenceError("invalid_state", "A metric context and complete PilotState are required")
    if state.preparation_id != context.preparation_id:
        raise MetricEvidenceError("preparation_mismatch", "State and evidence preparations differ")
    validity = validate_pilot_candidate(state.assignments, context.config)
    if not validity.valid or PilotState(state.preparation_id, state.assignments).state_id != state.state_id:
        raise MetricEvidenceError("invalid_state", "State must have canonical identity and complete valid membership")
    members = {a.entity_id: a.service_id for a in state.assignments}
    boundary = dict.fromkeys(context.config.entity_ids, 0)
    cut = 0
    for a, b in context.edges:
        if members[a] != members[b]:
            cut += 1
            boundary[a] += 1
            boundary[b] += 1
    within = [value for a, b, value in context.pair_cosines if members[a] == members[b]]
    semantic = math.fsum(within) / len(within) if within else None
    if semantic is not None and not math.isfinite(semantic):
        raise MetricEvidenceError("nonfinite_metric", "Semantic reduction is not finite")
    return Metrics(context.context_id, state.state_id, cut, cut / len(context.edges), semantic, len(within),
                   tuple(boundary.items()), tuple((s, sum(v == s for v in members.values())) for s in context.config.service_ids),
                   len(context.edges), len(context.pair_cosines))


def progress_checks(parent, candidate, p0):
    """Target-independent gates; unavailable metrics never enter comparisons."""
    if not all(m.available for m in (parent, candidate, p0)):
        raise MetricEvidenceError("no_within_service_pairs", "The complete policy requires within-service pairs")
    if any(not math.isfinite(m.S) for m in (parent, candidate, p0)):
        raise MetricEvidenceError("nonfinite_metric", "Semantic evidence must be finite")
    if len({m.context_id for m in (parent, candidate, p0)}) != 1:
        raise MetricEvidenceError("context_mismatch", "Metrics must use the same frozen evidence")
    return {"global_decrease": candidate.c < parent.c,
            "parent_semantic_floor": candidate.S >= parent.S - EPSILON,
            "p0_semantic_floor": candidate.S >= p0.S - EPSILON}


@dataclass(frozen=True)
class ProgressDecision:
    accepted: bool
    available: bool
    reason: str
    details: dict


def assess_patch(context, parent, candidate, p0, target, patch):
    """Full T1/T3/T5 predicate, including binding the operation to candidate."""
    gates = dict.fromkeys(("validity", "permitted_operation", "state_change", "global_decrease",
                          "parent_semantic_floor", "p0_semantic_floor", "target_repair"))
    details = {"policy": METRIC_POLICY, "epsilon": EPSILON, "context_id": context.context_id,
               "parent_id": parent.state_id, "p0_id": p0.state_id, "candidate_id": candidate.state_id,
               "target": target, "gates": gates}
    validity = validate_pilot_candidate(candidate.assignments, context.config)
    gates["validity"] = validity.valid and candidate.preparation_id == context.preparation_id
    if not gates["validity"]:
        return ProgressDecision(False, True, "invalid_candidate", details)
    gates["permitted_operation"] = False
    if type(patch) is PilotPatch:
        materialized = materialize_patch(patch, parent, context.config, context.preparation_id)
        gates["permitted_operation"] = materialized.valid and materialized.candidate == candidate
    if not gates["permitted_operation"]:
        return ProgressDecision(False, True, "invalid_operation", details)
    gates["state_change"] = candidate.state_id != parent.state_id
    if not gates["state_change"]:
        return ProgressDecision(False, True, "no_state_change", details)
    try:
        a, c, original = (measure(context, s) for s in (parent, candidate, p0))
        details.update(parent=a.to_dict(), candidate=c.to_dict(), p0=original.to_dict())
        gates.update(progress_checks(a, c, original))
        if target not in context.config.entity_ids:
            raise MetricEvidenceError("invalid_target", "Target must be an entity from the frozen context")
        gates["target_repair"] = c.boundary(target) < a.boundary(target)
        details.update(parent_semantic_margin=c.S - a.S, p0_semantic_margin=c.S - original.S,
                       parent_target_count=a.boundary(target), candidate_target_count=c.boundary(target))
    except MetricEvidenceError as exc:
        details["error"] = str(exc)
        return ProgressDecision(False, False, exc.code, details)
    reasons = {"global_decrease": "global_non_improvement", "parent_semantic_floor": "parent_semantic_failure",
               "p0_semantic_floor": "p0_semantic_failure", "target_repair": "target_not_repaired"}
    failed = [reasons[key] for key, value in gates.items() if value is False]
    details["failed_gates"] = failed
    return ProgressDecision(not failed, True, failed[0] if failed else "accepted_progress", details)
