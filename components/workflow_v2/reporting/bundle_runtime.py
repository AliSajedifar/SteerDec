"""Explicit trusted producer pins; no source rewriting or identity substitution."""
from pathlib import Path
import hashlib, json, os, sys, tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
PINS = json.loads((HERE / 'PINS.json').read_bytes())
_verified = set()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    def unique(rows):
        out = {}
        for key, value in rows:
            need(key not in out, 'DUPLICATE_JSON_KEY:' + key)
            out[key] = value
        return out
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique)


def raw(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n').encode()


def ref(path, base):
    path = Path(path).resolve()
    return dict(path=Path(os.path.relpath(path, Path(base).resolve().parent)).as_posix(), sha256=sha(path))


def atomic_create(path, value):
    """Create only; an existing report is never overwritten, even in a race."""
    atomic_create_bytes(path, raw(value))


def atomic_create_bytes(path, data):
    """Preserve the producer's precise serialization, including numeric key order."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        need(path.read_bytes() == data, 'CONFLICTING_REPORT:' + str(path)); return
    fd, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            need(path.read_bytes() == data, 'CONFLICTING_REPORT:' + str(path))
    finally:
        os.unlink(temporary)


def verify(key):
    from release_view import view
    spec = PINS['dependencies'][key]
    root = view(spec['component']) if 'component' in spec else WORKSPACE / spec['root']
    if key not in _verified:
        marker = root / spec['manifest']
        need(sha(marker) == spec['sha256'], 'PINNED_MANIFEST_DRIFT:' + key)
        files = read(marker)['files']
        need(len(files) == spec['members'], 'RELEASE_MEMBER_COUNT:' + key)
        for name, expected in files.items():
            path = (root / name).resolve()
            need(path.is_relative_to(root.resolve()) and sha(path) == expected, 'PINNED_SOURCE_DRIFT:' + key + ':' + name)
        _verified.add(key)
    return root.resolve()


def standard():
    root = verify('standard')
    for key in ('v12', 'v11'):
        verify(key)
    need(sha(WORKSPACE / 'CURRENT_RELEASE.json') == PINS['production_pointer_sha256'],
         'PRODUCTION_POINTER_DRIFT')
    sys.path[:0] = [str(root / 'implementation'), str(root / 'code')]
    return root


def completion_reader():
    path = WORKSPACE / PINS['completion_reader']['path']
    need(sha(path) == PINS['completion_reader']['sha256'], 'COMPLETION_READER_DRIFT')
    import importlib.util
    spec = importlib.util.spec_from_file_location('retained_completion', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def production(key):
    need(key in PINS['production_wrappers'], 'UNSUPPORTED_PRODUCTION_READER')
    root = verify(key)
    entry = PINS['production_wrappers'][key]
    wrapper = root / 'implementation' if 'component' in entry else WORKSPACE / entry['root']
    for name, expected in entry['files'].items():
        need(sha(wrapper / name) == expected, 'PRODUCTION_WRAPPER_DRIFT:' + name)
    return root, wrapper.resolve()
