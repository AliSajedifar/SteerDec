"""Strict, client-free proposal parsing and detached pilot materialization.

Current baseline JSON has exactly ``preparation_id`` and ``assignments_by_entity``.
Historical arrays have an explicit read-only decoder. Patch JSON
has ``preparation_id``, ``parent_id``, ``operation`` and optional
``interpretation``. The sole operation discriminator is ``type``:
``{"type": "transfer", "component_id": ..., "to_service_id": ...}`` or
``{"type": "exchange", "component_a": ..., "component_b": ...}``.

Interpretation is untrusted task data. Missing claims and unresolved evidence
references are review flags, never architectural quality decisions. No parser
repair, model client, accepted pointer, quality gate, or inference lives here.
"""

from copy import deepcopy
from dataclasses import dataclass
import json
import math
from typing import Optional, Tuple, Union

from .pilot_contracts import (
    Assignment, PilotConfig, PilotState, ValidationDiagnostic,
    validate_pilot_candidate,
)


def _id(value):
    return type(value) is str and bool(value.strip())


def _diagnostic(code, message, **details):
    return ValidationDiagnostic(code, message, **details)


def diagnostic_dict(value):
    return {"code": value.code, "message": value.message,
            "entity_ids": list(value.entity_ids), "service_ids": list(value.service_ids),
            "record_indices": list(value.record_indices)}


def state_dict(value):
    """Detached JSON state representation using the T1 architectural identity."""
    if value is None:
        return None
    return {"preparation_id": value.preparation_id, "state_id": value.state_id,
            "assignments": [{"entity_id": item.entity_id, "service_id": item.service_id}
                            for item in value.assignments]}


@dataclass(frozen=True)
class Interpretation:
    responsibility_claim: Optional[str] = None
    evidence_ids: Optional[Tuple[str, ...]] = None
    proposed_benefit: Optional[str] = None
    counterargument: Optional[str] = None
    review_flags: Tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("responsibility_claim", "proposed_benefit", "counterargument"):
            if getattr(self, name) is not None and type(getattr(self, name)) is not str:
                raise TypeError(name + " must be a string when present")
        if self.evidence_ids is not None:
            if not isinstance(self.evidence_ids, (list, tuple)) or any(not _id(x) for x in self.evidence_ids):
                raise TypeError("evidence_ids must be a list/tuple of nonempty strings")
            object.__setattr__(self, "evidence_ids", tuple(self.evidence_ids))
        if not isinstance(self.review_flags, (list, tuple)) or any(not _id(x) for x in self.review_flags):
            raise TypeError("review_flags must be strings")
        object.__setattr__(self, "review_flags", tuple(self.review_flags))

    def to_dict(self):
        result = {}
        for name in ("responsibility_claim", "evidence_ids", "proposed_benefit", "counterargument"):
            value = getattr(self, name)
            if value is not None:
                result[name] = list(value) if name == "evidence_ids" else value
        return result


@dataclass(frozen=True)
class TransferOperation:
    component_id: str
    to_service_id: str

    def __post_init__(self):
        if not _id(self.component_id) or not _id(self.to_service_id):
            raise TypeError("Transfer IDs must be nonempty strings")

    def to_dict(self):
        return {"type": "transfer", "component_id": self.component_id,
                "to_service_id": self.to_service_id}


@dataclass(frozen=True)
class ExchangeOperation:
    component_a: str
    component_b: str

    def __post_init__(self):
        if not _id(self.component_a) or not _id(self.component_b):
            raise TypeError("Exchange IDs must be nonempty strings")

    def to_dict(self):
        return {"type": "exchange", "component_a": self.component_a,
                "component_b": self.component_b}


@dataclass(frozen=True)
class PilotPatch:
    preparation_id: str
    parent_id: str
    operation: Union[TransferOperation, ExchangeOperation]
    interpretation: Optional[Interpretation] = None
    review_flags: Tuple[str, ...] = ()

    def __post_init__(self):
        if not _id(self.preparation_id) or not _id(self.parent_id):
            raise TypeError("Preparation and parent IDs must be nonempty strings")
        if type(self.operation) not in (TransferOperation, ExchangeOperation):
            raise TypeError("Patch requires one registered operation")
        if self.interpretation is not None and type(self.interpretation) is not Interpretation:
            raise TypeError("interpretation must be an Interpretation record")
        if not isinstance(self.review_flags, (list, tuple)) or any(not _id(x) for x in self.review_flags):
            raise TypeError("review_flags must be strings")
        object.__setattr__(self, "review_flags", tuple(self.review_flags))

    def to_dict(self):
        result = {"preparation_id": self.preparation_id, "parent_id": self.parent_id,
                  "operation": self.operation.to_dict()}
        if self.interpretation is not None:
            result["interpretation"] = self.interpretation.to_dict()
        return result


