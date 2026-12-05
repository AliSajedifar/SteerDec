"""Durable controller with isolated mock seams and explicit real pilot evaluation.

Ordinary budgets include P0; validated baseline imports spend no child slot.
Only controller_test/scripted retains mock gates. Model and comparator modes
use the same T5/T6 evaluator, with rendered requests durable before transport.
All callbacks receive detached values. An outcome is written, flushed and
fsynced before the accepted pointer moves. Optional progress failures stop the
run after any already-confirmed acceptance; they cannot rewrite its decision.
"""

from copy import deepcopy
from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
from typing import Any
import uuid

from .pilot_contracts import Assignment, PilotConfig, PilotResult, PilotState, ValidationDiagnostic, validate_pilot_candidate
from .pilot_proposals import diagnostic_dict, materialize_patch, parse_baseline, parse_patch, state_dict


SCRIPTED_MODE = "controller_test/scripted"
REAL_MODE = "pilot_test/scripted_real_metrics_search"
from .pilot_runtime import MOCK_MODEL_MODE, LIVE_MODEL_MODE, COMPARATOR_MODE
MODEL_MODES = (MOCK_MODEL_MODE, LIVE_MODEL_MODE)
REAL_MODES = (REAL_MODE, *MODEL_MODES, COMPARATOR_MODE)
STOP_CATEGORIES = {"budget_exhausted", "invalid_baseline", "infrastructure_failure", "input_integrity_failure", "treatment_integrity_failure", "evidence_failure", "neighborhood_exhausted"}


def _json_copy(value):
    """JSON input contract: reject coercive keys/nonfinite values; detach data."""
    def check(item):
        if type(item) is dict:
            if any(type(key) is not str for key in item):
                raise TypeError("JSON object keys must be strings")
            for child in item.values():
                check(child)
        elif type(item) in (list, tuple):
            for child in item:
                check(child)
        elif item is not None and type(item) not in (str, bool, int, float):
            raise TypeError("Callback data must contain only JSON values")
    check(value)
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


def _credential_free(value):
    # No credentials are constructed or needed by this route. Reject explicit
    # authentication fields in callback-provided request/context data instead
    # of silently changing the input sent to the scripted source.
    forbidden = {"apikey", "authorization", "accesstoken", "refreshtoken", "password", "cookie", "clientsecret"}
    if type(value) is dict:
        for key, child in value.items():
            if key.lower().replace("_", "").replace("-", "") in forbidden:
                raise ValueError("Credential fields are not allowed in scripted request/context data")
            _credential_free(child)
    elif type(value) is list:
        for child in value:
            _credential_free(child)


def _clone_state(state):
    if state is None:
        return None
    return PilotState(state.preparation_id, tuple(Assignment(item.entity_id, item.service_id) for item in state.assignments))


@dataclass(frozen=True)
class SourceResponse:
    raw_response: Any
    usage: Any = None

    def __post_init__(self):
        object.__setattr__(self, "raw_response", deepcopy(self.raw_response))
        if self.usage is not None and type(self.usage) is not dict:
            raise TypeError("usage must be a JSON object or None (unknown)")
        object.__setattr__(self, "usage", _json_copy(self.usage))


@dataclass(frozen=True)
class EvidenceAssessment:
    available: bool
    reason: str
    details: dict = field(default_factory=dict)

    def __post_init__(self):
        if type(self.available) is not bool or type(self.reason) is not str or not self.reason.strip():
            raise TypeError("Evidence assessment requires explicit availability and reason")
        if type(self.details) is not dict:
            raise TypeError("Assessment details must be a JSON object")
        object.__setattr__(self, "details", _json_copy(self.details))

    def to_dict(self):
        return {"mode": SCRIPTED_MODE, "available": self.available, "reason": self.reason, "details": _json_copy(self.details)}


