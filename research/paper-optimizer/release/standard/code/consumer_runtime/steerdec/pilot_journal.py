"""One-writer local pilot journal and conservative read-only reconstruction.

An append acknowledges only after serialization, write, flush and ``os.fsync``.
The writer permanently stops on failure. This is a local-file protocol, not an
exactly-once guarantee, a filesystem transaction or automatic crash resumption.

A readable accepted outcome alone does not prove its fsync was acknowledged:
the fsync may have failed after all bytes became visible. Reconstruction keeps
it tentative until a later valid start or terminal attests the resulting state.
EOF after an accepted outcome therefore returns the earlier confirmed prefix.
``complete`` describes a structurally complete readable journal; it cannot
independently certify terminal fsync, hardware durability, or untampered files.
"""

from dataclasses import dataclass
import json
import hashlib
import base64
import math
import os
from pathlib import Path
from typing import Optional

from .pilot_contracts import PilotConfig, PilotState, validate_pilot_candidate
from .pilot_proposals import materialize_patch, parse_baseline, parse_historical_baseline, parse_patch, diagnostic_dict, state_dict as state_to_dict
from .pilot_response_contract import BASELINE_RESPONSE_VERSION, model_json_receipt


JOURNAL_SCHEMA_VERSION = 1
SCRIPTED_MODE = "controller_test/scripted"
REAL_MODE = "pilot_test/scripted_real_metrics_search"
from .pilot_runtime import fingerprint, MOCK_MODEL_MODE, LIVE_MODEL_MODE, COMPARATOR_MODE
from .pilot_integrity import REQUEST_POLICY, assess_response
MODEL_MODES = (MOCK_MODEL_MODE, LIVE_MODEL_MODE)
REAL_MODES = (REAL_MODE, *MODEL_MODES, COMPARATOR_MODE)
EVENT_TYPES = frozenset(("attempt_start", "raw_response", "outcome", "terminal", 'baseline_import',
                        'transport_start', 'transport_result', 'metadata_start', 'metadata_result', 'identity_check'))
STOP_CATEGORIES = frozenset(("budget_exhausted", "invalid_baseline", "infrastructure_failure",
                             "evidence_failure", "neighborhood_exhausted", "input_integrity_failure", "treatment_integrity_failure"))


def _identifier(value):
    return type(value) is str and bool(value.strip())


def _json_value(value):
    """Reject silent JSON key coercion and nonfinite numbers before any write."""
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return
    if type(value) is list:
        for item in value:
            _json_value(item)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for item in value.values():
            _json_value(item)
        return
    raise TypeError("Journal values must be JSON data with string object keys")


def _encode(value):
    _json_value(value)
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")


def _pairs(items):
    value = {}
    for key, item in items:
        if key in value:
            raise ValueError("Duplicate JSON key: " + key)
        value[key] = item
    return value


def _reject_constant(value):
    raise ValueError("Nonfinite JSON value: " + value)


def _decode(content):
    value = json.loads(content, object_pairs_hook=_pairs, parse_constant=_reject_constant)
    _json_value(value)
    return value


class JournalError(OSError):
    """A failed operation, including whether bytes may already be visible."""

    def __init__(self, stage, error, *, uncertain):
        self.stage = stage
        self.uncertain = bool(uncertain)
        super().__init__(f"Pilot journal {stage} failed: {error}")


