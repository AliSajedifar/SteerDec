"""Offline pilot preparation and finalized JSON/NumPy bundles.

Importing this module loads only the standard library and the pure T1 contracts.
The parser and NumPy are loaded only when preparing or reading actual arrays.
This is a heuristic structural-relation / lexical-similarity preparation, not a
compiler, architecture evaluator, model client, or refinement entry point.
"""

from collections import Counter
from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import tempfile
import time
from typing import Any

from .pilot_contracts import InvalidPilotConfiguration, PilotConfig, ValidationDiagnostic


SCHEMA_VERSION = 1
PREPARATION_RULE_VERSION = "pilot-preparation-1-text-blocks-v1"
DEFAULT_SERVICES = tuple(f"service_{i}" for i in range(1, 7))


class BundleError(ValueError):
    """Incomplete, corrupt, or incompatible preparation bundle."""


class StalePreparationError(BundleError):
    """The caller's source, configuration, or preparation policy changed."""


def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _digest(value):
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _paths(values, label, allow_empty=False):
    if not isinstance(values, (list, tuple)) or (not values and not allow_empty):
        raise ValueError(f"{label} must be an explicit {'possibly empty ' if allow_empty else ''}list/tuple")
    result = []
    for value in values:
        if not isinstance(value, str) or not value or "\\" in value or ":" in value:
            raise ValueError(f"{label} must contain relative POSIX paths")
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts or str(path) != value:
            raise ValueError(f"Noncanonical or escaping {label} path: {value!r}")
        result.append(value)
    if len(set(result)) != len(result):
        raise ValueError(f"Duplicate {label} paths")
    return tuple(sorted(result))


@dataclass(frozen=True)
class PreparationSettings:
    """Explicit roots and a versioned, deterministic preparation policy.

    Exclusions are project-relative subtree prefixes. Only Java files are
    inventoried, including those outside the selected roots. No ignore file
    or implicit legacy parser policy influences this path.
    """

    source_roots: tuple[str, ...]
    excluded_roots: tuple[str, ...] = ("build", "generated", "src/test", "target")
    max_features: int = 5000

    def __post_init__(self):
        object.__setattr__(self, "source_roots", _paths(self.source_roots, "source_roots"))
        object.__setattr__(self, "excluded_roots", _paths(self.excluded_roots, "excluded_roots", True))
        if type(self.max_features) is not int or self.max_features < 1:
            raise ValueError("max_features must be a positive integer")

    def to_dict(self):
        return {"source_roots": list(self.source_roots), "excluded_roots": list(self.excluded_roots),
                "max_features": self.max_features}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or set(value) != {"source_roots", "excluded_roots", "max_features"}:
            raise BundleError("Invalid preparation settings schema")
        return cls(**value)


@dataclass(frozen=True)
class PreparedProject:
    """Frozen-input value; no candidate or accepted state is created here.

    Arrays are read-only. Integrity is rechecked at persistence boundaries,
    including accidental mutation of the JSON metadata. A non-ready value
    retains diagnostics and can be saved for inspection.
    """

    metadata: dict
    vectors: Any
    idf: Any
    duration_seconds: float = 0.0

    @property
    def preparation_id(self):
        return self.metadata["preparation_id"]

    @property
    def entity_ids(self):
        return tuple(self.metadata["text"]["entity_order"])

    @property
    def config(self):
        value = self.metadata["config"]
        return None if value is None else PilotConfig.from_dict(value)

    @property
    def ready(self):
        return not any(issue.get("blocking", True) for issue in self.metadata["issues"])

    @property
    def edges(self):
        return tuple(tuple(edge) for edge in self.metadata["project"]["edges"])

    @property
    def cards(self):
        return self.metadata["text"]["cards"]


def _environment():
    return {"python": platform.python_version(), "numpy": importlib.metadata.version("numpy"),
            "javalang": importlib.metadata.version("javalang"),
            "six": importlib.metadata.version("six")}


def _implementation():
    # Exact local implementation hashes make unversioned extraction changes
    # incompatible too. Source/output paths and timestamps do not enter identity.
    here = Path(__file__).parent
    names = ("pilot_contracts.py", "pilot_java.py", "java_text_blocks.py", "pilot_text.py", "preparation.py")
    return {"rule_version": PREPARATION_RULE_VERSION,
            "files": {name: hashlib.sha256((here / name).read_bytes()).hexdigest() for name in names}}


def _inventory_signature(files):
    return [{"path": item["path"], "sha256": item.get("sha256"),
             "disposition": item.get("inventory_disposition", item["disposition"])}
            for item in files]