@dataclass(frozen=True)
class GateAssessment:
    accepted: bool
    reason: str
    available: bool = True
    details: dict = field(default_factory=dict)

    def __post_init__(self):
        if type(self.accepted) is not bool or type(self.available) is not bool or type(self.reason) is not str or not self.reason.strip():
            raise TypeError("Gate assessment requires explicit booleans and reason")
        if type(self.details) is not dict:
            raise TypeError("Assessment details must be a JSON object")
        object.__setattr__(self, "details", _json_copy(self.details))

    def to_dict(self):
        return {"mode": SCRIPTED_MODE, "accepted": self.accepted, "available": self.available,
                "reason": self.reason, "details": _json_copy(self.details)}


@dataclass(frozen=True)
class AttemptContext:
    public_input: dict = field(default_factory=dict)
    private_context: dict = field(default_factory=dict)
    stop_category: str | None = None
    reason: str = "context_ready"

    def __post_init__(self):
        if type(self.public_input) is not dict or type(self.private_context) is not dict:
            raise TypeError("Attempt context fields must be JSON objects")
        if self.stop_category not in {None, "neighborhood_exhausted", "evidence_failure", "infrastructure_failure"}:
            raise ValueError("Unsupported context stop signal")
        if type(self.reason) is not str or not self.reason.strip():
            raise TypeError("Context reason must be a nonempty string")
        object.__setattr__(self, "public_input", _json_copy(self.public_input))
        object.__setattr__(self, "private_context", _json_copy(self.private_context))
        _credential_free(self.public_input)
        _credential_free(self.private_context)

    def to_dict(self):
        return {"public_input": _json_copy(self.public_input), "private_context": _json_copy(self.private_context),
                "stop_category": self.stop_category, "reason": self.reason}


class _PersistenceStop(Exception):
    pass


class _UnusableCompletion(Exception):
    pass


