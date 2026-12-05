"""Deterministic lexical preparation and source-backed extractive evidence.

This module is an explicit pilot path. It never imports the legacy semantic or
descriptor implementations and has no parser, client, or model dependencies.
Tokens are Unicode word runs of length >= 2; no stemming, stop-word removal,
identifier splitting, projection, or replacement of invalid rows is performed.
"""

from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

import numpy as np


TEXT_VERSION = "pilot-lexical-extractive-v1"
CARD_POLICY = {
    "version": "source-card-v1",
    "declaration": "Exact declaration signature when present, otherwise full owner span.",
    "documentation": "All attached owner and method documentation with verified source spans.",
    "methods": "All method signatures in source order; first four source lines per method excerpt.",
    "nested": "All nested declarations with source references, owned by their top-level entity.",
    "relations": "All owned observations in source order; no inferred responsibility claims.",
    "text": "Owned top-level source span once, plus verified attached documentation outside it once.",
}


@dataclass(frozen=True)
class TfidfSettings:
    """Persist every realized vectorizer choice, including fixed arithmetic."""

    max_features: int = 5000
    token_pattern: str = r"(?u)\b\w\w+\b"
    lowercase: bool = True
    dtype: str = "float64"
    norm: str = "l2"
    smooth_idf: bool = True
    sublinear_tf: bool = False
    use_idf: bool = True
    feature_selection: str = "corpus_term_frequency_desc_then_lexical"
    vocabulary_order: str = "lexical"
    backend: str = "numpy_tfidf"

    def __post_init__(self) -> None:
        if type(self.max_features) is not int or self.max_features < 1:
            raise ValueError("max_features must be a positive integer")
        if type(self.lowercase) is not bool:
            raise ValueError("lowercase must be boolean")
        if not isinstance(self.token_pattern, str) or not self.token_pattern:
            raise ValueError("token_pattern must be a nonempty regular expression")
        expression = re.compile(self.token_pattern)
        if expression.groups or expression.search("") is not None:
            raise ValueError("token_pattern must have no capture groups or empty matches")
        expected = {
            "dtype": "float64", "norm": "l2", "smooth_idf": True,
            "sublinear_tf": False, "use_idf": True,
            "feature_selection": "corpus_term_frequency_desc_then_lexical",
            "vocabulary_order": "lexical", "backend": "numpy_tfidf",
        }
        for name, value in expected.items():
            supplied = getattr(self, name)
            if type(supplied) is not type(value) or supplied != value:
                raise ValueError(f"Unsupported {name}: {supplied!r}")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TfidfSettings":
        if not isinstance(payload, Mapping):
            raise ValueError("TF-IDF settings must be a mapping")
        if set(payload) != set(cls.__dataclass_fields__):
            raise ValueError("TF-IDF settings must explicitly declare every supported setting")
        return cls(**dict(payload))


def fit_tfidf(texts: Sequence[str], settings: TfidfSettings = TfidfSettings()) -> dict:
    """Fit raw-TF, smooth-IDF, float64 L2 vectors in supplied row order.

    Feature cutoff ranks corpus raw term counts descending, lexical on ties;
    selected vocabulary is then lexically ordered. Empty/invalid evidence stays
    visible as zero rows and issues, never fabricated vectors or dropped rows.
    """
    if not isinstance(settings, TfidfSettings):
        raise TypeError("settings must be TfidfSettings")
    if isinstance(texts, (str, bytes)):
        raise TypeError("texts must be a sequence of strings")
    texts = list(texts)
    if any(not isinstance(value, str) for value in texts):
        raise TypeError("Every text must be a string")
    pattern = re.compile(settings.token_pattern)
    rows = [Counter(pattern.findall(text.lower() if settings.lowercase else text)) for text in texts]
    if any("" in row for row in rows):
        raise ValueError("token_pattern matched an empty token")
    frequency = Counter()
    for row in rows:
        frequency.update(row)
    vocabulary = sorted(sorted(frequency, key=lambda token: (-frequency[token], token))[:settings.max_features])
    columns = {token: index for index, token in enumerate(vocabulary)}
    vectors = np.zeros((len(texts), len(vocabulary)), dtype=np.float64)
    for row_index, row in enumerate(rows):
        for token, count in row.items():
            if token in columns:
                vectors[row_index, columns[token]] = count
    document_frequency = np.count_nonzero(vectors, axis=0)
    idf = np.log((1.0 + len(texts)) / (1.0 + document_frequency)) + 1.0
    vectors *= idf
    norms = np.linalg.norm(vectors, axis=1)
    nonzero = norms > 0
    vectors[nonzero] /= norms[nonzero, None]
    issues = []
    if not vocabulary:
        issues.append({"code": "empty_vocabulary", "rows": list(range(len(texts))), "message": "No tokens survived the configured tokenization."})
    return {"vectors": vectors, "vocabulary": vocabulary, "idf": idf,
            "settings": settings.to_dict(), "version": TEXT_VERSION, "issues": issues}


