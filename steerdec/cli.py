"""Inspect registered routes, dispatch producers and construct a fixed-K grouping."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "config/routes.json").is_file():
    ROOT = Path(os.environ.get("STEERDEC_ROOT", Path.cwd())).resolve()


def load_registry():
    return json.loads((ROOT / "config/routes.json").read_text(encoding="utf-8"))


def local_path(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("Route path escapes the source distribution")
    return path


def inspect_route(name, registry):
    route = registry["routes"][name]
    components = registry["components"]
    pending = [route["component"]]
    seen = set()
    missing = []
    checked = 0
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        component = components[key]
        pending.extend(component.get("dependencies", []))
        if not component.get("manifest"):
            continue
        marker = local_path(component["manifest"])
        if hashlib.sha256(marker.read_bytes()).hexdigest() != component["manifest_sha256"]:
            raise ValueError("Distribution manifest changed: " + key)
        base = local_path(component["root"])
        for relative, expected in json.loads(marker.read_bytes())["files"].items():
            member = (base / relative).resolve()
            if not member.is_relative_to(base):
                raise ValueError("Manifest member escapes component")
            if not member.is_file():
                missing.append(member.relative_to(ROOT).as_posix())
                continue
            with member.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != expected:
                raise ValueError("Distribution member changed: " + str(member.relative_to(ROOT)))
            checked += 1
    declared = {x["path"] for x in json.loads((ROOT / "config/external-assets.json").read_bytes())["files"]}
    undeclared = sorted(set(missing) - declared)
    if undeclared:
        raise ValueError("Missing undeclared source members: " + ", ".join(undeclared))
    entry = local_path(route["entry"])
    if not entry.is_file():
        raise ValueError("Missing route entry")
    return {"route": name, "entry": str(entry), "components": sorted(seen),
            "verified_source_members": checked, "missing_external_assets": sorted(set(missing)),
            "declared_manifest_check": "PASS",
            "declared_asset_check_passed": not missing,
            "execution_readiness": "NOT_EVALUATED",
            "not_checked": ["Python runtime dependencies", "Linux/CUDA/NVIDIA L4",
                            "provider/model provisioning", "accepted input and ancestry",
                            "raw-intake kit when required", "scientific execution"],
            "runtime_qualification": "UNEXECUTED_DISTRIBUTION_BOUNDARY",
            "frozen_evidence_compatibility": "Use the original frozen producer and reader for historical results."}


def main():
    parser = argparse.ArgumentParser(prog="steerdec", description="SteerDec. " + __doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("list", "inspect", "check-assets", "run"):
        cmd = commands.add_parser(name)
        cmd.add_argument("route", nargs="?")
        cmd.add_argument("arguments", nargs=argparse.REMAINDER)
    fixed = commands.add_parser("construct", help="group a supplied TYPE affinity matrix at fixed K")
    fixed.add_argument("--input", type=Path, required=True)
    fixed.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    registry = load_registry()
    if args.command == "construct":
        from .construct_grouping import group_from_affinities, write_grouping

        # Inspect the registered source, including its transitive members. Only the
        # constructor is imported here. The full producer retains its asset gate.
        inspect_route("maker", registry)
        component = registry["components"][registry["routes"]["maker"]["component"]]
        code = local_path(component["root"]) / "code"
        try:
            result = group_from_affinities(args.input, code, component["manifest_sha256"])
            write_grouping(result, args.output)
        except (ValueError, OSError, ImportError) as exc:
            parser.exit(2, f"construct: {exc}\n")
        print(f"Wrote {result['type_count']} TYPEs in {result['service_count']} services to {args.output}")
        return
    if args.command == "list":
        print(json.dumps({name: {k: row[k] for k in ("purpose", "status", "component")}
                          for name, row in registry["routes"].items()}, indent=2))
        return
    if args.route not in registry["routes"]:
        parser.error("Choose an explicit route from `list`")
    result = inspect_route(args.route, registry)
    if args.command in ("inspect", "check-assets"):
        if args.arguments:
            parser.error("Inspection commands do not accept producer arguments")
        print(json.dumps(result, indent=2))
        if args.command == "check-assets" and not result["declared_asset_check_passed"]:
            raise SystemExit(2)
        return
    if result["missing_external_assets"]:
        parser.error("Install the declared pinned external assets before execution; use `inspect` for the exact list")
    route = registry["routes"][args.route]
    component = registry["components"][route["component"]]
    base = local_path(component["root"])
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = os.pathsep.join(str(base / part) for part in ("implementation", "code"))
    rest = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    if route.get("arguments") and any(item.split("=", 1)[0] in ("--source-policy", "--route") for item in rest):
        parser.error("This route fixes its source policy and scientific entry")
    if args.route in ("ordinary", "raw-intake"):
        assets = [rest[index + 1] for index, item in enumerate(rest[:-1]) if item == "--assets"]
        assets += [item.split("=", 1)[1] for item in rest if item.startswith("--assets=")]
        if len(assets) != 1:
            parser.error("Supply one explicit --assets path for the authenticated raw-intake kit")
        contract = json.loads((ROOT / "config/raw-intake-assets.json").read_bytes())
        marker = Path(assets[0]).expanduser().resolve() / "ASSET_MANIFEST.json"
        if hashlib.sha256(marker.read_bytes()).hexdigest() != contract["asset_manifest_sha256"]:
            parser.error("Raw-intake kit manifest does not match the declared external contract")
    command = [sys.executable, "-B"]
    if route.get("module"):
        command += ["-P", "-m", route["module"]]
    else:
        command.append(str(local_path(route["entry"])))
    command += route.get("arguments", [])
    command += rest
    raise SystemExit(subprocess.run(command, env=env, cwd=ROOT).returncode)


if __name__ == "__main__":
    main()