def _array_digest(array):
    return hashlib.sha256(array.tobytes(order="C")).hexdigest()


def _identity(metadata, vectors, idf):
    content = {key: value for key, value in metadata.items() if key != "preparation_id"}
    return _digest({"metadata": content,
                    "vectors": {"shape": list(vectors.shape), "dtype": str(vectors.dtype),
                                "sha256": _array_digest(vectors)},
                    "idf": {"shape": list(idf.shape), "dtype": str(idf.dtype),
                            "sha256": _array_digest(idf)}})


def _issue(code, message, **fields):
    return {"code": code, "message": message, "blocking": True, **fields}


def prepare_project(project_root, settings, *, config=None, service_ids=DEFAULT_SERVICES, constraints=()):
    """Parse and freeze one scoped project offline, with no legacy pipeline call.

    Supply a prevalidated PilotConfig to pin an existing eligible universe, or
    supply service IDs/typed constraints and derive that universe from audited
    sources. Source/configuration failures remain visible and block readiness.
    """
    started = time.perf_counter()
    if not isinstance(settings, PreparationSettings):
        raise TypeError("settings must be PreparationSettings")
    if config is not None and not isinstance(config, PilotConfig):
        raise TypeError("config must be a validated PilotConfig")
    if config is not None and (constraints or service_ids != DEFAULT_SERVICES):
        raise ValueError("Supply config or service_ids/constraints, not both")
    root = Path(project_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("project_root must be a directory")
    for path in (*settings.source_roots, *settings.excluded_roots):
        if not (root / path).resolve().is_relative_to(root):
            raise ValueError("Source policy escapes project_root through a link")

    from .pilot_java import parse_project
    from .pilot_text import TfidfSettings, prepare_text

    parsed = parse_project(root, settings.source_roots, settings.excluded_roots)
    issues = list(parsed["issues"])
    unique_ids = tuple(sorted({entity["entity_id"] for entity in parsed["entities"]}))
    # Conflicting identities must not be merged into semantic rows/cards.
    if len(unique_ids) != len(parsed["entities"]):
        issues.append(_issue("identity_conflict", "Duplicate qualified identities prevent aligned preparation"))
        text_parsed = {**parsed, "entities": []}
    else:
        text_parsed = parsed
    text = prepare_text(text_parsed, TfidfSettings(max_features=settings.max_features))
    vectors, idf = text.pop("vectors"), text.pop("idf")
    issues.extend(text.pop("issues"))
    text["entity_order"] = [item["entity_id"] for item in text["text_inputs"]]

    requested_config = config.to_dict() if config is not None else {
        "service_ids": list(service_ids),
        "constraints": [_constraint_dict(c) for c in constraints],
    }
    try:
        actual_config = config or PilotConfig(unique_ids, service_ids, constraints)
    except InvalidPilotConfiguration as exc:
        actual_config = None
        issues.extend(_issue("configuration_" + d.code, d.message, entity_ids=list(d.entity_ids),
                             service_ids=list(d.service_ids)) for d in exc.diagnostics)
    if actual_config is not None and actual_config.entity_ids != unique_ids:
        issues.append(_issue("entity_universe_mismatch", "Audited entities do not match supplied PilotConfig",
                             expected=list(actual_config.entity_ids), actual=list(unique_ids)))
    if not parsed["edges"]:
        issues.append(_issue("empty_internal_graph", "No internal relation edge is assessable"))
    if actual_config is not None and len(unique_ids) <= actual_config.k:
        issues.append(_issue("no_possible_within_service_pairs", "N <= K leaves no assessable within-service pairs"))
    if not unique_ids:
        issues.append(_issue("no_eligible_entities", "No eligible top-level class/interface was prepared"))
    metadata = {
        "schema_version": SCHEMA_VERSION, "settings": settings.to_dict(),
        "environment": _environment(), "implementation": _implementation(),
        "project": parsed, "text": text, "requested_config": requested_config,
        "config": None if actual_config is None else actual_config.to_dict(),
        "components": [] if actual_config is None else [
            {"component_id": c.component_id, "entity_ids": list(c.entity_ids)} for c in actual_config.components],
        "entity_to_component": {} if actual_config is None else dict(actual_config.entity_to_component),
        "inventory_fingerprint": _digest(_inventory_signature(parsed["files"])),
        "issues": sorted(issues, key=lambda item: _canonical_json(item)),
    }
    metadata["preparation_id"] = _identity(metadata, vectors, idf)
    vectors.setflags(write=False)
    idf.setflags(write=False)
    result = PreparedProject(metadata, vectors, idf, time.perf_counter() - started)
    _validate(result)
    return result


def _constraint_dict(constraint):
    from .pilot_contracts import MustCoLocate, MustSeparate
    if type(constraint) is MustCoLocate:
        return {"type": "must_co_locate", "entity_ids": list(constraint.entity_ids)}
    if type(constraint) is MustSeparate:
        return {"type": "must_separate", "entity_a": constraint.entity_a, "entity_b": constraint.entity_b}
    raise InvalidPilotConfiguration((ValidationDiagnostic(
        "unsupported_constraint", "Only typed pilot constraints are supported"),))


def _validate(project):
    """Check alignment/content independently of file checksums; never refit."""
    import numpy as np
    metadata, vectors, idf = project.metadata, project.vectors, project.idf
    required = {"schema_version", "preparation_id", "settings", "environment", "implementation", "project",
                "text", "requested_config", "config", "components", "entity_to_component", "inventory_fingerprint", "issues"}
    if set(metadata) != required:
        raise BundleError("Preparation fields do not match the schema")
    if metadata.get("schema_version") != SCHEMA_VERSION:
        raise BundleError("Unsupported bundle schema version")
    if _identity(metadata, vectors, idf) != metadata.get("preparation_id"):
        raise BundleError("Preparation content identity does not match")
    settings = PreparationSettings.from_dict(metadata["settings"])
    from .pilot_text import CARD_POLICY, TEXT_VERSION, TfidfSettings, validate_vectors
    from .pilot_java import PARSER_VERSION, POLICY_VERSION, RESOLUTION_VERSION
    try:
        text_settings = TfidfSettings.from_dict(metadata["text"]["settings"])
    except (TypeError, ValueError) as exc:
        raise BundleError("Unsupported TF-IDF settings") from exc
    if text_settings != TfidfSettings(max_features=settings.max_features):
        raise BundleError("Realized vectorizer settings differ from preparation policy")
    if metadata["text"]["version"] != TEXT_VERSION or metadata["text"]["card_policy"] != CARD_POLICY:
        raise BundleError("Unsupported text backend or evidence-card policy version")
    for key, value in (("parser_version", PARSER_VERSION), ("policy_version", POLICY_VERSION),
                       ("resolution_version", RESOLUTION_VERSION)):
        if metadata["project"][key] != value:
            raise BundleError("Unsupported Java extraction compatibility version")
    if _digest(_inventory_signature(metadata["project"]["files"])) != metadata["inventory_fingerprint"]:
        raise BundleError("Source inventory fingerprint mismatch")
    names = list(project.entity_ids)
    if names != sorted(set(names)):
        raise BundleError("Entity row order must be sorted and unique")
    vocabulary = metadata["text"]["vocabulary"]
    if not isinstance(vocabulary, list) or any(not isinstance(word, str) for word in vocabulary):
        raise BundleError("Vocabulary must be a list of strings")
    if vocabulary != sorted(set(vocabulary)) or len(vocabulary) > settings.max_features:
        raise BundleError("Invalid vocabulary order or feature count")
    if vectors.dtype != np.float64 or vectors.shape != (len(names), len(vocabulary)):
        raise BundleError("Vector shape/dtype does not match row order and vocabulary")
    if idf.dtype != np.float64 or idf.shape != (len(vocabulary),):
        raise BundleError("IDF shape/dtype does not match vocabulary")
    if not np.isfinite(idf).all() or (idf < 1).any():
        raise BundleError("Invalid IDF values")
    if np.isfinite(vectors).all():
        norms = np.linalg.norm(vectors, axis=1)
        if (vectors < 0).any() or not np.all(np.isclose(norms, 1.0, atol=1e-12, rtol=0) | (norms == 0)):
            raise BundleError("Vectors must be nonnegative and L2 normalized")
    issue_codes = {issue["code"] for issue in metadata["issues"]}
    for limitation in validate_vectors(vectors, names):
        if limitation["code"] not in issue_codes:
            raise BundleError("Vector evidence limitation is missing from diagnostics")
    if [card["entity_id"] for card in project.cards] != names:
        raise BundleError("Evidence cards are not aligned to entity rows")
    if [item["entity_id"] for item in metadata["text"]["text_inputs"]] != names:
        raise BundleError("Text inputs are not aligned to entity rows")
    entities = metadata["project"]["entities"]
    parsed_names = [entity["entity_id"] for entity in entities]
    if len(parsed_names) == len(set(parsed_names)) and sorted(parsed_names) != names:
        raise BundleError("Parsed entities are not aligned to semantic rows")
    if project.ready:
        if metadata["project"]["issues"] or any(item["disposition"] not in {
            "parsed", "excluded", "outside_source_roots"
        } for item in metadata["project"]["files"]):
            raise BundleError("A ready bundle cannot hide failed/incomplete source extraction")
        if not entities or len(parsed_names) != len(set(parsed_names)):
            raise BundleError("A ready bundle requires unique eligible entities")
        if not np.isfinite(vectors).all() or (np.linalg.norm(vectors, axis=1) == 0).any():
            raise BundleError("A ready bundle cannot contain nonfinite/zero vector rows")
        if project.config is None or tuple(names) != project.config.entity_ids:
            raise BundleError("A ready bundle requires an aligned valid configuration")
        if not project.edges or len(names) <= project.config.k:
            raise BundleError("A ready bundle requires assessable graph and possible semantic pairs")
    if project.config is not None:
        expected_components = [{"component_id": c.component_id, "entity_ids": list(c.entity_ids)}
                               for c in project.config.components]
        if metadata["components"] != expected_components or metadata["entity_to_component"] != dict(project.config.entity_to_component):
            raise BundleError("Constraint components do not match configuration")
    observations = metadata["project"]["observations"]
    observation_ids = [o["observation_id"] for o in observations]
    if len(set(observation_ids)) != len(observation_ids):
        raise BundleError("Duplicate relation evidence IDs")
    expected_edges = set()
    files = {item["path"]: item for item in metadata["project"]["files"]}
    if len(files) != len(metadata["project"]["files"]):
        raise BundleError("Duplicate source inventory path")
    for item in metadata["project"]["files"]:
        source = item.get("source_text")
        if source is not None and hashlib.sha256(source.encode("utf-8")).hexdigest() != item["sha256"]:
            raise BundleError("Persisted source text does not match its source hash")
    for entity in entities:
        _validate_span(entity["span"], files[entity["source_path"]]["source_text"])
        if entity["source_sha256"] != files[entity["source_path"]]["sha256"]:
            raise BundleError("Entity source hash mismatch")
        for nested in entity["nested"]:
            _validate_span(nested["span"], files[entity["source_path"]]["source_text"], entity["span"])
        for method in entity["methods"]:
            _validate_span(method["span"], files[entity["source_path"]]["source_text"], entity["span"])
    for obs in observations:
        if obs["status"] not in {"resolved", "external", "ambiguous", "unresolved"}:
            raise BundleError("Unknown relation resolution status")
        source = files[obs["source_path"]]["source_text"]
        _validate_span(obs["span"], source)
        if source[obs["span"]["start_offset"]:obs["span"]["end_offset"]] != obs["excerpt"]:
            raise BundleError("Relation excerpt does not match its exact source span")
        if obs["source_id"] not in parsed_names:
            raise BundleError("Unknown relation source owner")
        if obs["status"] == "resolved":
            if obs["target_id"] not in parsed_names:
                raise BundleError("Unknown resolved internal target")
            if obs["source_id"] != obs["target_id"]:
                expected_edges.add(tuple(sorted((obs["source_id"], obs["target_id"]))))
    if project.edges != tuple(sorted(expected_edges)):
        raise BundleError("Simple edges do not match resolved observations")
    _validate_cached_evidence(project, files, observations)


def _validate_cached_evidence(project, files, observations):
    text = project.metadata["text"]
    evidence = {}
    for item in text["evidence"]:
        key = item["evidence_id"]
        if key in evidence or item["entity_id"] not in project.entity_ids:
            raise BundleError("Duplicate evidence ID or unknown evidence owner")
        record = {name: value for name, value in item.items() if name != "evidence_id"}
        if "evidence:" + _digest(record)[:24] != key:
            raise BundleError("Evidence identity does not match cached content")
        file = files[item["source_path"]]
        _validate_span(item["span"], file["source_text"])
        span = item["span"]
        if item["source_sha256"] != file["sha256"] or item["excerpt"] != file["source_text"][span["start_offset"]:span["end_offset"]]:
            raise BundleError("Cached evidence differs from its source")
        evidence[key] = item

    def reference(key, owner):
        if key not in evidence or evidence[key]["entity_id"] != owner:
            raise BundleError("Dangling or wrong-owner cached evidence reference")
        return evidence[key]

    by_observation = {item["observation_id"]: item for item in observations}
    for item in text["text_inputs"]:
        records = [reference(key, item["entity_id"]) for key in item["evidence_ids"]]
        if item["text"] != "\n".join(record["excerpt"] for record in records):
            raise BundleError("Vectorizer input differs from its frozen source evidence")
    for card in project.cards:
        owner = card["entity_id"]
        if len(set(card["evidence_ids"])) != len(card["evidence_ids"]):
            raise BundleError("Duplicate card evidence reference")
        for key in card["evidence_ids"]:
            reference(key, owner)
        if card["declaration"] is not None:
            declaration = card["declaration"]
            if declaration["text"] != reference(declaration["evidence_id"], owner)["excerpt"]:
                raise BundleError("Cached declaration differs from source evidence")
        for doc in card["documentation"]:
            if doc["text"] != reference(doc["evidence_id"], owner)["excerpt"]:
                raise BundleError("Cached documentation differs from source evidence")
        for method in card["methods"]:
            if method["signature"] != reference(method["signature_evidence_id"], owner)["excerpt"]:
                raise BundleError("Cached method signature differs from source evidence")
            for key in ("documentation_evidence_id", "excerpt_evidence_id"):
                if method[key] is not None:
                    reference(method[key], owner)
        for nested in card["nested"]:
            if nested["owner_id"] != owner:
                raise BundleError("Cached nested type has the wrong eligible owner")
            reference(nested["evidence_id"], owner)
        for relation in card["relations"]:
            original = by_observation.get(relation["observation_id"])
            if original is None or original["source_id"] != owner:
                raise BundleError("Cached relation has no matching owned observation")
            ref = reference(relation["evidence_id"], owner)
            if ref["span"] != original["span"] or ref["source_path"] != original["source_path"]:
                raise BundleError("Cached relation evidence location differs from observation")
            if any(relation[name] != original[name] for name in (
                "raw_target", "kind", "status", "target_id", "candidates", "reason"
            )):
                raise BundleError("Cached relation details differ from observation")


def _validate_span(span, source, owner=None):
    start, end = span["start_offset"], span["end_offset"]
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source):
        raise BundleError("Invalid source span offsets")
    if span["start_line"] != source.count("\n", 0, start) + 1 or span["end_line"] != source.count("\n", 0, end - 1) + 1:
        raise BundleError("Source span line/offset mismatch")
    if owner and not owner["start_offset"] <= start < end <= owner["end_offset"]:
        raise BundleError("Nested evidence escapes eligible owner")


