"""Recover a single verified composite export. Publish its standard root last."""
from contextlib import ExitStack
from fractions import Fraction
from itertools import combinations
import os
from pathlib import Path
import re

from bundle_runtime import PINS, atomic_create, need, raw, read, ref, sha
from global_k54.common import digest as file_digest
from partition_roots import original_partition
from prepared_input import check_pair
from steerdec.user_intent import digest, empty_rules
from workflow_operations import operation_lock, sync_directory
import optimizer_partition as partition
import user_intent_adapter as adapter
import user_intent_state as state
import workflow_staging as staging


CONSUMER_FILES = {'configuration.json', 'assignment.json', 'bind.json', 'bind-receipt.json'}


def location(value):
    path = Path(value)
    resolved = path.resolve()
    need(resolved.name and resolved == Path(os.path.abspath(path)) and not path.is_symlink(),
         'INVALID_EXPORT_LAYOUT: linked or ambiguous destination ' + str(path))
    if os.name == 'nt':
        need(not any(part.endswith((' ', '.')) or ':' in part or Path(part).is_reserved()
                     for part in resolved.parts[1:]), 'INVALID_EXPORT_LAYOUT: reserved Windows name')
    for parent in resolved.parents:
        need(not parent.exists() or parent.is_dir(), 'INVALID_EXPORT_LAYOUT: file ancestor ' + str(parent))
    return resolved


def layout(composite, out, receipt, admission, *, locked=False):
    """Include the private stage and every persistent lock in the collision check."""
    stage = admission.with_name(admission.name + '.staging')
    locks = [p.with_name(p.name + '.operation.lock') for p in (composite, out, receipt, admission, stage)]
    paths = [out, receipt, admission, stage, *locks]
    for a, b in combinations([composite, *paths], 2):
        need(not a.is_relative_to(b) and not b.is_relative_to(a),
             f'INVALID_EXPORT_LAYOUT: overlapping paths {a} and {b}')
    for path in paths:
        need(location(path) == path, 'INVALID_EXPORT_LAYOUT: redirected destination')
        # All published references must be representable before staging starts.
        os.path.relpath(path, receipt.parent)
        if path.exists():
            if path in (admission, stage):
                need(path.is_dir(), 'INVALID_EXPORT_LAYOUT: directory required ' + str(path))
            else:
                need(path.is_file(), 'INVALID_EXPORT_LAYOUT: file required ' + str(path))
                if path in locks:
                    # Windows locks byte zero even against a second local handle.
                    need(path.stat().st_nlink == 1 and (locked or path.read_bytes() == b'0'),
                         'EXPORT_LOCK_CONFLICT: ' + str(path))
    need(not (stage.exists() and admission.exists()), 'EXPORT_CONFLICT: two admission directories')
    root = admission if admission.exists() else stage
    if root.exists():
        need((root/'STAGING.json').is_file(), 'EXPORT_CONFLICT: unowned directory')
        members = {'STAGING.json', 'PARTITION.json', 'DERIVED_BINDING.json', 'EXTERNAL_ROOT.json', 'EXPORT.json'}
        for path in root.iterdir():
            if path.is_file():
                name = path.name.removesuffix('.part')
                need(name in members and (name == path.name or
                     (root == stage and name != 'STAGING.json' and not (root/name).exists())),
                     'EXPORT_CONFLICT: unexpected admission member')
            else:
                need(path.is_dir() and path.resolve() == path and (path.name == 'original-consumer' or
                     re.fullmatch(r'interrupted-consumer-[0-9a-f]{32}', path.name)) and
                     all(p.is_file() and p.name.removesuffix('.part') in CONSUMER_FILES for p in path.iterdir()),
                     'EXPORT_CONFLICT: unexpected consumer evidence')
        for member in root.rglob('*'):
            need(not member.is_symlink() and member.resolve() == member and (member.is_dir() or
                 (member.is_file() and member.stat().st_nlink == 1)), 'EXPORT_CONFLICT: linked or special member')
    if out.exists() or receipt.exists() or admission.exists():
        need(out.is_file() and (root/'EXPORT.json').is_file() and (root/'EXTERNAL_ROOT.json').is_file(),
             'EXPORT_CONFLICT: destinations do not belong to a prepared export')
    return stage