@dataclass(frozen=True)
class BaselineParseResult:
    raw_response: str
    diagnostics: Tuple[ValidationDiagnostic, ...] = ()
    candidate: Optional[PilotState] = None
    response_contract_receipt: Optional[dict] = None

    def __post_init__(self):
        object.__setattr__(self, "raw_response", deepcopy(self.raw_response))
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))

    @property
    def valid(self):
        return not self.diagnostics and self.candidate is not None

    def to_dict(self):
        return {"valid": self.valid, "raw_response": deepcopy(self.raw_response),
                "diagnostics": [diagnostic_dict(d) for d in self.diagnostics],
                "candidate": state_dict(self.candidate),
                **({} if self.response_contract_receipt is None else
                   {"response_contract_receipt": deepcopy(self.response_contract_receipt)})}


@dataclass(frozen=True)
class PatchParseResult:
    raw_response: str
    diagnostics: Tuple[ValidationDiagnostic, ...] = ()
    patch: Optional[PilotPatch] = None

    def __post_init__(self):
        object.__setattr__(self, "raw_response", deepcopy(self.raw_response))
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))

    @property
    def valid(self):
        return not self.diagnostics and self.patch is not None

    def to_dict(self):
        return {"valid": self.valid, "raw_response": deepcopy(self.raw_response),
                "diagnostics": [diagnostic_dict(d) for d in self.diagnostics],
                "patch": self.patch.to_dict() if self.patch else None,
                "review_flags": list(self.patch.review_flags) if self.patch else []}


@dataclass(frozen=True)
class MaterializationResult:
    diagnostics: Tuple[ValidationDiagnostic, ...] = ()
    candidate: Optional[PilotState] = None
    changed_entity_ids: Tuple[str, ...] = ()
    component_sizes: Tuple[Tuple[str, int], ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))
        object.__setattr__(self, "changed_entity_ids", tuple(self.changed_entity_ids))
        object.__setattr__(self, "component_sizes", tuple(tuple(x) for x in self.component_sizes))

    @property
    def valid(self):
        return not self.diagnostics and self.candidate is not None

    def to_dict(self):
        return {"valid": self.valid, "diagnostics": [diagnostic_dict(d) for d in self.diagnostics],
                "candidate": state_dict(self.candidate),
                "changed_entity_ids": list(self.changed_entity_ids),
                "changed_entity_count": len(self.changed_entity_ids),
                "component_sizes": [{"component_id": key, "size": size}
                                    for key, size in self.component_sizes]}


class _StrictJSONError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class _ObjectPairs(list):
    """Retain every pair until a path-aware traversal checks for ambiguity."""


def _materialize_json(value, path='$'):
    if type(value) is _ObjectPairs:
        result = {}
        for key, child in value:
            child_path = path + '[' + json.dumps(key, ensure_ascii=False) + ']'
            if key in result:
                raise _StrictJSONError('duplicate_json_key', 'Duplicate JSON object key at ' + child_path)
            result[key] = _materialize_json(child, child_path)
        return result
    if type(value) is list:
        return [_materialize_json(child, path + '[' + str(i) + ']') for i, child in enumerate(value)]
    return value


def _nonfinite(value):
    raise _StrictJSONError("nonfinite_json", "Nonfinite JSON numeric value: " + value)


def _float(value):
    number = float(value)
    if not math.isfinite(number):
        _nonfinite(value)
    return number


def _decode(raw_response):
    if type(raw_response) is not str:
        return None, (_diagnostic("wrong_response_type", "Response must be a string; bytes and containers are not decoded."),)
    try:
        value = _materialize_json(json.loads(raw_response, object_pairs_hook=_ObjectPairs,
                           parse_constant=_nonfinite, parse_float=_float))
    except _StrictJSONError as error:
        return None, (_diagnostic(error.code, str(error)),)
    except (ValueError, RecursionError) as error:
        return None, (_diagnostic("malformed_json", str(error)),)
    if type(value) is not dict:
        return None, (_diagnostic("wrong_root_type", "Response must be one complete JSON object."),)
    return value, ()


