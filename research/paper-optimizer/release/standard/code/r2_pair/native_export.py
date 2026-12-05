"""Versioned, reference-backed native packaging; never generates science.

Legacy full exports remain self-contained and the default. Compact exports
require an explicit consumer root and authenticate every referenced byte.
"""
from contextlib import contextmanager, nullcontext
from pathlib import Path, PurePosixPath
import base64
import hashlib
import json
import os
import time
import zipfile
from .common import raw, sha, require
from .call_codec import read_calls

VERSION = 'steerdec-native-reference-export-v1'
ROOT_VERSION = 'steerdec-native-evidence-root-v1'
FULL = 'full'
COMPACT = 'compact-v1'
REQUIRED = {'REPORT.md', 'RESULTS.csv', 'TRAJECTORY.csv', 'STATES.jsonl', 'CALLS.jsonl', 'AUDIT.json'}
FULL_SENTENCE = 'Exact journal/checkpoint/table/request/provider bytes are embedded in AUDIT.json.disconnected_diagnostics; no live session is required.\n'
COMPACT_SENTENCE = 'REFERENCE-BACKED EXPORT v1: not self-contained. Exact raw evidence remains at the declared durable root; supply an explicit matching root and authenticate every reference before consumption. Full export remains available on demand.\n'

class Timings:
    def __init__(self): self.values = {}
    @contextmanager
    def phase(self, name):
        wall, cpu = time.perf_counter(), time.process_time()
        try: yield
        finally:
            row = self.values.setdefault(name, dict(calls=0, wall_seconds=0., cpu_seconds=0.))
            row['calls'] += 1
            row['wall_seconds'] += time.perf_counter() - wall
            row['cpu_seconds'] += time.process_time() - cpu

def phase(timings, name):
    return timings.phase(name) if timings is not None else nullcontext()

def relative(name):
    require(isinstance(name, str) and bool(name) and '\\' not in name and ':' not in name, 'P2_REFERENCE_PATH')
    path = PurePosixPath(name)
    require(not path.is_absolute() and str(path) == name and all(p not in ('', '.', '..') for p in path.parts), 'P2_REFERENCE_PATH')
    return path

def resolve(root, name):
    base = Path(root).resolve(strict=True)
    path = base.joinpath(*relative(name).parts).resolve(strict=True)
    require(path.is_relative_to(base) and path.is_file(), 'P2_REFERENCE_ESCAPE_OR_TYPE')
    return path

def file_identity(path):
    """Streaming exact byte authentication; no parsed-object reconstruction."""
    path = Path(path)
    before = path.stat()
    h = hashlib.sha256(); size = 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block); size += len(block)
        after_fd = os.fstat(stream.fileno())
    after = path.stat()
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    require(key(before) == key(after) == key(after_fd) and size == after.st_size, 'P2_REFERENCE_UNSTABLE')
    return dict(bytes=size, sha256=h.hexdigest())

def inventory(root):
    base = Path(root).resolve(strict=True)
    return sorted(p.relative_to(base).as_posix() for a in (base/'arms').iterdir() if a.is_dir()
                  for p in a.rglob('*') if p.is_file() and not p.name.endswith(('.lock', '.part')))

def evidence_inventory(diagnostics, campaign_manifest):
    """Canonical captured identities, independent of the physical root locator."""
    expected_arms = {row['arm_id'] for row in campaign_manifest['arms']}
    require(set(diagnostics['arms']) == expected_arms, 'P2_REQUIRED_ARM_COVERAGE')
    files = []
    for aid, arm in sorted(diagnostics['arms'].items()):
        relative(aid); require('/' not in aid, 'P2_ARM_ID')
        for name, record in sorted(arm['files'].items()):
            relative(name)
            require(not PurePosixPath(name).name.endswith(('.lock', '.part')), 'P21_EXCLUDED_EVIDENCE_PATH')
            require(type(record['bytes']) is int and record['bytes'] >= 0 and
                    isinstance(record['sha256'], str) and len(record['sha256']) == 64 and
                    all(c in '0123456789abcdef' for c in record['sha256']), 'P2_REFERENCE_IDENTITY_TYPE')
            files.append(dict(path='arms/'+aid+'/'+name, bytes=record['bytes'], sha256=record['sha256']))
    require(files and len({r['path'] for r in files}) == len(files), 'P2_EMPTY_OR_DUPLICATE_REFERENCES')
    return files

def root_binding(diagnostics, campaign_manifest, durable_locator):
    require(isinstance(durable_locator, str) and bool(durable_locator), 'P2_DURABLE_ROOT_REQUIRED')
    files = evidence_inventory(diagnostics, campaign_manifest)
    core = dict(version=ROOT_VERSION, durable_locator=durable_locator,
                campaign_manifest_sha256=sha(raw(campaign_manifest)), files=files)
    return dict(**core, identity=sha(raw(core)))

