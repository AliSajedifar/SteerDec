"""Small, one-copy reports. Raw journals are never trimmed or reconstructed for export."""
import json
from pathlib import Path
import zipfile

from .explainability_records import encoded, sha

LOG_LIMIT = 96 * 1024
DIAGNOSTICS = ('dependencies.log', 'setup.log', 'server.log', 'progress.log', 'setup-metadata.jsonl',
    'runtime.json', 'runtime-paths.json', 'runtime-start.json', 'gpu-backend.json',
    'gpu-libraries.json', 'SETUP_ERROR.json', 'EXECUTION_ERROR.txt', 'CLEANUP_ERROR.json',
    'BOOTSTRAP_ERROR.txt', 'server-process.json', 'server-stopped.json')


def compact_report(target, payload, *, omissions=(), truncations=None):
    """One physical member per distinct byte sequence, with explicit alias metadata."""
    unique, aliases, by_hash = {}, {}, {}
    for name, raw in sorted(payload.items()):
        if name.lower().endswith(('.zip', '.tar', '.zst', '.gz')) or name == 'MANIFEST.json':
            raise ValueError('Nested archives and reserved manifest are not report members')
        digest = sha(raw)
        if digest in by_hash:
            aliases[name] = by_hash[digest]
        else:
            by_hash[digest] = name
            unique[name] = raw
    manifest = {'schema': 'steerdec-compact-report-v1', 'aliases': aliases,
        'omissions': list(omissions), 'truncations': truncations or {},
        'files': {n: {'bytes': len(raw), 'sha256': sha(raw)} for n, raw in unique.items()}}
    with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED) as archive:
        for name, raw in unique.items():
            archive.writestr(name, raw)
        archive.writestr('MANIFEST.json', encoded(manifest))
    path = Path(target)
    return {'path': str(path.resolve()), 'bytes': path.stat().st_size, 'sha256': sha(path.read_bytes())}


def _export_report(root, result, *, ledger=None, diagnostic_roots=(), extra_payload=None, successor=False, diagnostic_labels=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    payload = {'RESULT.json': encoded({k: v for k, v in result.items() if k != 'accounting'})}
    if 'accounting' in result:
        payload['ACCOUNTING.json'] = encoded(result['accounting'])
    payload['STATUS.md'] = (str(result['status'])+'\n\n'+
        str(result.get('message', result.get('failure', 'See structured accounting.')))+'\n\n'+
        'Current invocation: '+json.dumps(result.get('invocation', {}), sort_keys=True)+
        '\nZero within-run generation retries; successor cross-run re-execution is explicitly reported. A receipt does not imply a successful response.\n'+
        'Review this report in a fresh ChatGPT chat using Astra high, in English. Keep the current Codex task only for a narrow repair.\n'+
        'Live GPU fitness remains UNVERIFIED; usefulness and causal faithfulness remain NOT_EVALUATED.\n').encode()
    omissions = ['Model weights, executable libraries, caches, source/notebook copies and nested archives omitted.',
                 'Unchanged deterministic cards remain in the prior evidence; they are not duplicated.',
                 'Provider outputs, when present, are retained once in the complete raw journals.']
    payload.update(extra_payload or {})
    if successor:
        omissions[1] = 'Exact request grounding is included only for reserved successor jobs; unissued cards are omitted.'
        omissions[2] = 'Successor responses occur once as hash-addressed files referenced by raw journals.'
    truncations = {}
    if ledger is not None:
        ledger = Path(ledger)
        for name in (('authorization.json', 'ledger.jsonl') if successor else
                     ('authorization.json', 'ledger.jsonl', 'setup-recovery-v1_2.jsonl')):
            path = ledger/name
            if path.is_file():
                payload['ledger/'+name] = path.read_bytes()
            else:
                omissions.append('Missing expected campaign member: '+name)
    for index, folder in enumerate(dict.fromkeys(map(str, (root, *diagnostic_roots)))):
        absent = []
        for name in DIAGNOSTICS:
            path = Path(folder)/name
            if not path.is_file():
                absent.append(name)
                continue
            raw = path.read_bytes()
            label = (diagnostic_labels or {}).get(folder, str(index))
            member = 'diagnostics/'+label+'/'+name
            if any(marker in raw for marker in (b'output omitted after bounded log limit',
                                                 b'subprocess output omitted after 65536 bytes')):
                omissions.append({'diagnostic_member': member, 'capture_truncated': True,
                    'detail': 'Capture reached its bounded log limit; omitted byte count is unknown. '
                              'The captured file hash does not cover omitted output.'})
            if path.suffix in ('.log', '.txt', '.jsonl') and len(raw) > LOG_LIMIT:
                # Keep separate head/tail text excerpts; never pretend to preserve valid JSONL.
                size = LOG_LIMIT//2
                excerpt = member+'.excerpt.txt'
                payload[excerpt] = raw[:size]+b'\n[DIAGNOSTIC BYTES OMITTED; SEE MANIFEST]\n'+raw[-size:]
                truncations[excerpt] = {'original_bytes': len(raw), 'original_sha256': sha(raw),
                    'head_bytes': size, 'tail_bytes': size, 'omitted_bytes': len(raw)-2*size,
                    'original_path': str(path)}
            else:
                payload[member] = raw
        if absent:
            omissions.append({'diagnostic_root': folder, 'unavailable_members': absent})
    for name in ('RESULT.json', 'ACCOUNTING.json', 'STATUS.md'):
        if name in payload:
            (root/name).write_bytes(payload[name])
    if successor and result.get('status') == 'GPU_PILOT_COMPLETE':
        # Completed evidence only. This dependency-free path cannot dispatch or set up.
        # A reporting error remains separate from the historical runtime result.
        try:
            from .explainability_offline import derived_payload
            derived = derived_payload(payload)
        except Exception as exc:
            derived = {'OFFLINE_REVIEW_ERROR.json': encoded({
                'status': 'unknown', 'reason': type(exc).__name__+': '+str(exc),
                'original_status': result['status']})}
        payload.update(derived)
        for name, raw in derived.items():
            (root/name).write_bytes(raw)
    try:
        review = compact_report(root/'report_for_chatgpt.zip', payload,
                                omissions=omissions, truncations=truncations)
    except (Exception, KeyboardInterrupt) as exc:
        # Preserve the original execution status even when export itself fails.
        result['export_failure'] = type(exc).__name__+': '+str(exc)
        (root/'EXPORT_ERROR.json').write_bytes(encoded({'original_status': result['status'],
            'original_failure': result.get('failure'), 'export_failure': result['export_failure']}))
        print('Report export failed; original execution reason and evidence remain in '+str(root), flush=True)
        return result
    return {**result, 'review': review, 'full_audit': {'kind': 'durable_directory', 'path': str(root)}}


def export_report(root, result, **kwargs):
    try:
        return _export_report(root, result, **kwargs)
    except (Exception, KeyboardInterrupt) as exc:
        result['export_failure'] = type(exc).__name__+': '+str(exc)
        print('Export failed. Original status: '+result['status']+'; '+result['export_failure'], flush=True)
        try:
            (Path(root)/'EXPORT_ERROR.json').write_bytes(encoded(result))
        except OSError:
            pass
        return result