def _fields(value, required, optional=(), label="response"):
    diagnostics = []
    missing = set(required) - set(value)
    unknown = set(value) - set(required) - set(optional)
    if missing:
        diagnostics.append(_diagnostic("missing_control_field", label + " missing fields: " + ", ".join(sorted(missing))))
    if unknown:
        diagnostics.append(_diagnostic("unknown_control_field", label + " unknown fields: " + ", ".join(sorted(unknown))))
    return diagnostics


def _context(config, expected_preparation_id):
    if type(config) is not PilotConfig:
        raise TypeError("config must be a validated PilotConfig")
    if not _id(expected_preparation_id):
        raise TypeError("expected_preparation_id must be a nonempty string")


def _preparation(value, expected_preparation_id):
    if "preparation_id" not in value:
        return []
    if not _id(value["preparation_id"]):
        return [_diagnostic("wrong_field_type", "preparation_id must be a nonempty string.")]
    if value["preparation_id"] != expected_preparation_id:
        return [_diagnostic("preparation_mismatch", "Response does not belong to the frozen preparation.")]
    return []


def parse_baseline(raw_response, config, expected_preparation_id):
    """Current native entity-map contract only; no shape guessing or completion."""
    from .pilot_response_contract import (response_receipt, model_json_receipt,
        normalize_entity_map, ResponseContractError)
    _context(config, expected_preparation_id)
    receipt = response_receipt(config)
    value, diagnostics = _decode(raw_response)
    receipt.update(model_json_receipt(diagnostics))
    if diagnostics:
        code = diagnostics[0].code
        receipt['baseline_response_contract_status'] = ('failed_duplicate_json_key' if code == 'duplicate_json_key'
            else 'failed_nonfinite_json' if code == 'nonfinite_json' else 'failed_wire_shape')
        return BaselineParseResult(raw_response, diagnostics, response_contract_receipt=receipt)
    try:
        records = normalize_entity_map(value, config, expected_preparation_id, receipt)
    except ResponseContractError as exc:
        receipt.update(baseline_response_contract_status=exc.reason, wire_diagnostics=exc.details)
        return BaselineParseResult(raw_response, (_diagnostic(exc.reason, json.dumps(exc.details, ensure_ascii=False, sort_keys=True)),),
            response_contract_receipt=receipt)
    validation = validate_pilot_candidate(records, config)
    receipt['baseline_validity_status'] = 'valid' if validation.valid else 'invalid_baseline'
    candidate = PilotState(expected_preparation_id, validation.canonical_assignments) if validation.valid else None
    return BaselineParseResult(raw_response, validation.diagnostics, candidate, receipt)


def parse_historical_baseline(raw_response, config, expected_preparation_id):
    """Read a recorded V1-V4 array P0; never used for new generation.

    Only a completely valid candidate is returned. This neither assesses
    baseline evidence nor accepts the state. Optional baseline justification
    indexes are deliberately not introduced in this version of the schema.
    """
    _context(config, expected_preparation_id)
    value, diagnostics = _decode(raw_response)
    if diagnostics:
        return BaselineParseResult(raw_response, diagnostics)
    errors = _fields(value, ("preparation_id", "assignments"))
    errors.extend(_preparation(value, expected_preparation_id))
    if "assignments" in value:
        if type(value["assignments"]) is not list:
            errors.append(_diagnostic("wrong_field_type", "assignments must be an array of exact assignment records."))
        else:
            for index, record in enumerate(value["assignments"]):
                if type(record) is not dict or set(record) != {"entity_id", "service_id"}:
                    errors.append(_diagnostic("malformed_record", "Assignment requires exactly entity_id and service_id.", record_indices=(index,)))
                elif not _id(record["entity_id"]) or not _id(record["service_id"]):
                    errors.append(_diagnostic("wrong_field_type", "Assignment IDs must be nonempty strings, not membership arrays.", record_indices=(index,)))
            # Delegate coverage, duplicate/conflicting records, catalog and all
            # hard constraints to T1 before constructing a membership mapping.
            validation = validate_pilot_candidate(value["assignments"], config)
            errors.extend(validation.diagnostics)
    if errors:
        return BaselineParseResult(raw_response, tuple(errors))
    return BaselineParseResult(raw_response, (), PilotState(expected_preparation_id, validation.canonical_assignments))


