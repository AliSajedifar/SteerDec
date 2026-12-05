"""Fixed-K GANC-inspired objective, two sweeps, then frozen-core attachment.

The normative Task60 specification adapts GANC (arXiv:1105.0974 sections 3/4).
No hierarchy below K, model-order selection, official metrics or size target.
"""
from pathlib import Path
import math
import time
import numpy as np
from global_k54.affinity import canonical, validate
from global_k57.features import calibrate
from .common import *

EPS = 1e-12

def mass(values):
    return math.fsum(float(x) for x in np.asarray(values).flat)

def statistics(a, q, core):
    idx = list(core)
    return mass(a[np.ix_(idx, idx)]), mass(q[idx])

def objective(a, q, cores):
    values = [statistics(a, q, c) for c in cores]
    return math.fsum(i / v if v > 0 else 0.0 for i, v in values)

def merge_gain(ic, vc, id_, vd, cross):
    return (ic + id_ + 2 * cross) / (vc + vd) - ic / vc - id_ / vd

def move_gain(ic, vc, id_, vd, qi, sic, sid):
    return (ic - 2 * sic) / (vc - qi) + (id_ + 2 * sid) / (vd + qi) - ic / vc - id_ / vd

def reconcile(actual, predicted, label):
    require(math.isfinite(actual) and math.isfinite(predicted), 'NONFINITE_' + label)
    require(math.isclose(actual, predicted, rel_tol=1e-10, abs_tol=1e-12), 'DELTA_MISMATCH_' + label)
    return actual - predicted

def attach(cores, zeros, l0, packages, cap):
    """Reference tuples never acquire attached nodes; only total sizes grow."""
    frozen = tuple(sorted(tuple(sorted(c)) for c in cores))
    groups = [list(c) for c in frozen]
    records = []
    for i in zeros:
        choices, excluded = [], []
        for c, ref in enumerate(frozen):
            if len(groups[c]) >= cap:
                excluded.append(c)
                continue
            lex = mass(l0[i, list(ref)]) / len(ref)
            pkg = sum(bool(packages[i]) and packages[i] == packages[j] for j in ref) / len(ref)
            choices.append(dict(core=c, lexical=lex, package=pkg, current_size=len(groups[c]), reference=list(ref)))
        require(bool(choices), 'ATTACHMENT_CAPACITY')
        remaining = list(choices)
        decided = 'ONLY_AVAILABLE_CORE' if len(remaining) == 1 else None
        for rule, key, maximize in [('LEXICAL', 'lexical', True), ('PACKAGE', 'package', True), ('CURRENT_SIZE', 'current_size', False), ('FROZEN_CORE_TUPLE', 'reference', False)]:
            if len(remaining) == 1:
                break
            best = (max if maximize else min)(x[key] for x in remaining)
            remaining = [x for x in remaining if x[key] == best]
            if len(remaining) == 1:
                decided = rule
        chosen = remaining[0]
        groups[chosen['core']].append(i)
        records.append(dict(TYPE_index=i, destination_core=chosen['core'], lexical=chosen['lexical'], package=chosen['package'],
                            support='WEAK_CURRENT_SOURCE_SUPPORT' if chosen['lexical'] > 0 or chosen['package'] > 0 else 'NO_SOURCE_SUPPORT',
                            deciding_rule=decided, available_choices=choices, capacity_exclusions=excluded))
    return groups, dict(frozen_reference_cores=[list(c) for c in frozen], frozen_reference_sha256=digest(frozen),
                       attachment_order=list(zeros), attachments=records, attached_zeros_join_references=False,
                       no_source_support_count=sum(x['support'] == 'NO_SOURCE_SUPPORT' for x in records))

