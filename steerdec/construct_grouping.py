"""Build a grouping from supplied affinities using the ordinary Maker constructor."""
import hashlib
import json
from pathlib import Path
import sys


def group_from_affinities(source, code, producer_sha256):
    # The caller has verified the pinned Maker source before importing it.
    # The pinned constructor view has an exact member set even when the
    # caller invokes the console entry without the interpreter's -B flag.
    write_disabled = sys.dont_write_bytecode
    sys.path.insert(0, str(code))
    try:
        sys.dont_write_bytecode = True
        import numpy as np
        from global_k62.construct import construct
        from global_k54.common import unique
    finally:
        sys.dont_write_bytecode = write_disabled
        sys.path.pop(0)

    raw = Path(source).read_bytes()
    data = json.loads(raw, object_pairs_hook=unique)
    fields = {"types", "service_count", "affinity", "source_cosine"}
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("Expected types, service_count, affinity and source_cosine")
    types = data["types"]
    if not isinstance(types, list) or not all(isinstance(t, str) and t.strip() == t and t for t in types):
        raise ValueError("types must be a list of nonempty TYPE names")
    if len(set(types)) != len(types):
        raise ValueError("TYPE names must be unique")
    k = data["service_count"]
    if type(k) is not int or not 3 <= k <= min(30, len(types)):
        raise ValueError("service_count must be an integer from 3 to min(30, number of TYPEs)")

    def matrix(key):
        rows = data[key]
        n = len(types)
        if not isinstance(rows, list) or len(rows) != n or not all(
                isinstance(row, list) and len(row) == n for row in rows):
            raise ValueError(f"{key} must be a square matrix on the supplied TYPE order")
        # A mixed numeric array can silently promote JSON booleans to 0 or 1.
        if any(type(value) not in (int, float) for row in rows for value in row):
            raise ValueError(f"{key} entries must be JSON numbers")
        # Distinct large JSON integers can round to the same float64.
        if any(rows[i][j] != rows[j][i] for i in range(n) for j in range(i)):
            raise ValueError(f"{key} must be symmetric")
        try:
            values = np.asarray(rows, dtype=np.float64)
        except OverflowError as exc:
            raise ValueError(f"{key} entries must fit finite float64 values") from exc
        if not np.all(np.isfinite(values)) or not np.array_equal(values, values.T) or np.any(values < 0):
            raise ValueError(f"{key} must be finite, symmetric and nonnegative")
        return values

    affinity = matrix("affinity")
    source_cosine = matrix("source_cosine")
    if np.any(np.diag(affinity) != 0):
        raise ValueError("affinity must have a zero diagonal")
    if np.any(source_cosine > 1):
        raise ValueError("source_cosine values must be in [0, 1]")
    packages = [name.rpartition(".")[0] for name in types]
    labels, _ = construct(affinity, k, source_cosine, packages)
    if (len(labels) != len(types) or any(type(label) is not int for label in labels)
            or set(labels) != set(range(k)) or max(labels.count(i) for i in range(k)) > len(types) // 2):
        raise ValueError("Constructor returned invalid TYPE coverage, occupancy or capacity")
    services = [{"id": f"S{i + 1:02d}", "entities": []} for i in range(k)]
    for name, label in zip(types, labels, strict=True):
        services[label]["entities"].append(name)
    return {
        "operation": "fixed_k_construction",
        "maker_manifest_sha256": producer_sha256,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "type_count": len(types),
        "service_count": k,
        "services": services,
    }


def write_grouping(result, output):
    """Write a new human-readable result without replacing an earlier grouping."""
    body = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        try:
            stream.write(body)
            stream.flush()
        except BaseException:
            stream.close()
            output.unlink()
            raise
