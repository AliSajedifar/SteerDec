"""One file-only admission boundary for published, unassigned Parser-B input."""
from hashlib import sha256
import json
from pathlib import Path

from va.full_evidence import read, require, safe, unique
from global_k54.common import digest

CONSUMER_SHA = "9b32462e1f547edf020801446f4f821bbf293bc75a395a580319a51d08949462"


def identity(path):
    data = path.read_bytes()
    return dict(bytes=len(data), sha256=sha256(data).hexdigest())


def canonical_descriptor(path):
    path = Path(path)
    require(path.name == "veriarch-input.json" and not path.is_symlink(),
            "Canonical veriarch-input.json required")
    return path.resolve(strict=True)


def admit(path):
    """Check all roles and bytes before anyone opens a feature store or a cache."""
    path = canonical_descriptor(path)
    root = path.parent
    marker = safe(root, "manifest.json")
    manifest = read(marker)
    require(manifest["schema"] == "veriarch-java-b-manifest-v1", "Published Parser-B manifest required")
    members = manifest["members"]
    require(isinstance(members, dict) and path.name in members and "manifest.json" not in members,
            "Descriptor must be a published member")
    actual = set()
    for member in root.rglob("*"):
        require(not member.is_symlink(), "Unexpected source link: " + str(member))
        if member.is_file():
            actual.add(member.relative_to(root).as_posix())
    require(actual == set(members) | {"manifest.json"}, "Unexpected/missing published source member")
    for name, expected in members.items():
        require(identity(safe(root, name)) == expected, "Published member changed: " + name)
    descriptor = read(path)
    require(descriptor["schema"] == "veriarch-java-b-input-v1" and
            descriptor.get("baseline_required") is True and descriptor.get("chosen_k") is None and
            descriptor.get("universe_mode") == "B_FULL_SOURCE_TYPES_V1", "Unassigned full TYPE source required")
    roles = descriptor["roles"]
    required = {"consumer", "context", "facts", "source_index", "components", "model_evidence",
                "weighted_graph", "cards", "metric_view", "runtime_binding"}
    require(required <= roles.keys() and all(name in members for name in roles.values()),
            "Bound descriptor roles required")
    require(members[roles["consumer"]]["sha256"] == CONSUMER_SHA, "Unsupported data-only consumer version")
    index = read(root / roles["model_evidence"])
    require(index["facts"] == roles["facts"] and index["source_index"] == roles["source_index"],
            "Evidence roles differ from the descriptor")
    for role in ("facts", "source_index", "model_evidence"):
        require(members[roles[role]]["sha256"] == descriptor["scientific_binding"][role + "_sha256"],
                "Scientific binding changed: " + role)
    config = read(root / roles["context"])["configuration"]
    axis = config["entity_ids"]
    require(axis and len(axis) == len(set(axis)) and config["constraints"] == [],
            "Supported source TYPE axis and base constraints required")
    return dict(descriptor=path, d=descriptor, type_order=axis,
                descriptor_sha256=members[path.name]["sha256"], manifest_sha256=identity(marker)["sha256"])


def check_features(bundle, features, receipt):
    """Also used on restart, before trusting a retained feature projection."""
    d = bundle["d"]
    require(features["type_ids"] == bundle["type_order"] and features["N"] == len(bundle["type_order"]) and
            features["input_id"] == d["preparation_id"] and
            features["source_binding"] == receipt["scientific_binding"] == d["scientific_binding"] and
            receipt["source_features_sha256"] == digest(features) and
            features["descriptor_sha256"] == receipt["descriptor_sha256"] == bundle["descriptor_sha256"] and
            receipt["manifest_sha256"] == bundle["manifest_sha256"], "Prepared source binding changed")
    for name, key in (("veriarch-input.json", "descriptor_sha256"), ("manifest.json", "manifest_sha256")):
        require(identity(bundle["descriptor"].parent / name)["sha256"] == bundle[key],
                "Source changed during preparation: " + name)


def catalog_rows(bundle):
    """Preserve nullable names. Handles and order always come from the canonical TYPE axis."""
    facts = bundle["descriptor"].parent / bundle["d"]["roles"]["facts"]
    rows = {}
    axis = bundle["type_order"]
    population = set(axis)
    with facts.open(encoding="utf-8") as stream:
        for line in stream:
            item = json.loads(line, object_pairs_hook=unique)
            row = item["record"]
            if item["family"] != "entities" or row.get("id") not in population:
                continue
            key = row["id"]
            require(key not in rows, "Duplicate source TYPE: " + key)
            name, fqn = row.get("name"), row.get("qualified_name")
            require(all(v is None or isinstance(v, str) for v in (name, fqn)), "Invalid TYPE name: " + key)
            rows[key] = dict(id=key, name=name, fqn=fqn)
    require(set(rows) == population, "Complete TYPE catalog required")
    return [dict(rows[key], handle=f"T{i:04d}") for i, key in enumerate(axis, 1)]