def construct(a, k, l0, packages):
    n = len(a)
    require(a.dtype == np.float64 and a.shape == (n, n), 'FLOAT64_SQUARE_A')
    require(3 <= k <= n and n >= 3, 'VALID_K_DOMAIN')
    require(np.array_equal(a, a.T) and np.all(a >= 0) and np.isfinite(a).all() and np.all(np.diag(a) == 0), 'EXACT_SYMMETRIC_NONNEGATIVE_A')
    require(l0.shape == a.shape and np.isfinite(l0).all() and np.all(l0 >= 0) and len(packages) == n, 'AUXILIARY_SOURCE_INPUT')
    cap = n // 2
    q = a.sum(axis=1)
    active = [int(i) for i in np.flatnonzero(q > 0)]
    zeros = [int(i) for i in np.flatnonzero(q == 0)]
    cores = {i: (i,) for i in active}
    merges, moves, sweeps, flags, seeds = [], [], [], [], []
    zero_stop = False
    initial_j = objective(a, q, cores.values())
    if len(active) >= k:
        # Core slots retain their original canonical index; cross updates add
        # nonnegative blocks and never subtract or alter A.
        cross = a.copy()
        internal = {i: 0.0 for i in active}
        volume = {i: float(q[i]) for i in active}
        while len(cores) > k:
            ids = sorted(cores, key=lambda c: cores[c])
            ix = np.asarray(ids)
            size = np.asarray([len(cores[c]) for c in ids])
            ii = np.asarray([internal[c] for c in ids])
            vv = np.asarray([volume[c] for c in ids])
            xx = cross[np.ix_(ix, ix)]
            upper = np.triu(np.ones(xx.shape, dtype=bool), 1)
            fits = upper & ((size[:, None] + size[None, :]) <= cap)
            positive = upper & (xx > 0)
            eligible = fits & positive
            forced = not np.any(eligible)
            if forced:
                eligible = fits
            require(np.any(eligible), 'MERGE_CAPACITY_EXISTS')
            gains = (ii[:, None] + ii[None, :] + 2 * xx) / (vv[:, None] + vv[None, :]) - ii[:, None] / vv[:, None] - ii[None, :] / vv[None, :]
            best = np.max(gains[eligible])
            # Rows and columns follow canonical core tuples, so first exact tie
            # is precisely the required lexicographically ordered tuple pair.
            row, col = np.argwhere(eligible & (gains == best))[0]
            c, d = ids[int(row)], ids[int(col)]
            before = objective(a, q, cores.values())
            left, right = cores[c], cores[d]
            direct_x = mass(a[np.ix_(list(left), list(right))])
            reconcile(direct_x, float(cross[c, d]), 'CROSS')
            gain = float(gains[row, col])
            joined = tuple(sorted(left + right))
            for e in ids:
                if e != c and e != d:
                    cross[c, e] = cross[e, c] = math.fsum((float(cross[c, e]), float(cross[d, e])))
            cores[c] = joined
            del cores[d]
            internal[c], volume[c] = statistics(a, q, joined)
            del internal[d], volume[d]
            after = objective(a, q, cores.values())
            residual = reconcile(after - before, gain, 'MERGE')
            merges.append(dict(left=list(left), right=list(right), result=list(joined), gain=gain, J_before=before, J_after=after, residual=residual,
                               cross_mass=direct_x, status='FORCED_ZERO_CROSS_MERGE' if forced else 'POSITIVE_CROSS_MERGE',
                               cap_ineligible_positive_pairs=int(np.count_nonzero(positive & ~fits)),
                               positive_cross_existed_but_cap_ineligible=bool(forced and np.any(positive))))
        merged_j = objective(a, q, cores.values())
        for sweep in range(1, 3):
            count = 0
            for i in active:
                c = next(c for c in sorted(cores) if i in cores[c])
                if len(cores[c]) <= 1:
                    continue
                ic, vc = statistics(a, q, cores[c])
                sic = mass(a[i, list(cores[c])])
                donor = tuple(j for j in cores[c] if j != i)
                remaining_v = vc - float(q[i])
                # Recompute affected sums directly when subtraction loses
                # positive volume; never substitute an epsilon denominator.
                direct_donor = statistics(a, q, donor)
                recomputed = remaining_v <= 0
                require(direct_donor[1] > 0, 'ACTIVE_DONOR_POSITIVE_VOLUME')
                candidates = []
                for d in sorted(cores, key=lambda c: cores[c]):
                    if d == c or len(cores[d]) >= cap:
                        continue
                    sid = mass(a[i, list(cores[d])])
                    if sid <= 0:
                        continue
                    id_, vd = statistics(a, q, cores[d])
                    gain = (direct_donor[0] / direct_donor[1] + (id_ + 2 * sid) / (vd + q[i]) - ic / vc - id_ / vd) if recomputed else move_gain(ic, vc, id_, vd, q[i], sic, sid)
                    require(math.isfinite(gain), 'FINITE_MOVE_GAIN')
                    candidates.append((float(gain), cores[d], d))
                if not candidates:
                    continue
                gain, dest_tuple, d = min(candidates, key=lambda x: (-x[0], x[1]))
                if gain <= EPS:
                    continue
                before = objective(a, q, cores.values())
                from_tuple = cores[c]
                cores[c] = donor
                cores[d] = tuple(sorted(cores[d] + (i,)))
                after = objective(a, q, cores.values())
                moves.append(dict(sweep=sweep, TYPE_index=i, donor_before=list(from_tuple), destination_before=list(dest_tuple), gain=gain,
                                  J_before=before, J_after=after, residual=reconcile(after - before, gain, 'MOVE'), donor_direct_recovery=recomputed))
                count += 1
            sweeps.append(dict(sweep=sweep, moves=count, J=objective(a, q, cores.values())))
            if count == 0:
                zero_stop = True
                break
    else:
        flags.append('INSUFFICIENT_ACTIVE_SUPPORT')
        if not active:
            flags.append('NO_HYBRID_AFFINITY_SUPPORT')
        seeds = zeros[:k - len(active)]
        cores.update({i: (i,) for i in seeds})
        zeros = zeros[len(seeds):]
        merged_j = initial_j
    refined_j = objective(a, q, cores.values())
    groups, attachment = attach(cores.values(), zeros, l0, packages, cap)
    vector = [None] * n
    for c, group in enumerate(groups):
        for i in group:
            require(vector[i] is None, 'UNIQUE_TYPE')
            vector[i] = c
    final = canonical(vector)
    sizes = validate(final, n)
    require(len(sizes) == k and max(sizes) <= cap and None not in vector, 'EXACT_K_COVERAGE_CAP')
    final_groups = [tuple(i for i, c in enumerate(final) if c == g) for g in range(k)]
    final_j = objective(a, q, final_groups)
    reconcile(final_j, refined_j, 'ZERO_ATTACHMENT_OBJECTIVE')
    group_stats = []
    for g, core in enumerate(final_groups):
        i, v = statistics(a, q, core)
        boundary = mass(a[np.ix_(list(core), [j for j in range(n) if j not in core])])
        reconcile(v, i + boundary, 'GROUP_VOLUME')
        group_stats.append(dict(service=g, n=len(core), I_A=i, V_A=v, boundary_A=boundary, normalized_association=i / v if v > 0 else None))
    for row in attachment['attachments']:
        row['final_service'] = final[row['TYPE_index']]
    trace = dict(objective='sum I_A/V_A over positive-volume groups', EPS=EPS, cap=cap, active_TYPE_indices=active,
                 zero_A_TYPE_indices=[int(i) for i in np.flatnonzero(q == 0)], fixed_q_sha256=sha(q.tobytes()),
                 initial_core_count=len(active), final_core_count=k, zero_only_seed_indices=seeds, flags=flags,
                 merges=merges, merge_count=len(merges), merge_gain_counts={label:sum((x['gain'] > 0 if label == 'positive' else x['gain'] < 0 if label == 'negative' else x['gain'] == 0) for x in merges) for label in ('positive','zero','negative')},
                 forced_zero_cross_merges=sum(x['status'] == 'FORCED_ZERO_CROSS_MERGE' for x in merges),
                 refinement_moves=moves, refinement_sweeps=sweeps, actual_zero_move_stop=zero_stop, refinement_budget=2,
                 J_initial=initial_j, J_merged=merged_j, J_refined=refined_j, J_final=final_j,
                 merge_delta_residual=reconcile(merged_j-initial_j,math.fsum(x['gain'] for x in merges),'MERGE_TOTAL'),
                 move_delta_residual=reconcile(refined_j-merged_j,math.fsum(x['gain'] for x in moves),'MOVE_TOTAL'),
                 attachment=attachment, final_group_statistics=group_stats,
                 zero_volume_groups=sum(x['V_A'] == 0 for x in group_stats), zero_internal_A_groups=sum(x['I_A'] == 0 for x in group_stats),
                 normalized_cut=(k-final_j) if all(x['V_A'] > 0 for x in group_stats) else None)
    return final, trace