def validate_vectors(vectors: np.ndarray, entity_ids: Sequence[str]) -> list[dict]:
    """Return deterministic alignment/zero/nonfinite diagnostics without repair."""
    ids = list(entity_ids)
    issues = []
    if len(ids) != len(set(ids)):
        issues.append({"code": "duplicate_row_identity", "entity_ids": sorted({x for x in ids if ids.count(x) > 1})})
    if not isinstance(vectors, np.ndarray) or vectors.ndim != 2:
        return issues + [{"code": "invalid_vector_shape", "entity_ids": ids}]
    if vectors.shape[0] != len(ids):
        issues.append({"code": "row_alignment_mismatch", "expected_rows": len(ids), "actual_rows": vectors.shape[0], "entity_ids": ids})
    if vectors.dtype != np.dtype("float64"):
        issues.append({"code": "invalid_vector_dtype", "expected": "float64", "actual": str(vectors.dtype), "entity_ids": ids})
    if not np.issubdtype(vectors.dtype, np.number):
        return issues
    finite = np.isfinite(vectors).all(axis=1)
    zero = np.all(vectors == 0, axis=1)
    for code, rows in (("nonfinite_vector_rows", np.flatnonzero(~finite)), ("zero_vector_rows", np.flatnonzero(zero))):
        if len(rows):
            indexes = rows.tolist()
            issues.append({"code": code, "rows": indexes, "entity_ids": [ids[x] for x in indexes if x < len(ids)]})
    return issues


def _span(source: str, start: int, end: int) -> dict:
    return {"start_offset": start, "end_offset": end,
            "start_line": source.count("\n", 0, start) + 1,
            "end_line": source.count("\n", 0, max(start, end - 1)) + 1}


def _checked_span(source: str, value: Any) -> dict | None:
    if not isinstance(value, Mapping):
        return None
    start, end = value.get("start_offset"), value.get("end_offset")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source):
        return None
    actual = _span(source, start, end)
    if any(name in value and value[name] != actual[name] for name in ("start_line", "end_line")):
        return None
    return actual