class PilotJournal:
    """Exclusive new run directory; a single caller owns the open writer.

    ``_write``, ``_flush`` and ``_sync`` are small failure-injection seams for
    offline tests. Production use keeps their ordinary file implementations.
    Config creation is also flushed/fsynced before any append can occur.
    Files/directories are never replaced, repaired or resumed by this class.
    """

    @classmethod
    def create(cls, output_dir, *, run_id, preparation_id, config, execution_mode, attempt_budget, budget_includes_baseline=True):
        return cls(output_dir, run_id=run_id, preparation_id=preparation_id, config=config,
                   execution_mode=execution_mode, attempt_budget=attempt_budget, budget_includes_baseline=budget_includes_baseline)

    def __init__(self, output_dir, *, run_id, preparation_id, config, execution_mode, attempt_budget, budget_includes_baseline=True):
        self.run_dir = Path(output_dir)
        self.path = self.run_dir / "journal.jsonl"
        self.failed = False
        self._file = None
        self._seq = 0
        self._common = {"schema_version": JOURNAL_SCHEMA_VERSION, "run_id": run_id,
                        "preparation_id": preparation_id, "execution_mode": execution_mode}
        stage = "configuration_serialization"
        try:
            if not all(_identifier(value) for value in (run_id, preparation_id, execution_mode)):
                raise ValueError("Run, preparation and execution-mode IDs must be nonempty strings")
            if type(config) is not PilotConfig:
                raise TypeError("config must be PilotConfig")
            if type(attempt_budget) is not int or attempt_budget < 0:
                raise ValueError("attempt_budget must be a nonnegative integer including P0")
            record = {**self._common, "configuration": config.to_dict(),
                      "attempt_budget": attempt_budget, "budget_includes_baseline": budget_includes_baseline,
                      "durability": "write, flush, os.fsync before acknowledgment; one local writer"}
            record['baseline_response_contract_version'] = BASELINE_RESPONSE_VERSION
            if execution_mode in MODEL_MODES:
                record['request_policy'] = REQUEST_POLICY
                from .pilot_treatment import PROMPT_VERSION
                record['prompt_contract_version'] = PROMPT_VERSION
            encoded = _encode(record)
            stage = "directory_creation"
            self.run_dir.mkdir(parents=True, exist_ok=False)
            stage = "configuration_write"
            with (self.run_dir / "run.json").open("xb") as stream:
                if stream.write(encoded) != len(encoded):
                    raise OSError("Short configuration write")
                stage = "configuration_flush"
                stream.flush()
                stage = "configuration_sync"
                os.fsync(stream.fileno())
            stage = "journal_creation"
            self._file = self.path.open("xb")
        except Exception as error:
            self.failed = True
            raise JournalError(stage, error, uncertain=stage not in (
                "configuration_serialization", "directory_creation")) from error

    def _write(self, encoded):
        if self._file.write(encoded) != len(encoded):
            raise OSError("Short journal write")

    def _flush(self):
        self._file.flush()

    def _sync(self):
        os.fsync(self._file.fileno())

    def append(self, event_type, **payload):
        if self.failed:
            raise JournalError("already_failed", "Writer cannot continue or resume", uncertain=True)
        stage = "serialization"
        try:
            if event_type not in EVENT_TYPES:
                raise ValueError("Unsupported journal event type")
            reserved = set(self._common) | {"seq", "event_type"}
            if reserved.intersection(payload):
                raise ValueError("Event payload cannot override journal identity fields")
            record = {**self._common, "seq": self._seq, "event_type": event_type, **payload}
            encoded = _encode(record)
            stage = "write"
            self._write(encoded)
            stage = "flush"
            self._flush()
            stage = "sync"
            self._sync()
        except Exception as error:
            self.failed = True
            raise JournalError(stage, error, uncertain=stage != "serialization") from error
        self._seq += 1
        return record

    def close(self):
        if self._file is not None and not self._file.closed:
            try:
                self._file.close()
            except Exception as error:
                self.failed = True
                raise JournalError("close", error, uncertain=True) from error


def state_from_dict(value, config, expected_preparation_id):
    """Decode and completely validate a recorded accepted state using T1."""
    if type(value) is not dict or set(value) != {"preparation_id", "state_id", "assignments"}:
        raise ValueError("Invalid recorded state schema")
    if value["preparation_id"] != expected_preparation_id:
        raise ValueError("Recorded state preparation does not match run")
    if type(value["assignments"]) is not list:
        raise ValueError("Recorded assignments must be a list")
    for item in value["assignments"]:
        if type(item) is not dict or set(item) != {"entity_id", "service_id"} or not all(
                _identifier(item[key]) for key in ("entity_id", "service_id")):
            raise ValueError("Invalid recorded assignment schema")
    validation = validate_pilot_candidate(value["assignments"], config)
    if not validation.valid:
        raise ValueError("Recorded accepted state violates T1: " +
                         ", ".join(item.code for item in validation.diagnostics))
    state = PilotState(expected_preparation_id, validation.canonical_assignments)
    if state.state_id != value["state_id"]:
        raise ValueError("Recorded state identity does not match canonical membership")
    return state


@dataclass(frozen=True)
class JournalReconstruction:
    accepted_state: Optional[PilotState] = None
    baseline_state: Optional[PilotState] = None
    accepted_revision: Optional[int] = None
    integrity: str = "incomplete"
    diagnostics: tuple[str, ...] = ()
    reason: Optional[str] = None
    stop_category: Optional[str] = None
    attempts_started: int = 0
    attempts_completed: int = 0
    events_read: int = 0
    treatment_receipts: tuple = ()
    response_contract_receipts: tuple = ()
    service_coverage_receipts: tuple = ()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _revision(value):
    return value is None or (type(value) is int and value >= 0)


def make_baseline_reference(run_dir):
    root = Path(run_dir).resolve()
    run = _decode((root/'run.json').read_bytes())
    rebuilt = reconstruct_journal(root)
    if rebuilt.integrity != 'complete' or rebuilt.accepted_revision != 0 or rebuilt.accepted_state is None:
        raise ValueError('Shared P0 must be a confirmed revision-zero run')
    return {'run_dir': str(root), 'run_id': run['run_id'], 'state_id': rebuilt.accepted_state.state_id,
            'run_sha256': hashlib.sha256((root/'run.json').read_bytes()).hexdigest(),
            'journal_sha256': hashlib.sha256((root/'journal.jsonl').read_bytes()).hexdigest()}


