"""Opt-in exact-method pair-statistic cache; the reference core remains unchanged."""
import math
import time
from itertools import combinations
from va.common import require
from . import core

ENGINE = 'cached-v1'
CONTRACT = 'VA-B6-EXACT-PAIR-CACHE-1'


class PairCache:
    """One graph/cap per instance. Only current immutable group pairs are retained."""
    def __init__(self, graph, cap, counters=None):
        self.graph = graph; self.cap = cap; self.rows = {}; self.previous = ()
        self.counters = counters if counters is not None else {}
        self.counters.update(pair_scans=0, cache_hits=0, cache_misses=0, retired_entries=0,
                             edge_operand_visits=0, degree_operand_visits=0,
                             max_cache_entries=0, max_current_candidates=0,
                             cache_entry_bound=len(graph['nodes']) * (len(graph['nodes']) - 1) // 2)

    def choose(self, groups):
        groups = core.canonical(groups); W = self.graph['W']
        require(W > 0, 'UNSUPPORTED_ZERO_CALL_AFFINITY')
        current = set(groups)
        # Retire only pairs touching removed groups. No stale positive edge can
        # influence a later zero-edge fallback; cache never spans two builds.
        for retired in set(self.previous) - current:
            for other in self.previous:
                if retired == other:
                    continue
                key = (retired, other) if retired < other else (other, retired)
                if self.rows.pop(key, None) is not None:
                    self.counters['retired_entries'] += 1
        self.previous = groups
        choices = []
        for A, B in combinations(groups, 2):
            self.counters['pair_scans'] += 1
            if len(A) + len(B) > self.cap:
                continue
            key = (A, B); row = self.rows.get(key)
            if row is None:
                # These are the exact reference expressions and operand orders.
                # In particular, do not add already-rounded cluster statistics.
                E = math.fsum(self.graph['edges'].get(tuple(sorted((u, v))), 0) for u in A for v in B)
                DA = math.fsum(self.graph['degree'][u] for u in A)
                DB = math.fsum(self.graph['degree'][u] for u in B)
                row = dict(A=A, B=B, E=E, gain=E/W - DA*DB/(2*W*W), mass=len(A)+len(B))
                self.rows[key] = row
                self.counters['cache_misses'] += 1
                self.counters['edge_operand_visits'] += len(A) * len(B)
                self.counters['degree_operand_visits'] += len(A) + len(B)
            else:
                self.counters['cache_hits'] += 1
            choices.append(row)
        self.counters['max_cache_entries'] = max(self.counters['max_cache_entries'], len(self.rows))
        self.counters['max_current_candidates'] = max(self.counters['max_current_candidates'], len(choices))
        require(len(self.rows) <= self.counters['cache_entry_bound'], 'CACHE_ENTRY_BOUND')
        require(choices, 'NO_LEGAL_MERGE')
        positive = [r for r in choices if r['E'] > 0]; pool = positive or choices
        peak = max(r['gain'] for r in pool)
        tied = [r for r in pool if r['gain'] >= peak - core.EPS]
        result = min(tied, key=lambda r: (r['mass'], r['A'], r['B']))
        return dict(result, positive_edge_preferred=bool(positive), legal_pairs=len(choices),
                    eligible_pairs=len(pool), tie_candidates=len(tied), maximum_gain=peak)


def build(nodes, pairs, typed, cap, *, timeout_seconds=120, diagnostics=None):
    """Byte-identical successful banks; timing/progress exists only in diagnostics."""
    start = time.monotonic()
    receipt = diagnostics if diagnostics is not None else {}
    receipt.update(engine=ENGINE, contract=CONTRACT, status='ENTERED_OUTCOME_UNKNOWN',
                   timeout_seconds=timeout_seconds, last_completed_merge=0, working_clusters=None,
                   memory_scope='Current pair rows bounded by N*(N-1)/2; keys reference canonical group tuples. No cross-build cache; no measured RSS claim.')
    try:
        require(cap == len(nodes)//2 and len(nodes) >= 12, 'UNSUPPORTED_PROFILE')
        graph = core.affinity(nodes, pairs); require(graph['W'] > 0, 'UNSUPPORTED_ZERO_CALL_AFFINITY')
        groups, deferred, audit = core.attach(graph, typed, cap)
        require(len(groups) >= 12 and all(1 <= len(g) <= cap for g in groups), 'UNSUPPORTED_WORKING_CLUSTERS')
        initial = groups; merges = []; cuts = []; cache = PairCache(graph, cap, receipt)
        receipt['working_clusters'] = len(groups)
        while True:
            require(time.monotonic()-start <= timeout_seconds, 'CPU_BUILD_DEADLINE')
            if len(groups) in core.KS:
                cuts.append(core.finish_cut(groups, deferred, audit, cap, graph, len(merges)))
            if len(groups) == 3:
                break
            require(len(merges) < len(nodes)-3, 'MERGE_BUDGET')
            row = cache.choose(groups); merged = tuple(sorted(row['A']+row['B']))
            groups = core.canonical([g for g in groups if g not in (row['A'], row['B'])]+[merged])
            merges.append(dict(row, step=len(merges)+1, resulting_cluster=merged, remaining_clusters=len(groups)))
            receipt.update(last_completed_merge=len(merges), working_clusters=len(groups))
        cuts.sort(key=lambda r: r['K'])
        require([r['K'] for r in cuts] == list(core.KS), 'COMPLETE_K_BANK')
        receipt['status'] = 'COMPLETE'
        return dict(initial_working_clusters=initial, isolates=audit, deferred=deferred,
                    W=graph['W'], merges=merges, cuts=cuts,
                    hierarchy_scope='CALL_CONNECTED_SKELETON_WITH_ATTACHED_ISOLATES; FULL_CUTS_MAY_BE_NON_NESTED')
    except BaseException as exc:
        receipt.update(status='TIMEOUT' if str(exc) == 'CPU_BUILD_DEADLINE' else 'FAILED',
                       error_type=type(exc).__name__, error=str(exc),
                       progress_role='Observed progress only; no certified partial bank or resume checkpoint')
        raise
    finally:
        receipt['wall_seconds'] = time.monotonic() - start
