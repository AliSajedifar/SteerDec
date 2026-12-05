"""Explicit offline archival verification, separate from diagnostic evaluation.

Reuses original episode readers on copies. Recorded provider evidence is replayed
without a live transport. Existing focused scans are verified, never full G1 or
new controls. Normal post-run reporting consumes the detached capture instead.
"""
import argparse
import hashlib
import json
from pathlib import Path

from .pilot_runtime import canonical_json, fingerprint


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_preparation(root, expected, context):
    import numpy as np
    from .preparation import PreparedProject, _validate, _read_json
    root = Path(root)
    if sha(root / 'manifest.json') != expected:
        raise ValueError('preparation_manifest_hash')
    manifest = _read_json(root / 'manifest.json')
    if set(manifest['files']) != {'preparation.json', 'vectors.npy', 'idf.npy'} or not manifest['complete']:
        raise ValueError('complete_frozen_preparation_required')
    for name, digest in manifest['files'].items():
        if sha(root / name) != digest:
            raise ValueError('preparation_file_hash:' + name)
    prep = PreparedProject(_read_json(root / 'preparation.json'),
        np.load(root / 'vectors.npy', allow_pickle=False), np.load(root / 'idf.npy', allow_pickle=False))
    _validate(prep)  # archived content identity; no re-extraction, fit or environment-freshness claim
    if not prep.ready or prep.preparation_id != context['preparation_id'] or prep.preparation_id != manifest['preparation_id']:
        raise ValueError('preparation_identity')
    if prep.metadata['config'] != context['configuration'] or prep.metadata['project']['edges'] != context['edges']:
        raise ValueError('preparation_graph_or_universe_mismatch')
    return prep, manifest


def capture(manifest_path, work):
    from .v3_common_parent_comparison import restore_result
    from .v3_episode_bundle import load_bundle as load_pf
    from .v3_acmeair_bundle import load_bundle as load_acme
    from .v3_episode import reconstruct as replay_pf
    from .v3_acmeair_episode import reconstruct as replay_acme
    from .pilot_proposals import state_dict
    from .v3_turbomq import fingerprint as endpoint_fingerprint
    manifest_path = Path(manifest_path).resolve()
    spec = json.loads(manifest_path.read_text(encoding='utf-8'))
    base = manifest_path.parent
    work = Path(work)
    work.mkdir(parents=True, exist_ok=False)
    projects, archives = {}, []
    for index, e in enumerate(spec['episodes']):
        if e['kind'] == 'plants-flowchat-v1':
            loader, replay = load_pf, replay_pf
        elif e['kind'] == 'acmeair-v2':
            loader, replay = load_acme, replay_acme
        else:
            raise ValueError('unsupported_episode_version')
        paths = {k: base / e[k]['path'] for k in ('input', 'result')}
        before = {k: sha(p) for k, p in paths.items()}
        if before != {k: e[k]['sha256'] for k in paths}:
            raise ValueError('archive_identity')
        inputs, binding, *_ = loader(paths['input'], e['published_sha'])
        journal, receipt = restore_result(paths['result'], work / str(index))
        state = replay(journal, inputs, binding)
        if not state['closed'] or state['torn_tail']:
            raise ValueError('complete_closed_journal_required')
        archive = {'kind': e['kind'], 'hashes': before, 'published_sha': e['published_sha'],
            'journal_sha256': state['journal_hash'], 'closed': state['closed'],
            'source_identity': state['header']['source'], 'original_receipt': receipt}
        archives.append(archive)
        for p, info in state['projects'].items():
            if p in projects:
                raise ValueError('duplicate_project')
            reference = spec['preparations'][p]
            prep, prep_manifest = verify_preparation(base / reference['path'], reference['manifest_sha256'], inputs[p]['context'])
            states = [{'revision': i, 'state': state_dict(s), 'Q': str(info['contract'].progress_order(s))}
                      for i, s in enumerate(info['states'])]
            attempts, revision = [], 0
            for a in info['attempts']:
                if a['outcome'] == 'committed':
                    revision += 1
                attempts.append({'attempt': a['reservation']['project_attempt'],
                    'parent_state_id': a['reservation']['parent_state_id'], 'retained_revision': revision,
                    'retained_state_id': states[revision]['state']['state_id'], 'outcome': a['outcome'],
                    'endpoint_hash': endpoint_fingerprint(a['endpoint']) if a.get('endpoint') else None,
                    'payload_sha256': a['reservation']['payload_sha256']})
            projects[p] = {'closed': state['closed'], 'states': states, 'attempts': attempts,
                'last_confirmed_state_id': info['state'].state_id, 'journal_sha256': state['journal_hash'],
                'preparation_id': prep.preparation_id, 'configuration': prep.metadata['config'],
                'preparation_manifest': prep_manifest, 'preparation_reference': reference,
                'initializer': spec['initializers'][p], 'initializer_provenance': inputs[p]['source_provenance']}
        if before != {k: sha(p) for k, p in paths.items()}:
            raise ValueError('historical_archive_mutated')
    result = {'schema': 'postrun-verified-capture-v1', 'manifest_sha256': sha(manifest_path),
        'verification': 'original closed-journal semantic replay on copies; no new proposal or architecture commit',
        'work': {'live_calls': 0, 'full_G1_scans': 0, 'new_controls': 0, 'new_architecture_commits': 0},
        'archives': archives, 'projects': projects}
    return {'sha256': fingerprint(result), 'capture': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--work', required=True, help='Fresh directory for original reader restoration')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if Path(args.output).exists():
        raise FileExistsError(args.output)
    result = capture(args.manifest, args.work)
    with Path(args.output).open('x', encoding='utf-8') as stream:
        stream.write(canonical_json(result) + '\n')
    print(json.dumps({'projects': {p: len(v['states']) for p, v in result['capture']['projects'].items()}, 'sha256': result['sha256']}))


if __name__ == '__main__':
    main()
