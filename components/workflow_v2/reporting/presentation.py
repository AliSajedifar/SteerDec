"""Report-only Task66 policy. Outcome tolerance is deliberately independent."""
from fractions import Fraction

EPS = 1e-12
PERCENT_DENOMINATOR = 1e-9
METRICS = ('SM', 'Static_ICP', 'IFN', 'NED_5_20', 'NED_R')
RATIOS = {'Static_ICP', 'NED_5_20', 'NED_R'}
VERSION = 'steerdec-delta-presentation-v2'


def metric(name, before, after):
    if before is None or after is None:
        return dict(before=before, after=after, signed=None, percentage_points=None,
                    relative_percent=None, relative_percent_reason='NO_NUMERIC_COMPARISON')
    delta = after - before
    reason = ('NEAR_ZERO_REFERENCE' if abs(before) < PERCENT_DENOMINATOR else
              'SIGN_CROSSING' if before * after < 0 else
              'NONPOSITIVE_SM_REFERENCE' if name == 'SM' and before <= 0 else None)
    return dict(before=before, after=after, signed=delta,
                percentage_points=100 * delta if name in RATIOS else None,
                relative_percent=None if reason else 100 * delta / before,
                relative_percent_reason=reason)


def difference(before, after):
    return dict(Q_exact=str(Fraction(after['Q_exact']) - Fraction(before['Q_exact'])),
                moved_TYPEs=sorted(e for e in before['assignment'] if before['assignment'][e] != after['assignment'][e]),
                K=after['K'] - before['K'],
                metrics={k: metric(k, before['official'][k], after['official'][k]) for k in METRICS})
