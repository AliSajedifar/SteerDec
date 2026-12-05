"""Small best-effort timings at changed seams; never decision inputs."""
from contextlib import contextmanager
from math import isfinite
from time import perf_counter


def tick():
    try:
        value = perf_counter()
        return value if isinstance(value, (int, float)) and isfinite(value) else None
    except Exception:
        return None


def elapsed(start):
    end = tick()
    return None if start is None or end is None or end < start else end - start


@contextmanager
def span(target, name, *, nested_in):
    start = tick()
    try:
        yield
    finally:
        # Instrumentation failures cannot replace the operation's result/error.
        try:
            seconds = elapsed(start)
            target.setdefault('timing_spans', {})[name] = dict(
                seconds=seconds, status='MEASURED' if seconds is not None else 'UNAVAILABLE',
                scope='inclusive', nested_in=nested_in,
                aggregation='Do not add to its enclosing timer; latest invocation only.')
        except Exception:
            pass