def _write_bytes(path, data):
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def save_bundle(project, output_path):
    """Finalize a new directory. Existing outputs are always refused.

    A failed write may leave an explicitly named staging directory for diagnosis;
    it is never loadable as a finalized bundle. Nothing historical is overwritten.
    """
    import numpy as np
    _validate(project)
    output = Path(output_path).absolute()
    if output.exists() or output.name.startswith(".pilot-staging-"):
        raise BundleError("Output exists or uses the reserved staging prefix; choose a new directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".pilot-staging-", dir=output.parent))
    _write_bytes(stage / "preparation.json", _canonical_json(project.metadata))
    for name, array in (("vectors.npy", project.vectors), ("idf.npy", project.idf)):
        with (stage / name).open("xb") as handle:
            np.save(handle, array, allow_pickle=False)
            handle.flush()
            os.fsync(handle.fileno())
    checksums = {name: hashlib.sha256((stage / name).read_bytes()).hexdigest()
                 for name in ("preparation.json", "vectors.npy", "idf.npy")}
    _write_bytes(stage / "manifest.json", _canonical_json({"schema_version": SCHEMA_VERSION,
                 "complete": True, "preparation_id": project.preparation_id, "files": checksums}))
    # Windows rename and the preceding existence check refuse replacement. On
    # POSIX, a nonempty finalized bundle also cannot be replaced by os.rename.
    if output.exists():
        raise BundleError("Output appeared during save; refusing replacement")
    os.rename(stage, output)
    return output


def _no_duplicate_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise BundleError(f"Duplicate JSON field: {key}")
        value[key] = item
    return value


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys,
                      parse_constant=lambda value: (_ for _ in ()).throw(BundleError("Nonfinite JSON constant")))


