"""One file-only admission boundary for published, unassigned Parser-B input."""
from hashlib import sha256
import json
from pathlib import Path

from va.full_evidence import read, require, safe, unique
from global_k54.common import digest
from release_view import raw_contract

CONSUMER = 'src/m2m_adapters/veriarch_java/consumer.py'


def identity(path):
    data = path.read_bytes()
    return dict(bytes=len(data), sha256=sha256(data).hexdigest())


def canonical_descriptor(path):
    path = Path(path)
    require(path.name == "veriarch-input.json" and not path.is_symlink(),
            "Canonical veriarch-input.json required")
    return path.resolve(strict=True)


# The pinned consumer and retained adapter read these exact members. Additional
# producer roles are allowed, but cannot redirect these inputs to a sibling.
ROLES = dict(consumer="consumer.py", context="native/context.json", facts="facts.jsonl",
             source_index="native/source-index.json", components="native/components.json",
             model_evidence="model-evidence/index.json", weighted_graph="native/weighted-graph.json",
             cards="native/source-cards.json", metric_view="native/metric-view.json",
             runtime_binding="runtime-binding.json", profile="profile.json",
             projection="native/projection.json", implementation_binding="implementation-binding.json")


OPTIONAL_ROLES = dict(text_input="native/text-input.json", text="native/text.json",
                      vectors="native/vectors.npy", idf="native/idf.npy", mapping="mapping.jsonl",
                      coverage="coverage.json", provenance="input-provenance.json",
                      support="native/support-index.json")


def parser_digest(value):
    """Parser-B uses compact UTF-8 without the SteerDec receipt newline."""
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode("utf-8")).hexdigest()


def pair(bundle):
    return {name: bundle[name] for name in ("descriptor_sha256", "manifest_sha256")}


_OMITTED = object()


def check_pair(bundle, expected=_OMITTED):
    actual = pair(bundle)
    if expected is not _OMITTED:
        require(actual == expected, "Prepared descriptor or manifest differs from the accepted pair")
    root = bundle["descriptor"].parent
    for name, key in (("veriarch-input.json", "descriptor_sha256"), ("manifest.json", "manifest_sha256")):
        require(identity(root / name)["sha256"] == actual[key], "Prepared source changed: " + name)
    return actual


def check_maker_request(bundle, request, producer):
    """Use one expectation at first admission and at completion, preserving extra provenance."""
    require(isinstance(request, dict) and
            (request.get('form') in ('prepared', 'translated_empty')) == ('prepared_input' in request),
            'INVALID_MAKER_INPUT_FORM')
    if 'prepared_input' not in request:
        return
    accepted = request['prepared_input']
    require(isinstance(accepted, dict) and isinstance(accepted.get('source'), dict) and
            isinstance(accepted.get('scientific_binding'), dict), 'EXPECTED_BASELINE_INPUT')
    check_pair(bundle, accepted['source'])
    require(parser_digest(accepted['scientific_binding']) == bundle['d']['input_id'],
            'ACCEPTED_SCIENTIFIC_INPUT_CHANGED')
    if 'plan_sha256' in accepted or 'fresh_intake' in accepted:
        from raw_source import child_input
        child_input(producer, bundle, accepted)


# This producer restores the final six-component R2 campaign. The consumer
# reads these fields unconditionally. Only the two mass parameters vary.
NATIVE_PROFILE = dict(movements=15, rounds=15, domain_floor=220, domain_per_destination=41,
                      native_fresh_campaign='veriarch-six-uniform-fqn-p0-seed1730-r2-final-v1')
PROFILE_METADATA = dict(focus_components=6, generation_starts=45, domain_rule='max(220,41*(k-1))')


