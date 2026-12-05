"""Explicit stationary V3 contracts over the existing frozen pilot measurements.

This adapter is infrastructure, not a final architectural quality definition.
TODO(E0): preregister the metric/direction, guard, delta and resource budgets on
development projects before testing held-out projects or any proposal policy.
No target, moving parent floor, P0 floor, model or V2 acceptance gate lives here.
"""
from dataclasses import KW_ONLY, dataclass, field
import hashlib
from itertools import combinations
import math
import json
from fractions import Fraction
from pathlib import Path
import re

from .pilot_contracts import PilotConfig, PilotState, validate_pilot_candidate
from .pilot_metrics import METRIC_POLICY, MetricContext, MetricEvidenceError, measure
from .pilot_runtime import canonical_json, fingerprint
from .v3_turbomq import OBJECTIVE, SCHEMA as D_SCHEMA, measure_d


PROTOCOL = 'steerdec-v3-deterministic-progress-v1'
CONTRACT_SCHEMA = 'steerdec-v3-explicit-contract-v1'
CONTEXT_SCHEMA = 'steerdec-v3-frozen-derived-metrics-v1'
IMPLEMENTATION_VERSION = 'steerdec-v3-stationary-scalar-adapter-v1'
STOP_REASONS = ('local_optimum', 'incomplete_scan', 'commit_limit', 'edit_budget',
                'evaluation_error')
_PROVENANCE = ('Frozen graph and complete derived cosine table; original vectors '
               'are not stored or reconstructed. context_id is original provenance, '
               'evidence_sha256 binds the replayable inputs.')
_SPEC_FIELDS = ('version', 'progress_metric', 'direction', 'delta',
                'guard_min_service_size', 'guard_max_service_size',
                'guard_min_lexical_s', 'edit_budget', 'commit_limit', 'scan_limit')