def load_bundle(bundle_path, *, project_root=None, expected_settings=None, expected_config=None):
    """Load actual arrays/evidence without parsing or fitting.

    Environment and implementation compatibility are always enforced. Supplying
    project_root additionally checks current source inventory; expected settings
    and config reject stale caller inputs. Omit project_root only for explicit
    archival use of the frozen sources (no claim of current-checkout freshness).
    """
    import numpy as np
    bundle = Path(bundle_path)
    try:
        if bundle.name.startswith(".pilot-staging-"):
            raise BundleError("Staged writes are not finalized bundles")
        manifest = _read_json(bundle / "manifest.json")
        expected_files = {"preparation.json", "vectors.npy", "idf.npy"}
        if manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("complete") is not True or set(manifest.get("files", {})) != expected_files:
            raise BundleError("Incomplete or unsupported bundle manifest")
        for name, digest in manifest["files"].items():
            if hashlib.sha256((bundle / name).read_bytes()).hexdigest() != digest:
                raise BundleError(f"Payload checksum mismatch: {name}")
        metadata = _read_json(bundle / "preparation.json")
        vectors = np.load(bundle / "vectors.npy", allow_pickle=False)
        idf = np.load(bundle / "idf.npy", allow_pickle=False)
        result = PreparedProject(metadata, vectors, idf)
        _validate(result)
        if result.preparation_id != manifest["preparation_id"]:
            raise BundleError("Manifest and preparation identities differ")
        if metadata["environment"] != _environment() or metadata["implementation"] != _implementation():
            raise StalePreparationError("Preparation implementation or dependency versions changed")
        settings = PreparationSettings.from_dict(metadata["settings"])
        if expected_settings is not None and expected_settings != settings:
            raise StalePreparationError("Preparation settings changed")
        if expected_config is not None and expected_config.to_dict() != metadata["config"]:
            raise StalePreparationError("Pilot configuration/constraints changed")
        if project_root is not None:
            from .pilot_java import source_inventory
            inventory = source_inventory(Path(project_root).resolve(strict=True), settings.source_roots, settings.excluded_roots)
            if _digest(_inventory_signature(inventory)) != metadata["inventory_fingerprint"]:
                raise StalePreparationError("Source inventory/content changed; prepare a new bundle")
        vectors.setflags(write=False)
        idf.setflags(write=False)
        return result
    except BundleError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise BundleError(f"Invalid/incomplete preparation bundle: {exc}") from exc


