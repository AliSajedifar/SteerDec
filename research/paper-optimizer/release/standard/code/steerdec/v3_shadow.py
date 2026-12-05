"""V3 focus-only shadow policies, with no model execution or commit authority.

Policies see one immutable architecture/graph request, never a contract callback,
candidate labels, verifier, or journal. Every focus set is expanded by filtering
the unchanged canonical G1 iterator. Evaluation uses the Version A evaluator and
selector, but shadow output cannot be submitted to the confirmed-state loop.

The included graph and seeded-random policies are offline controls only. Their
availability says nothing about architectural quality or future LLM value.
"""

from dataclasses import dataclass
import json
import random
from typing import Protocol, runtime_checkable

from .pilot_contracts import PilotConfig, PilotState
from .pilot_proposals import ExchangeOperation, TransferOperation, state_dict
from .pilot_runtime import fingerprint
from .pilot_v2_opportunity import operations
from .pilot_v2_protocol import GroupMove


SHADOW_VERSION = "steerdec-v3-focus-shadow-v1"
EXPANDER_VERSION = "steerdec-v3-g1-all-moved-in-focus-v1"


@dataclass(frozen=True)
class FocusRequest:
    """The complete, identical information boundary for every compared policy.

    ``focus_count`` counts atomic co-location components, not entities. Graph
    edges are the frozen entity graph; there are no evaluated opportunities or
    target labels. All containers are copied into immutable canonical values.
    """

    state: PilotState
    config: PilotConfig
    graph_edges: tuple
    context_id: str
    focus_count: int

    def __post_init__(self):
        if type(self.state) is not PilotState or type(self.config) is not PilotConfig:
            raise ValueError("FocusRequest requires a PilotState and PilotConfig")
        config = PilotConfig.from_dict(self.config.to_dict())
        state = PilotState.from_candidate(self.state.preparation_id, self.state.assignments, config)
        if type(self.focus_count) is not int or not 1 <= self.focus_count <= len(config.components):
            raise ValueError("focus_count must be an explicit positive component count within the catalog")
        if type(self.context_id) is not str or not self.context_id.strip():
            raise ValueError("A frozen graph context identity is required")
        if not isinstance(self.graph_edges, (list, tuple)):
            raise ValueError("graph_edges must be a sequence of frozen entity pairs")
        edges = []
        for edge in self.graph_edges:
            if (not isinstance(edge, (list, tuple)) or len(edge) != 2 or
                    any(type(e) is not str or e not in config.entity_ids for e in edge) or edge[0] == edge[1]):
                raise ValueError("Graph edges require two distinct known entity IDs")
            edges.append(tuple(sorted(edge)))
        if len(set(edges)) != len(edges):
            raise ValueError("Duplicate graph edges are not permitted")
        object.__setattr__(self, "config", config)
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "graph_edges", tuple(sorted(edges)))

    @classmethod
    def from_context(cls, context, state, *, focus_count):
        if state.preparation_id != context.preparation_id:
            raise ValueError("Focus state and frozen context preparation differ")
        return cls(state, context.config, context.edges, context.context_id, focus_count)

    @property
    def component_ids(self):
        return tuple(c.component_id for c in self.config.components)

    def to_dict(self):
        return {"version": SHADOW_VERSION, "state": state_dict(self.state),
                "config": self.config.to_dict(), "graph_edges": [list(e) for e in self.graph_edges],
                "context_id": self.context_id, "focus_count": self.focus_count}

    @property
    def request_id(self):
        return fingerprint(self.to_dict())


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object keys are not permitted")
        result[key] = value
    return result