def _export(result, *, real_evaluation=False, diagnostic_config=None, diagnostic_view=None, diagnostic_condition=None):
    """Final derived exports only; no empty-success assignment without a P0.

    Export failure is reported separately from the already recorded controller
    terminal event. It cannot roll back or invent a durable accepted state.
    """
    root = Path(result.output_dir)
    summary = {
        "schema_version": 1, "run_id": result.run_id, "preparation_id": result.preparation_id,
        "execution_mode": result.execution_mode, "stop_category": result.stop_category, "reason": result.reason,
        "accepted_state_id": None if result.accepted_state is None else result.accepted_state.state_id,
        "baseline_state_id": None if result.baseline_state is None else result.baseline_state.state_id,
        "accepted_revision": result.accepted_revision, "attempts_started": result.attempts_started,
        "attempts_completed": result.attempts_completed, "trace_integrity": result.trace_integrity,
        "assignment_available": result.has_baseline, "architectural_progress_assessed": False,
        "proxy_metrics_assessed": real_evaluation and result.has_baseline,
        "assignment_schema": 'entity_id -> [service_id]', "membership_policy": 'disjoint fixed-K nonempty services',
        "proposal_origin": result.execution_mode, "evaluator_origin": 'real T5/T6' if real_evaluation else 'scripted',
        "diagnostics": [diagnostic_dict(d) for d in result.diagnostics],
        "confirmed_state_authority": "journal_reconstruction",
        "reconstruction_integrity": result.reconstruction.integrity,
    }
    values = []
    if result.execution_mode in MODEL_MODES:
        from .pilot_paired import read_events
        from .pilot_integrity import integrity_summary
        summary['input_integrity'] = integrity_summary(read_events(root))
        from .pilot_treatment import treatment_summary
        summary['treatment_exposure'] = treatment_summary(read_events(root))
    # Derived after the terminal record. Nothing below can feed a next state.
    try:
        from .pilot_replication import safe_run_diagnostics
        from .pilot_paired import read_events
        events = read_events(root)
        data = None if diagnostic_view is None else diagnostic_view.data
        condition = diagnostic_condition
        if not any(e.get('event_type') == 'baseline_import' for e in events):
            condition = 'shared_p0'
        summary['replication_diagnostics'] = safe_run_diagnostics(events, diagnostic_config,
            result.preparation_id, data=data, condition=condition,
            reconstruction=result.reconstruction)
    except Exception as exc:
        summary['replication_diagnostics'] = {'policy': 'display_only', 'version': 'mo2om-display-diagnostics-v1',
            'status': 'failed_diagnostic_exception', 'reason': type(exc).__name__, 'rows': []}
    if result.accepted_state is not None:
        values.append(("assignment.json", {a.entity_id: [a.service_id] for a in result.accepted_state.assignments}))
    values.append(("summary.json", summary))
    for name, value in values:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode("utf-8") + b"\n"
        with (root / name).open("xb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())


def run_pilot(preparation_id, config, *, output_dir, attempt_budget, source=None,
              baseline_evidence=None, prepare_context=None, evaluate=None,
              execution_mode="production", on_progress=None, journal_factory=None,
              known_evidence_ids=None, metric_context=None, scan_options=None,
              source_driver=None, baseline_reference=None, diagnostic_view=None, diagnostic_condition=None):
    """Run the controller against a fixed preparation/configuration.

    Callbacks: source(request)->str/SourceResponse; baseline_evidence(candidate)
    ->EvidenceAssessment; prepare_context(parent,p0)->AttemptContext;
    evaluate(parent,candidate,p0,context)->GateAssessment. Progress receives a
    detached completed outcome. Callback exceptions stop as infrastructure
    failures. REAL_MODE supplies these seams from an explicitly bound T5 metric
    context and T6 scan. Mock overrides in that mode are refused. Production
    mode named 'production' remains the original fail-closed legacy entry.
    Explicit native model modes require PilotModelSource and real evaluation.
    Comparator mode consumes only the scan's Ft comparator, in its own run.

    Ordinary attempt_budget includes P0. A baseline_reference imports revision
    zero without a source response or child slot. Started counts logical source
    attempts; completed counts returned envelopes, including failed completions.
    Physical requests and retries are separately journaled by the native driver.
    """
    from .pilot_journal import PilotJournal, JournalReconstruction, reconstruct_journal

    if type(preparation_id) is not str or not preparation_id.strip() or type(config) is not PilotConfig:
        raise TypeError("A fixed preparation identity and validated PilotConfig are required")
    if type(attempt_budget) is not int or attempt_budget < 0:
        raise ValueError("attempt_budget must be a nonnegative integer including the baseline")
    if execution_mode not in {"production", SCRIPTED_MODE, *REAL_MODES}:
        raise ValueError("Unknown execution mode")
    config = PilotConfig.from_dict(config.to_dict())
    known_evidence_ids = None if known_evidence_ids is None else frozenset(known_evidence_ids)
    run_id = uuid.uuid4().hex
    accepted = baseline = None
    revision = None
    started = completed = 0
    diagnostics = []
    integrity = "intact"
    writer = None
    real_evaluation = None
    last_context = None
    category, reason = "budget_exhausted", "attempt_budget_exhausted"

    def append(event_type, **payload):
        nonlocal integrity
        try:
            writer.append(event_type, **payload)
        except Exception as exc:
            integrity = "uncertain"
            diagnostics.append(ValidationDiagnostic("journal_write_failure", f"{type(exc).__name__}: {exc}; failure diagnostic is returned, not claimed persisted"))
            raise _PersistenceStop from exc

    def finish(stop_category, stop_reason, write_terminal=True):
        nonlocal integrity
        if writer is not None and write_terminal and integrity != "uncertain":
            try:
                append("terminal", stop_category=stop_category, reason=stop_reason,
                       retained_state_id=None if accepted is None else accepted.state_id,
                       accepted_revision=revision, attempts_started=started, attempts_completed=completed,
                       trace_integrity=integrity, evaluation_context=last_context)
            except _PersistenceStop:
                stop_category, stop_reason = "infrastructure_failure", "persistence_failure"
        if writer is not None:
            try:
                writer.close()
            except Exception as exc:
                integrity = "uncertain"
                stop_category, stop_reason = "infrastructure_failure", "journal_close_failure"
                diagnostics.append(ValidationDiagnostic("journal_close_failure", f"{type(exc).__name__}: {exc}; not claimed persisted"))
        rebuilt = (reconstruct_journal(output_dir, expected_preparation_id=preparation_id, expected_config=config)
            if writer is not None else JournalReconstruction())
        if rebuilt.integrity != "complete":
            integrity = "uncertain"
        result = PilotResult(preparation_id, rebuilt.accepted_state, stop_reason, tuple(diagnostics),
                             stop_category=stop_category, baseline_state=rebuilt.baseline_state,
                             accepted_revision=rebuilt.accepted_revision, attempts_started=started, attempts_completed=completed,
                             run_id=run_id, execution_mode=execution_mode, trace_integrity=integrity,
                             output_dir=str(Path(output_dir).absolute()), reconstruction=rebuilt)
        if writer is not None:
            try:
                _export(result, real_evaluation=real_evaluation is not None, diagnostic_config=config,
                    diagnostic_view=source_driver.view if source_driver is not None else diagnostic_view,
                    diagnostic_condition=source_driver.condition if source_driver is not None else diagnostic_condition)
                result = replace(result, exports_complete=True)
            except Exception as exc:
                result = replace(result, stop_category="infrastructure_failure",
                                 reason=result.reason if result.trace_integrity == "uncertain" else "export_failure",
                                 diagnostics=result.diagnostics + (ValidationDiagnostic(
                                     "export_failure", f"{type(exc).__name__}: {exc}; journal terminal precedes this derived-export failure"),))
        return result

    try:
        factory = PilotJournal.create if journal_factory is None else journal_factory
        import_options = {} if baseline_reference is None else {'budget_includes_baseline': False}
        writer = factory(output_dir, run_id=run_id, preparation_id=preparation_id, config=config,
                         execution_mode=execution_mode, attempt_budget=attempt_budget, **import_options)
    except Exception as exc:
        integrity = "uncertain"
        diagnostics.append(ValidationDiagnostic("journal_create_failure", f"{type(exc).__name__}: {exc}; no diagnostic persistence claimed"))
        return finish("infrastructure_failure", "journal_create_failure", False)
    if execution_mode == "production":
        if attempt_budget == 0:
            return finish('budget_exhausted', 'zero_attempt_budget')
        return finish("evidence_failure", "production_evaluation_unavailable")
    if attempt_budget == 0 and baseline_reference is None:
        return finish('budget_exhausted', 'zero_attempt_budget')
    if execution_mode in REAL_MODES:
        from .pilot_evaluation import PilotEvaluation
        from .pilot_metrics import MetricContext
        if type(metric_context) is not MetricContext:
            return finish("evidence_failure", "missing_metric_context")
        if metric_context.preparation_id != preparation_id or metric_context.config.to_dict() != config.to_dict():
            return finish("evidence_failure", "metric_context_mismatch")
        if any(value is not None for value in (baseline_evidence, prepare_context, evaluate)):
            return finish("evidence_failure", "conflicting_evaluation_dependencies")
        try:
            real_evaluation = PilotEvaluation(metric_context, scan_options=scan_options)
        except (TypeError, ValueError) as exc:
            diagnostics.append(ValidationDiagnostic("invalid_evaluation_configuration", str(exc)))
            return finish("evidence_failure", "invalid_evaluation_configuration")
        baseline_evidence, prepare_context = real_evaluation.baseline, real_evaluation.prepare
        evaluate = real_evaluation.evaluate
    elif metric_context is not None or scan_options is not None:
        return finish("evidence_failure", "real_evaluation_requires_explicit_mode")
    if execution_mode in MODEL_MODES:
        from .pilot_sources import PilotModelSource
        expected_origin = 'mock_transport' if execution_mode == MOCK_MODEL_MODE else 'live_ollama'
        if (type(source_driver) is not PilotModelSource or source is not None or
                source_driver.client.origin != expected_origin or source_driver.context.context_id != metric_context.context_id):
            return finish('evidence_failure', 'invalid_model_source_binding')
        known_evidence_ids = source_driver.known_evidence_ids
        if attempt_budget > (1 if baseline_reference is None else 2):
            return finish('evidence_failure', 'model_slot_budget_exceeded')
        if source_driver.condition == 'C4':
            if baseline_reference is None:
                return finish('evidence_failure', 'c4_requires_imported_baseline')
            try:
                from .pilot_reference import save_reference
                save_reference(source_driver.reference, Path(output_dir)/'reference')
            except Exception as exc:
                diagnostics.append(ValidationDiagnostic('reference_audit_failure', str(exc)))
                return finish('infrastructure_failure', 'reference_audit_failure')
    elif source_driver is not None:
        return finish('evidence_failure', 'model_source_requires_explicit_mode')
    elif execution_mode == COMPARATOR_MODE:
        if source is not None or baseline_reference is None or attempt_budget > 2:
            return finish('evidence_failure', 'invalid_comparator_configuration')
    elif not callable(source):
        return finish("infrastructure_failure", "missing_source")
    if not all(callable(value) for value in (baseline_evidence, prepare_context, evaluate)):
        return finish("evidence_failure", "missing_evaluation_dependency")
    if on_progress is not None and not callable(on_progress):
        return finish("infrastructure_failure", "invalid_progress_callback")

    if baseline_reference is not None:
        from .pilot_journal import load_baseline_reference
        try:
            if execution_mode not in REAL_MODES:
                raise ValueError('Baseline imports require real evaluation')
            from .pilot_treatment import PROMPT_VERSION
            source_run = json.loads((Path(baseline_reference['run_dir'])/'run.json').read_text(encoding='utf-8'))
            from .pilot_response_contract import BASELINE_RESPONSE_VERSION
            if (source_run.get('baseline_response_contract_version') != BASELINE_RESPONSE_VERSION or
                    source_run.get('prompt_contract_version', PROMPT_VERSION) != PROMPT_VERSION):
                raise ValueError('Baseline prompt contract changed; historical P0 cannot start new scientific work')
            imported = load_baseline_reference(baseline_reference, preparation_id, config, metric_context.context_id)
            assessment = baseline_evidence(imported)
            if not assessment.available:
                raise ValueError('Imported baseline evidence unavailable')
            gate = assessment.to_dict(); gate['mode'] = execution_mode
            append('baseline_import', reference=_json_copy(baseline_reference), candidate=state_dict(imported),
                   gate=gate, accepted_revision=0, retained_state_id=imported.state_id)
            accepted = baseline = _clone_state(imported); revision = 0
        except _PersistenceStop:
            return finish('infrastructure_failure', 'persistence_failure', False)
        except Exception as exc:
            diagnostics.append(ValidationDiagnostic('baseline_import_failure', str(exc)))
            return finish('evidence_failure', 'baseline_import_failure')
    if attempt_budget == 0:
        return finish('budget_exhausted', 'zero_attempt_budget')

    for index in range(attempt_budget):
        parent = _clone_state(accepted)
        context = AttemptContext()
        if parent is not None:
            try:
                supplied = prepare_context(_clone_state(parent), _clone_state(baseline))
                if type(supplied) is not AttemptContext:
                    raise TypeError("prepare_context must return AttemptContext")
                context = AttemptContext(**supplied.to_dict())
                last_context = context.to_dict()
            except Exception as exc:
                diagnostics.append(ValidationDiagnostic("context_failure", f"{type(exc).__name__}: {exc}"))
                return finish("infrastructure_failure", "context_failure")
            if context.stop_category is not None:
                return finish(context.stop_category, context.reason)
        common = {"attempt_id": f"{run_id}:attempt:{index}", "attempt_index": index,
                  "kind": "baseline" if parent is None else "patch",
                  "parent_id": None if parent is None else parent.state_id, "parent_revision": revision}
        request = {"run_id": run_id, "preparation_id": preparation_id, "execution_mode": execution_mode,
                   **common, "config": config.to_dict(), "parent": state_dict(parent),
                   "public_input": _json_copy(context.public_input)}
        rendered = None
        if source_driver is not None:
            try:
                rendered = source_driver.render(request, context)
                if rendered.preview['blocked']:
                    last_context = {**context.to_dict(), 'request_budget': rendered.to_dict()}
                    return finish('evidence_failure', 'request_budget_blocked')
            except Exception as exc:
                from .pilot_treatment import ArchitectViewError, TreatmentIntegrityError
                if isinstance(exc, ArchitectViewError):
                    last_context = {**context.to_dict(), 'architect_view_failure': {**exc.details, 'phase': common['kind']},
                        'full_evidence_audit': source_driver.view.data}
                    diagnostics.append(ValidationDiagnostic(exc.reason, str(exc)))
                    return finish('treatment_integrity_failure' if isinstance(exc, TreatmentIntegrityError) else 'evidence_failure', exc.reason)
                diagnostics.append(ValidationDiagnostic('request_render_failure', str(exc)))
                return finish('evidence_failure', 'request_render_failure')
        try:
            append("attempt_start", **common, request_input=_json_copy(request), context=context.to_dict(),
                   **({} if rendered is None else {'rendered_request': rendered.to_dict(),
                       'model_identity': _json_copy(source_driver.identity_binding)}))
        except _PersistenceStop:
            return finish("infrastructure_failure", "persistence_failure", False)
        started += 1
        candidate = None
        parsed = materialized = None
        response_contract_receipt = None
        service_coverage_receipt = None
        parse_diagnostics, materialization_diagnostics, review_flags = [], [], []
        interpretation = gate = operation = None
        usage = None
        completion = None
        citations = {}
        failure_diagnostics = []
        decision, outcome_reason = "failed", "source_failure"
        stop_after = None
        try:
            if source_driver is not None:
                completion = source_driver.complete(rendered, common['attempt_id'],
                    lambda event_type, **data: append(event_type, **common, **data))
                returned = SourceResponse(completion.content, completion.usage)
            elif execution_mode == COMPARATOR_MODE:
                returned = json.dumps(context.private_context['scan']['comparator']['patch'])
            else:
                returned = source(_json_copy(request))
        except _PersistenceStop:
            return finish('infrastructure_failure', 'persistence_failure', False)
        except Exception as exc:
            failure = ValidationDiagnostic("source_failure", f"{type(exc).__name__}: {exc}")
            diagnostics.append(failure)
            failure_diagnostics.append(diagnostic_dict(failure))
            stop_after = ("infrastructure_failure", "source_failure")
        else:
            # A returned driver decision need not mean HTTP returned (e.g.
            # identity failed before transport, or every attempt timed out).
            completed += 1 if completion is None else int(completion.response_received)
            normalization_error = None
            raw_available = False
            raw = None
            try:
                raw = deepcopy(returned.raw_response if type(returned) is SourceResponse else returned)
                raw_available = completion is None or completion.response_received
                usage = _json_copy(returned.usage) if type(returned) is SourceResponse else None
            except Exception as exc:
                # A malformed injected envelope cannot escape the controller.
                # Preserve captured raw text even when optional usage is bad;
                # opaque Python objects that cannot be copied are explicitly
                # unavailable, never represented as an invented response.
                normalization_error = f"{type(exc).__name__}: {exc}"
                usage = None
            try:
                append("raw_response", **common, raw_response=raw, usage=usage,
                       raw_response_available=raw_available, normalization_error=normalization_error,
                       **({} if completion is None else {'completion': completion.details}))
            except _PersistenceStop:
                return finish("infrastructure_failure", "persistence_failure", False)
            try:
                if completion is not None and not completion.usable:
                    raise _UnusableCompletion
                if normalization_error is not None:
                    raise ValueError("Source response normalization failed: " + normalization_error)
                if parent is None:
                    from .pilot_response_contract import service_coverage_receipt as coverage_receipt
                    service_coverage_receipt = coverage_receipt(raw, config)
                    parsed = parse_baseline(raw, config, preparation_id)
                    response_contract_receipt = parsed.response_contract_receipt
                    candidate = parsed.candidate
                    parse_diagnostics = [diagnostic_dict(d) for d in parsed.diagnostics]
                    valid = parsed.valid
                else:
                    parsed = parse_patch(raw, config, preparation_id, parent, known_evidence_ids=known_evidence_ids)
                    from .pilot_response_contract import model_json_receipt
                    response_contract_receipt = {**model_json_receipt(parsed.diagnostics),
                        'baseline_response_contract_status': 'not_applicable'}
                    parse_diagnostics = [diagnostic_dict(d) for d in parsed.diagnostics]
                    valid = parsed.valid
                    if parsed.valid:
                        operation = parsed.patch.operation.to_dict()
                        interpretation = None if parsed.patch.interpretation is None else parsed.patch.interpretation.to_dict()
                        review_flags = list(parsed.patch.review_flags)
                        if rendered is not None:
                            from .pilot_prompts import citation_flags
                            citations = citation_flags(parsed.patch.interpretation, source_driver.view, rendered.supplied_evidence_ids,
                                                       reference=source_driver.reference)
                            review_flags.extend('citation_'+status+':'+eid for eid, status in citations.items() if status != 'known_and_supplied')
                        materialized = materialize_patch(parsed.patch, parent, config, preparation_id)
                        candidate = materialized.candidate
                        materialization_diagnostics = [diagnostic_dict(d) for d in materialized.diagnostics]
                        valid = materialized.valid
                # Always enforce production membership validity independently of
                # the injected assessment and even of the parsing helpers.
                if valid:
                    validity = validate_pilot_candidate(candidate.assignments, config)
                    valid = validity.valid and candidate.preparation_id == preparation_id
                    if not valid:
                        materialization_diagnostics.extend(diagnostic_dict(d) for d in validity.diagnostics)
                        if candidate.preparation_id != preparation_id:
                            materialization_diagnostics.append(diagnostic_dict(ValidationDiagnostic("preparation_mismatch", "Candidate preparation differs")))
                if not valid:
                    decision, outcome_reason = "rejected", "invalid_baseline" if parent is None else "invalid_proposal"
                    if parent is None:
                        stop_after = ("invalid_baseline", "invalid_baseline")
                else:
                    try:
                        if parent is None:
                            assessment = baseline_evidence(_clone_state(candidate))
                            if type(assessment) is not EvidenceAssessment:
                                raise TypeError("baseline_evidence must return EvidenceAssessment")
                            gate = EvidenceAssessment(assessment.available, assessment.reason, assessment.details).to_dict()
                            gate["mode"] = execution_mode
                            if assessment.available:
                                decision, outcome_reason = "accepted", "baseline_evidence_available"
                            else:
                                outcome_reason = "baseline_evidence_unavailable"
                                stop_after = ("evidence_failure", outcome_reason)
                        else:
                            args = (_clone_state(parent), _clone_state(candidate), _clone_state(baseline),
                                    AttemptContext(**context.to_dict()))
                            assessment = evaluate(*args, parsed.patch) if real_evaluation is not None else evaluate(*args)
                            if type(assessment) is not GateAssessment:
                                raise TypeError("evaluate must return GateAssessment")
                            gate = GateAssessment(assessment.accepted, assessment.reason, assessment.available, assessment.details).to_dict()
                            gate["mode"] = execution_mode
                            if not assessment.available:
                                outcome_reason = "gate_evidence_unavailable"
                                stop_after = ("evidence_failure", outcome_reason)
                            else:
                                decision = "accepted" if assessment.accepted else "rejected"
                                outcome_reason = assessment.reason
                    except Exception as exc:
                        decision, outcome_reason = "failed", "baseline_evidence_failure" if parent is None else "gate_failure"
                        gate = {"mode": execution_mode, "available": False, "reason": outcome_reason,
                                "error_type": type(exc).__name__, "error": str(exc)}
                        diagnostics.append(ValidationDiagnostic(outcome_reason, f"{type(exc).__name__}: {exc}"))
                        stop_after = ("infrastructure_failure", outcome_reason)
            except _UnusableCompletion:
                decision, outcome_reason = 'rejected', completion.status
                if completion.status == 'input_integrity_failure':
                    decision = 'failed'
                    outcome_reason = completion.details['input_integrity_reason']
                    stop_after = ('input_integrity_failure', outcome_reason)
                elif completion.terminal_failure:
                    stop_after = ('infrastructure_failure', completion.status)
                elif parent is None:
                    stop_after = ('invalid_baseline', completion.status)
            except Exception as exc:
                decision, outcome_reason = "failed", "proposal_processing_failure"
                parse_diagnostics.append(diagnostic_dict(ValidationDiagnostic(outcome_reason, f"{type(exc).__name__}: {exc}")))
                stop_after = ("infrastructure_failure", outcome_reason)
        next_state = candidate if decision == "accepted" else accepted
        next_revision = (0 if revision is None else revision + 1) if decision == "accepted" else revision
        event = {**common, "decision": decision, "reason": outcome_reason,
                 "previous_state_id": None if accepted is None else accepted.state_id,
                 "retained_state_id": None if next_state is None else next_state.state_id,
                 "accepted_revision": next_revision, "candidate": state_dict(candidate),
                 "parse_diagnostics": parse_diagnostics, "materialization_diagnostics": materialization_diagnostics,
                 "response_contract_receipt": response_contract_receipt,
                 "service_coverage_receipt": service_coverage_receipt,
                 "operation": operation, "interpretation": interpretation, "review_flags": review_flags,
                 "citation_statuses": citations, "completion_status": None if completion is None else completion.status,
                 "prompt_budget": None if completion is None else completion.details['prompt_budget'],
                 "gate": gate, "usage": usage,
                 "failure_diagnostics": failure_diagnostics,
                 "changed_entity_ids": [] if materialized is None else list(materialized.changed_entity_ids),
                 "component_sizes": [] if materialized is None else materialized.to_dict()["component_sizes"]}
        if source_driver is not None and source_driver.condition == 'C4':
            event.update(source_driver.reference_review(rendered, interpretation, parent, candidate))
        try:
            append("outcome", **event)
        except _PersistenceStop:
            return finish("infrastructure_failure", "persistence_failure", False)
        # This is the only acceptance transition; all durable writes above must
        # have returned successfully. Candidate/gate callbacks never hold it.
        if decision == "accepted":
            accepted, revision = _clone_state(candidate), next_revision
            if baseline is None:
                baseline = _clone_state(accepted)
        if on_progress is not None:
            try:
                on_progress(_json_copy({"event_type": "outcome", **event}))
            except Exception as exc:
                diagnostics.append(ValidationDiagnostic("progress_callback_failure", f"{type(exc).__name__}: {exc}"))
                return finish("infrastructure_failure", "progress_callback_failure")
        if stop_after is not None:
            return finish(*stop_after)
    return finish(category, reason)