_CONTEXT_FIELDS = {'schema_version', 'preparation_id', 'configuration', 'row_ids',
                   'edges', 'pair_cosines', 'context_id', 'metric_policy',
                   'provenance', 'evidence_sha256'}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _sha256(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _source_fingerprints(exact=False):
    """Bind semantic code, normalizing checkout-dependent newline conventions."""
    directory = Path(__file__).parent
    names = ('v3_contract.py', 'pilot_contracts.py', 'pilot_metrics.py', 'pilot_runtime.py',
             'pilot_proposals.py', 'pilot_v2_protocol.py', 'pilot_v2_opportunity.py', 'user_intent.py')
    if exact:
        names += ('v3_turbomq.py',)
    return tuple((name, hashlib.sha256((directory / name).read_text(
        encoding='utf-8').encode('utf-8')).hexdigest()) for name in names)


def legacy_fingerprints():
    """One pinned pre-D implementation, accepted only for legacy replay."""
    return json.loads(Path(__file__).with_name('v3_legacy_fingerprints.json').read_text(encoding='utf-8'))


def _context_values(record):
    """Validate a complete derived table without inventing unavailable vectors."""
    _require(type(record) is dict and set(record) == _CONTEXT_FIELDS,
             'Frozen V3 context fields must match the registered schema')
    _require(record['schema_version'] == CONTEXT_SCHEMA and
             record['metric_policy'] == METRIC_POLICY and record['provenance'] == _PROVENANCE,
             'Unsupported frozen context semantics')
    _require(type(record['preparation_id']) is str and bool(record['preparation_id'].strip()),
             'A preparation identity is required')
    _require(_sha256(record['context_id']) and _sha256(record['evidence_sha256']),
             'Invalid context or evidence identity')
    config = PilotConfig.from_dict(record['configuration'])
    _require(canonical_json(config.to_dict()) == canonical_json(record['configuration']),
             'Configuration must be canonical')
    rows = record['row_ids']
    _require(type(rows) is list and all(type(row) is str for row in rows) and
             len(rows) == len(set(rows)) and set(rows) == set(config.entity_ids),
             'Every entity requires exactly one named context row')
    edges = record['edges']
    _require(type(edges) is list and bool(edges) and all(
        type(edge) is list and len(edge) == 2 and
        all(type(e) is str and e in config.entity_ids for e in edge) and edge[0] < edge[1]
        for edge in edges), 'Invalid canonical frozen graph')
    edges = tuple(tuple(edge) for edge in edges)
    _require(tuple(sorted(set(edges))) == edges, 'Graph must be sorted and duplicate-free')
    pairs = record['pair_cosines']
    _require(type(pairs) is list and all(
        type(pair) is list and len(pair) == 3 and
        type(pair[0]) is str and type(pair[1]) is str and
        _finite(pair[2]) and abs(pair[2]) <= 1 + 1e-10 for pair in pairs),
        'Invalid finite cosine table')
    pairs = tuple(tuple(pair) for pair in pairs)
    _require(tuple(pair[:2] for pair in pairs) == tuple(combinations(config.entity_ids, 2)),
             'Cosine table must contain every canonical entity pair exactly once')
    core = {key: value for key, value in record.items() if key != 'evidence_sha256'}
    _require(fingerprint(core) == record['evidence_sha256'], 'Frozen evidence hash mismatch')
    return dict(preparation_id=record['preparation_id'], config=config, row_ids=tuple(rows),
                edges=edges, pair_cosines=pairs, context_id=record['context_id'], policy=METRIC_POLICY)


def context_record(context):
    """Return a detached, self-contained record of all inputs used by measure()."""
    _require(type(context) is MetricContext, 'An exact frozen MetricContext is required')
    record = {'schema_version': CONTEXT_SCHEMA, 'preparation_id': context.preparation_id,
              'configuration': context.config.to_dict(), 'row_ids': list(context.row_ids),
              'edges': [list(edge) for edge in context.edges],
              'pair_cosines': [list(pair) for pair in context.pair_cosines],
              'context_id': context.context_id, 'metric_policy': context.policy,
              'provenance': _PROVENANCE}
    record['evidence_sha256'] = fingerprint(record)
    _context_values(record)
    return record


def context_from_record(record):
    """Restore only the validated derived inputs; never claim vector regeneration."""
    values = _context_values(record)
    context = object.__new__(MetricContext)
    for name, value in values.items():
        object.__setattr__(context, name, value)
    return context


@dataclass(frozen=True)
class V3Contract:
    """The shipped immutable adapter. All scientific/run choices are mandatory.

    edit_budget counts cumulatively committed component movements; Exchange costs
    two and GroupMove costs two or three. scan_limit counts candidate operations
    per confirmed parent, including hard-invalid outcomes. These are finite run
    controls, not quality criteria. The engine owns their consumption.
    """
    context: MetricContext
    _: KW_ONLY
    version: str
    progress_metric: str
    direction: str
    delta: float | None
    guard_min_service_size: int
    guard_max_service_size: int
    guard_min_lexical_s: float | None
    edit_budget: int
    commit_limit: int
    scan_limit: int
    _evidence_sha256: str = field(init=False, repr=False)
    _sources: tuple = field(init=False, repr=False)
    _legacy_replay: bool = field(init=False, default=False, repr=False)

    def __post_init__(self):
        _require(type(self.version) is str and bool(self.version.strip()),
                 'An explicit contract version is required')
        _require(self.progress_metric in ('c', 'S', OBJECTIVE) and type(self.progress_metric) is str,
                 'Supported progress measurements are c, S and exact fixed-K TurboMQ v1')
        _require(self.direction in ('maximize', 'minimize') and type(self.direction) is str,
                 'Progress direction must be explicit: maximize or minimize')
        if self.exact:
            _require(self.delta is None and self.direction == 'maximize' and
                     self.guard_min_lexical_s is None,
                     'TurboMQ requires exact strict maximize, delta=None and no lexical floor')
        else:
            _require(_finite(self.delta) and self.delta > 0, 'delta must be finite and strictly positive')
        _require(type(self.guard_min_service_size) is int and self.guard_min_service_size >= 1 and
                 type(self.guard_max_service_size) is int and
                 self.guard_max_service_size >= self.guard_min_service_size,
                 'Occupancy guard bounds must be explicit ordered positive integers')
        _require(self.guard_min_lexical_s is None or
                 (_finite(self.guard_min_lexical_s) and -1 <= self.guard_min_lexical_s <= 1),
                 'The absolute lexical floor must be explicit None or a finite value in [-1, 1]')
        for name in ('edit_budget', 'commit_limit', 'scan_limit'):
            _require(type(getattr(self, name)) is int and getattr(self, name) >= 0,
                     name + ' must be an explicit nonnegative integer')
        record = context_record(self.context)
        # Detach even immutable upstream records from caller-owned object graphs.
        object.__setattr__(self, 'context', context_from_record(record))
        object.__setattr__(self, '_evidence_sha256', record['evidence_sha256'])
        object.__setattr__(self, '_sources', _source_fingerprints(self.exact))

    @property
    def exact(self):
        return self.progress_metric == OBJECTIVE

    @property
    def evidence_sha256(self):
        return self._evidence_sha256

    @property
    def contract_hash(self):
        return fingerprint(self.to_dict())

    def hard_valid(self, state):
        """Membership, frozen preparation and canonical identity, without repair."""
        if type(state) is not PilotState or state.preparation_id != self.context.preparation_id:
            return False
        try:
            return (validate_pilot_candidate(state.assignments, self.context.config).valid and
                    PilotState(state.preparation_id, state.assignments).state_id == state.state_id)
        except (ValueError, TypeError, AttributeError):
            return False

    def guard(self, state):
        """A frozen state-only guard. No dependence on parent, P0 or target."""
        if not self.hard_valid(state):
            return False
        sizes = dict.fromkeys(self.context.config.service_ids, 0)
        for assignment in state.assignments:
            sizes[assignment.service_id] += 1
        if any(not self.guard_min_service_size <= size <= self.guard_max_service_size
               for size in sizes.values()):
            return False
        if self.guard_min_lexical_s is not None:
            semantic = measure(self.context, state).S
            return semantic is not None and semantic >= self.guard_min_lexical_s
        return True

    def progress_order(self, state):
        """Return the declared existing scalar, oriented so greater is better."""
        if self.exact:
            _require(self.hard_valid(state), 'TurboMQ requires a hard-valid complete assignment')
            return measure_d(self.context, state)['q']
        values = measure(self.context, state)
        value = getattr(values, self.progress_metric)
        if not _finite(value):
            raise MetricEvidenceError('progress_unavailable', 'Declared progress metric is unavailable')
        return value if self.direction == 'maximize' else -value

    def improves(self, child_q, parent_q):
        if self.exact:
            _require(type(child_q) is Fraction and type(parent_q) is Fraction,
                     'TurboMQ progress operands must be exact Fractions')
            return child_q > parent_q
        _require(_finite(child_q) and _finite(parent_q), 'Progress operands must be finite real scalars')
        return child_q > parent_q and child_q - parent_q >= self.delta

    def to_dict(self):
        record = {'protocol': PROTOCOL, 'schema_version': CONTRACT_SCHEMA,
                'implementation_version': IMPLEMENTATION_VERSION,
                'source_fingerprints': dict(self._sources), 'evidence_sha256': self.evidence_sha256,
                'metric_policy': METRIC_POLICY, 'progress_order': 'oriented_scalar_greater_is_better',
                'guard_policy': 'absolute_state_occupancy_and_optional_lexical_floor',
                'edit_budget_unit': 'cumulative_committed_component_movements',
                'scan_budget_unit': 'candidate_operations_per_confirmed_parent',
                'stop_reasons': list(STOP_REASONS),
                **{name: getattr(self, name) for name in _SPEC_FIELDS}}
        if self.exact:
            record.update(schema_version=D_SCHEMA, implementation_version=OBJECTIVE,
                          objective_version=OBJECTIVE,
                          progress_order='exact_rational_strict_greater_than',
                          guard_policy='absolute_state_entity_occupancy_only',
                          graph_policy='frozen_simple_undirected_entity_edges_unit_weight',
                          K=len(self.context.config.service_ids),
                          service_ids=list(self.context.config.service_ids),
                          selector='maximum-Q_then-minimum-components_then-operation-id-v1')
        return record

    @classmethod
    def from_dict(cls, context, record):
        _require(cls is V3Contract and type(record) is dict,
                 'Only the supported declarative V3 contract can be restored')
        _require(all(name in record for name in _SPEC_FIELDS), 'Missing explicit contract choice')
        contract = cls(context, **{name: record[name] for name in _SPEC_FIELDS})
        # Older journals keep their historical identity and floating c/S rules.
        # Only the explicitly pinned pre-D source set is recognized; never D.
        legacy = legacy_fingerprints()
        old_sources = {name: legacy[name] for name, _ in _source_fingerprints() if name in legacy}
        if not contract.exact and record.get('source_fingerprints') == old_sources:
            object.__setattr__(contract, '_sources', tuple(old_sources.items()))
            object.__setattr__(contract, '_legacy_replay', True)
        # JSON types are part of the certificate: Python equality aliases
        # True/1 and 0/0.0, despite their different canonical encodings/hashes.
        _require(canonical_json(contract.to_dict()) == canonical_json(record),
                 'Contract schema, evidence or implementation mismatch')
        return contract


def require_contract(value):
    """Fail closed on missing/default, subclassed, mutated or unsupported adapters."""
    _require(type(value) is V3Contract, 'An explicit supported V3Contract is required')
    _require(context_record(value.context)['evidence_sha256'] == value.evidence_sha256,
             'Contract evidence changed after construction')
    expected = _source_fingerprints(value.exact)
    if value._legacy_replay and not value.exact:
        legacy = legacy_fingerprints()
        expected = tuple((name, legacy[name]) for name, _ in _source_fingerprints() if name in legacy)
    _require(value._sources == expected, 'Contract implementation changed after construction')
    return value