def evidence(verified, receipt):
    from wrapper_observations import phase_files
    root = Path(verified['evidence']['composite_plan']['path']).parent
    need(set(phase_files(root)) == {k for k in verified['observed_originals'] if k.startswith('wrapper_phase/')},
         'EXPORT_EVIDENCE_CHANGED: wrapper phases')
    for key, path in verified['observed_paths'].items():
        need(Path(path).is_file() == (verified['observed_originals'][key] == 'PRESENT'),
             'EXPORT_EVIDENCE_CHANGED: ' + key)
    records = {}
    for key, item in verified['evidence'].items():
        records[key] = ref(item['path'], receipt)
        need(records[key]['sha256'] == item['sha256'], 'EXPORT_EVIDENCE_CHANGED: ' + key)
    return records


def validate_root(root, admission, binding, payload, normalized, verified):
    """Reload outside the staging validation cache, including on an identical retry."""
    marker = root/'EXTERNAL_ROOT.json'
    header = read(root/'STAGING.json')
    need(raw(header['binding']) == raw(binding) and (root/'PARTITION.json').read_bytes() == raw(payload),
         'EXPORT_CONFLICT: different operation or partition')
    parent = adapter.load_parent(marker)
    record = parent['record']
    need(parent['kind'] == partition.EXTERNAL and parent['path'] == marker and
         record['producer_sha256'] == binding['producer'] and record['publication'] is None and
         record['published_UTC'] == header['started_UTC'] and record['submission_namespace'] == str(admission) and
         parent['revision_id'] == binding['revision'] and check_pair(parent['auth']) == binding['source'] and
         parent['auth']['descriptor'] == Path(verified['descriptor']).resolve() and
         record['partition'] == ref(root/'PARTITION.json', marker) and
         parent['original_bind'] == root/'original-consumer/bind.json' and
         parent['original_receipt'] == root/'original-consumer/bind-receipt.json' and
         parent['derived_binding'] == root/'DERIVED_BINDING.json', 'EXPORT_CONFLICT: admission changed')
    partition.payload_agrees(normalized, parent)
    # The standard reader validates the bound snapshot and receipt. Also verify
    # the exact inputs saved by va.receiver before completing a partial handoff.
    consumer = root/'original-consumer'
    configuration, assignment = original_partition(parent['auth'])
    need({p.name for p in consumer.iterdir()} == CONSUMER_FILES and
         (consumer/'configuration.json').read_bytes() == raw(configuration) and
         (consumer/'assignment.json').read_bytes() == raw(assignment),
         'EXPORT_CONFLICT: original consumer inputs changed')
    need(Fraction(parent['Q_exact']) == Fraction(verified['Q_exact']) and parent['rules'] == empty_rules(),
         'EXPORTED_NATIVE_Q_OR_RULE_MISMATCH')
    return parent


def prepare(admission, stage, auth, payload, normalized, operation, binding, verified):
    root = admission if admission.exists() else stage
    if root.exists():
        stamp = read(root/'STAGING.json')
        need(set(stamp) == {'binding', 'started_UTC'} and raw(stamp['binding']) == raw(binding) and
             raw(stamp) == (root/'STAGING.json').read_bytes(), 'EXPORT_CONFLICT: different request')
    if not (root/'EXTERNAL_ROOT.json').exists():
        need(root == stage and not (root/'EXPORT.json').exists(), 'EXPORT_CONFLICT: missing prepared root')
        data = dict(auth=auth, normalized=normalized, payload=payload)
        with state.validation_scope() as ctx:
            partition.stage_admission(data, admission, ctx, None, export=operation)
    validate_root(root, admission, binding, payload, normalized, verified)
    return root


def commit_files(root, admission, out, receipt, payload, attribution, verified):
    # References name the final logical locations. No caller-visible file
    # can precede this durable description of all three byte identities.
    value = dict(attribution,
        partition=dict(path=Path(os.path.relpath(out, receipt.parent)).as_posix(), sha256=file_digest(payload)),
        standard_root=dict(path=Path(os.path.relpath(admission/'EXTERNAL_ROOT.json', receipt.parent)).as_posix(),
                           sha256=sha(root/'EXTERNAL_ROOT.json')))
    ready = dict(schema='steerdec-composite-export-commit-v1', operation=sha(root/'STAGING.json'),
                 partition=file_digest(payload), standard_root=value['standard_root']['sha256'],
                 receipt=file_digest(value))
    need(evidence(verified, receipt) == value['original_evidence'], 'EXPORT_EVIDENCE_CHANGED')
    staging.export_member(root/'EXPORT.json', ready)
    sync_directory(root)
    for path, content in ((out, payload), (receipt, value)):
        atomic_create(path, content)
        sync_directory(path.parent)
    need(ref(out, receipt) == value['partition'] and sha(receipt) == ready['receipt'], 'EXPORT_FILES_CHANGED')
    if root != admission:
        need(sha(root/'EXTERNAL_ROOT.json') == ready['standard_root'] and
             evidence(verified, receipt) == value['original_evidence'], 'EXPORT_REFERENCE_MISMATCH')
        staging.promote(root, admission)
    return value, ready


