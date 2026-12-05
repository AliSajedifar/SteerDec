"""Registered method parameters; independent of a selected dataset or model answer."""
K_MIN = 3
K_MAX = 9
INITIALIZER_STARTS = 3
R2_STARTS = 45
ROUNDS = 15
MOVEMENTS = 15
FOCUS = 6
EXCLUDED_SETS = 10
CONTEXT = 32768
INITIALIZER_RESERVE = 4096
R2_RESERVE = 2048


def row_cap(k):
    if type(k) is not int or not K_MIN <= k <= K_MAX:
        raise ValueError('REGISTERED_K_RANGE_REQUIRED')
    return max(220, 41 * (k - 1))