def native_profile(profile):
    require(isinstance(profile, dict), 'Missing future_profile object')
    for key in ('maximum_mass_denominator', 'minimum_service_mass'):
        value = profile.get(key)
        require(type(value) is int and value > 0, 'Expected a positive integer for future_profile.' + key)
    for key, expected in {**NATIVE_PROFILE, **PROFILE_METADATA}.items():
        if key in PROFILE_METADATA and key not in profile:
            continue
        value = profile.get(key)
        require(type(value) is type(expected) and value == expected,
                f'Unsupported or missing future_profile.{key}, expected {expected!r}')
    return profile


def native_limits(profile, n):
    """The admitted TYPE axis consists of singleton components of unit mass."""
    return profile['minimum_service_mass'], n // profile['maximum_mass_denominator']


def check_consumed_profile(snapshot, profile):
    """Compare the original consumer's contract with its admitted source."""
    original = snapshot['input']['original']
    cfg = original['context']['configuration']
    minimum, maximum = native_limits(profile, len(cfg['entity_ids']))
    scan = max(profile['domain_floor'], profile['domain_per_destination'] * (len(cfg['service_ids']) - 1))
    limits = dict(edit_budget=profile['movements'], commit_limit=profile['rounds'], scan_limit=scan,
                  guard_min_service_size=minimum, guard_max_service_size=maximum)
    for key, expected in limits.items():
        value = original['contract'][key]
        require(type(value) is int and value == expected, 'Original configured limit changed: ' + key)
    require(snapshot['start']['fresh_campaign'] == profile['native_fresh_campaign'] and
            snapshot['start']['remaining_movement_allowance'] == profile['movements'],
            'Original native campaign or allowance changed')


def scientific_identity(root, descriptor, members):
    """Reconstruct adapter_finish.finish without running the supplied consumer."""
    roles = descriptor["roles"]
    require(isinstance(roles, dict) and all(roles.get(k) == v for k,v in ROLES.items())
            and all(name in members for name in roles.values()), "Unbound or redirected Parser-B role")
    require(all(roles.get(k, v) == v for k,v in OPTIONAL_ROLES.items()), "Redirected auxiliary role")
    # The distribution declares these identities independently of an input.
    # No raw kit directory or checkout is needed to read a prepared bundle.
    contract = raw_contract()['members']
    consumer = members[roles['consumer']]
    require(consumer == contract['adapter/' + CONSUMER], 'Unsupported data-only consumer version')

    def data(role):
        return read(safe(root, roles[role]))

    scientific = descriptor["scientific_binding"]
    profile = data("profile")
    future = native_profile(descriptor.get("future_profile"))
    require(isinstance(profile, dict), "Missing profile object")
    native_profile(profile.get("future_profile"))
    require(scientific["subject"] == descriptor["subject_id"] and
            scientific["treatment"] == descriptor["treatment"] and
            scientific["profile_sha256"] == parser_digest(profile) and
            scientific["projection_sha256"] == parser_digest(data("projection")) and
            parser_digest(future) == parser_digest(profile["future_profile"]), "Scientific profile or subject mismatch")
    for role, key in (("facts", "facts"), ("source_index", "source_index"),
                      ("model_evidence", "model_evidence"), ("implementation_binding", "implementation")):
        require(members[roles[role]]["sha256"] == scientific[key + "_sha256"],
                "Scientific binding changed: " + role)
    # Earlier bundles without a renderer declaration can only omit it as a unit.
    if "renderer_binding" in roles or "renderer_sha256" in scientific or "renderer-binding.json" in members:
        require(roles.get("renderer_binding") == "renderer-binding.json", "Renderer role")
        renderer = data("renderer_binding")
        require(renderer["schema"] == "veriarch-java-full-renderer-binding-v1" and renderer["members"] and
                parser_digest(renderer["members"]) == scientific["renderer_sha256"], "Renderer binding changed")
        names = {name.removeprefix('renderer/') for name in contract if name.startswith('renderer/')}
        require(names == renderer['members'].keys(), 'Unsupported renderer inventory')
    implementation = data('implementation_binding')
    if 'members' in implementation and CONSUMER in implementation['members']:
        require(implementation['members'][CONSUMER] == consumer, 'Consumer and implementation disagree')
    runtime = data("runtime_binding")
    require(runtime["schema"] == "veriarch-java-runtime-binding-v1" and runtime["members"],
            "Missing consumer runtime binding")
    prefix = 'p5/code/consumer_runtime/'
    declared = {name.removeprefix(prefix): value for name,value in contract.items()
                if name.startswith(prefix + 'veriarch/') and name.count('/') == 4 and name.endswith('.py')}
    require(declared and runtime['members'] == declared, 'Unsupported Parser-B compatibility runtime')
    input_id = parser_digest(scientific)
    require(descriptor["input_id"] == input_id and descriptor["preparation_id"] == "parser-b:" + input_id,
            "Parser-B input or preparation ID changed")
    index = data("model_evidence")
    require(index["schema"] == "veriarch-full-type-evidence-index-v1" and
            index["facts"] == roles["facts"] and index["source_index"] == roles["source_index"] and
            index["facts_identity"] == members[roles["facts"]], "Evidence index differs from the descriptor")
    context = data("context")
    require(context["preparation_id"] == descriptor["preparation_id"], "Context preparation ID changed")
    config = context["configuration"]
    axis = config["entity_ids"]
    atoms = sorted(data("components"), key=lambda item: item["component_id"])
    require(axis and len(axis) == len(set(axis)) and config["constraints"] == [] and
            [r["component_id"] for r in atoms] == axis and
            all(type(r["entity_mass"]) in (int, float) and r["entity_mass"] == 1 and
                r["entity_ids"] == [r["component_id"]] for r in atoms),
            "Supported source TYPE axis and base constraints required")
    # V3Contract itself cannot be constructed with an inverted interval,
    # independent of the later choice of service count or ownership.
    minimum, maximum = native_limits(future, len(axis))
    require(minimum <= maximum,
            f"Unsupported future_profile.minimum_service_mass {minimum} exceeds native maximum {maximum} "
            f"for {len(axis)} TYPEs and maximum_mass_denominator {future['maximum_mass_denominator']}")
    return axis