def preparation_audit(project):
    """Measured preparation diagnostics only; no architecture score or adequacy claim."""
    import numpy as np
    parsed = project.metadata["project"]
    degree = Counter(endpoint for edge in project.edges for endpoint in edge)
    zero = [name for name, row in zip(project.entity_ids, project.vectors) if not np.any(row)]
    nonfinite = [name for name, row in zip(project.entity_ids, project.vectors) if not np.isfinite(row).all()]
    return {
        "preparation_id": project.preparation_id, "ready": project.ready,
        "duration_seconds": project.duration_seconds,
        "eligible_count": len(parsed["entities"]), "entity_order": list(project.entity_ids),
        "file_dispositions": dict(sorted(Counter(item["disposition"] for item in parsed["files"]).items())),
        "files": [{key: item.get(key) for key in ("path", "disposition", "reason", "sha256")} for item in parsed["files"]],
        "identity_conflicts": [item for item in project.metadata["issues"] if "identity" in item["code"] or "duplicate" in item["code"]],
        "simple_name_collisions": {name: sorted(e["entity_id"] for e in parsed["entities"] if e["simple_name"] == name)
                                   for name, count in sorted(Counter(e["simple_name"] for e in parsed["entities"]).items()) if count > 1},
        "relation_status_vocabulary": {"resolved": "internal eligible owner", "external": "explicit external type evidence",
                                       "ambiguous": "multiple or conflicting candidates", "unresolved": "insufficient/shadowed receiver evidence"},
        "relation_counts": {status: sum(o["status"] == status for o in parsed["observations"])
                            for status in ("resolved", "external", "ambiguous", "unresolved")},
        "observation_count": len(parsed["observations"]), "unique_edges": len(project.edges),
        "isolated_entities": [name for name in project.entity_ids if not degree[name]],
        "vector_shape": list(project.vectors.shape), "vector_dtype": str(project.vectors.dtype),
        "zero_rows": zero, "nonfinite_rows": nonfinite, "evidence_card_count": len(project.cards),
        "components": project.metadata["components"], "config": project.metadata["config"],
        "text_settings": project.metadata["text"].get("settings"), "environment": project.metadata["environment"],
        "issues": project.metadata["issues"],
        "interpretation": "Heuristic structural relations and provisional lexical similarity; no adequacy or architecture-quality claim.",
    }
