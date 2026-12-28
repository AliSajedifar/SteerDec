"""Inspect registered routes, dispatch producers and construct a fixed-K grouping."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "config/routes.json").is_file():
    ROOT = Path(os.environ.get("STEERDEC_ROOT", Path.cwd())).resolve()


def load_registry():
    return json.loads((ROOT / "config/routes.json").read_bytes())


def local_path(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or path.relative_to(ROOT).as_posix() != relative:
        raise ValueError("Noncanonical distribution path: " + relative)
    return path


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_module(name, path, expected):
    if file_hash(path) != expected:
        raise ValueError("Pinned distribution module changed: " + name)
    source = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(source)
    source.loader.exec_module(module)
    return module


def resolver(registry):
    spec = registry["release_resolver"]
    return checked_module("release_view", local_path(spec["path"]), spec["sha256"])


def submission_id(name, action, rest, registry):
    if name == "pre-maker":
        mode, member = action, "implementation/submission.py"
    elif name == "report" and action == "pre-maker":
        mode, member = "execute", "submission.py"
    else:
        return None
    key = registry["routes"][name]["component"]
    path, expected = resolver(registry).sources(key)[member]
    parser = checked_module("submission", path, expected)
    return parser.preflight(rest[1:], mode, ROOT)


def kit_status(assets, required, runtime):
    """The owner-supplied kit has an independent manifest and member contract."""
    if not required:
        if assets is not None:
            raise ValueError("--assets is only for actions using the raw-intake kit")
        return {"status": "NOT_REQUIRED"}
    contract = runtime.raw_contract()
    members = contract["members"]
    result = dict(status="REQUIRED_NOT_SUPPLIED", expected_members=len(members),
                  manifest_sha256=contract["asset_manifest_sha256"], verified_members=0,
                  classpath_members=runtime.classpath_names(contract))
    if assets is None:
        return result
    root = Path(assets).resolve()
    marker = root / "ASSET_MANIFEST.json"
    if (marker.stat().st_size != contract["asset_manifest_bytes"] or
            file_hash(marker) != result["manifest_sha256"] or json.loads(marker.read_bytes()) != members):
        raise ValueError("Raw-intake kit manifest does not match the declared contract")
    for name, binding in members.items():
        member = (root / name).resolve()
        if (not member.is_relative_to(root) or member.stat().st_size != binding["bytes"]
                or file_hash(member) != binding["sha256"]):
            raise ValueError("Raw-intake kit member changed: " + name)
        result["verified_members"] += 1
    return dict(result, status="VERIFIED", root=str(root))


def closure(route, action, producer):
    """No action selects a conservative union. Named actions select their own dependencies."""
    actions = route.get("actions", {})
    if action is not None and action not in actions:
        raise ValueError("Unknown action for this route: " + action)
    required = {route["component"]}
    for name, dependencies in actions.items():
        if action in (None, name):
            required.update(dependencies)
    choices = route.get("producer_dependencies", {})
    if choices and (action is None or action in route["producer_actions"]):
        if producer is not None and producer not in choices:
            raise ValueError("Unknown producer: " + producer)
        for key, dependencies in choices.items():
            if producer in (None, key):
                required.update(dependencies)
    elif producer is not None:
        raise ValueError("--producer does not apply to this action")
    return required


def inspect_route(name, registry, *, action=None, assets=None, producer=None, cpu=False, provider_data=None):
    route = registry["routes"][name]
    components = registry["components"]
    pending = list(closure(route, action, producer))
    entry = local_path(route["entry"])
    declared = {x["path"]: x for x in json.loads((ROOT / "config/external-assets.json").read_bytes())["files"]}
    runtime = None
    if components[route["component"]].get("workflow"):
        runtime = resolver(registry)
        if not cpu:
            # Prepared-only consumers also authenticate the Parser-B role map.
            # Checking this small declaration does not require the raw kit.
            runtime.raw_contract()
        if file_hash(ROOT / "components/CURRENT_RELEASE.json") != registry["selector_sha256"]:
            raise ValueError("Production selector changed")
    coverage = {}
    verified, missing, required, conditional = set(), set(), set(), set()
    uncovered = []
    entry_checked = False
    constructor_checked = False
    while pending:
        key = pending.pop()
        if key in coverage:
            continue
        component = components[key]
        pending.extend(component.get("dependencies", []))
        conditional.update(component.get("conditional_readers", []))
        row = dict(verified=0, verified_external=0, skipped=0, missing_external=0)
        coverage[key] = row
        if not component.get("manifest"):
            row["status"] = "NO_MANIFEST"
            uncovered.append(key)
            continue
        marker = local_path(component["manifest"])
        if file_hash(marker) != component["manifest_sha256"]:
            raise ValueError("Distribution manifest changed: " + key)
        manifest = json.loads(marker.read_bytes())
        if component.get("layered"):
            members = runtime.sources(key, cpu=cpu)
        else:
            members = {n: (local_path(component["root"] + "/" + n), h) for n, h in manifest["files"].items()}
        if cpu:
            if key != "workflow_ordinary":
                raise ValueError("The fixed-K constructor requires the registered Maker")
            selected = {n: members[n] for n in manifest["cpu_members"]}
            row["skipped"] = len(manifest["files"]) - len(selected)
            row["scope"] = "FIXED_K_CONSTRUCTOR_ONLY"
            members = selected
        for logical, (member, expected) in members.items():
            relative = member.relative_to(ROOT).as_posix()
            external = declared.get(relative)
            if external:
                if external["sha256"] != expected:
                    raise ValueError("External contract differs from producer: " + relative)
                required.add(relative)
            if not member.is_file():
                if not external:
                    raise ValueError("Missing undeclared source member: " + relative)
                missing.add(relative)
                row["missing_external"] += 1
                continue
            if (external and member.stat().st_size != external["bytes"]) or file_hash(member) != expected:
                raise ValueError("Distribution member changed: " + relative)
            if key == route["component"] and not cpu and member == entry:
                if logical != route.get("logical_entry", logical):
                    raise ValueError("Entry does not identify the selected logical member")
                entry_checked = True
            if cpu and logical == "code/global_k62/construct.py":
                constructor_checked = True
            if external:
                row["verified_external"] += 1
            else:
                verified.add(relative)
                row["verified"] += 1
        if not row["verified"]:
            uncovered.append(key)
        row["status"] = "COVERED" if row["verified"] else "NO_VERIFIED_MEMBERS"
    if not cpu and not entry_checked:
        uncovered.append("route_entry")
    if cpu and not constructor_checked:
        uncovered.append("constructor")
    kit = kit_status(assets, route.get("raw_kit", False), runtime)
    calibration = dict(status="RELEASE_MEMBERS_ONLY")
    if provider_data is not None:
        if name in ("maker", "ordinary", "small-n") or (name == "raw-intake" and action != "prepare"):
            owner = "workflow_ordinary"
        elif (name == "pre-maker" and action in (None, "execute")) or (name == "report" and action == "pre-maker"):
            owner = "workflow_standard"
        else:
            raise ValueError("--provider-data applies only to Maker generation")
        files = json.loads(runtime.marker(owner).read_bytes())["files"]
        reference, rows = runtime.calibration_data(provider_data, {k[5:]:v for k,v in files.items() if k.startswith("code/")})
        calibration = dict(status="VERIFIED", component=owner, root=str(Path(provider_data).resolve()),
                           reference_sha256=hashlib.sha256(reference).hexdigest(), requests=sorted(rows))
    source_ok = bool(verified) and not uncovered
    return dict(route=name, action="construct" if cpu else action, producer=producer,
                entry=str(entry) if not cpu else "global_k62.construct.construct",
                selection="ACTION" if action or cpu else "DECLARED_UNION",
                components=sorted(coverage), component_coverage=coverage, uncovered_components=sorted(uncovered),
                conditional_readers_not_inspected=sorted(conditional - coverage.keys()),
                verified_source_members=len(verified), required_external_assets=sorted(required),
                verified_external_assets=sorted(required - missing), missing_external_assets=sorted(missing),
                raw_intake_kit=kit, tokenizer_calibration=calibration,
                declared_manifest_check="PASS" if source_ok else "INCOMPLETE",
                declared_asset_check_passed=source_ok and not missing and kit["status"] in ("NOT_REQUIRED", "VERIFIED"),
                execution_readiness="NOT_EVALUATED",
                not_checked=["Python runtime dependencies", "Linux/CUDA/NVIDIA L4", "provider/model provisioning",
                             "selected input and historical ancestry", "scientific execution"],
                runtime_qualification="UNEXECUTED_DISTRIBUTION_BOUNDARY",
                frozen_evidence_compatibility="Use the original producer and reader for historical results.")


def option(rest, name):
    values = []
    for index, value in enumerate(rest):
        flag = value.split("=", 1)[0]
        if flag.startswith("--") and flag != name and name.startswith(flag):
            raise ValueError("Use the full option " + name)
        if value == name:
            if index + 1 == len(rest) or rest[index+1].startswith("--"):
                raise ValueError("Missing value for " + name)
            values.append(rest[index+1])
        elif value.startswith(name + "="):
            values.append(value.split("=", 1)[1])
    if len(values) > 1 or (values and not values[0]):
        raise ValueError("Supply exactly one value for " + name)
    return values[0] if values else None


def dispatch(name, route, rest, registry):
    if route.get("arguments") and any(item.split("=", 1)[0] in ("--source-policy", "--route") for item in rest):
        raise ValueError("This route fixes its source policy and scientific entry")
    action = None
    if "actions" in route:
        if not rest or rest[0] not in route["actions"]:
            raise ValueError("Choose an action from " + ", ".join(route["actions"]))
        action = rest[0]
    producer = option(rest, "--producer") if route.get("producer_dependencies") else None
    if action in route.get("producer_actions", []) and producer is None:
        raise ValueError("Supply an explicit --producer for this action")
    assets = option(rest, "--assets") if route.get("raw_kit") else None
    if route.get("raw_kit") and assets is None:
        raise ValueError("Supply one explicit --assets path for the authenticated raw-intake kit")
    if assets is not None:
        # Child paths are relative to the distribution root.
        assets = ROOT / Path(assets)
    selected = submission_id(name, action, rest, registry)
    supplied = None
    if (name in ('maker', 'ordinary', 'small-n') or (name == 'raw-intake' and action != 'prepare')
            or (name == 'pre-maker' and action == 'execute') or (name == 'report' and action == 'pre-maker')):
        supplied = option(rest, '--provider-data')
    result = inspect_route(name, registry, action=action, producer=producer, assets=assets,
                           provider_data=ROOT / supplied if supplied else None)
    if not result["declared_asset_check_passed"]:
        raise ValueError("Incomplete source or pinned assets. Use inspect for the exact requirements")
    key = route["component"]
    component = registry["components"][key]
    base = local_path(component["root"])
    entry = local_path(route["entry"])
    roots = []
    if component.get("layered"):
        base = resolver(registry).view(key)
        entry = base / route["logical_entry"]
    if route.get("module") and entry != base / "code" / (route["module"].replace(".", "/") + ".py"):
        raise ValueError("The module and checked entry differ")
    if component.get("layered") or not component.get("workflow"):
        roots.extend((base / "implementation", base / "code"))
    if component.get("workflow"):
        roots.append(local_path(registry["release_resolver"]["path"]).parent)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(map(str, roots)))
    if selected is not None:
        env["STEERDEC_PRE_MAKER_SUBMISSION_SHA256"] = selected
    command = [sys.executable, "-B"]
    if route.get("module"):
        command += ["-P", "-m", route["module"]]
    else:
        command.append(str(entry))
    return subprocess.run(command + route.get("arguments", []) + rest, env=env, cwd=ROOT).returncode


def main():
    parser = argparse.ArgumentParser(prog="steerdec", description="SteerDec. " + __doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for name in ("inspect", "check-assets"):
        cmd = commands.add_parser(name)
        cmd.add_argument("route")
        cmd.add_argument("action", nargs="?")
        cmd.add_argument("--assets", type=Path, help="Verify the separate raw-intake kit")
        cmd.add_argument("--provider-data", type=Path, help="Verify relocated Maker tokenizer calibration")
        cmd.add_argument("--producer", help="Select a composite reader")
    run = commands.add_parser("run")
    run.add_argument("route")
    run.add_argument("arguments", nargs=argparse.REMAINDER)
    fixed = commands.add_parser("construct", help="group a supplied TYPE affinity matrix at fixed K")
    fixed.add_argument("--input", type=Path, required=True)
    fixed.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    registry = load_registry()
    if args.command == "list":
        print(json.dumps({name: {k: row[k] for k in ("purpose", "status", "component")}
                          for name, row in registry["routes"].items()}, indent=2))
        return
    try:
        if args.command == "construct":
            from .construct_grouping import group_from_affinities, write_grouping
            check = inspect_route("maker", registry, cpu=True)
            if not check["declared_asset_check_passed"]:
                raise ValueError("Incomplete fixed-K constructor source")
            key = registry["routes"]["maker"]["component"]
            with resolver(registry).cpu_view(key) as temporary:
                result = group_from_affinities(args.input, temporary / "code",
                                               registry["components"][key]["manifest_sha256"])
            write_grouping(result, args.output)
            print(f"Wrote {result['type_count']} TYPEs in {result['service_count']} services to {args.output}")
            return
        if args.route not in registry["routes"]:
            parser.error("Choose an explicit route from list")
        if args.command == "run":
            rest = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
            raise SystemExit(dispatch(args.route, registry["routes"][args.route], rest, registry))
        result = inspect_route(args.route, registry, action=args.action, assets=args.assets, producer=args.producer,
                               provider_data=args.provider_data)
        print(json.dumps(result, indent=2))
        if args.command == "check-assets" and not result["declared_asset_check_passed"]:
            raise SystemExit(2)
    except (ValueError, KeyError, OSError, ImportError) as exc:
        parser.exit(2, f"{args.command}: {exc}\n")


if __name__ == "__main__":
    main()
