"""Constrained publication is a one-way chain. The receipt is written last."""
from pathlib import Path
import math
from global_k54.common import read, digest, sha
from steerdec.user_intent import require

VERSION = 'STEERDEC_PRE_MAKER_INTENT_V2_1'
ENVELOPE = 'steerdec-constrained-draft-v1'


def operation(out):
    """The root can name the earlier science seal without hashing a future receipt."""
    out = Path(out).resolve()
    return dict(kind=ENVELOPE, directory=str(out),
                submission_sha256=sha((out/'SUBMISSION.json').read_bytes()),
                seal_sha256=sha((out/'maker/CONSTRAINED_SEAL.json').read_bytes()))


def draft(out, public):
    return dict(schema=ENVELOPE, submission_sha256=sha((out/'SUBMISSION.json').read_bytes()),
                payload=public)


def history(out, folder):
    return {p.name: sha(p.read_bytes()) for p in sorted((out/folder).glob('*.json'))}


def terminal(out):
    timing = read(out/'TIMING.json')
    duration = timing['seconds']
    require(timing['operation'] == operation(out) and type(duration) in (float, int) and
            math.isfinite(duration) and duration >= 0 and timing['mode'] in ('LIVE', 'OFFLINE_RECOVERY'),
            'BINDING_ERROR', 'Invalid constrained timing')
    attempts = history(out, 'provider_attempts')
    states = []
    for index, name in enumerate(sorted(attempts), 1):
        item = read(out/'provider_attempts'/name)
        require(name == f'{index:06d}.json' and item['submission_sha256'] == timing['operation']['submission_sha256']
                and item['cleanup'] in ('UNKNOWN', 'FAILED', 'COMPLETE'), 'BINDING_ERROR', 'Provider attempt')
        states.append(item['cleanup'])
    require(states, 'BINDING_ERROR', 'Missing original provider history')
    return dict(schema='steerdec-constrained-terminal-v1', status='READY_FOR_RECEIPT',
                operation=operation(out), timing_sha256=digest(timing), provider_attempts=attempts,
                cleanup=states, standard_root_sha256=sha((out/'standard/EXTERNAL_ROOT.json').read_bytes()),
                final_partition_sha256=sha((out/'FINAL_PARTITION.json').read_bytes()))


def check(parent, prospective=None):
    """Check selection without routing back through load_parent or importing a feature."""
    import user_intent_adapter as a
    import optimizer_partition as partition
    root = parent['path'].resolve()
    out = root.parent.parent
    marker = out/'PRODUCTION_RECEIPT.json'
    require(prospective is not None or marker.is_file(), 'PUBLICATION_PENDING',
            'Run pre-maker execute with the original submission for offline completion')
    value = prospective if prospective is not None else read(marker)
    origin = operation(out)
    require(root == out/'standard/EXTERNAL_ROOT.json' and
            parent['record']['submission_namespace'] == str(root.parent) and
            parent['record']['publication'] == origin == parent['lineage']['publication'],
            'BINDING_ERROR', 'Constrained publication location or origin changed')
    submission = read(out/'SUBMISSION.json')
    seal_path = out/'maker/CONSTRAINED_SEAL.json'
    seal = read(seal_path)
    terminal_record = terminal(out)
    failures = history(out, 'failures')
    require(read(out/'TERMINAL_STATUS.json') == terminal_record and value['failures'] == failures and
            value['cleanup'] == terminal_record['cleanup'] and
            value['record_hash'] == digest({k:v for k,v in value.items() if k != 'record_hash'}) and
            value['schema'] == 'steerdec-constrained-maker-receipt-v2' and value['version'] == submission['version'] == VERSION,
            'BINDING_ERROR', 'Constrained receipt or terminal changed')
    if value['status'] == 'SUCCESS':
        require(not failures and terminal_record['cleanup'] == ['COMPLETE'] and
                read(out/'TIMING.json')['mode'] == 'LIVE', 'BINDING_ERROR', 'Incomplete original operation')
    elif value['status'] == 'COMPLETED_AFTER_RETRY':
        require(terminal_record['cleanup'][-1] == 'COMPLETE' and
                (failures or len(terminal_record['cleanup']) > 1), 'BINDING_ERROR', 'Missing retry evidence')
    else:
        require(value['status'] == 'COMPLETED_OFFLINE' and value['publication_model_calls'] == 0,
                'BINDING_ERROR', 'Unconfirmed offline completion')
    require(seal['schema'] == 'steerdec-constrained-maker-seal-v2' and
            seal['record_hash'] == digest({k:v for k,v in seal.items() if k != 'record_hash'}) and
            seal['status'] == 'SEALED_BEFORE_EVALUATION' and
            value['standard_producer_sha256'] == seal['standard_producer_sha256'] ==
            submission['standard_producer_sha256'] == parent['record']['producer_sha256'] ==
            value['frozen_pins']['standard_manifest_sha256'] and
            value['feature_code'] == submission['feature_code'] == seal['feature_code'] and
            value['unique_baselines'] == seal['unique_baselines'] == 1 and
            value['constructor_executions'] == seal['constructor_executions'] and
            value['optimizer_episodes'] == value['alternative_baselines'] == 0,
            'BINDING_ERROR', 'Constrained producer or seal changed')
    for ref in seal['artifacts'].values():
        a.checked_reference(ref, seal_path)
    refs = {name: a.checked_reference(ref, marker) for name, ref in value['artifacts'].items()}
    required = dict(terminal=out/'TERMINAL_STATUS.json', timing=out/'TIMING.json', standard_root=root,
                    descriptor=parent['auth']['descriptor'], final_partition=out/'FINAL_PARTITION.json',
                    seal=seal_path, submission=out/'SUBMISSION.json', policy=out/'K_POLICY.json',
                    K_decision=out/'maker/K_DECISION.json', constructed_partition=out/'CONSTRUCTED_PARTITION.json')
    require(all(refs[k] == path for k,path in required.items()), 'BINDING_ERROR', 'Publication references')
    final = partition.public_content(parent)
    final['native_state'] = dict(a.reference(root, refs['final_partition']), revision_id=parent['revision_id'])
    decision = read(refs['K_decision'])
    policy = read(refs['policy'])
    require(final == read(refs['final_partition']) and
            digest(read(refs['constructed_partition'])['payload']) == seal['partition_sha256'] and
            read(refs['constructed_partition']) == read(root.parent/'PARTITION.json') and
            seal['K_decision_sha256'] == digest(decision) and seal['policy_sha256'] == digest(policy) and
            value['K'] == len(parent['catalog']) == decision['chosen_K'] and
            value['K_origin'] == decision['origin'] and value['allowed_K'] == policy['allowed_K'] and
            value['rules_satisfied'] is True and value['native_revision_id'] == parent['revision_id'] and
            value['ownership_sha256'] == digest(parent['assignment']) and value['rules_sha256'] == digest(parent['rules']) and
            value['catalog_sha256'] == digest(parent['catalog']) and value['Q_exact'] == parent['Q_exact'],
            'BINDING_ERROR', 'Constrained output differs from the completed operation')
    return value