def verify_evidence(audit, *, evidence_root=None, expected_root_identity=None):
    """Fail closed. Claimed capture status is never used as readback proof."""
    diagnostics = audit.get('disconnected_diagnostics')
    require(isinstance(diagnostics, dict), 'P2_DIAGNOSTICS_REQUIRED')
    expected_arms = {row['arm_id'] for row in audit['campaign_manifest']['arms']}
    require(set(diagnostics['arms']) == expected_arms, 'P2_REQUIRED_ARM_COVERAGE')
    contract = audit.get('export_contract')
    count = size = 0
    if contract is not None:
        require(diagnostics.get('version') == 'r2-reference-diagnostics-v1', 'P2_REFERENCE_DIAGNOSTICS_VERSION')
        require(all(row.get('encoding') == 'external-reference-v1' and 'data' not in row
                    for arm in diagnostics['arms'].values() for row in arm['files'].values()), 'P2_REFERENCE_ENCODING')
        require(contract.get('version') == VERSION and contract.get('mode') == COMPACT
                and contract.get('self_contained') is False, 'P2_EXPORT_VERSION')
        bound = contract['evidence_root']
        require(bound == root_binding(diagnostics, audit['campaign_manifest'], bound['durable_locator']), 'P2_ROOT_BINDING')
        require(evidence_root is not None and expected_root_identity == bound['identity'], 'P2_EXPLICIT_MATCHING_ROOT_REQUIRED')
        require(inventory(evidence_root) == [r['path'] for r in bound['files']], 'P2_REFERENCE_COVERAGE')
        for row in bound['files']:
            actual = file_identity(resolve(evidence_root, row['path']))
            require(actual == {k:row[k] for k in ('bytes','sha256')}, 'P2_REFERENCE_MISMATCH:'+row['path'])
            count += 1; size += row['bytes']
        mode = COMPACT
    else:
        require(diagnostics.get('version') == 'r2-disconnected-diagnostics-v1', 'P2_FULL_DIAGNOSTICS_VERSION')
        for aid, arm in diagnostics['arms'].items():
            relative(aid); require('/' not in aid, 'P2_ARM_ID')
            for name, row in arm['files'].items():
                relative(name)
                require(row.get('encoding') == 'base64', 'P2_FULL_ENCODING')
                body = base64.b64decode(row['data'], validate=True)
                require(len(body) == row['bytes'] and sha(body) == row['sha256'], 'P2_EMBEDDED_EVIDENCE_MISMATCH')
                count += 1; size += len(body)
        require(count > 0, 'P2_EMPTY_FULL_EVIDENCE')
        mode = FULL
    require(not diagnostics.get('errors') and all(not a.get('read_error') for a in diagnostics['arms'].values()), 'P2_EVIDENCE_READ_INCOMPLETE')
    return dict(status='VERIFIED_BYTES', mode=mode, files=count, bytes=size,
                scientific_status='UNCHANGED_RECORDED_STATUS; byte verification does not promote scientific closure')

def read_native(review, *, evidence_root=None, expected_root_identity=None):
    """Real native reader: sealed archive, scientific members, calls and evidence."""
    path = Path(review['path'])
    require(file_identity(path) == {k:review[k] for k in ('bytes','sha256')}, 'P2_ARCHIVE_IDENTITY')
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and set(names) == REQUIRED, 'P2_ARCHIVE_MEMBERS')
        members = {n:archive.read(n) for n in names}  # ZIP CRC checked on each complete read.
    audit = json.loads(members['AUDIT.json'])
    require(set(audit['archive_member_hashes']) == REQUIRED-{'AUDIT.json'}, 'P2_MEMBER_BINDING_COVERAGE')
    for name, digest in audit['archive_member_hashes'].items():
        require(sha(members[name]) == digest, 'P2_MEMBER_BINDING:'+name)
    read_calls(members['CALLS.jsonl'], audit)
    verified = verify_evidence(audit, evidence_root=evidence_root, expected_root_identity=expected_root_identity)
    return members, audit, verified

def read_endpoint(result, *, evidence_root=None):
    review = result['review']
    members, audit, verified = read_native(review, evidence_root=evidence_root,
        expected_root_identity=review.get('evidence_root_identity'))
    states = [json.loads(line) for line in members['STATES.jsonl'].splitlines() if line]
    selected = [r for r in states if r.get('retained_endpoint') and r.get('endpoint_available')]
    require(len(selected) <= 1 and len(audit['arms']) == 1, 'P2_SINGLE_ARM_ENDPOINT')
    return (selected[0] if selected else None), verified

def read_audit_arms(result, *, evidence_root=None):
    review = result['review']
    _, audit, verified = read_native(review, evidence_root=evidence_root,
        expected_root_identity=review.get('evidence_root_identity'))
    return audit['arms'], verified

