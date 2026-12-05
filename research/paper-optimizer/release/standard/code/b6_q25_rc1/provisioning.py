"""Create-once setup invocations; scientific journals and runtime caches stay put."""
import uuid
from pathlib import Path
from .binding import raw, read, sha, require

REVISION = 'B6_PROVISIONING_INVOCATION_V1'


def allocate(store, state, invocation_id=None):
    invocation_id = invocation_id or uuid.uuid4().hex
    require(isinstance(invocation_id, str) and len(invocation_id) == 32
            and all(c in '0123456789abcdef' for c in invocation_id), 'PROVISIONING_INVOCATION_ID')
    relative = 'infrastructure/invocations/' + invocation_id
    directory = store.root / relative
    directory.parent.mkdir(parents=True, exist_ok=True)
    # The exclusive directory claim survives processes/restarts, unlike a counter.
    directory.mkdir(exist_ok=False)
    identity = {k: state.get(k) for k in ('source', 'profile', 'seed', 'subject',
                'fresh_only', 'started', 'conditional_saved_catalog', 'staged_catalog')}
    receipt = dict(version=REVISION, invocation_id=invocation_id, directory=relative,
                   diagnostics=relative + '/PROVISIONING_DIAGNOSTICS.jsonl',
                   scientific_work=identity, scientific_work_sha256=sha(raw(identity)))
    store.put(relative + '/INVOCATION.json', receipt, True)
    return directory, receipt


def saved(work):
    """Read both layouts without creating, moving or editing evidence."""
    root = Path(work)
    result = []
    legacy = root / 'infrastructure/PROVISIONING_DIAGNOSTICS.jsonl'
    if legacy.is_file():
        result.append(dict(layout='LEGACY_FLAT', diagnostics=legacy.relative_to(root).as_posix(),
                           diagnostics_sha256=sha(legacy.read_bytes())))
    for path in sorted(root.glob('infrastructure/invocations/*/INVOCATION.json')):
        receipt = read(path)
        require(receipt['version'] == REVISION and receipt['invocation_id'] == path.parent.name
                and receipt['directory'] == path.parent.relative_to(root).as_posix()
                and receipt['diagnostics'] == receipt['directory'] + '/PROVISIONING_DIAGNOSTICS.jsonl'
                and receipt['scientific_work_sha256'] == sha(raw(receipt['scientific_work'])),
                'PROVISIONING_RECEIPT_IDENTITY')
        log = root / receipt['diagnostics']
        result.append(dict(layout=REVISION, receipt=receipt, receipt_sha256=sha(path.read_bytes()),
                           diagnostics_sha256=sha(log.read_bytes()) if log.is_file() else None))
    return result