def build(source, vocabulary, calibration, terms, k, directory, config_hash, a, features, feature_seconds):
    directory = Path(directory)
    require(read(directory/'K_DECISION.json') == k and read(directory/'TERM_DECISIONS.json') == terms, 'PERSISTED_DECISIONS_REQUIRED')
    require(not (directory/'CONSTRUCTION_INTENT.json').exists(), 'INTERRUPTED_CONSTRUCTION_INSPECTION_REQUIRED')
    save(directory/'CONSTRUCTION_INTENT.json', dict(started_UTC=now(), K_decision_sha256=digest(k), term_decisions_sha256=digest(terms), calibration_sha256=digest(calibration), config_sha256=config_hash))
    tick = time.perf_counter()
    prepared = read(directory/'PREPARED_A.json')
    a_hash = sha(a.tobytes())
    require(a_hash == prepared['features']['A']['sha256'] == features['A']['sha256'], 'CONSTRUCT_EXACT_PRE_K_A')
    recovery_tick = time.perf_counter()
    _, l0, recovered = calibrate(source, vocabulary)
    require(recovered == calibration and sha(l0.tobytes()) == calibration['L_source']['sha256'], 'EXACT_SOURCE_L0')
    recovery_seconds = time.perf_counter() - recovery_tick
    packages = [r['package'] if isinstance(r['package'],str) and r['package'] else None for r in source['semantic']]
    require([r['type_id'] for r in source['semantic']] == source['type_ids'], 'PACKAGE_SOURCE_ORDER')
    final, trace = construct(a, k['chosen_K'], l0, packages)
    require(sha(a.tobytes()) == a_hash, 'A_UNCHANGED')
    sizes = validate(final, source['N'])
    code_hashes = {p.name:sha(p.read_bytes()) for p in sorted(Path(__file__).parent.glob('*.py'))}
    receipt = dict(version=VERSION, features=features, feature_seconds=feature_seconds, prepared_A_sha256=digest(prepared),
                   A_prepared_before_K=True, A_recomputed_after_K=False, L0_sha256=sha(l0.tobytes()), L0_recovered_by_unchanged_calibrate=True,
                   L0_recovery_seconds=recovery_seconds, package_mapping=packages, package_mapping_sha256=digest(packages),
                   package_provenance='Authenticated source.semantic.package from exact PACKAGE declaration records in global_k54.source.prepare',
                   construction=trace, constructor_executions=1, refinement_executions=1 if len(trace['active_TYPE_indices'])>=k['chosen_K'] else 0,
                   final_baselines=1, alternative_candidates=0, official_metric_evaluations=0, code_sha256=code_hashes,
                   total_seconds=time.perf_counter()-tick, completed_UTC=now())
    bindings = dict(version=VERSION, source_features_sha256=digest(source), source_binding=source['source_binding'], descriptor_sha256=source['descriptor_sha256'],
                    D_sha256=source['D_sha256'], type_order_sha256=digest(source['type_ids']), method_config_sha256=config_hash, K_origin=k['origin'],
                    K_decision_sha256=digest(k), term_decisions_sha256=digest(terms), calibration_sha256=digest(calibration), vocabulary_sha256=digest(vocabulary),
                    A_sha256=a_hash, L0_sha256=sha(l0.tobytes()), package_mapping_sha256=digest(packages), code_sha256=code_hashes,
                    construction_receipt_sha256=digest(receipt), export_status='BASELINE_EXPORT_ONLY', consumer_validation_status='NOT_RUN')
    baseline = dict(**bindings, N=source['N'], type_order=source['type_ids'], canonical_assignment=final, canonical_partition_hash=digest(final),
                    chosen_K=k['chosen_K'], occupied_K=len(sizes), sizes=sorted(sizes), sizes_in_service_order=sizes, completed_UTC=now())
    export = dict(**bindings, type_order=source['type_ids'], assignment=[dict(entity_id=t,service_id=f'S{final[i]+1:02d}') for i,t in enumerate(source['type_ids'])],
                  services=[dict(id=f'S{i+1:02d}',name=f'Service {i+1:02d}',TYPE_count=n) for i,n in enumerate(sizes)],
                  chosen_K=k['chosen_K'], occupied_K=len(sizes), canonical_partition_hash=digest(final))
    save(directory/'CONSTRUCTION_RECEIPT.json',receipt)
    save(directory/'BASELINE.json',baseline)
    save(directory/'BASELINE_EXPORT.json',export)
    seal = dict(status='SEALED_BEFORE_EVALUATION', sealed_UTC=now(), baseline_sha256=digest(baseline), export_sha256=digest(export), construction_sha256=digest(receipt),
                K_decision_sha256=digest(k), term_decisions_sha256=digest(terms), calibration_sha256=digest(calibration), source_features_sha256=digest(source),
                A_sha256=a_hash, L0_sha256=sha(l0.tobytes()), code_sha256=code_hashes, canonical_partition_hash=digest(final), official_metrics_computed=False)
    save(directory/'FINAL_SEAL.json',seal)
    return baseline,seal