def publish(members, audit, calls, root, *, output_root=None, mode=FULL,
            durable_locator=None, timings=None, append_diagnostics=True, expected_inventory=None):
    """Common post-projection publication used by live export and saved re-export."""
    from .saved_diagnostics import capture, messages
    require(mode in (FULL, COMPACT), 'P2_EXPORT_MODE')
    diagnostics = capture(root, references=mode == COMPACT, timings=timings)
    if expected_inventory is not None:
        # Bind the capture used below, not a preflight followed by unchecked recapture.
        require(not diagnostics.get('errors') and
                all(not arm.get('read_error') for arm in diagnostics['arms'].values()),
                'P2_EVIDENCE_READ_INCOMPLETE')
        require(evidence_inventory(diagnostics, audit['campaign_manifest']) == expected_inventory,
                'P21_SOURCE_EVIDENCE_MISMATCH')
    members = dict(members); audit = dict(audit)
    text = members['REPORT.md'].decode('utf-8')
    if append_diagnostics:
        text += '\nSaved exceptions (exact journal fields):\n'+'\n'.join(messages(diagnostics))+'\n'+FULL_SENTENCE
    require(text.count(FULL_SENTENCE) + text.count(COMPACT_SENTENCE) == 1,
            'P2_REPORT_PORTABILITY_DECLARATION')
    source_sentence = FULL_SENTENCE if FULL_SENTENCE in text else COMPACT_SENTENCE
    text = text.replace(source_sentence, COMPACT_SENTENCE if mode == COMPACT else FULL_SENTENCE, 1)
    if mode == COMPACT:
        bound = root_binding(diagnostics, audit['campaign_manifest'], durable_locator or str(Path(root).resolve()))
        audit['export_contract'] = dict(version=VERSION, mode=COMPACT, self_contained=False,
            evidence_root=bound, capture_status='HASHED_AT_EXPORT; consumer must reauthenticate',
            scientific_status='Recorded audit/closure unchanged; reference integrity is a separate claim')
    else:
        audit.pop('export_contract', None)
    members['REPORT.md'] = text.encode()
    audit['archive_member_hashes'] = {n:sha(b) for n,b in members.items()}
    audit['disconnected_diagnostics'] = diagnostics
    with phase(timings, 'json_serialization'):
        members['AUDIT.json'] = raw(audit)
    dest = Path(output_root) if output_root is not None else Path(root)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest/'tm_b_result.zip'; part = dest/'tm_b_result.zip.part'
    with phase(timings, 'compression_write'):
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, body in members.items(): archive.writestr(name, body)
    with phase(timings, 'mandatory_export_readback'):
        with zipfile.ZipFile(part) as archive:
            require(archive.testzip() is None and len(archive.namelist()) == len(members)
                    and set(archive.namelist()) == set(members), 'Result ZIP verification failed')
            for name, body in members.items():
                require(archive.read(name) == body, 'Result member readback mismatch: '+name)
            require(raw(read_calls(archive.read('CALLS.jsonl'), audit)) == raw(calls), 'Result CALLS roundtrip failed')
        identity = file_identity(part)
    part.replace(target)
    review = dict(path=str(target), **identity)
    if mode == COMPACT: review.update(export_version=VERSION, evidence_root_identity=bound['identity'])
    return review

def saved_projection(members, audit):
    """Keep the fixed saved scientific projection; no loader/scorer/controller."""
    out = {n:b for n,b in members.items() if n != 'AUDIT.json'}
    base = {k:v for k,v in audit.items() if k not in ('disconnected_diagnostics','export_contract','archive_member_hashes')}
    return out, base, read_calls(members['CALLS.jsonl'], audit)

def reexport(review, evidence_root, output_root, *, mode=FULL, timings=None, durable_locator=None):
    members, audit, verified = read_native(review, evidence_root=evidence_root,
        expected_root_identity=review.get('evidence_root_identity'))
    expected = evidence_inventory(audit['disconnected_diagnostics'], audit['campaign_manifest'])
    members, audit, calls = saved_projection(members, audit)
    result = publish(members, audit, calls, evidence_root, output_root=output_root,
        mode=mode, durable_locator=durable_locator, timings=timings, append_diagnostics=False,
        expected_inventory=expected)
    return dict(review=result, source_verification=verified,
                source_binding=dict(status='MATCHED_CAPTURE_USED_FOR_PUBLICATION',
                    source_archive_sha256=review['sha256'], inventory_sha256=sha(raw(expected)),
                    files=len(expected), bytes=sum(row['bytes'] for row in expected)))

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Re-export an authenticated fixed native result; no science.')
    for name in ('review','evidence-root','output'): parser.add_argument('--'+name, required=True)
    parser.add_argument('--mode', choices=(FULL,COMPACT), default=FULL)
    args = parser.parse_args()
    from .export_guard import install_export_guard
    provenance = dict(forbidden_entries=[])
    install_export_guard(args.evidence_root, Path(__file__).resolve().parents[1], provenance)
    review = json.loads(Path(args.review).read_bytes())
    print(json.dumps(reexport(review, args.evidence_root, args.output, mode=args.mode)))

if __name__ == '__main__': main()
