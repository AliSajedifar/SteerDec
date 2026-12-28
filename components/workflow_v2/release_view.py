"""Resolve sparse successor manifests without editing or importing a parent.

The native journal, P3 freeze and consumer read sibling files relative to
__file__. Each producer therefore needs one real package tree. A content-
addressed directory of checked copies preserves those paths and bytes, including
the locations used by native evidence symlinks after the command returns.
"""
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
COMPONENTS = HERE.parent
ROOT = COMPONENTS.parent


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def local(base, name):
    path = (base / name).resolve()
    need(path.is_relative_to(base) and path.relative_to(base).as_posix() == name,
         "Unsafe release path: " + name)
    return path


def entry(key):
    return read(ROOT / "config/routes.json")["components"][key]


def marker(key):
    spec = entry(key)
    path = local(ROOT, spec["manifest"])
    need(sha(path) == spec["manifest_sha256"], "Distribution manifest changed: " + key)
    return path


def raw_contract():
    locator = read(ROOT/'config/routes.json')['raw_contract']
    path = local(ROOT, locator['path'])
    need(sha(path) == locator['sha256'], 'Raw contract changed')
    return read(path)


def classpath_names(contract):
    """The producer uses the main JAR followed by sorted, direct lib/*.jar children."""
    main = 'parser-runtime/parser-real-project-analyzer-0.1.0-SNAPSHOT.jar'
    members = contract['members']
    libs = sorted(n for n in members if n.startswith('parser-runtime/lib/')
                  and n.count('/') == 2 and n.endswith('.jar'))
    need(main in members and libs, 'Missing raw Java runtime contract')
    return [main, *libs]


def sources(key, *, cpu=False):
    """Logical member -> (one explicit, checked source locator, expected digest)."""
    manifest = read(marker(key))
    layer = manifest["layer"]
    parent = layer["parent"]
    need(sha(marker(parent)) == layer["parent_sha256"], "Parent release changed: " + parent)
    need(sha(Path(__file__)) == layer["resolver_sha256"], "Release resolver changed")
    inherited = read(marker(parent))["files"]
    base = local(ROOT, entry(parent)["root"])
    overrides = layer["overrides"]
    need(overrides.keys() <= manifest["files"].keys(), "Unbound overrides")
    result = {}
    selected = manifest['cpu_members'] if cpu else manifest['files']
    for name in selected:
        digest = manifest['files'][name]
        if name in overrides:
            source = local(HERE, overrides[name])
        else:
            if name in inherited:
                need(digest == inherited[name], "Unacknowledged parent change: " + name)
            source = local(base, name)
        result[name] = (source, digest)
    return result


def _verify(root, members):
    need(root.resolve() == root and root.is_dir(), "Invalid release view")
    actual = set()
    for child in root.rglob("*"):
        need(not child.is_symlink(), "Unexpected symlink in release view")
        if child.is_file():
            actual.add(child.relative_to(root).as_posix())
    need(actual == set(members), "Unexpected or missing release members")
    for name, (_, expected) in members.items():
        need(sha(local(root, name)) == expected, "Copied release changed: " + name)