def admit(path, *, expected=_OMITTED):
    """Check all roles and bytes before anyone opens a feature store or a cache."""
    path = canonical_descriptor(path)
    root = path.parent
    marker = safe(root, "manifest.json")
    manifest_bytes = marker.read_bytes()
    manifest = json.loads(manifest_bytes, object_pairs_hook=unique)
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
    for name, member_identity in members.items():
        require(identity(safe(root, name)) == member_identity, "Published member changed: " + name)
    descriptor_bytes = path.read_bytes()
    require(sha256(descriptor_bytes).hexdigest() == members[path.name]["sha256"], "Descriptor changed")
    descriptor = json.loads(descriptor_bytes, object_pairs_hook=unique)
    require(descriptor["schema"] == "veriarch-java-b-input-v1" and
            descriptor.get("baseline_required") is True and descriptor.get("chosen_k") is None and
            descriptor.get("universe_mode") == "B_FULL_SOURCE_TYPES_V1", "Unassigned full TYPE source required")
    axis = scientific_identity(root, descriptor, members)
    bundle = dict(descriptor=path, d=descriptor, type_order=axis,
                  descriptor_sha256=members[path.name]["sha256"], manifest_sha256=sha256(manifest_bytes).hexdigest())
    check_pair(bundle, expected)
    return bundle


def check_features(bundle, features, receipt):
    """Also used on restart, before trusting a retained feature projection."""
    d = bundle["d"]
    require(features["type_ids"] == bundle["type_order"] and features["N"] == len(bundle["type_order"]) and
            features["input_id"] == d["preparation_id"] and
            features["source_binding"] == receipt["scientific_binding"] == d["scientific_binding"] and
            receipt["source_features_sha256"] == digest(features) and
            features["descriptor_sha256"] == receipt["descriptor_sha256"] == bundle["descriptor_sha256"] and
            receipt["manifest_sha256"] == bundle["manifest_sha256"], "Prepared source binding changed")
    check_pair(bundle)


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