def _interpretation(value, known_evidence_ids):
    if type(value) is not dict:
        return None, [_diagnostic("wrong_field_type", "interpretation must be an object when present.")]
    names = {"responsibility_claim", "evidence_ids", "proposed_benefit", "counterargument"}
    errors = _fields(value, (), names, "interpretation")
    for name in sorted(names - {"evidence_ids"}):
        if name in value and type(value[name]) is not str:
            errors.append(_diagnostic("wrong_field_type", "interpretation." + name + " must be a string."))
    if "evidence_ids" in value and (type(value["evidence_ids"]) is not list or any(not _id(x) for x in value["evidence_ids"])):
        errors.append(_diagnostic("wrong_field_type", "interpretation.evidence_ids must be an array of nonempty strings."))
    if errors:
        return None, errors
    flags = ["missing_" + name for name in sorted(names) if not value.get(name)]
    # A matching evidence ID checks existence only. It never certifies support
    # for the supplied claim, and no text is invented for absent fields.
    if value.get("evidence_ids"):
        if known_evidence_ids is None:
            flags.append("evidence_references_unchecked")
        elif any(item not in known_evidence_ids for item in value["evidence_ids"]):
            flags.append("unknown_evidence_reference")
    flags.append("architectural_support_unassessed")
    return Interpretation(**value, review_flags=tuple(flags)), []


def parse_patch(raw_response, config, expected_preparation_id, parent, *, known_evidence_ids=None):
    """Parse one strict parent-bound patch without constructing a model client."""
    _context(config, expected_preparation_id)
    if type(parent) is not PilotState:
        raise TypeError("parent must be a PilotState")
    if known_evidence_ids is not None:
        if not isinstance(known_evidence_ids, (list, tuple, set, frozenset)) or any(not _id(x) for x in known_evidence_ids):
            raise TypeError("known_evidence_ids must be a collection of string IDs")
        known_evidence_ids = frozenset(known_evidence_ids)
    value, diagnostics = _decode(raw_response)
    if diagnostics:
        return PatchParseResult(raw_response, diagnostics)
    errors = _fields(value, ("preparation_id", "parent_id", "operation"), ("interpretation",))
    errors.extend(_preparation(value, expected_preparation_id))
    if parent.preparation_id != expected_preparation_id:
        errors.append(_diagnostic("parent_preparation_mismatch", "Parent does not belong to the frozen preparation."))
    if "parent_id" in value:
        if not _id(value["parent_id"]):
            errors.append(_diagnostic("wrong_field_type", "parent_id must be a nonempty string."))
        elif value["parent_id"] != parent.state_id:
            errors.append(_diagnostic("stale_parent", "Patch parent_id is not the current accepted state identity."))
    operation = None
    if "operation" in value:
        op = value["operation"]
        if type(op) is not dict:
            errors.append(_diagnostic("wrong_field_type", "operation must be exactly one object."))
        elif "type" not in op:
            errors.append(_diagnostic("missing_control_field", "operation is missing type."))
        elif type(op["type"]) is not str:
            errors.append(_diagnostic("wrong_field_type", "operation.type must be a string."))
        elif op["type"] not in ("transfer", "exchange"):
            errors.append(_diagnostic("unsupported_operation", "Only transfer and exchange are supported."))
        else:
            fields = (("component_id", "to_service_id") if op["type"] == "transfer"
                      else ("component_a", "component_b"))
            op_errors = _fields(op, ("type",) + fields, label="operation")
            for name in fields:
                if name in op and not _id(op[name]):
                    op_errors.append(_diagnostic("wrong_field_type", "operation." + name + " must be a nonempty string."))
            if not op_errors:
                operation = (TransferOperation(op["component_id"], op["to_service_id"]) if op["type"] == "transfer"
                             else ExchangeOperation(op["component_a"], op["component_b"]))
                components = {item.component_id for item in config.components}
                referenced = ((operation.component_id,) if type(operation) is TransferOperation
                              else (operation.component_a, operation.component_b))
                if any(component not in components for component in referenced):
                    op_errors.append(_diagnostic("unknown_component", "Operation must name registered co-location component IDs."))
                if type(operation) is TransferOperation and operation.to_service_id not in config.service_ids:
                    op_errors.append(_diagnostic("unknown_service", "Transfer destination is not a configured service.", service_ids=(operation.to_service_id,)))
            errors.extend(op_errors)
    interpretation = None
    flags = ("missing_interpretation", "architectural_support_unassessed")
    if "interpretation" in value:
        interpretation, interpretation_errors = _interpretation(value["interpretation"], known_evidence_ids)
        errors.extend(interpretation_errors)
        if interpretation is not None:
            flags = interpretation.review_flags
    if errors:
        return PatchParseResult(raw_response, tuple(errors))
    return PatchParseResult(raw_response, (), PilotPatch(expected_preparation_id, parent.state_id, operation, interpretation, flags))