def prepare_text(parsed: Mapping[str, Any], settings: TfidfSettings = TfidfSettings()) -> dict:
    """Freeze exact owned text, extractive cards and reusable source evidence.

    Malformed source references are reported and omitted from cards; the
    corresponding owned text is empty when its top-level span is invalid.
    Callers must treat any issue as an evidence limitation before readiness.
    """
    files = {}
    issues: list[dict] = []
    for record in parsed.get("files", []):
        if record.get("path") in files:
            issues.append({"code": "duplicate_source_path", "source_path": record.get("path")})
        else:
            files[record.get("path")] = record
    entities = sorted(parsed.get("entities", []), key=lambda entity: entity["entity_id"])
    entity_order = [entity["entity_id"] for entity in entities]
    if len(entity_order) != len(set(entity_order)):
        issues.append({"code": "duplicate_text_identity", "entity_ids": sorted({x for x in entity_order if entity_order.count(x) > 1})})
    evidence: dict[str, dict] = {}
    cards = []
    text_inputs = []

    for entity in entities:
        entity_id = entity["entity_id"]
        source_path = entity.get("source_path")
        source_record = files.get(source_path, {})
        source = source_record.get("source_text")
        card = {"entity_id": entity_id, "kind": entity.get("kind"), "simple_name": entity.get("simple_name"),
                "source_path": source_path, "declaration": None, "documentation": [],
                "methods": [], "nested": [], "relations": [], "evidence_ids": [], "policy_version": CARD_POLICY["version"]}
        cards.append(card)

        def problem(code: str, **details: Any) -> None:
            issues.append({"code": code, "entity_id": entity_id, "source_path": source_path, **details})

        if not isinstance(source, str):
            problem("missing_source_text")
            text_inputs.append({"entity_id": entity_id, "text": "", "evidence_ids": []})
            continue
        owner_span = _checked_span(source, entity.get("span"))
        if owner_span is None:
            problem("invalid_owner_span", span=entity.get("span"))
            text_inputs.append({"entity_id": entity_id, "text": "", "evidence_ids": []})
            continue
        # Source hashes are hashes of the original file bytes, not necessarily
        # UTF-8 re-encodings of decoded text (e.g. a UTF-8 BOM).
        source_sha256 = source_record.get("sha256")
        if entity.get("source_sha256") != source_sha256 or not isinstance(source_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
            problem("source_hash_mismatch")
        start, end = owner_span["start_offset"], owner_span["end_offset"]

        def add_evidence(kind: str, span_value: Any, *, outside_owner: bool = False) -> str | None:
            span = _checked_span(source, span_value)
            if span is None or (not outside_owner and not (start <= span["start_offset"] < span["end_offset"] <= end)):
                problem("invalid_evidence_span", kind=kind, span=span_value)
                return None
            record = {"entity_id": entity_id, "kind": kind, "source_path": source_path,
                      "source_sha256": source_sha256, "span": span,
                      "excerpt": source[span["start_offset"]:span["end_offset"]]}
            key = "evidence:" + hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:24]
            evidence[key] = {"evidence_id": key, **record}
            if key not in card["evidence_ids"]:
                card["evidence_ids"].append(key)
            return key

        owned_id = add_evidence("owned_source", owner_span)
        text_ids = [owned_id] if owned_id else []
        prefixes = []

        def signature_evidence(item: Mapping[str, Any], item_span: dict, key: str, kind: str) -> str | None:
            signature = item.get(key)
            if not isinstance(signature, str) or not signature:
                return add_evidence(kind, item_span)
            position = source.find(signature, item_span["start_offset"], item_span["end_offset"])
            if position < 0:
                problem("untraceable_signature", kind=kind, signature=signature)
                return None
            return add_evidence(kind, _span(source, position, position + len(signature)))

        def documentation_evidence(item: Mapping[str, Any], item_span: dict) -> str | None:
            documentation = item.get("documentation")
            if not documentation:
                return None
            if not isinstance(documentation, str):
                problem("malformed_documentation")
                return None
            declared = item.get("documentation_span")
            if declared is not None:
                located = _checked_span(source, declared)
                if located is None or source[located["start_offset"]:located["end_offset"]] != documentation:
                    problem("untraceable_documentation")
                    return None
            else:
                position = source.find(documentation, item_span["start_offset"], item_span["end_offset"])
                if position < 0:
                    position = source.rfind(documentation, 0, item_span["start_offset"])
                    if position < 0 or source[position + len(documentation):item_span["start_offset"]].strip():
                        problem("untraceable_documentation")
                        return None
                located = _span(source, position, position + len(documentation))
            inside_item = item_span["start_offset"] <= located["start_offset"] < located["end_offset"] <= item_span["end_offset"]
            attached_before = (located["end_offset"] <= item_span["start_offset"]
                               and not source[located["end_offset"]:item_span["start_offset"]].strip())
            if not inside_item and not attached_before:
                problem("unattached_documentation")
                return None
            return add_evidence("documentation", located, outside_owner=True)

        declaration_id = signature_evidence(entity, owner_span, "declaration", "declaration")
        if declaration_id:
            card["declaration"] = {"text": evidence[declaration_id]["excerpt"], "evidence_id": declaration_id}
        documentation_id = documentation_evidence(entity, owner_span)
        if documentation_id:
            card["documentation"].append({"text": evidence[documentation_id]["excerpt"], "evidence_id": documentation_id})
            doc_record = evidence[documentation_id]
            if doc_record["span"]["end_offset"] <= start:
                prefixes.append(doc_record["excerpt"])
                text_ids.insert(0, documentation_id)

        for method in sorted(entity.get("methods", []), key=lambda item: (item.get("span", {}).get("start_offset", -1), item.get("name", ""))):
            method_span = _checked_span(source, method.get("span"))
            if method_span is None or not start <= method_span["start_offset"] < method_span["end_offset"] <= end:
                problem("invalid_method_span", method=method.get("name"))
                continue
            signature_id = signature_evidence(method, method_span, "signature", "method_signature")
            if not signature_id:
                continue
            method_documentation_id = documentation_evidence(method, method_span)
            excerpt_end = method_span["end_offset"]
            cursor = method_span["start_offset"]
            for _ in range(4):
                newline = source.find("\n", cursor, excerpt_end)
                if newline < 0:
                    break
                cursor = newline + 1
            else:
                excerpt_end = cursor
            excerpt_id = add_evidence("method_excerpt", _span(source, method_span["start_offset"], excerpt_end))
            card["methods"].append({"name": method.get("name"), "kind": method.get("kind"),
                                    "signature": evidence[signature_id]["excerpt"], "signature_evidence_id": signature_id,
                                    "documentation_evidence_id": method_documentation_id, "excerpt_evidence_id": excerpt_id})

        for nested in sorted(entity.get("nested", []), key=lambda item: (item.get("span", {}).get("start_offset", -1), item.get("name", ""))):
            if nested.get("owner_id") != entity_id:
                problem("nested_owner_mismatch", nested=nested.get("name"))
                continue
            nested_id = add_evidence("nested_source", nested.get("span"))
            if nested_id:
                card["nested"].append({"name": nested.get("name"), "qualified_name": nested.get("qualified_name"), "kind": nested.get("kind"), "owner_id": entity_id, "evidence_id": nested_id})

        observations = [observation for observation in parsed.get("observations", []) if observation.get("source_id") == entity_id]
        for observation in sorted(observations, key=lambda item: (item.get("span", {}).get("start_offset", -1), item.get("observation_id", ""))):
            if observation.get("source_path") != source_path:
                problem("relation_source_mismatch", observation_id=observation.get("observation_id"))
                continue
            relation_id = add_evidence("relation", observation.get("span"))
            if relation_id:
                provided_excerpt = observation.get("excerpt")
                if provided_excerpt is not None and provided_excerpt != evidence[relation_id]["excerpt"]:
                    problem("relation_excerpt_mismatch", observation_id=observation.get("observation_id"))
                card["relations"].append({name: observation.get(name) for name in ("observation_id", "raw_target", "kind", "status", "target_id", "candidates", "reason")} | {"evidence_id": relation_id})
        text_inputs.append({"entity_id": entity_id, "text": "\n".join(prefixes + [source[start:end]]), "evidence_ids": text_ids})

    result = fit_tfidf([item["text"] for item in text_inputs], settings)
    fit_issues = result["issues"]
    for issue in fit_issues:
        issue["entity_ids"] = [entity_order[index] for index in issue.get("rows", [])]
    result.update({"entity_order": entity_order, "text_inputs": text_inputs, "cards": cards,
                   "evidence": [evidence[key] for key in sorted(evidence)], "card_policy": dict(CARD_POLICY),
                   "issues": issues + fit_issues + validate_vectors(result["vectors"], entity_order)})
    return result