def _copy(root, members):
    root.mkdir()
    for name, (source, _) in members.items():
        target = local(root, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        # Keep executable slots runnable without making read-only sources
        # impossible to clean up on Windows.
        if os.name == 'posix':
            target.chmod(target.stat().st_mode | (source.stat().st_mode & 0o111))
    _verify(root, members)


@contextmanager
def cpu_view(key):
    """No checkout writes, dependency installation or persistent evidence tree."""
    need(key == 'workflow_ordinary', 'The CPU route uses the registered Maker')
    members = sources(key, cpu=True)
    with tempfile.TemporaryDirectory(prefix='steerdec-constructor-') as work:
        root = Path(work).resolve()/'release'
        _copy(root, members)
        yield root


def view(key):
    """Keep the original sibling layout and stable evidence paths across processes."""
    path = marker(key)
    spec = entry(key)
    members = sources(key)
    for name, (source, expected) in members.items():
        need(sha(source) == expected, "Source drift: " + name)
    members["metadata/" + path.name] = (path, spec["manifest_sha256"])
    cache = COMPONENTS / (".workflow-" + spec["manifest_sha256"])
    root = cache / "release"
    need(root.resolve() == root, "Unexpected release link")
    if not root.exists():
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as work:
            stage = Path(work).resolve() / "release"
            _copy(stage, members)
            try:
                stage.rename(root)
            except OSError:
                if not root.is_dir():
                    raise
    _verify(root, members)
    return root


def maker_identity(method):
    """Recognize the canonical METHOD_FREEZE digest and the exact manifest bytes."""
    current = ("workflow_ordinary", "workflow_standard")
    previous = ("ordinary", "standard_partition", "ordinary_small_n", "intent_v12", "intent_v11", "previous_production")
    for key in current if "producer_sha256" in method else previous:
        path = marker(key)
        canonical = json.dumps(read(path), sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"), allow_nan=False) + "\n"
        if sha256(canonical.encode()).hexdigest() == method["release_sha256"]:
            identity = sha(path)
            need(method.get("producer_sha256", identity) == identity, "Maker producer mismatch")
            if "producer_sha256" in method:
                files = read(path)["files"]
                need(method["code_hashes"] == {n[5:]: h for n,h in files.items() if n.startswith("code/")}
                     and method["parent_restoration_sha256"] == files["metadata/RESTORATION_RECEIPT.json"],
                     "Maker code or restoration lineage mismatch")
            return identity
    raise ValueError("Unrecognized Maker method freeze")


def calibration_data(directory, code):
    """Used by inspection and both live providers. Return the bytes checked here."""
    directory = Path(directory).resolve(strict=True)
    name = 'tokenizer/TOKENIZER_REFERENCE.json'
    reference = (directory/name).read_bytes()
    need(sha256(reference).hexdigest() == code[name], 'TOKENIZER_REFERENCE_DRIFT')
    rows = json.loads(reference)['calibrations']
    need(isinstance(rows, list) and rows, 'EMPTY_TOKENIZER_CALIBRATION')
    evidence = {}
    for row in rows:
        item = row['request_file']
        need(Path(item).name == item and item not in ('', '.', '..') and chr(92) not in item,
             'INVALID_CALIBRATION_PATH')
        relative = 'tokenizer/' + item
        data = (directory/relative).read_bytes()
        need(sha256(data).hexdigest() == row['request_file_sha256'] == code[relative],
             'TOKENIZER_REQUEST_BINDING:' + item)
        evidence[item] = data
    return reference, evidence


def method_config(root, requested):
    """A registered parent path may be an independent copy of the exact config."""
    root = Path(root).resolve()
    release = read(root/'metadata/RELEASE_IDENTITIES.json')
    name = 'metadata/METHOD_CONFIG.json'
    parent = local(ROOT, entry(release['layer']['parent'])['root'])
    path = Path(requested).resolve(strict=True)
    need(path in (root/name, parent/name), 'REGISTERED_METHOD_CONFIG_REQUIRED')
    data = path.read_bytes()
    need(sha256(data).hexdigest() == release['files'][name] == sha(root/name), 'METHOD_CONFIG_DRIFT')
    return data


def maker_release(requested=None):
    """Resolve the ordinary Maker independently of the selected native adapter."""
    registry = read(ROOT / "config/routes.json")
    pointer = COMPONENTS / "CURRENT_RELEASE.json"
    need(sha(pointer) == registry["selector_sha256"], "Production selector changed")
    selected = read(pointer)["release_manifest"]
    key = "workflow_ordinary"
    path = marker(key)
    need(local(COMPONENTS, selected["path"]) == path and sha(path) == selected["sha256"],
         "Maker release selector mismatch")
    root = view(key)
    if requested is not None:
        need(Path(requested).resolve() in (root, path.parents[1], local(ROOT, entry("ordinary")["root"])),
             "Registered ordinary Maker release required")
    return root


def composite_releases(native, requested, maker, intake):
    """Check both releases, their common Maker contract and the actual intake script."""
    native = Path(native).resolve()
    manifest = read(native / "metadata/RELEASE_IDENTITIES.json")
    key = manifest["profile"]
    need(key in ("workflow_ordinary", "workflow_small_n") and native == view(key),
         "Registered native adapter required")
    parent = manifest["layer"]["parent"]
    need(Path(requested).resolve() in (native, marker(key).parents[1], local(ROOT, entry(parent)["root"])),
         "Native release does not match this route")
    ordinary = maker_release(maker)
    expected = read(ordinary / "metadata/RELEASE_IDENTITIES.json")
    if key == "workflow_small_n":
        need(manifest["maker_sha256"] == sha(marker("workflow_ordinary")) and
             manifest["ordinary_native_applicability_revision"] == "ordinary-validated-component-admission-v1",
             "Incompatible small-N release")
    for name in ("code/baseline_maker_v1/run.py", "code/baseline_maker_v1/build.py",
                 "code/global_k62/construct.py", "metadata/METHOD_CONFIG.json", "metadata/R2_TEMPLATE.json"):
        need(manifest["files"][name] == expected["files"][name], "Maker contract mismatch: " + name)
    need(Path(intake).resolve() == HERE / "intake.py" and
         sha(HERE / "intake.py") == read(marker("workflow_intake"))["files"]["intake.py"],
         "Registered workflow intake required")
    return ordinary, key