def publish(composite, producer, out, receipt, admission, inspect, observations):
    composite = Path(composite).resolve(strict=True)
    need(composite.name and composite.is_dir(), 'INVALID_EXPORT_SOURCE')
    out, receipt, admission = map(location, (out, receipt, admission))
    stage = layout(composite, out, receipt, admission)
    # The isolated producer takes its own source lock. Acquire ours after it
    # returns and compare every evidence identity before using the result.
    verified = inspect(composite, producer)
    need(verified['producer'] == producer and verified['evidence']['producing_manifest']['sha256']
         == PINS['dependencies'][producer]['sha256'], 'EXPORT_PRODUCER_MISMATCH')
    descriptor = Path(verified['descriptor']).resolve()
    for path in (out, receipt, admission, stage):
        need(not path.is_relative_to(descriptor.parent) and
             not any(path.is_relative_to(item['path']) or Path(item['path']).is_relative_to(path)
                     for item in verified['evidence'].values()), 'INVALID_EXPORT_LAYOUT: source evidence')
    os.path.relpath(descriptor, admission)
    for item in verified['evidence'].values():
        os.path.relpath(item['path'], receipt.parent)
    with ExitStack() as stack:
        writers = [out, receipt, admission, stage]
        if producer in ('production', 'small_n'):
            writers.append(composite)
        for path in sorted(writers):
            stack.enter_context(operation_lock(path))
        layout(composite, out, receipt, admission, locked=True)
        auth = partition.authenticate_source(descriptor)
        need(auth['manifest_sha256'] == verified['prepared_manifest_sha256'] and
             auth['descriptor_sha256'] == verified['evidence']['descriptor']['sha256'] and
             auth['d']['scientific_binding'] == verified['source_binding'], 'EXPORT_SOURCE_MISMATCH')
        payload = dict(schema_version=partition.VERSION, project=partition.project_identity(auth),
            services=[dict(id=sid, name=sid, entities=[e for e in auth['type_order']
                      if verified['assignment'][e] == sid]) for sid in verified['services']],
            constraints=empty_rules(), producer=dict(name='SteerDec production composite endpoint', version='2'))
        normalized = partition.normalize(payload, auth)
        need(normalized['assignment'] == verified['assignment'], 'EXPORT_ENDPOINT_OWNERS_MISMATCH')
        attribution = dict(schema='steerdec-production-endpoint-export-v2',
            report_conflict=verified['report_conflict'], original_evidence=evidence(verified, receipt),
            producing_release=producer, **observations(verified), evidence_root_identity=verified['evidence_root_identity'],
            verification=verified['native_verification'], endpoint_state_id=verified['endpoint_state_id'],
            Q_exact=verified['Q_exact'], scientific_closure=verified['closure'],
            attribution='NEW_STANDARD_ROOT_AT_IMPORTED_ENDPOINT; earlier production history linked only by this receipt',
            new_model_calls=0)
        operation = dict(composite=str(composite), partition=str(out), receipt=str(receipt),
                         producer=producer, attribution_sha256=file_digest(attribution))
        source = PINS['dependencies']['standard']['sha256']
        _, _, revision = partition.root_identity(normalized, auth, str(admission), source)
        binding = staging.binding_for(admission, 'admission', auth, revision, source,
                                      payload_sha256=digest(payload), publication=None, export=operation)
        root = prepare(admission, stage, auth, payload, normalized, operation, binding, verified)
        value, ready = commit_files(root, admission, out, receipt, payload, attribution, verified)
        parent = validate_root(admission, admission, binding, payload, normalized, verified)
        need((admission/'EXPORT.json').read_bytes() == raw(ready) and
             sha(admission/'STAGING.json') == ready['operation'] and
             ref(parent['path'], receipt) == value['standard_root'] and
             ref(out, receipt) == value['partition'] and sha(receipt) == ready['receipt'] and
             evidence(verified, receipt) == value['original_evidence'], 'EXPORT_REFERENCE_MISMATCH')
        return dict(status='EXPORTED_ADMITTED_RELOADED', partition=str(out), receipt=str(receipt),
                    root=partition.summary(parent), new_model_calls=0, delivery_complete=False, **observations(verified))
