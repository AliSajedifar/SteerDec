"""Pure contracts for the disjoint pilot; no parser, vectorizer, or model imports.

The legacy overlap-capable configuration and validator remain separate. These
direct configuration checks are not a general constraint satisfiability solver.
Candidate validation checks supplied complete membership and never repairs it.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
import hashlib
import json
from types import MappingProxyType
from typing import Any, Optional, Tuple


@dataclass(frozen=True)
class ValidationDiagnostic:
    code: str
    message: str
    entity_ids: Tuple[str, ...] = ()
    service_ids: Tuple[str, ...] = ()
    record_indices: Tuple[int, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "entity_ids", tuple(self.entity_ids))
        object.__setattr__(self, "service_ids", tuple(self.service_ids))
        object.__setattr__(self, "record_indices", tuple(self.record_indices))


def _ordered_diagnostics(diagnostics):
    return tuple(sorted(diagnostics, key=lambda d: (
        d.code, d.entity_ids, d.service_ids, d.record_indices, d.message
    )))


class InvalidPilotConfiguration(ValueError):
    """Malformed or directly contradictory project configuration, not a candidate."""

    def __init__(self, diagnostics):
        self.diagnostics = _ordered_diagnostics(diagnostics)
        super().__init__("; ".join(d.message for d in self.diagnostics))


def _is_id(value):
    return isinstance(value, str) and bool(value.strip())


def _canonical_ids(values, label):
    diagnostics = []
    if not isinstance(values, (list, tuple)) or not values:
        raise InvalidPilotConfiguration((ValidationDiagnostic(
            "invalid_" + label + "_catalog", label + " IDs must be a non-empty list or tuple."
        ),))
    if any(not _is_id(value) for value in values):
        diagnostics.append(ValidationDiagnostic(
            "invalid_" + label + "_id", label + " IDs must be non-empty strings."
        ))
    valid_ids = [value for value in values if _is_id(value)]
    duplicate_ids = tuple(sorted({value for value in valid_ids if valid_ids.count(value) > 1}))
    if duplicate_ids:
        diagnostics.append(ValidationDiagnostic(
            "duplicate_" + label + "_id", "Duplicate " + label + " IDs are not permitted.",
            entity_ids=duplicate_ids if label != "service" else (),
            service_ids=duplicate_ids if label == "service" else (),
        ))
    if diagnostics:
        raise InvalidPilotConfiguration(diagnostics)
    return tuple(sorted(values))


@dataclass(frozen=True)
class MustCoLocate:
    entity_ids: Tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "entity_ids", _canonical_ids(self.entity_ids, "constraint_entity"))


@dataclass(frozen=True)
class MustSeparate:
    entity_a: str
    entity_b: str

    def __post_init__(self):
        if not _is_id(self.entity_a) or not _is_id(self.entity_b):
            raise InvalidPilotConfiguration((ValidationDiagnostic(
                "invalid_constraint_entity_id", "Separation endpoints must be non-empty strings."
            ),))
        a, b = sorted((self.entity_a, self.entity_b))
        object.__setattr__(self, "entity_a", a)
        object.__setattr__(self, "entity_b", b)


from .user_intent import UserAssignmentRules, RULE_TYPE, check_constraints


@dataclass(frozen=True)
class CoLocationComponent:
    component_id: str
    entity_ids: Tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "entity_ids", tuple(self.entity_ids))


def _constraint_key(constraint):
    if type(constraint) is UserAssignmentRules:
        return (RULE_TYPE, (constraint.rules_json,))
    if type(constraint) is MustCoLocate:
        return ("must_co_locate", constraint.entity_ids)
    return ("must_separate", (constraint.entity_a, constraint.entity_b))


@dataclass(frozen=True)
class PilotConfig:
    """Canonical fixed universe and typed hard constraints for a disjoint pilot.

    ``num_services`` defaults to the catalog length; if supplied it must equal
    that length. Invalid configuration raises ``InvalidPilotConfiguration``.
    Only direct contradictions are rejected: graph colorability is not solved.
    """

    entity_ids: Tuple[str, ...]
    service_ids: Tuple[str, ...]
    constraints: Tuple[Any, ...] = ()
    num_services: Optional[int] = None
    components: Tuple[CoLocationComponent, ...] = field(init=False)
    entity_to_component: Mapping = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        entities = _canonical_ids(self.entity_ids, "entity")
        services = _canonical_ids(self.service_ids, "service")
        k = len(services) if self.num_services is None else self.num_services
        diagnostics = []
        if type(k) is not int or k < 1 or k != len(services):
            diagnostics.append(ValidationDiagnostic(
                "invalid_k", "K must be a positive integer equal to the service catalog size.",
                service_ids=services,
            ))
        if not isinstance(self.constraints, (list, tuple)):
            raise InvalidPilotConfiguration((ValidationDiagnostic(
                "invalid_constraint_catalog", "Constraints must be a list or tuple of typed constraints."
            ),))
        constraints = []
        for index, constraint in enumerate(self.constraints):
            if type(constraint) not in (MustCoLocate, MustSeparate, UserAssignmentRules):
                diagnostics.append(ValidationDiagnostic(
                    "unsupported_constraint", "Only MustCoLocate and MustSeparate are registered.",
                    record_indices=(index,),
                ))
                continue
            constraints.append(constraint)
            if type(constraint) is UserAssignmentRules:
                try:
                    constraint.validate_catalog(entities, services)
                except ValueError as exc:
                    diagnostics.append(ValidationDiagnostic("invalid_user_rules", str(exc)))
                continue
            endpoints = (constraint.entity_ids if type(constraint) is MustCoLocate
                         else (constraint.entity_a, constraint.entity_b))
            unknown = tuple(sorted(set(endpoints) - set(entities)))
            if unknown:
                diagnostics.append(ValidationDiagnostic(
                    "unknown_constraint_entity", "Constraint endpoints must be eligible entities.",
                    entity_ids=unknown, record_indices=(index,),
                ))
        if diagnostics:
            raise InvalidPilotConfiguration(diagnostics)

        parents = {entity: entity for entity in entities}

        def root(entity):
            while parents[entity] != entity:
                entity = parents[entity]
            return entity

        for constraint in constraints:
            if type(constraint) is MustCoLocate:
                anchor = constraint.entity_ids[0]
                for entity in constraint.entity_ids[1:]:
                    left, right = root(anchor), root(entity)
                    parents[max(left, right)] = min(left, right)
        groups = {}
        for entity in entities:
            groups.setdefault(root(entity), []).append(entity)
        components = tuple(CoLocationComponent(key, tuple(groups[key])) for key in sorted(groups))
        mapping = {entity: component.component_id for component in components for entity in component.entity_ids}
        for constraint in constraints:
            if type(constraint) is MustSeparate:
                pair = (constraint.entity_a, constraint.entity_b)
                if mapping[pair[0]] == mapping[pair[1]]:
                    diagnostics.append(ValidationDiagnostic(
                        "separation_within_component", "Separated entities belong to the same co-location component.",
                        entity_ids=pair,
                    ))
                if k == 1:
                    diagnostics.append(ValidationDiagnostic(
                        "separation_requires_multiple_services", "A separation constraint cannot hold with K=1.",
                        entity_ids=pair, service_ids=services,
                    ))
        if len(components) < k:
            diagnostics.append(ValidationDiagnostic(
                "too_few_components", "There are too few co-location components to populate every service.",
                entity_ids=entities, service_ids=services,
            ))
        if diagnostics:
            raise InvalidPilotConfiguration(diagnostics)
        object.__setattr__(self, "entity_ids", entities)
        object.__setattr__(self, "service_ids", services)
        object.__setattr__(self, "constraints", tuple(sorted(constraints, key=_constraint_key)))
        object.__setattr__(self, "num_services", k)
        object.__setattr__(self, "components", components)
        object.__setattr__(self, "entity_to_component", MappingProxyType(mapping))

    @property
    def k(self):
        return self.num_services

    def to_dict(self):
        """Return JSON-ready configuration, without mutable references to this object."""
        constraints = []
        for constraint in self.constraints:
            if type(constraint) is UserAssignmentRules:
                constraints.append(constraint.to_dict())
            elif type(constraint) is MustCoLocate:
                constraints.append({"type": "must_co_locate", "entity_ids": list(constraint.entity_ids)})
            else:
                constraints.append({"type": "must_separate", "entity_a": constraint.entity_a,
                                    "entity_b": constraint.entity_b})
        return {"entity_ids": list(self.entity_ids), "service_ids": list(self.service_ids),
                "num_services": self.num_services, "constraints": constraints}

    @classmethod
    def from_dict(cls, payload):
        """Load the strict typed configuration schema; unsupported fields/types fail."""
        required = {"entity_ids", "service_ids", "num_services", "constraints"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise InvalidPilotConfiguration((ValidationDiagnostic(
                "invalid_config_payload", "Configuration fields must match the pilot schema."
            ),))
        if not isinstance(payload["constraints"], (list, tuple)):
            raise InvalidPilotConfiguration((ValidationDiagnostic(
                "invalid_constraint_catalog", "Serialized constraints must be a list or tuple."
            ),))
        constraints = []
        for index, value in enumerate(payload["constraints"]):
            if isinstance(value, Mapping) and value.get("type") == RULE_TYPE and set(value) == {"type", "rules"}:
                constraints.append(UserAssignmentRules.from_rules(value["rules"]))
            elif isinstance(value, Mapping) and value.get("type") == "must_co_locate" and set(value) == {"type", "entity_ids"}:
                constraints.append(MustCoLocate(value["entity_ids"]))
            elif isinstance(value, Mapping) and value.get("type") == "must_separate" and set(value) == {"type", "entity_a", "entity_b"}:
                constraints.append(MustSeparate(value["entity_a"], value["entity_b"]))
            else:
                raise InvalidPilotConfiguration((ValidationDiagnostic(
                    "unsupported_constraint", "Serialized constraint does not match a registered typed schema.",
                    record_indices=(index,),
                ),))
        return cls(payload["entity_ids"], payload["service_ids"], constraints, payload["num_services"])


@dataclass(frozen=True)
class Assignment:
    entity_id: str
    service_id: str


@dataclass(frozen=True)
class CandidateValidation:
    diagnostics: Tuple[ValidationDiagnostic, ...]
    canonical_assignments: Optional[Tuple[Assignment, ...]] = None

    def __post_init__(self):
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))
        if self.canonical_assignments is not None:
            object.__setattr__(self, "canonical_assignments", tuple(self.canonical_assignments))

    @property
    def valid(self):
        return not self.diagnostics and self.canonical_assignments is not None


def validate_pilot_candidate(candidate, config):
    """Validate complete membership without mutation, coercion, or repair.

    Canonical membership is a tuple of ``Assignment(entity_id, service_id)``
    in config entity order. Input may also be a mapping from entity ID to a
    service string or collection, or a list/tuple of Assignment records or
    exact ``{entity_id, service_id}`` dictionaries. Record duplicates are
    checked before constructing any assignment dictionary. This function is
    not a model-response parser and accepts no JSON text or patch operations.
    """
    if not isinstance(config, PilotConfig):
        raise InvalidPilotConfiguration((ValidationDiagnostic(
            "invalid_config", "Candidate validation requires a validated PilotConfig."
        ),))
    diagnostics = []
    records = []
    if isinstance(candidate, Mapping):
        records = list(candidate.items())
    elif isinstance(candidate, (list, tuple)):
        for index, record in enumerate(candidate):
            if type(record) is Assignment:
                records.append((record.entity_id, record.service_id))
            elif isinstance(record, Mapping) and set(record) == {"entity_id", "service_id"}:
                records.append((record["entity_id"], record["service_id"]))
            else:
                diagnostics.append(ValidationDiagnostic(
                    "malformed_record", "Assignment records must have exactly entity_id and service_id.",
                    record_indices=(index,),
                ))
                records.append((None, None))
    else:
        return CandidateValidation((ValidationDiagnostic(
            "malformed_candidate", "A complete candidate must be a membership mapping or list/tuple of records."
        ),))

    occurrences = {}
    decoded = []
    for index, (entity, memberships) in enumerate(records):
        if not _is_id(entity):
            if not any(d.code == "malformed_record" and d.record_indices == (index,) for d in diagnostics):
                diagnostics.append(ValidationDiagnostic(
                    "malformed_entity_id", "Assignment entity IDs must be non-empty strings.", record_indices=(index,)
                ))
            decoded.append(None)
            continue
        occurrences.setdefault(entity, []).append(index)
        if entity not in config.entity_ids:
            diagnostics.append(ValidationDiagnostic(
                "unknown_entity", "The candidate names an entity outside the eligible universe.",
                entity_ids=(entity,), record_indices=(index,),
            ))
        if isinstance(memberships, str):
            memberships = (memberships,)
        elif isinstance(memberships, (list, tuple, set, frozenset)):
            memberships = tuple(memberships)
        else:
            diagnostics.append(ValidationDiagnostic(
                "malformed_membership", "Membership must be a service string or singleton collection.",
                entity_ids=(entity,), record_indices=(index,),
            ))
            decoded.append(None)
            continue
        if len(memberships) != 1:
            diagnostics.append(ValidationDiagnostic(
                "empty_membership" if not memberships else "multiple_memberships",
                "Each pilot entity must have exactly one service membership.",
                entity_ids=(entity,), record_indices=(index,),
            ))
        valid_strings = tuple(sorted(value for value in memberships if _is_id(value)))
        if len(valid_strings) != len(memberships):
            diagnostics.append(ValidationDiagnostic(
                "malformed_service_id", "Service IDs must be non-empty strings.",
                entity_ids=(entity,), record_indices=(index,),
            ))
        if len(set(valid_strings)) != len(valid_strings):
            diagnostics.append(ValidationDiagnostic(
                "duplicate_membership", "Repeated service memberships are not permitted.",
                entity_ids=(entity,), service_ids=tuple(sorted(set(valid_strings))), record_indices=(index,),
            ))
        unknown = tuple(sorted(set(valid_strings) - set(config.service_ids)))
        if unknown:
            diagnostics.append(ValidationDiagnostic(
                "unknown_service", "The candidate names an unconfigured service.",
                entity_ids=(entity,), service_ids=unknown, record_indices=(index,),
            ))
        decoded.append(valid_strings[0] if len(memberships) == len(valid_strings) == 1 and not unknown else None)

    # Duplicate detection precedes the membership dictionary below. Invalid
    # records are never resolved by taking the first or last assignment.
    for entity in sorted(occurrences):
        indices = tuple(occurrences[entity])
        if len(indices) > 1:
            diagnostics.append(ValidationDiagnostic(
                "duplicate_assignment", "Every entity must appear in exactly one assignment record.",
                entity_ids=(entity,), record_indices=indices,
            ))
            services = tuple(sorted({decoded[index] for index in indices if decoded[index] is not None}))
            if len(services) > 1:
                diagnostics.append(ValidationDiagnostic(
                    "conflicting_assignment", "Repeated records assign the same entity to different services.",
                    entity_ids=(entity,), service_ids=services, record_indices=indices,
                ))
    missing = tuple(entity for entity in config.entity_ids if entity not in occurrences)
    if missing:
        diagnostics.append(ValidationDiagnostic(
            "missing_entity", "The candidate does not cover every eligible entity.", entity_ids=missing,
        ))
    assignment = {
        entity: decoded[indices[0]] for entity, indices in occurrences.items()
        if entity in config.entity_ids and len(indices) == 1 and decoded[indices[0]] is not None
    }
    empty = tuple(service for service in config.service_ids if service not in assignment.values())
    if empty:
        diagnostics.append(ValidationDiagnostic(
            "empty_service", "Every configured service must contain an eligible entity.", service_ids=empty,
        ))
    for component in config.components:
        services = tuple(sorted({assignment[entity] for entity in component.entity_ids if entity in assignment}))
        if len(services) > 1:
            diagnostics.append(ValidationDiagnostic(
                "must_co_locate", "A co-location component is split across services.",
                entity_ids=component.entity_ids, service_ids=services,
            ))
    for constraint in config.constraints:
        if type(constraint) is UserAssignmentRules:
            for violation in check_constraints(assignment, constraint):
                diagnostics.append(ValidationDiagnostic(violation['code'], "User assignment rule violated.",
                                                       entity_ids=tuple(violation['entity_ids'])))
        if type(constraint) is MustSeparate:
            a, b = constraint.entity_a, constraint.entity_b
            if a in assignment and b in assignment and assignment[a] == assignment[b]:
                diagnostics.append(ValidationDiagnostic(
                    "must_separate", "Separated entities share a service.",
                    entity_ids=(a, b), service_ids=(assignment[a],),
                ))
    if diagnostics:
        return CandidateValidation(_ordered_diagnostics(diagnostics))
    return CandidateValidation((), tuple(Assignment(entity, assignment[entity]) for entity in config.entity_ids))


@dataclass(frozen=True)
class PilotState:
    """Immutable membership snapshot; construction alone does not accept a baseline.

    ``from_candidate`` is the complete-validity factory. No controller, patch
    materialization, metrics, or acceptance transition is implemented here.
    """

    preparation_id: str
    assignments: Tuple[Assignment, ...]
    state_id: str = field(init=False)

    def __post_init__(self):
        if not _is_id(self.preparation_id):
            raise ValueError("preparation_id must be a non-empty string")
        if not isinstance(self.assignments, (list, tuple)) or not self.assignments:
            raise ValueError("assignments must be a non-empty list or tuple")
        if any(type(item) is not Assignment or not _is_id(item.entity_id) or not _is_id(item.service_id)
               for item in self.assignments):
            raise ValueError("state assignments must contain string Assignment records")
        if len({item.entity_id for item in self.assignments}) != len(self.assignments):
            raise ValueError("state assignments must not contain duplicate entity IDs")
        assignments = tuple(sorted(self.assignments, key=lambda item: item.entity_id))
        payload = {"preparation_id": self.preparation_id,
                   "assignments": [[item.entity_id, item.service_id] for item in assignments]}
        identity = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                            ensure_ascii=False).encode("utf-8")).hexdigest()
        object.__setattr__(self, "assignments", assignments)
        object.__setattr__(self, "state_id", identity)

    @classmethod
    def from_candidate(cls, preparation_id, candidate, config):
        validation = validate_pilot_candidate(candidate, config)
        if not validation.valid:
            raise ValueError("Cannot create a valid state from an invalid candidate: " +
                             ", ".join(d.code for d in validation.diagnostics))
        return cls(preparation_id, validation.canonical_assignments)


@dataclass(frozen=True)
class PilotResult:
    """Pilot outcome with an explicit absent baseline and durable revision facts.

    Revision zero is P0; None means no accepted baseline. Attempt counters are
    distinct from architectural identity and accepted revision numbering.
    There is deliberately no VSCORE or convergence claim.
    """

    preparation_id: str
    accepted_state: Optional[PilotState] = None
    reason: str = "not_started"
    diagnostics: Tuple[ValidationDiagnostic, ...] = ()
    stop_category: str = "not_started"
    baseline_state: Optional[PilotState] = None
    accepted_revision: Optional[int] = None
    attempts_started: int = 0
    attempts_completed: int = 0
    run_id: Optional[str] = None
    execution_mode: str = "unconfigured"
    trace_integrity: str = "not_started"
    output_dir: Optional[str] = None
    exports_complete: bool = False
    # One post-close reconstruction is shared by all derived exporters.
    reconstruction: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if not _is_id(self.preparation_id):
            raise ValueError("preparation_id must be a non-empty string")
        if self.accepted_state is not None and (
            not isinstance(self.accepted_state, PilotState) or
            self.accepted_state.preparation_id != self.preparation_id
        ):
            raise ValueError("accepted_state must belong to this preparation")
        if not isinstance(self.diagnostics, (list, tuple)) or any(
            not isinstance(item, ValidationDiagnostic) for item in self.diagnostics
        ):
            raise ValueError("diagnostics must contain ValidationDiagnostic records")
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))
        if self.baseline_state is not None and (
            not isinstance(self.baseline_state, PilotState) or
            self.baseline_state.preparation_id != self.preparation_id
        ):
            raise ValueError("baseline_state must belong to this preparation")
        if self.accepted_revision is not None and (
            type(self.accepted_revision) is not int or self.accepted_revision < 0
        ):
            raise ValueError("accepted_revision must be a nonnegative integer or None")
        if any(type(value) is not int or value < 0 for value in (
            self.attempts_started, self.attempts_completed
        )) or self.attempts_completed > self.attempts_started:
            raise ValueError("Attempt counters must be nonnegative and completed <= started")

    @property
    def has_baseline(self):
        return self.accepted_state is not None
