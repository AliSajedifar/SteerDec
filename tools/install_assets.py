"""Copy explicitly supplied external files to declared placements after SHA verification."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PAPER_RELEASE = ROOT / "research/experiments/optimizer_wording_closeout_20261116/working/repository/native" / "release/standard"


def placement(relative):
    target = (ROOT / relative).resolve()
    if not any(target.is_relative_to(base) for base in (ROOT / "components", PAPER_RELEASE)):
        raise ValueError("External placement escapes the component and paper release roots")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path, required=True,
                        help="JSON object mapping required SHA-256 values to local supplied files")
    parser.add_argument("--require-complete", action="store_true",
                        help="Exit 2 unless every declared placement is present and verified after installation")
    args = parser.parse_args()
    supplied = json.loads(args.mapping.read_bytes())
    contract = json.loads((ROOT / "config/external-assets.json").read_bytes())
    placements = contract["files"]
    copied = 0
    for spec in placements:
        original = spec.get("source_sha256", spec["sha256"])
        if original not in supplied:
            continue
        source = Path(supplied[original]).expanduser().resolve(strict=True)
        content = source.read_bytes()
        if hashlib.sha256(content).hexdigest() != original or len(content) != spec.get("source_bytes", spec["bytes"]):
            raise ValueError("Supplied external asset identity mismatch")
        for before, after in contract["source_substitutions"].get(original, []):
            content = content.replace(before.encode(), after.encode())
        if hashlib.sha256(content).hexdigest() != spec["sha256"] or len(content) != spec["bytes"]:
            raise ValueError("Successor placement identity mismatch")
        target = placement(spec["path"])
        if target.exists():
            if target.read_bytes() != content:
                raise ValueError("Refusing to overwrite different existing content")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            temporary = Path(temp.name)
        try:
            temporary.write_bytes(content)
            try:
                os.link(temporary, target)
            except FileExistsError:
                if target.read_bytes() != content:
                    raise ValueError("Conflicting concurrent provision")
        finally:
            temporary.unlink(missing_ok=True)
        copied += 1
    missing = []
    verified = 0
    for spec in placements:
        target = placement(spec["path"])
        if not target.is_file():
            missing.append(spec["path"])
            continue
        with target.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != spec["sha256"] or target.stat().st_size != spec["bytes"]:
            raise ValueError("Existing external placement identity mismatch: " + spec["path"])
        verified += 1
    print(json.dumps({"installed_placements": copied, "verified_placements": verified,
                      "required_placements": len(placements), "complete": not missing,
                      "missing_placements": missing,
                      "unmapped_sha256": sorted({s.get("source_sha256", s["sha256"]) for s in placements} - set(supplied)),
                      "downloads": 0, "execution": False}, indent=2))
    if args.require_complete and missing:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