def materialize_patch(patch, parent, config, expected_preparation_id=None):
    """Apply one operation to a detached complete candidate, never accept it.

    Final hard-constraint failures retain the complete candidate for audit.
    Therefore callers must inspect ``valid``, not just candidate presence.
    Invalid parent/identity/operation preconditions produce no candidate.
    """
    if type(parent) is not PilotState or type(patch) is not PilotPatch:
        raise TypeError("materialize_patch requires PilotPatch and PilotState records")
    expected_preparation_id = parent.preparation_id if expected_preparation_id is None else expected_preparation_id
    _context(config, expected_preparation_id)
    errors = []
    if patch.preparation_id != expected_preparation_id:
        errors.append(_diagnostic("preparation_mismatch", "Patch does not belong to the frozen preparation."))
    if parent.preparation_id != expected_preparation_id:
        errors.append(_diagnostic("parent_preparation_mismatch", "Parent does not belong to the frozen preparation."))
    if patch.parent_id != parent.state_id:
        errors.append(_diagnostic("stale_parent", "Patch is not based on the current accepted state."))
    parent_validation = validate_pilot_candidate(parent.assignments, config)
    if not parent_validation.valid:
        errors.append(_diagnostic("invalid_parent", "Parent must satisfy the complete pilot validator."))
        errors.extend(parent_validation.diagnostics)
    if errors:
        return MaterializationResult(tuple(errors))
    membership = {item.entity_id: item.service_id for item in parent.assignments}
    components = {item.component_id: item.entity_ids for item in config.components}
    operation = patch.operation
    references = ((operation.component_id,) if type(operation) is TransferOperation
                  else (operation.component_a, operation.component_b))
    if any(component not in components for component in references):
        return MaterializationResult((_diagnostic("unknown_component", "Operation names an unregistered component."),))
    sizes = tuple((component, len(components[component])) for component in references)
    if type(operation) is TransferOperation:
        if operation.to_service_id not in config.service_ids:
            return MaterializationResult((_diagnostic("unknown_service", "Transfer destination is not configured.", service_ids=(operation.to_service_id,)),), component_sizes=sizes)
        source = membership[components[operation.component_id][0]]
        if source == operation.to_service_id:
            return MaterializationResult((_diagnostic("no_op", "Same-service transfer changes no membership."),), component_sizes=sizes)
        for entity in components[operation.component_id]:
            membership[entity] = operation.to_service_id
    else:
        if operation.component_a == operation.component_b:
            return MaterializationResult((_diagnostic("same_component_exchange", "An exchange requires two distinct components."),), component_sizes=sizes)
        first = membership[components[operation.component_a][0]]
        second = membership[components[operation.component_b][0]]
        if first == second:
            return MaterializationResult((_diagnostic("no_op", "Same-service exchange changes no membership."),), component_sizes=sizes)
        # Apply both movements before validating, so a legal exchange is not
        # rejected because either hypothetical intermediate service is empty.
        for entity in components[operation.component_a]:
            membership[entity] = second
        for entity in components[operation.component_b]:
            membership[entity] = first
    candidate = PilotState(expected_preparation_id, tuple(Assignment(entity, membership[entity]) for entity in config.entity_ids))
    changed = tuple(item.entity_id for item in parent.assignments if membership[item.entity_id] != item.service_id)
    validation = validate_pilot_candidate(candidate.assignments, config)
    if candidate.state_id == parent.state_id:
        return MaterializationResult((_diagnostic("no_op", "Candidate has the same architectural identity as its parent."),), component_sizes=sizes)
    return MaterializationResult(validation.diagnostics, candidate, changed, sizes)
