"""Exclusive fresh roots and explicit, unchanged-pair interruption recovery."""
from pathlib import Path
from .contract import raw,decode,identity,require
from .profile import PROFILE
from experiments.boundary_planner.ledger import read

def policies(infra,planning=None):
    if infra.get('status')=='BLOCKED':
        return 'TERMINAL_PREPROJECT_INFRASTRUCTURE_FAILURE', 'Terminal preproject infrastructure failure. Preserve this root and report; it cannot be resumed or reset. Do not consume held replicate pairs to replace a failed primary.'
    if planning and planning.get('shared_integrity_failure'):
        return 'SHARED_INTEGRITY_FAILURE_NO_DISPATCH', 'Shared runtime/accounting/binding integrity failure: no later dispatch or same-root restart is authorized. Preserve all evidence and charges; report the precise failure.'
    if (any(s.get('reserved') and not s.get('completion') for s in infra.get('steps',[])) or
        planning and (planning.get('shared_integrity_failure') or any(s.get('reserved') and not s.get('completion') for s in planning['steps'].values()))):
        return 'CHARGED_OR_AMBIGUOUS_NO_RETRY', 'Charged/ambiguous or shared-integrity failure. Preserve all reservations; never retry or refund them. No automatic restart of this root.'
    return 'RECOVERABLE_UNCHANGED_PAIR', 'Recoverable interruption only: use the exact same seed notebook/input and root with explicit resume=True. Saved acknowledged calls are not repeated. Current runtime/model/context/vocabulary/placement must be admitted again. Ambiguous reservations close without retry.'

def open_root(folder,study,source,input_sha256,*,resume=False):
    root=Path(folder)
    require(root.name=='V5-l4-executable-repair-'+str(study['planner_seed']), 'SEED_ROOT_NAME')
    claim=dict(study_identity=identity(study),source_identity=source,input_sha256=input_sha256,profile=PROFILE)
    if not resume:
        root.mkdir(parents=True,exist_ok=False)
        with (root/'ROOT_CLAIM.json').open('xb') as f:f.write(raw(claim));f.flush();__import__('os').fsync(f.fileno())
    else:
        require(root.is_dir(),'RESUME_EXISTING_ROOT_REQUIRED')
        require(decode((root/'ROOT_CLAIM.json').read_bytes())==claim,'RESUME_EXACT_PAIR_REQUIRED')
        infra=read(root/'profile-preflight.jsonl')[1] if (root/'profile-preflight.jsonl').exists() else {}
        planning=read(root/'planning/planning.jsonl')[1] if (root/'planning/planning.jsonl').exists() else None
        kind,_=policies(infra,planning)
        require(kind=='RECOVERABLE_UNCHANGED_PAIR','TERMINAL_OR_AMBIGUOUS_ROOT_NO_RESTART')
    return root
