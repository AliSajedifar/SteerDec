"""Correlate a live failure to the episode that owned the invocation."""
import re
from pathlib import Path
from uuid import uuid4

from global_k54.common import read, exact, now, sha, raw
from steerdec.user_intent import require


def begin():
    return dict(invocation_id=uuid4().hex, attempt_started_UTC=now(), stage='NATIVE_BIND')


def target(directory, stem, invocation_id):
    first = directory/(stem + '.json')
    if first.exists() or first.is_symlink():
        return directory/f'{stem}.{invocation_id}.json'
    return first


def locations(edited):
    import user_intent_adapter as a
    out = edited['path'].parent
    if edited['kind'] == a.PARTITION_START:
        return 'PARTITION_STATUS', [out]
    return 'FEATURE_STATUS', [out, out.with_name(out.name + '.translation')]


def belongs(path, value, edited):
    if not isinstance(value, dict) or value.get('request_id') != edited['record']['request_id']:
        return False
    if path.parent == edited['path'].parent:
        return value.get('revision_id') == edited['revision_id']
    return value.get('public_edit_exists') is False and 'revision_id' not in value


def history(edited, progress):
    """Freeze earlier attempts before reservation. Never infer ownership from order or mtime."""
    import user_intent_adapter as a
    stem, folders = locations(edited)
    out = folders[0]
    prior = []
    pattern = re.compile(stem + r'(?:\.[0-9a-f]{32})?\.json')
    for folder in folders:
        for path in sorted(folder.glob(stem + '*.json')):
            if not pattern.fullmatch(path.name):
                continue
            if path.is_symlink() or not path.is_file():
                continue
            value = read(path)
            if (belongs(path, value, edited) and value.get('invocation_id') and
                    path.name in (stem + '.json', f"{stem}.{value['invocation_id']}.json")):
                require(value['invocation_id'] != progress['invocation_id'], 'BINDING_ERROR', 'Repeated attempt')
                prior.append(a.reference(path, out/'EPISODE.json'))
    name = target(out, stem, progress['invocation_id']).name
    progress.update(failure_target=name, stage='EPISODE_RESERVATION')
    return dict(invocation_id=progress['invocation_id'], attempt_started_UTC=progress['attempt_started_UTC'],
                failure_target=name, prior_failures=prior)


def record(directory, stem, failure, progress):
    from workflow_operations import sync_directory
    owner = progress['invocation_id']
    name = progress.get('failure_target', target(directory, stem, owner).name)
    require(name in (stem + '.json', f'{stem}.{owner}.json'), 'BINDING_ERROR', 'Attempt failure location')
    path = directory/name
    failure.update(progress, failed_UTC=now())
    if failure.get('scientific_endpoint_complete'):
        failure['status'] = 'ENDPOINT_PUBLICATION_FAILED'
    require(not path.is_symlink(), 'BINDING_ERROR', 'Linked attempt record')
    exact(path, failure)
    sync_directory(directory)


def failed_publication(final, progress):
    """Only a live first publication may add a failure to the original attempt."""
    import user_intent_adapter as a
    path = final['path']
    if (path.parent/'REPORT_FINALIZATION.v2.json').exists():
        return
    episode_path = a.checked_reference(final['record']['episode'], path)
    episode = read(episode_path)
    stem = 'PARTITION_STATUS' if 'PARTITION_START.json' == Path(
        final['record']['edited_parent']['path']).name else 'FEATURE_STATUS'
    ownership = dict(stage='REPORT_FINALIZATION', episode_sha256=sha(episode_path.read_bytes()),
                     **{key: episode[key] for key in ('invocation_id', 'attempt_started_UTC', 'failure_target')})
    failure = dict(progress, request_id=episode['request_id'], revision_id=episode['revision_id'])
    record(episode_path.parent, stem, failure, ownership)


def evidence(edited, final, receipt, work):
    """Only the registered attempt can report a failure of this endpoint."""
    import user_intent_adapter as a
    if edited.get('historical_reader'):
        return {}, {}
    path = a.checked_reference(final['record']['episode'], final['path'])
    episode = read(path)
    owner = episode['invocation_id']
    stem, folders = locations(edited)
    current, prior = {}, {}
    for link in episode['prior_failures']:
        previous = a.checked_reference(link, path)
        value = read(previous)
        require(previous.parent in folders and belongs(previous, value, edited) and
                value['invocation_id'] != owner and previous.name in
                (stem + '.json', f"{stem}.{value['invocation_id']}.json"),
                'BINDING_ERROR', 'Earlier failure ownership')
        reference = a.reference(previous, receipt)
        prior[reference['path']] = reference
    name = episode['failure_target']
    require(name in (stem + '.json', f'{stem}.{owner}.json'), 'BINDING_ERROR', 'Episode failure location')
    candidate = path.parent/name
    if candidate.is_file() and not candidate.is_symlink():
        value = read(candidate)
        if isinstance(value, dict) and value.get('invocation_id') == owner:
            require(belongs(candidate, value, edited) and value['failure_target'] == name and
                    value['attempt_started_UTC'] == episode['attempt_started_UTC'] and
                    value['episode_sha256'] == sha(path.read_bytes()) and
                    value['stage'] in ('ENDPOINT_PUBLICATION', 'LIVE_REPORT', 'PUBLIC_TIMING', 'REPORT_FINALIZATION') and
                    value.get('endpoint_revision', final['revision_id']) == final['revision_id'],
                    'BINDING_ERROR', 'Endpoint failure ownership')
            if 'closure' in value:
                require(raw(value['closure']) == raw(final['record']['closure']),
                        'BINDING_ERROR', 'Failure closure conflicts with the endpoint')
            if 'invocation' in value:
                require(raw(value['invocation']) == raw(work) and
                        raw(value['new_model_calls']) == raw(work['physical_starts']),
                        'BINDING_ERROR', 'Failure counters conflict with the original episode')
            current[name] = a.reference(candidate, receipt)
    return current, prior