def load_baseline_reference(reference, preparation_id, config, context_id):
    _require(type(reference) is dict and set(reference) == {'run_dir','run_id','state_id','run_sha256','journal_sha256'},
             'Invalid baseline reference')
    root = Path(reference['run_dir'])
    run_bytes, journal_bytes = (root/'run.json').read_bytes(), (root/'journal.jsonl').read_bytes()
    _require(hashlib.sha256(run_bytes).hexdigest() == reference['run_sha256'] and
             hashlib.sha256(journal_bytes).hexdigest() == reference['journal_sha256'], 'Shared baseline source changed')
    run = _decode(run_bytes)
    _require(type(run) is dict and run.get('budget_includes_baseline') is True and run.get('run_id') == reference['run_id'] and
             run.get('execution_mode') in REAL_MODES, 'Baseline source must be an ordinary real-evaluation run')
    events = [_decode(line) for line in journal_bytes.splitlines()]
    _require(all(type(e) is dict and e.get('event_type') != 'baseline_import' for e in events),
             'Transitive baseline imports are prohibited')
    rebuilt = reconstruct_journal(root, expected_preparation_id=preparation_id, expected_config=config)
    _require(rebuilt.integrity == 'complete' and rebuilt.accepted_revision == 0 and rebuilt.attempts_started == 1 and
             rebuilt.accepted_state is not None and rebuilt.accepted_state.state_id == reference['state_id'],
             'Source does not confirm one shared P0')
    accepted = [e for e in events if e.get('event_type') == 'outcome' and e.get('decision') == 'accepted']
    _require(len(accepted) == 1 and accepted[0]['gate']['details']['metrics']['context_id'] == context_id,
             'Imported baseline metric context changed')
    return rebuilt.accepted_state


def _check_real_gate(gate, candidate, parent, p0, attempt_context):
    """Check recorded real-gate binding/arithmetic, not vector provenance.

    Replaying evidence extraction or recomputing cosines is outside this
    read-only reconstruction. Preparation/context IDs bind the recorded facts;
    these checks cannot authenticate an edited journal or its original inputs.
    """
    details = gate.get('details', {})
    policy = 'pilot-cut-all-within-pair-cosine-v1'
    _require(type(details) is dict, 'Missing real gate details')

    def metric(value, state, context_id):
        _require(type(value) is dict and value.get('state_id') == state.state_id and
                 value.get('context_id') == context_id and value.get('policy') == policy and
                 value.get('available') is True, 'Real metric identity/availability mismatch')
        _require(type(value.get('c')) is int and type(value.get('edge_count')) is int and
                 0 <= value['c'] <= value['edge_count'] and value['edge_count'] > 0 and
                 value.get('B') == value['c'] / value['edge_count'], 'Invalid recorded cut arithmetic')
        _require(type(value.get('S')) in (int, float) and math.isfinite(value['S']) and
                 type(value.get('pair_count')) is int and value['pair_count'] > 0,
                 'Unavailable recorded semantic evidence')

    if parent is None:
        value = details.get('metrics', {})
        _require(type(value) is dict, 'Missing baseline metrics')
        _require(_identifier(value.get('context_id')), 'Missing baseline metric context')
        metric(value, candidate, value['context_id'])
        return
    _require(type(attempt_context) is dict and type(attempt_context.get('private_context')) is dict,
             'Missing real attempt context')
    scan = attempt_context['private_context'].get('scan', {})
    _require(type(scan) is dict, 'Missing real scan evidence')
    context_id = details.get('context_id')
    _require(_identifier(context_id) and details.get('policy') == policy and details.get('epsilon') == 1e-10 and
             (details.get('parent_id'), details.get('candidate_id'), details.get('p0_id')) ==
             (parent.state_id, candidate.state_id, p0.state_id), 'Real gate state/policy binding mismatch')
    _require(scan.get('complete') is True and scan.get('available') is True and
             (scan.get('context_id'), scan.get('parent_id'), scan.get('p0_id'), scan.get('target')) ==
             (context_id, parent.state_id, p0.state_id, details.get('target')),
             'Real gate does not match the frozen complete scan')
    for key, state in (('parent', parent), ('candidate', candidate), ('p0', p0)):
        metric(details.get(key), state, context_id)
    a, c, original = (details[key] for key in ('parent', 'candidate', 'p0'))
    target = details.get('target')
    _require(target in a.get('boundary_counts', {}) and target in c.get('boundary_counts', {}),
             'Real gate has no target evidence')
    expected = {'validity': True, 'permitted_operation': True, 'state_change': True,
                'global_decrease': c['c'] < a['c'], 'parent_semantic_floor': c['S'] >= a['S'] - 1e-10,
                'p0_semantic_floor': c['S'] >= original['S'] - 1e-10,
                'target_repair': c['boundary_counts'][target] < a['boundary_counts'][target]}
    _require(all(expected.values()) and details.get('gates') == expected,
             'Accepted real gate fails recorded arithmetic')


