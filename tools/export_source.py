"""Build the positively selected source snapshot; never recurse over the project."""
from pathlib import Path
import argparse
import hashlib
import json
import stat
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def selected_bytes(name):
    relative = Path(name)
    if relative.is_absolute() or relative.drive or ".." in relative.parts or "\\" in name or name != relative.as_posix():
        raise ValueError("Invalid public member")
    path = ROOT / relative
    for item in [path, *path.parents]:
        if item == ROOT:
            break
        metadata = item.lstat()
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 1024:
            raise ValueError("Public export refuses reparse entries: " + name)
    if not path.is_file():
        raise ValueError("Missing public member: " + name)
    return path.read_bytes()


def public_registry(source, names):
    """Keep the workspace routes whose entries ship, plus their component closure."""
    registry = json.loads(source)
    routes = {key: route for key, route in registry["routes"].items() if route["entry"] in names}
    components = registry["components"]
    needed = set()
    pending = [route["component"] for route in routes.values()]
    for route in routes.values():
        for group in ("actions", "producer_dependencies"):
            for dependencies in route.get(group, {}).values():
                pending.extend(dependencies)
    for binding in ("release_resolver", "previous_selector"):
        if binding in registry and registry[binding]["path"] not in names:
            raise ValueError("Selected registry lacks " + binding)
    while pending:
        key = pending.pop()
        if key in needed:
            continue
        needed.add(key)
        component = components[key]
        if component.get("manifest") and component["manifest"] not in names:
            raise ValueError("Selected route lacks its component manifest: " + key)
        pending.extend(component.get("dependencies", []))
        pending.extend(component.get("conditional_readers", []))
        if component.get("layered"):
            pending.append(component["source_lineage"])
    registry["routes"] = routes
    registry["components"] = {key: value for key, value in components.items() if key in needed}
    return (json.dumps(registry, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output.exists():
        parser.error("Choose a new archive path outside the project")
    selection = json.loads((ROOT / "config/public-files.json").read_bytes())
    names = selection["files"]
    if len(names) != len(set(names)) or "PUBLIC_MANIFEST.json" in names:
        raise ValueError("Duplicate public members")
    data = {name: selected_bytes(name) for name in sorted(names)}
    data["config/routes.json"] = public_registry(data["config/routes.json"], data.keys())
    manifest = {"schema": "steerdec-public-source-v1", "license_status": "Apache-2.0 for SteerDec project-owned material. Separate terms apply to third-party material and external assets.",
                "qualification": "Source distribution. The CPU quickstart exercises the constructor; scientific workflows require the documented external assets and runtime.",
                "members": [{"path": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
                            for name, content in data.items()]}
    data["PUBLIC_MANIFEST.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in data.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != set(data):
            raise ValueError("Archive membership/CRC verification failed")
        for name, content in data.items():
            if archive.read(name) != content:
                raise ValueError("Archive readback mismatch")
    with output.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    print(json.dumps({"path": str(output), "bytes": output.stat().st_size, "sha256": digest,
                      "members": len(data), "verified": True}, indent=2))


if __name__ == "__main__":
    main()
