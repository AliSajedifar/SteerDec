"""Deterministic stage recovery under the destination's operation lock."""
import os
from pathlib import Path
from uuid import uuid4

from global_k54.common import read, exact, now, sha
from prepared_input import check_pair
from steerdec.user_intent import require
from workflow_operations import sync_directory


def begin(out, purpose, auth, revision, producer, **inputs):
    out = Path(out).resolve()
    stage = out.with_name(out.name + '.staging')
    require(not out.exists(), 'OUTPUT_EXISTS', 'Cannot replace a published destination')
    require(not stage.is_symlink(), 'STAGING_CONFLICT', 'Linked staging directory')
    stage.mkdir(parents=True, exist_ok=True)
    marker = stage/'STAGING.json'
    binding = dict(destination=str(out), purpose=purpose, source=check_pair(auth),
                   revision=revision, producer=producer, inputs=inputs)
    if marker.exists():
        saved = read(marker)
        require(saved['binding'] == binding, 'STAGING_CONFLICT', 'Preserved work belongs to a different request')
        return stage, saved['started_UTC']
    require(not any(p.name != 'STAGING.json.part' for p in stage.iterdir()),
            'STAGING_UNBOUND', 'Missing staging identity. Preserve this directory for explicit review.')
    stamp = now()
    exact(marker, dict(binding=binding, started_UTC=stamp))
    sync_directory(stage)
    return stage, stamp


def original(auth, stage, configuration, assignment):
    from va.receiver import invoke
    from user_intent_adapter import RELEASE
    work = stage/'original-consumer'
    output = work/'bind.json'
    proof = work/'bind-receipt.json'
    require(not work.is_symlink(), 'STAGING_CONFLICT', 'Linked consumer evidence')
    if work.exists():
        for name, value in (('configuration.json', configuration), ('assignment.json', assignment)):
            if (work/name).exists():
                require(read(work/name) == value, 'STAGING_CONFLICT', 'Consumer inputs changed')
        if proof.is_file() and output.is_file() and 'output_sha256' in read(proof):
            receipt = read(proof)
            require(receipt['returncode'] == 0 and receipt['data_only'] is True and
                    receipt['output_sha256'] == sha(output.read_bytes()) and
                    receipt['descriptor_sha256'] == check_pair(auth)['descriptor_sha256'],
                    'STAGING_CONFLICT', 'Original bind receipt changed')
            return read(output)
        # Bind is data-only. Never synthesize a receipt for incomplete output.
        work.rename(stage/('interrupted-consumer-' + uuid4().hex))
    result, _ = invoke(auth['descriptor'], work, 'bind', runtime_root=RELEASE/'code/consumer_runtime',
                       configuration=configuration, assignment=assignment)
    check_pair(auth)
    return result


def promote(stage, out):
    require(not Path(out).exists(), 'OUTPUT_EXISTS', 'Destination appeared during staging')
    sync_directory(stage)
    os.replace(stage, out)
    sync_directory(Path(out).parent)
