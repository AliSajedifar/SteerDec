"""Default-off static-site-weighted representation, distinct from historical D.

No extraction, diagnostic gates, coefficient search, runtime traffic inference,
or default-controller integration. Closed lexical records are inputs, not rules
to modify. See the frozen development protocol.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from .pilot_contracts import PilotConfig, PilotState
from .v3_contract import require_contract, context_record
from .v3_turbomq import canonical_json, fingerprint

VERSION = 'static-site-weighted-turbomq-development-v1'
PROTOCOL_SHA256 = '2eef3262663cb4852eaf6e4b09713180b6abbdbd72f4dc7bb0698e1645c93464'
ORIGINS = ('legacy_resolved_receiver', 'new_direct_lexical_declaration')
LEXICAL_VERSION = 'steerdec-qualified-calls-lexical-direct-enrichment-v2'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


@dataclass(frozen=True)
class ClosedCallSites:
    """Read an authenticated frozen artifact, without importing its extractor."""
    serialized: str

    @property
    def identity(self): return hashlib.sha256(self.serialized.encode('utf-8')).hexdigest()

    def to_dict(self): return json.loads(self.serialized)


@dataclass(frozen=True)
class WeightedGraph:
    config: PilotConfig
    preparation_id: str
    weighted_edges: tuple
    manifest_json: str

    def __post_init__(self):
        config = PilotConfig.from_dict(self.config.to_dict())
        edges = tuple(tuple(e) for e in self.weighted_edges)
        require(bool(edges) and all(len(e) == 3 and e[0] in config.entity_ids and
            e[1] in config.entity_ids and e[0] < e[1] and type(e[2]) is int and e[2] > 0
            for e in edges), 'positive_integer_nonself_weighted_edges_required')
        require(tuple(sorted(edges)) == edges and len({e[:2] for e in edges}) == len(edges),
                'canonical_unique_weighted_edges_required')
        data = json.loads(self.manifest_json)
        require(data['version'] == VERSION and data['preparation_id'] == self.preparation_id
            and data['configuration'] == config.to_dict() and
            tuple((r['a'], r['b'], r['weight']) for r in data['edges']) == edges,
            'weighted_graph_manifest_mismatch')
        object.__setattr__(self, 'config', config)
        object.__setattr__(self, 'weighted_edges', edges)

    @property
    def edges(self): return tuple((a, b) for a, b, _ in self.weighted_edges)

    @property
    def context_id(self): return fingerprint(json.loads(self.manifest_json))

    def to_dict(self): return json.loads(self.manifest_json)


def build_graph(old_context, lexical):
    """One source-only union/weight rule. No assignments or outcome arguments."""
    require(type(lexical) is ClosedCallSites, 'closed_lexical_view_required')
    old = context_record(old_context)
    view = lexical.to_dict()
    require(view['version'] == LEXICAL_VERSION and
        view['preparation_id'] == old_context.preparation_id and
        view['entity_ids'] == list(old_context.config.entity_ids), 'source_universe_mismatch')
    old_edges = set(old_context.edges)
    added, seen, locations, self_ids = set(), {}, {}, []
    sites = defaultdict(lambda: {origin: [] for origin in ORIGINS})
    ignored = Counter()
    for record in view['records']:
        obs = record['observation']; oid = obs['observation_id']
        require(type(oid) is str and bool(oid), 'site_identity_required')
        binding = canonical_json(record)
        if oid in seen:
            require(seen[oid] == binding, 'conflicting_duplicate_site_identity')
            continue
        seen[oid] = binding
        if record.get('status') != 'included':
            ignored[record.get('reason', 'not_included')] += 1
            continue
        origin = record.get('origin')
        require(origin in ORIGINS and obs['kind'] == 'qualified_invocation', 'accepted_qualified_origin_required')
        require(obs['status'] == ('resolved' if origin == ORIGINS[0] else 'unresolved'), 'origin_status_mismatch')
        require(origin != ORIGINS[0] or obs['target_id'] == record['target_id'], 'legacy_target_changed')
        a, b = obs['source_id'], record['target_id']
        require(a in view['entity_ids'] and b in view['entity_ids'], 'eligible_internal_pair_required')
        location = (obs['source_path'], obs['span']['start_offset'], obs['span']['end_offset'])
        require(location not in locations, 'duplicate_invocation_location')
        locations[location] = oid
        if a == b:
            self_ids.append(oid)
            continue
        pair = tuple(sorted((a, b)))
        sites[pair][origin].append(oid)
        if origin == ORIGINS[1]: added.add(pair)
    union = old_edges | added
    require(set(sites) <= union, 'counted_legacy_pair_missing_from_original_graph')
    rows = []
    for a, b in sorted(union):
        origins = sites[a, b]
        count = sum(len(ids) for ids in origins.values())
        rows.append({'a': a, 'b': b, 'weight': max(1, count), 'static_site_count': count,
            'original_structural_edge': (a, b) in old_edges,
            'new_direct_pair': (a, b) in added,
            'site_ids_by_origin': {o: sorted(ids) for o, ids in origins.items()}})
    manifest = {'version': VERSION, 'protocol_sha256': PROTOCOL_SHA256,
        'preparation_id': old_context.preparation_id, 'configuration': old_context.config.to_dict(),
        'old_context_id': old_context.context_id, 'old_evidence_sha256': old['evidence_sha256'],
        'old_edges': [list(e) for e in sorted(old_edges)], 'lexical_view_id': lexical.identity,
        'lexical_input_sha256': view['input_sha256'], 'edges': rows,
        'self_site_ids_excluded_from_graph': sorted(self_ids), 'ignored_records': dict(ignored),
        'weight_rule': 'max(1,distinct_qualified_site_IDs_across_both_origins_and_directions)',
        'old_edge_count': len(old_edges), 'union_edge_count': len(rows),
        'total_edge_weight': sum(r['weight'] for r in rows),
        'legacy_semantics': 'receiver/top owner retained, not newly certified direct implementation',
        'runtime_frequency': False, 'new_sites_selected_by_outcomes': False}
    return WeightedGraph(old_context.config, old_context.preparation_id,
        tuple((r['a'], r['b'], r['weight']) for r in rows), canonical_json(manifest))


def measure_weighted(graph, state):
    """Complete weighted edge traversal, including effects outside the focus."""
    require(type(state) is PilotState and state.preparation_id == graph.preparation_id,
            'weighted_state_preparation_mismatch')
    checked = PilotState.from_candidate(graph.preparation_id, state.assignments, graph.config)
    require(checked.state_id == state.state_id, 'weighted_state_identity_mismatch')
    owners = {a.entity_id: a.service_id for a in state.assignments}
    counts = {s: {'L': 0, 'B': 0, 'entities': 0} for s in graph.config.service_ids}
    for s in owners.values(): counts[s]['entities'] += 1
    cut_weight = 0
    for a, b, weight in graph.weighted_edges:
        sa, sb = owners[a], owners[b]
        if sa == sb: counts[sa]['L'] += weight
        else:
            counts[sa]['B'] += weight; counts[sb]['B'] += weight
            cut_weight += weight
    for row in counts.values():
        row['volume'] = 2 * row['L'] + row['B']
        row['CF'] = Fraction(2 * row['L'], row['volume']) if row['L'] else Fraction(0)
    total = sum(w for _, _, w in graph.weighted_edges)
    require(sum(r['L'] for r in counts.values()) + cut_weight == total and
        sum(r['B'] for r in counts.values()) == 2 * cut_weight and
        sum(r['volume'] for r in counts.values()) == 2 * total, 'weighted_bookkeeping_failure')
    return {'objective_version': VERSION, 'K': len(counts), 'total_edge_weight': total,
        'crossing_weight': cut_weight, 'services': counts,
        'q': sum((r['CF'] for r in counts.values()), Fraction(0))}


def verify_weighted_endpoint(graph, state):
    """Independent set/volume calculation on a complete assignment."""
    total = Fraction(0)
    for service in graph.config.service_ids:
        owned = {a.entity_id for a in state.assignments if a.service_id == service}
        volume = sum(w * (int(a in owned) + int(b in owned)) for a, b, w in graph.weighted_edges)
        retained = sum(2 * w for a, b, w in graph.weighted_edges if a in owned and b in owned)
        if volume: total += Fraction(retained, volume)
    return total


def improves(child, parent):
    require(type(child) is Fraction and type(parent) is Fraction, 'exact_fraction_operands_required')
    return child > parent


@dataclass(frozen=True)
class WeightedContract:
    base: object
    graph: WeightedGraph
    enabled: bool = False
    fresh_campaign: str | None = None
    search_profile: object = None

    def __post_init__(self):
        require(self.enabled is True, 'experimental_weighted_opt_in_required')
        require(self.fresh_campaign in (None,'steerdec-frozen-six-project-from-p0-seed1730-r1','steerdec-six-uniform-fqn-p0-seed1730-r2','veriarch-six-uniform-fqn-p0-seed1730-r2-final-v1'), 'known_fresh_schedule_required')
        from .search_profile import SearchProfile
        require(self.search_profile is None or type(self.search_profile) is SearchProfile, 'immutable_search_profile_required')
        base = require_contract(self.base)
        require(base.exact and base.guard_min_lexical_s is None and base.delta is None,
                'original_exact_D_without_S_floor_required')
        data = self.graph.to_dict()
        require(data['old_evidence_sha256'] == base.evidence_sha256 and
            data['configuration'] == base.context.config.to_dict() and
            self.graph.preparation_id == base.context.preparation_id, 'original_contract_binding_mismatch')

    @property
    def context(self): return self.graph

    @property
    def edit_budget(self): return self.base.edit_budget

    @property
    def scan_limit(self): return self.base.scan_limit

    @property
    def commit_limit(self): return (self.search_profile.rounds if self.search_profile else 15) if self.fresh_campaign else min(3, self.base.commit_limit)

    @property
    def focus_count(self):return self.search_profile.focus_size if self.search_profile else 6

    def hard_valid(self, state): return self.base.hard_valid(state)

    def guard(self, state): return self.base.guard(state)

    def progress_order(self, state):
        require(self.hard_valid(state), 'hard_valid_weighted_state_required')
        return measure_weighted(self.graph, state)['q']

    def improves(self, child, parent): return improves(child, parent)

    def to_dict(self):
        names = ('weighted_representation.py', 'weighted_pilot.py')
        return {'schema': VERSION + '-contract', 'objective_version': VERSION,
            'protocol_sha256': PROTOCOL_SHA256, 'weighted_context_id': self.graph.context_id,
            'old_contract_hash': self.base.contract_hash, 'old_contract': self.base.to_dict(),
            'implementation_sha256': {n: hashlib.sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in names},
            'direction': 'maximize', 'gain_rule': 'exact_child_Q_w_strictly_greater_than_current_Q_w',
            'diagnostic_gates': [], 'S_floor': None, 'edit_budget': self.edit_budget,
            'scan_limit': self.scan_limit, 'commit_limit': self.commit_limit,
            'decision_opportunities': self.commit_limit if self.fresh_campaign else 3, 'focus_count': self.focus_count, 'default_enabled': False,
            **({'search_profile':self.search_profile.record()} if self.search_profile else {}),
            **({'fresh_allowance_campaign':self.fresh_campaign} if self.fresh_campaign else {})}

    @property
    def contract_hash(self): return fingerprint(self.to_dict())