def reconstruct_journal(run_dir, *, expected_preparation_id=None, expected_config=None):
    """Read a run without modifying it, returning only its confirmed prefix.

    A start/raw-only attempt never becomes accepted. Invalid lineages and
    malformed/truncated JSON stop inspection at the first uncertainty. Rejected
    outcomes may preserve invalid complete candidates; accepted candidates must
    satisfy T1 and match the exact stored raw proposal parsed/materialized by T3.
    This helper does not resume or authorize a run.
    """
    accepted = baseline = pending = None
    revision = pending_revision = None
    active = None
    attempt_context = None
    raw_seen = False
    raw_response = None
    started = completed = events_read = 0
    reason = stop_category = None
    terminal_seen = False
    imported = False
    rendered = physical_start = physical_result = completion = None
    physical_count = 0
    identity_binding = None
    identity_checks = {}
    metadata_active = None
    metadata_observations = {}
    response_received = False
    input_failure = None
    treatment_receipts = []
    response_contract_receipts = []
    service_coverage_receipts = []

    def result(integrity, diagnostic=None):
        return JournalReconstruction(accepted, baseline, revision, integrity,
                                     () if diagnostic is None else (diagnostic,), reason,
                                     stop_category, started, completed, events_read, tuple(treatment_receipts), tuple(response_contract_receipts), tuple(service_coverage_receipts))

    try:
        run_dir = Path(run_dir)
        run = _decode((run_dir / "run.json").read_bytes())
        required = {"schema_version", "run_id", "preparation_id", "execution_mode", "configuration",
                    "attempt_budget", "budget_includes_baseline", "durability"}
        _require(type(run) is dict and (set(run) - {'baseline_response_contract_version'}) in (required, required | {'request_policy'}, required | {'request_policy', 'prompt_contract_version'}), "Invalid run configuration schema")
        if 'request_policy' in run:
            _require(run['request_policy'] == REQUEST_POLICY and run['execution_mode'] in MODEL_MODES,
                     'Unsupported scientific request policy')
        _require(run.get('baseline_response_contract_version', BASELINE_RESPONSE_VERSION) == BASELINE_RESPONSE_VERSION,
                 'Unsupported baseline response contract')
        _require(type(run["schema_version"]) is int and run["schema_version"] == JOURNAL_SCHEMA_VERSION,
                 "Unsupported journal schema")
        _require(all(_identifier(run[key]) for key in ("run_id", "preparation_id", "execution_mode")),
                 "Invalid run identity")
        _require(type(run["attempt_budget"]) is int and run["attempt_budget"] >= 0 and
                 type(run["budget_includes_baseline"]) is bool, "Invalid attempt budget")
        _require(type(run["durability"]) is str, "Invalid durability declaration")
        config = PilotConfig.from_dict(run["configuration"])
        if expected_preparation_id is not None:
            _require(run["preparation_id"] == expected_preparation_id, "Unexpected preparation identity")
        if expected_config is not None:
            _require(type(expected_config) is PilotConfig and config.to_dict() == expected_config.to_dict(),
                     "Unexpected pilot configuration")
        content = (run_dir / "journal.jsonl").read_bytes()
        for line_number, line in enumerate(content.splitlines(keepends=True), 1):
            _require(not terminal_seen, "Content after terminal record")
            _require(line.endswith(b"\n"), f"Truncated journal record at line {line_number}")
            event = _decode(line)
            _require(type(event) is dict, "Journal event must be an object")
            for key in ("schema_version", "run_id", "preparation_id", "execution_mode"):
                _require(event.get(key) == run[key] and type(event.get(key)) is type(run[key]),
                         "Event " + key + " does not match run")
            _require(type(event.get("seq")) is int and event["seq"] == events_read,
                     "Journal sequence is not contiguous")
            event_type = event.get("event_type")
            _require(type(event_type) is str and event_type in EVENT_TYPES, "Unknown journal event type")
            current = pending if pending is not None else accepted
            current_revision = pending_revision if pending is not None else revision
            current_id = None if current is None else current.state_id

            if event_type == 'baseline_import':
                _require(events_read == 0 and not run['budget_includes_baseline'] and run['execution_mode'] in REAL_MODES,
                         'Baseline import must be the first event of a seeded real run')
                candidate = state_from_dict(event.get('candidate'), config, run['preparation_id'])
                gate = event.get('gate')
                _require(type(gate) is dict and gate.get('mode') == run['execution_mode'] and gate.get('available') is True,
                         'Invalid imported evidence gate')
                _check_real_gate(gate, candidate, None, None, None)
                original = load_baseline_reference(event.get('reference'), run['preparation_id'], config,
                    gate['details']['metrics']['context_id'])
                _require(candidate == original and event.get('accepted_revision') == 0 and
                         event.get('retained_state_id') == candidate.state_id, 'Imported baseline lineage mismatch')
                pending, pending_revision, imported = candidate, 0, True
            elif event_type == "attempt_start":
                _require(input_failure is None, 'Attempt after terminal input-integrity failure')
                _require(run["execution_mode"] in (SCRIPTED_MODE, *REAL_MODES),
                         "This journal schema permits proposal attempts only in explicit scripted modes")
                _require(active is None, "New attempt before previous outcome")
                _require(started < run["attempt_budget"], "Attempt exceeds declared budget")
                _require(type(event.get("attempt_index")) is int and event["attempt_index"] == started,
                         "Attempt index is not contiguous")
                _require(event.get("attempt_id") == f"{run['run_id']}:attempt:{started}",
                         "Attempt ID does not match run/index")
                _require(event.get("kind") == ("baseline" if current is None else "patch"),
                         "Invalid baseline/patch attempt ordering")
                _require(run['budget_includes_baseline'] or imported, 'Seeded run has no baseline import')
                _require(started == 0 or current is not None, "Patch attempted without an accepted baseline")
                _require("parent_id" in event and event["parent_id"] == current_id and
                         "parent_revision" in event and _revision(event["parent_revision"]) and
                         event["parent_revision"] == current_revision, "Attempt parent lineage mismatch")
                _require(type(event.get("request_input")) is dict and
                         ("context" not in event or type(event["context"]) is dict),
                         "Attempt requires JSON request input/context objects")
                # The next operation was constructed only after the previous
                # accepted append acknowledged; validate it before confirming.
                if pending is not None:
                    accepted, revision = pending, pending_revision
                    if baseline is None:
                        baseline = accepted
                    pending = pending_revision = None
                active = {key: event[key] for key in (
                    "attempt_id", "attempt_index", "kind", "parent_id", "parent_revision")}
                attempt_context = event.get('context')
                rendered = event.get('rendered_request')
                physical_start = physical_result = completion = None
                physical_count = 0
                identity_binding = event.get('model_identity')
                identity_checks = {}
                metadata_active = None
                metadata_observations = {}
                response_received = False
                if identity_binding is not None:
                    from .pilot_readiness import usable_digest, IDENTITY_POLICY
                    _require(type(identity_binding) is dict and identity_binding.get('policy') == IDENTITY_POLICY and
                             usable_digest(identity_binding.get('expected_digest')), 'Invalid bound model identity')
                if run['execution_mode'] in MODEL_MODES:
                    _require(type(rendered) is dict and type(rendered.get('payload')) is dict and
                             rendered.get('payload_sha256') == fingerprint(rendered['payload']), 'Invalid rendered request')
                if 'prompt_contract_version' in run:
                    from .pilot_treatment import PROMPT_VERSION, READABLE_PROMPT_VERSIONS, verify_rendered, read_sections
                    from .pilot_prompts import output_schema
                    _require(run['prompt_contract_version'] in READABLE_PROMPT_VERSIONS, 'Unsupported prompt contract')
                    receipt = verify_rendered(rendered, allow_historical=True)
                    _require(receipt['prompt_contract_version'] == run['prompt_contract_version'], 'Prompt contract lineage mismatch')
                    _require(receipt['preparation_id'] == run['preparation_id'] and receipt['phase'] == event['kind'] and
                             receipt['parent_id'] == current_id, 'Treatment receipt lineage mismatch')
                    sections = read_sections(rendered['payload']['prompt'])
                    _require(sections['SERVICES, ENTITIES, AND HARD CONSTRAINTS']['configuration'] == config.to_dict(),
                             'Model-visible mandatory universe mismatch')
                    from .pilot_response_contract import historical_baseline_schema
                    from .pilot_treatment import ENTITY_MAP_PROMPT_VERSION
                    is_current = run['prompt_contract_version'] in (PROMPT_VERSION, ENTITY_MAP_PROMPT_VERSION)
                    _require(('baseline_response_contract_version' in run) == is_current, 'Baseline response version lineage mismatch')
                    expected_schema = (historical_baseline_schema(config, run['preparation_id'])
                        if event['kind'] == 'baseline' and not is_current else
                        output_schema(config, run['preparation_id'], event['kind'], current))
                    _require(rendered['payload']['format'] == expected_schema,
                             'Native response schema mismatch')
                    if current is not None:
                        _require(sections['CURRENT PARENT']['assignments'] == [[a.entity_id, a.service_id] for a in current.assignments],
                                 'Model-visible parent membership mismatch')
                    treatment_receipts.append(receipt)
                raw_seen = False
                raw_response = None
                started += 1

            elif event_type in ('metadata_start', 'metadata_result', 'identity_check'):
                _require(run['execution_mode'] in MODEL_MODES and active is not None and not raw_seen and
                         identity_binding is not None, 'Identity observation outside bound model attempt')
                _require(all(event.get(k) == v for k,v in active.items()), 'Metadata attempt linkage mismatch')
                observation_id = event.get('observation_id')
                generation_id = event.get('generation_request_id')
                boundary = event.get('boundary')
                _require(boundary in ('before','after') and observation_id == str(generation_id)+':'+str(boundary),
                         'Invalid identity boundary')
                if boundary == 'before':
                    _require(physical_start is None and generation_id == active['attempt_id']+':http:'+str(physical_count),
                             'Identity check not before next physical request')
                else:
                    _require(physical_start is None and physical_result is not None and
                             type(physical_result.get('status')) is int and
                             generation_id == physical_result['physical_request_id'], 'Post-identity lacks returned HTTP')
                if event_type == 'metadata_start':
                    _require(metadata_active is None and event.get('endpoint') in ('tags','ps') and
                             event.get('physical_request_id') == observation_id+':'+event['endpoint'],
                             'Invalid metadata request ordering')
                    metadata_active = event
                elif event_type == 'metadata_result':
                    _require(metadata_active is not None and all(event.get(k)==metadata_active.get(k) for k in
                             ('physical_request_id','observation_id','endpoint','boundary','generation_request_id')),
                             'Metadata result without matching start')
                    if event.get('http_status') == 200:
                        from .pilot_ollama import decode_provider
                        try:
                            obj = decode_provider(base64.b64decode(event['raw_body_base64'], validate=True))
                            if type(obj) is dict and 'error' not in obj:
                                metadata_observations.setdefault(observation_id,{})[event['endpoint']] = obj
                        except (ValueError, UnicodeError, TypeError, RecursionError):
                            pass  # A recorded malformed response cannot make readiness true.
                    metadata_active = None
                else:
                    decision = event.get('decision')
                    _require(metadata_active is None and type(decision) is dict and
                             decision.get('expected_digest') == identity_binding['expected_digest'] and
                             decision.get('observations') == metadata_observations.get(observation_id,{}),
                             'Identity decision differs from recorded observations')
                    if decision.get('ready') is True:
                        from .pilot_readiness import identity_assessment
                        checked = identity_assessment(decision['observations'], rendered['payload']['model'],
                            rendered['payload']['options']['num_ctx'], identity_binding['expected_digest'])
                        _require(checked['ready'], 'Recorded model identity/context is not ready')
                    identity_checks[(generation_id,boundary)] = decision
            elif event_type in ('transport_start', 'transport_result'):
                _require(run['execution_mode'] in MODEL_MODES and active is not None and not raw_seen,
                         'Transport outside model attempt')
                _require(all(event.get(k) == v for k, v in active.items()), 'Transport attempt linkage mismatch')
                _require(event.get('logical_request_id') == active['attempt_id'] and
                         event.get('payload') == rendered['payload'] and event.get('payload_sha256') == rendered['payload_sha256'],
                         'Transport payload/logical request mismatch')
                if event_type == 'transport_start':
                    if identity_binding is not None:
                        _require(identity_checks.get((event.get('physical_request_id'),'before'),{}).get('ready') is True,
                                 'Generation lacks successful pre-request identity observation')
                    _require(physical_start is None and physical_count < 2 and event.get('physical_index') == physical_count and
                             event.get('physical_request_id') == active['attempt_id']+':http:'+str(physical_count), 'Invalid physical request ordering')
                    physical_start = event
                    physical_count += 1
                else:
                    _require(physical_start is not None and event.get('physical_request_id') == physical_start['physical_request_id'] and
                             event.get('physical_index') == physical_start['physical_index'], 'Physical result without matching start')
                    physical_result, physical_start = event, None
                    response_received |= type(event.get('status')) is int
            elif event_type in ("raw_response", "outcome"):
                _require(active is not None, "Attempt event without a start")
                _require(all(key in event and event[key] == value and type(event[key]) is type(value)
                             for key, value in active.items()), "Attempt linkage mismatch")
                if event_type == "raw_response":
                    _require(not raw_seen and "raw_response" in event, "Missing or repeated raw response")
                    _require(event.get("usage") is None or type(event["usage"]) is dict, "Invalid raw usage metadata")
                    raw_seen = True
                    raw_response = event["raw_response"]
                    completion = event.get('completion')
                    if run['execution_mode'] in MODEL_MODES:
                        _require(physical_start is None and type(completion) is dict and
                                 (physical_result is not None or (identity_binding is not None and identity_checks)),
                                 'Model content lacks durable physical result/completion')
                        _require(completion.get('logical_request_id') == active['attempt_id'] and
                                 completion.get('payload_sha256') == rendered['payload_sha256'], 'Completion request mismatch')
                        if identity_binding is not None:
                            _require(completion.get('response_received') is response_received, 'HTTP completion count mismatch')
                            if physical_result is not None and type(physical_result.get('status')) is int:
                                _require((physical_result['physical_request_id'],'after') in identity_checks,
                                         'Returned generation lacks post-response identity decision')
                        if run.get('request_policy') == REQUEST_POLICY:
                            from .pilot_ollama import decode_provider, ProviderNumberError
                            body = b'' if physical_result is None or physical_result.get('raw_body_base64') is None else base64.b64decode(
                                physical_result['raw_body_base64'], validate=True)
                            provider = None
                            token_error = False
                            try:
                                provider = decode_provider(body)
                                if type(provider) is not dict:
                                    provider = None
                            except (ValueError, UnicodeError, TypeError, RecursionError) as exc:
                                token_error = isinstance(exc, ProviderNumberError) and exc.path == ('prompt_eval_count',)
                            assessment = assess_response(rendered['payload'], provider,
                                http_status=None if physical_result is None else physical_result.get('status'), body=body,
                                identity_ok=bool(identity_checks) and all(d.get('ready') is True for d in identity_checks.values()),
                                dispatched=physical_count > 0, token_protocol_error=token_error).to_dict()
                            _require(completion.get('prompt_budget') == assessment, 'Recorded input-integrity assessment differs from raw evidence')
                            if completion.get('status') == 'input_integrity_failure':
                                _require(assessment['input_integrity_status'].startswith('failed_') and
                                         completion.get('terminal_failure') is True and completion.get('usable') is False,
                                         'Invalid input-integrity failure classification')
                                input_failure = assessment['input_integrity_reason']
                    completed += 1 if completion is None else int(completion.get('response_received',True))
                else:
                    decision = event.get("decision")
                    if input_failure is not None:
                        _require(decision == 'failed' and event.get('reason') == input_failure and
                                 event.get('prompt_budget') == completion.get('prompt_budget'),
                                 'Input-integrity failure treated as proposal outcome')
                    _require(decision in ("accepted", "rejected", "failed"), "Invalid outcome decision")
                    _require(raw_seen or decision == "failed", "Completed proposal outcome has no raw response")
                    _require("previous_state_id" in event and event["previous_state_id"] == current_id,
                             "Outcome previous-state mismatch")
                    _require(_identifier(event.get("reason")), "Outcome requires a reason")
                    for key in ("parse_diagnostics", "materialization_diagnostics", "review_flags"):
                        _require(type(event.get(key)) is list, "Missing or invalid " + key)
                    for key in ("gate", "interpretation", "usage", "candidate"):
                        _require(key in event and (event[key] is None or type(event[key]) is dict),
                                 "Missing or invalid " + key)
                    _require("accepted_revision" in event and _revision(event["accepted_revision"]),
                             "Invalid accepted revision")
                    if (run.get('baseline_response_contract_version') == BASELINE_RESPONSE_VERSION and
                            run['execution_mode'] in MODEL_MODES and raw_seen and completion.get('usable') is True):
                        from .pilot_ollama import decode_provider
                        provider = decode_provider(base64.b64decode(physical_result['raw_body_base64'], validate=True))
                        _require(provider.get('response') == raw_response, 'Decoded model text differs from raw provider bytes')
                        checked = (parse_baseline(raw_response, config, run['preparation_id']) if active['kind'] == 'baseline' else
                            parse_patch(raw_response, config, run['preparation_id'], current))
                        decoded_receipt = (checked.response_contract_receipt if active['kind'] == 'baseline' else
                            {**model_json_receipt(checked.diagnostics), 'baseline_response_contract_status': 'not_applicable'})
                        _require(event.get('response_contract_receipt') == decoded_receipt, 'Response contract receipt differs from raw evidence')
                        _require(event['parse_diagnostics'] == [diagnostic_dict(d) for d in checked.diagnostics],
                            'Model parse diagnostics differ from raw evidence')
                        response_contract_receipts.append({'logical_request_id': active['attempt_id'], **decoded_receipt})
                        from .pilot_treatment import PROMPT_VERSION
                        if run.get('prompt_contract_version') == PROMPT_VERSION and active['kind'] == 'baseline':
                            from .pilot_response_contract import service_coverage_receipt
                            _require(event.get('service_coverage_receipt') == service_coverage_receipt(raw_response, config),
                                'Service coverage receipt differs from raw evidence')
                            service_coverage_receipts.append(event['service_coverage_receipt'])
                    if decision == "accepted":
                        if run['execution_mode'] in MODEL_MODES:
                            if identity_binding is not None:
                                key = physical_result['physical_request_id']
                                _require(all(identity_checks.get((key,b),{}).get('ready') is True for b in ('before','after')),
                                         'Accepted content lacks consistent model identity boundaries')
                            from .pilot_ollama import decode_provider
                            _require(completion.get('status') == 'complete' and completion.get('usable') is True and
                                     physical_result.get('status') == 200, 'Accepted incomplete model response')
                            provider = decode_provider(base64.b64decode(physical_result['raw_body_base64'], validate=True))
                            _require(type(provider) is dict and provider.get('done') is True and provider.get('done_reason') == 'stop' and
                                     provider.get('model') == rendered['payload']['model'] and 'error' not in provider and
                                     not provider.get('refusal') and provider.get('response') == raw_response,
                                     'Accepted content differs from complete raw provider response')
                            if run.get('request_policy') == REQUEST_POLICY:
                                checked = assess_response(rendered['payload'], provider, http_status=200,
                                    body=base64.b64decode(physical_result['raw_body_base64'], validate=True),
                                    identity_ok=identity_binding is not None and all(
                                        identity_checks.get((physical_result['physical_request_id'], b), {}).get('ready') is True
                                        for b in ('before', 'after'))).to_dict()
                                _require(checked['input_integrity_status'] == 'verified' and
                                         completion.get('prompt_budget') == checked and event.get('prompt_budget') == checked,
                                         'Accepted response input integrity is not verified')
                        _require(not event["parse_diagnostics"] and not event["materialization_diagnostics"],
                                 "Accepted outcome carries invalidity diagnostics")
                        gate = event["gate"]
                        _require(type(gate) is dict and gate.get("mode") == run["execution_mode"] and
                                 gate.get("available") is True and _identifier(gate.get("reason")),
                                 "Accepted outcome lacks an available labeled gate")
                        if active["kind"] == "patch":
                            _require(gate.get("accepted") is True, "Accepted patch lacks gate acceptance")
                        candidate = state_from_dict(event["candidate"], config, run["preparation_id"])
                        if active["kind"] == "baseline":
                            parser = parse_baseline if run.get("baseline_response_contract_version") == BASELINE_RESPONSE_VERSION else parse_historical_baseline
                            parsed = parser(raw_response, config, run["preparation_id"])
                            _require(parsed.valid, "Accepted baseline raw response fails strict T3 parsing")
                            expected_candidate = parsed.candidate
                            expected_operation = None
                        else:
                            parsed = parse_patch(raw_response, config, run["preparation_id"], current)
                            _require(parsed.valid, "Accepted patch raw response fails strict T3 parsing")
                            materialized = materialize_patch(parsed.patch, current, config, run["preparation_id"])
                            _require(materialized.valid, "Accepted raw patch fails atomic T3 materialization")
                            expected_candidate = materialized.candidate
                            expected_operation = parsed.patch.operation.to_dict()
                        _require(candidate.state_id == expected_candidate.state_id,
                                 "Accepted candidate does not match the exact stored raw proposal")
                        if run['execution_mode'] in REAL_MODES:
                            _check_real_gate(gate, candidate, current, baseline, attempt_context)
                        _require("operation" not in event or event["operation"] == expected_operation,
                                 "Recorded operation does not match the exact stored raw proposal")
                        _require(candidate.state_id != current_id, "Accepted outcome is a no-op")
                        new_revision = 0 if current_revision is None else current_revision + 1
                        _require(event["retained_state_id"] == candidate.state_id and
                                 event["accepted_revision"] == new_revision, "Accepted outcome lineage mismatch")
                        pending, pending_revision = candidate, new_revision
                    else:
                        _require("retained_state_id" in event and event["retained_state_id"] == current_id and
                                 event["accepted_revision"] == current_revision, "Rejected outcome changed accepted state")
                    active = None

            else:
                _require(active is None, "Terminal follows an incomplete attempt")
                if input_failure is not None:
                    _require(event.get('stop_category') == 'input_integrity_failure' and event.get('reason') == input_failure,
                             'Input-integrity failure lacks matching terminal status')
                _require(event.get("stop_category") in STOP_CATEGORIES and _identifier(event.get("reason")),
                         "Invalid terminal stop declaration")
                _require("retained_state_id" in event and event["retained_state_id"] == current_id and
                         "accepted_revision" in event and _revision(event["accepted_revision"]) and
                         event["accepted_revision"] == current_revision, "Terminal lineage mismatch")
                _require(type(event.get("attempts_started")) is int and event["attempts_started"] == started and
                         type(event.get("attempts_completed")) is int and event["attempts_completed"] == completed,
                         "Terminal attempt counts mismatch")
                _require(event.get("trace_integrity") == "intact",
                         "Terminal cannot confirm acceptance with non-intact trace integrity")
                if pending is not None:
                    accepted, revision = pending, pending_revision
                    if baseline is None:
                        baseline = accepted
                    pending = pending_revision = None
                reason, stop_category = event["reason"], event["stop_category"]
                terminal_seen = True
            events_read += 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        return result("integrity_error", str(error))
    if terminal_seen:
        return result("complete")
    if pending is not None:
        return result("unconfirmed_tail", "Accepted outcome has no subsequent confirming start or terminal")
    return result("incomplete", "Journal has no terminal record")
