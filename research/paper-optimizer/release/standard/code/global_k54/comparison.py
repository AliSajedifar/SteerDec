"""Saved-output reporting only; no construction decisions."""
from .common import EPS,METRICS

def full_row(r):
 r=dict(r);r['largest_TYPEs']=max(r['sizes']);r['top_two_TYPEs']=sum(sorted(r['sizes'],reverse=True)[:2]);return r
def dominates(a,b):
 ds=[(a[m]-b[m])*(1 if m=='SM' else -1) for m in METRICS];return min(ds)>=-EPS and max(ds)>EPS

RATIOS = ('Static_ICP', 'NED_5_20', 'NED_R', 'largest_share', 'top_two_share')


FIELDS = METRICS + ('K', 'R', 'B', 'T', 'largest_TYPEs', 'top_two_TYPEs', 'largest_share', 'top_two_share')


def magnitude(a, b, field):
    delta = b - a
    direction = 1 if field == 'SM' else -1
    neutral = field in ('K', 'T')
    outcome = 'UNCHANGED' if abs(delta) <= EPS else ('INCREASE' if delta > 0 else 'DECREASE') if neutral else 'FAVORABLE' if delta * direction > 0 else 'UNFAVORABLE'
    return dict(A=a, B=b, signed_delta=delta, outcome=outcome,
        relative_change_percent=100 * delta / a if a > 0 else None,
        relative_percentage_note='100*(B-A)/A' if a > 0 else 'N/A: reference A is zero or negative',
        **({'percentage_point_change': 100 * delta} if field in RATIOS else {}))


def changes(a, b):
    a, b = full_row(a), full_row(b)
    result = dict(reference_A=a, current_B=b, fields={m: magnitude(a[m], b[m], m) for m in FIELDS},
        sorted_group_sizes=dict(A=a['sizes'], B=b['sizes']), B_officially_dominates_A=dominates(b, a), A_officially_dominates_B=dominates(a, b),
        four_metric_families=['SM', 'ICP', 'IFN', 'NED (fixed and relative views)'])
    result['IFN_explanation'] = dict(R_A=a['R'], R_B=b['R'], K_A=a['K'], K_B=b['K'],
        denominator_only=a['R'] == b['R'] and a['K'] != b['K'],
        exact_multiplicative_ratio=(b['R']/a['R'])*(a['K']/b['K']) if a['R'] > 0 and b['R'] > 0 else None,
        formula='IFN_B/IFN_A = (R_B/R_A)*(K_A/K_B) for positive R; no additive attribution')
    return result


def optimal_overlap(matrix):
    # Rectangular contingency, padded to square; Hungarian minimum-cost potentials.
    n = max(len(matrix), len(matrix[0]))
    cost = [[-matrix[i][j] if i < len(matrix) and j < len(matrix[0]) else 0 for j in range(n)] for i in range(n)]
    u, v, p, way = [0]*(n+1), [0]*(n+1), [0]*(n+1), [0]*(n+1)
    for i in range(1, n+1):
        p[0], j0 = i, 0
        mins, used = [float('inf')]*(n+1), [False]*(n+1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], float('inf'), 0
            for j in range(1, n+1):
                if not used[j]:
                    cur = cost[i0-1][j-1] - u[i0] - v[j]
                    if cur < mins[j]:
                        mins[j], way[j] = cur, j0
                    if mins[j] < delta:
                        delta, j1 = mins[j], j
            for j in range(n+1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    mins[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    alignment = [(p[j]-1, j-1) for j in range(1, n+1) if p[j]-1 < len(matrix) and j-1 < len(matrix[0])]
    return sum(matrix[i][j] for i, j in alignment), [dict(primary_group=i, repeat_group=j, overlap=matrix[i][j]) for i, j in alignment]


def compare_vectors(a, b):
    assert len(a) == len(b)
    mat = [[0]*len(set(b)) for _ in set(a)]
    for i, j in zip(a, b):
        mat[i][j] += 1
    comb = lambda n: n*(n-1)//2
    same = sum(comb(x) for row in mat for x in row)
    sa = sum(comb(sum(row)) for row in mat)
    sb = sum(comb(sum(row[j] for row in mat)) for j in range(len(mat[0])))
    expected = sa*sb/comb(len(a))
    denominator = .5*(sa+sb)-expected
    ari = (same-expected)/denominator if denominator else 1.0
    overlap, alignment = optimal_overlap(mat)
    return dict(exact_complete_membership=a == b, K_equal=len(set(a)) == len(set(b)), ARI=ari,
        minimum_aligned_TYPE_moves=len(a)-overlap, changed_unordered_comembership_pairs=sa+sb-2*same,
        optimal_cluster_label_alignment=alignment)


