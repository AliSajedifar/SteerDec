"""Independent default request contract. No scientific policy or score changes."""
from copy import deepcopy
from pathlib import Path
import hashlib
from .common import require
from steerdec.v3_turbomq import fingerprint

REVISION='steerdec-default-request-direct-v1'
EXACT_REVISION='steerdec-optimizer-exact-preparation-v1'
PACKED_REVISION='steerdec-optimizer-bounded-source-refinement-exclusion-v1'
from contextvars import ContextVar
from contextlib import contextmanager
_POLICY=ContextVar('optimizer_source_policy',default=None)
def selected_revision(): return _POLICY.get() or REVISION
@contextmanager
def policy_scope(policy):
    require(policy in ('exact','packed'),'EXPLICIT_OPTIMIZER_SOURCE_POLICY')
    token=_POLICY.set(EXACT_REVISION if policy=='exact' else PACKED_REVISION)
    try: yield selected_revision()
    finally: _POLICY.reset(token)

EXPERIMENTS={k:'OFF' for k in ('ABC','synopsis_B','C','C2','incumbent_effects','context_guidance',
    'source_fallback_V2','fixed_K_repair','P5_A','RAM_cache_off')}
AUDIT_ONLY_FIELDS=(('optional_structural_exploration_aids','context_id'),)
GRAPH_WEIGHT_RULE=('Entire admitted native undirected graph: each nonself pair has weight max(1, admitted '
    'source-backed local METHOD_CALL site count across both directions). Admitted constructor/typed structural '
    'relations supply support; structural-only edges have weight 1 and do not add call-site counts. Not runtime traffic.')

def validate_revision(revision):
    require(revision in (None,REVISION,EXACT_REVISION,PACKED_REVISION),'UNKNOWN_REQUEST_CONTRACT_REVISION')

def enabled():
    from .channel import CURRENT
    c=CURRENT.get()
    return c is not None and c.get('request_contract') in (REVISION,EXACT_REVISION,PACKED_REVISION)

def validate_spec(spec):
    require(spec.get('request_contract') in (REVISION,EXACT_REVISION,PACKED_REVISION) and spec.get('optimizer_experiments')==EXPERIMENTS,
        'INDEPENDENT_DEFAULT_REQUEST_CONTRACT_AND_EXPERIMENTS_OFF')

def require_bundle(bundle):
    revision=bundle['settings'].get('request_contract')
    validate_revision(revision)
    from .channel import CURRENT
    c=CURRENT.get()
    require((None if c is None else c.get('request_contract'))==revision,'CONTROLLER_REQUEST_CONTRACT_MISMATCH')
    if revision:require(bundle['binding'].get('request_contract')==revision,'REQUEST_CONTRACT_RECOVERY_BINDING')

def model_projection(view):
    if not enabled():return view,[]
    out=deepcopy(view);omitted=[]
    for block,key in AUDIT_ONLY_FIELDS:
        if isinstance(out.get(block),dict) and key in out[block]:
            value=out[block].pop(key)
            omitted.append(dict(path=block+'.'+key,value=value,reason='Opaque audit identity; retained host-side'))
    return out,omitted

def require_receipt(receipt,format_value):
    from .channel import CURRENT
    ctx=CURRENT.get()
    if ctx is not None and ctx.get('request_contract')==PACKED_REVISION:
        from steerdec.refinement_exclusion import verify_receipt
        if verify_receipt(receipt,format_value):return
    from steerdec.direct_handle_focus import REVISION as OUTPUT_REVISION,STATUS,ADMISSION
    from steerdec.negative_focus import CapabilityError
    valid=bool(receipt and receipt.get('status')==STATUS and receipt.get('format_sha256')==fingerprint(format_value)
        and receipt.get('output_contract_revision')==OUTPUT_REVISION and receipt.get('host_admission')==ADMISSION
        and receipt.get('host_admission_identity')==fingerprint(ADMISSION) and receipt.get('native_exclusion_claim') is False)
    identity=receipt.get('runtime_identity',{}) if receipt else {}
    valid=valid and identity.get('request_contract_revision')==REVISION and identity.get('direct_source_sha256')==hashlib.sha256(
        (Path(__file__).resolve().parents[1]/'steerdec/direct_handle_focus.py').read_bytes()).hexdigest()
    if not valid:raise CapabilityError('NATIVE_WIRE_HOST_ADMISSION_UNESTABLISHED:before_reservation')

def verify_selection(selection,projection_audit=None):
    if not enabled():return
    from .channel import CURRENT,vocabulary
    universe=list(CURRENT.get()['forward'].values())
    u,b=vocabulary(universe,[r['focus'] for r in selection['audit']['certificates']])
    receipt=selection['native']
    if CURRENT.get().get('request_contract')==PACKED_REVISION:
        from steerdec.refinement_exclusion import context
        require(projection_audit is not None,'REFINEMENT_AUTHORITATIVE_VIEW_REQUIRED')
        expected=context(projection_audit['budgeted_history_full_authoritative_view'],selection['audit']['certificates'])
        require(selection.get('admission_context')==expected and receipt.get('admission_context')==expected,
                'REFINEMENT_STAGE_CONTEXT_BINDING')
        require(selection['output_contract_revision']==receipt['output_contract_revision'],'REFINEMENT_SELECTION_REVISION_BINDING')
    require(receipt['universe_sha256']==fingerprint(sorted(u)) and receipt['excluded_sets_sha256']==fingerprint(b),
        'DIRECT_NATIVE_HOST_CONTEXT_BINDING')