@dataclass(frozen=True)
class FocusProposal:
    """Untrusted focus selection; cardinality/catalog checks require a request."""

    focus_components: tuple
    abstain: bool

    def __post_init__(self):
        if type(self.abstain) is not bool:
            raise ValueError("abstain must be a JSON boolean")
        if not isinstance(self.focus_components, (tuple, list)):
            raise ValueError("focus_components must be a sequence")
        ids = self.focus_components
        if any(type(i) is not str or not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("Focus components must be distinct nonempty canonical ID strings")
        if self.abstain != (len(ids) == 0):
            raise ValueError("Abstention requires empty focus; non-abstention requires a focus")
        object.__setattr__(self, "focus_components", tuple(sorted(ids)))

    def validate(self, request):
        if type(request) is not FocusRequest:
            raise ValueError("A validated FocusRequest is required")
        if set(self.focus_components) - set(request.component_ids):
            raise ValueError("Unknown canonical component ID; entity aliases are not accepted")
        if not self.abstain and len(self.focus_components) != request.focus_count:
            raise ValueError("The focus must contain exactly the requested number of components")
        return self

    @classmethod
    def from_dict(cls, payload, request):
        if type(payload) is not dict or set(payload) != {"focus_components", "abstain"}:
            raise ValueError("Focus JSON must have exactly focus_components and abstain")
        if type(payload["focus_components"]) is not list:
            raise ValueError("focus_components must be a JSON array")
        return cls(payload["focus_components"], payload["abstain"]).validate(request)

    @classmethod
    def from_json(cls, raw, request):
        if type(raw) is not str:
            raise ValueError("Focus response must be JSON text")
        try:
            payload = json.loads(raw, object_pairs_hook=_unique_object)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError("Focus response must be one strict JSON object") from exc
        return cls.from_dict(payload, request)

    def to_dict(self):
        return {"focus_components": list(self.focus_components), "abstain": self.abstain}


def parse_focus(value, request):
    """Validate policy output without repair, dropping fields, or alias coercion."""
    if type(value) is FocusProposal:
        return value.validate(request)
    if type(value) is str:
        return FocusProposal.from_json(value, request)
    return FocusProposal.from_dict(value, request)


def focus_schema(request):
    """Exact future model response schema; this function does not call a model."""
    if type(request) is not FocusRequest:
        raise ValueError("A validated FocusRequest is required")
    return {"type": "object", "additionalProperties": False,
            "required": ["focus_components", "abstain"],
            "properties": {
                "focus_components": {"type": "array", "uniqueItems": True,
                    "items": {"type": "string", "enum": list(request.component_ids)}},
                "abstain": {"type": "boolean"}},
            "oneOf": [
                {"properties": {"abstain": {"const": True},
                                "focus_components": {"maxItems": 0}}},
                {"properties": {"abstain": {"const": False},
                                "focus_components": {"minItems": request.focus_count,
                                                     "maxItems": request.focus_count}}}]}


@runtime_checkable
class FocusPolicy(Protocol):
    """Policy implementations have selection authority only."""

    @property
    def policy_id(self) -> str: ...

    def propose(self, request: FocusRequest) -> FocusProposal | dict | str: ...


class LLMPolicy(FocusPolicy, Protocol):
    """Future model adapter contract only. No provider/client or execution exists."""


@dataclass(frozen=True)
class GraphHeuristicPolicy:
    """Offline control: most incident crossing graph edges, canonical-ID ties.

    Counts aggregate over complete co-location components. This is an explicitly
    named control, not a claim that hubs are useful repair regions.
    """

    @property
    def policy_id(self):
        return "graph-component-crossing-incidence-v1"

    def propose(self, request):
        owners = {a.entity_id: a.service_id for a in request.state.assignments}
        scores = dict.fromkeys(request.component_ids, 0)
        for left, right in request.graph_edges:
            if owners[left] != owners[right]:
                scores[request.config.entity_to_component[left]] += 1
                scores[request.config.entity_to_component[right]] += 1
        chosen = sorted(scores, key=lambda c: (-scores[c], c))[:request.focus_count]
        return FocusProposal(chosen, False).validate(request)


@dataclass(frozen=True)
class RandomPolicy:
    """Offline control: uniform component sampling, reproducible per seed/request."""

    seed: int

    def __post_init__(self):
        if type(self.seed) is not int:
            raise ValueError("RandomPolicy requires an explicit integer seed")

    @property
    def policy_id(self):
        return "uniform-component-random-v1:seed=" + str(self.seed)

    def propose(self, request):
        seed = fingerprint({"seed": self.seed, "request_id": request.request_id})
        chosen = random.Random(seed).sample(request.component_ids, request.focus_count)
        return FocusProposal(chosen, False).validate(request)


def moved_components(operation):
    """All edited atomic operands; Exchange requires both sides in the focus."""
    if type(operation) is TransferOperation:
        return (operation.component_id,)
    if type(operation) is ExchangeOperation:
        return (operation.component_a, operation.component_b)
    if type(operation) is GroupMove:
        return operation.component_ids
    raise ValueError("Only the existing G1 Move, Exchange, and GroupMove are supported")


def expand_focus(request, proposal):
    """Return the canonical G1 subsequence whose *all* edited operands are focused.

    No hard-invalid candidates are removed here. The same materializer/verifier
    labels them during evaluation, preserving candidate-domain accounting.
    """
    proposal = parse_focus(proposal, request)
    focus = frozenset(proposal.focus_components)
    if proposal.abstain:
        return
    for kind, operation in operations(request.config, request.state):
        if set(moved_components(operation)) <= focus:
            yield kind, operation


def evaluate_shadow(contract, request, proposal, *, seen_state_ids=(), edits_used=0):
    """Evaluate a focused domain using the shared V3 evaluator, without commits."""
    from .v3_contract import require_contract
    from .v3_engine import evaluate_candidates

    contract = require_contract(contract)
    proposal = parse_focus(proposal, request)
    expected = FocusRequest.from_context(contract.context, request.state, focus_count=request.focus_count)
    if expected != request:
        raise ValueError("Shadow request does not match the contract's frozen state/config/graph evidence")
    scan = evaluate_candidates(contract, request.state,
        candidate_operations=expand_focus(request, proposal),
        seen_state_ids=tuple(seen_state_ids), edits_used=edits_used)
    return {"version": SHADOW_VERSION, "request_id": request.request_id,
            "proposal": proposal.to_dict(), "expander_version": EXPANDER_VERSION,
            "source": "shadow", "llm_credit": 0, "decision_authority": False,
            "scope": "focus", "scan": scan}


def compare_policies(contract, parent, policies, *, focus_count, seen_state_ids=(), edits_used=0):
    """One matched request, cardinality, history, budget, expander and evaluator.

    Proposals are all collected before any labels are computed. Policy IDs must
    be distinct. Malformed outputs fail closed; no deterministic fallback is
    substituted and no model execution is supplied by this module.
    """
    from .v3_contract import require_contract

    contract = require_contract(contract)
    request = FocusRequest.from_context(contract.context, parent, focus_count=focus_count)
    policies = tuple(policies)
    identities = tuple(policy.policy_id for policy in policies)
    if (not policies or any(type(i) is not str or not i.strip() for i in identities) or
            len(set(identities)) != len(identities)):
        raise ValueError("Comparison requires nonempty policies with distinct explicit policy IDs")
    history = tuple(seen_state_ids)
    proposals = tuple(parse_focus(policy.propose(request), request) for policy in policies)
    outcomes = [{"policy_id": identity, **evaluate_shadow(contract, request, proposal,
                    seen_state_ids=history, edits_used=edits_used)}
                for identity, proposal in zip(identities, proposals)]
    return {"version": SHADOW_VERSION, "request": request.to_dict(),
            "request_id": request.request_id, "decision_authority": False,
            "source": "shadow", "llm_credit": 0, "outcomes": outcomes}
