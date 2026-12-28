"""Deterministic stage recovery under the destination's operation lock."""
import os
from pathlib import Path
from uuid import uuid4

from global_k54.common import read, exact, now, sha, raw
from prepared_input import check_pair
from steerdec.user_intent import require
from workflow_operations import sync_directory


def binding_for(out, purpose, auth, revision, producer, **inputs):
    return dict(destination=str(out), purpose=purpose, source=check_pair(auth),
                revision=revision, producer=producer, inputs=inputs)


def begin(out, purpose, auth, revision, producer, *, strict=False, **inputs):
    out = Path(out).resolve()
    stage = out.with_name(out.name + '.staging')
    require(not out.exists(), 'OUTPUT_EXISTS', 'Cannot replace a published destination')
    require(not stage.is_symlink(), 'STAGING_CONFLICT', 'Linked staging directory')
    marker = stage/'STAGING.json'
    binding = binding_for(out, purpose, auth, revision, producer, **inputs)
    if strict:
        # External files can outlive an interruption. Establish ownership in
        # one rename and never adopt even an empty pre-existing directory.
        if not stage.exists():
            initial_directory(stage, marker.name, dict(binding=binding, started_UTC=now()))
        require(marker.is_file() and not marker.is_symlink(),
                'STAGING_UNBOUND', 'Missing export ownership record')
    else:
        stage.mkdir(parents=True, exist_ok=True)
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


def export_member(path, value):
    """Only finish an interrupted write of the same bytes in an owned export."""
    partial = path.with_name(path.name + '.part')
    if partial.exists():
        require(not path.exists() and not partial.is_symlink() and partial.is_file() and
                partial.stat().st_nlink == 1 and raw(value).startswith(partial.read_bytes()),
                'STAGING_CONFLICT', 'Conflicting partial export member: ' + path.name)
    exact(path, value)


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


def episode_reservation(out):
    return out.with_name(out.name + '.episode-reservation.json')


def unissued(out):
    """The operation lock covers this check and the later reservation."""
    require(not episode_reservation(out).exists() and
            not any((out/name).exists() for name in (
                'EPISODE.json', 'RESULTS.json', 'TIMING.json', 'OPTIMIZER_RESULT_STATE.json',
                'RESULTS.presentation-v2.json', 'REPORT_FINALIZATION.v2.json')),
            'UNKNOWN_NOT_REISSUED', 'Reserved or incomplete native episode. Keep the seal for report finalize.')


def initial_directory(destination, member, value, write=exact):
    """Expose the directory and its complete ownership record in a single rename.

    A private interrupted prefix is never evidence of authority or a dispatch.
    A retry leaves it untouched and starts a fresh private initialization.
    """
    from tempfile import mkdtemp
    require(not destination.is_symlink() and not destination.exists(),
            'UNKNOWN_NOT_REISSUED', 'Initial publication already exists')
    temporary = Path(mkdtemp(prefix='.' + destination.name + '.init-', dir=destination.parent))
    marker = temporary/member
    write(marker, value)
    require(read(marker) == value, 'BINDING_ERROR', 'Initial registration changed')
    directory = marker.parent
    while directory != temporary:
        sync_directory(directory)
        directory = directory.parent
    promote(temporary, destination)


def prepare_binding(study, registration):
    """Set aside only an original, data-only bind interrupted before reservation."""
    from r2_pair.common import exact as native_exact
    unissued(study.parent)
    member = 'input/pair_data/USER_INTENT_REGISTRATION.json'
    require(not study.is_symlink(), 'UNKNOWN_NOT_REISSUED', 'Linked native work')
    if study.exists():
        marker = study/member
        require(marker.is_file() and marker.resolve() == marker and read(marker) == registration and
                all(p.name in ('input', 'BINDING_CHECK.json') for p in study.iterdir()),
                'UNKNOWN_NOT_REISSUED', 'Native work cannot be identified as the unissued binding')
        study.rename(study.with_name('interrupted-binding-' + uuid4().hex))
        sync_directory(study.parent)
    initial_directory(study, member, registration, native_exact)


def reserve_episode(out, episode):
    unissued(out)
    # This survives loss of the native output directory alongside an intact
    # translation. The native journal still owns each individual dispatch.
    exact(episode_reservation(out), episode)
    sync_directory(out.parent)
    exact(out/'EPISODE.json', episode)
    sync_directory(out)
