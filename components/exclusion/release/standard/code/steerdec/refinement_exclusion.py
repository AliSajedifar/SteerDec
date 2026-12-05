"""Refinement-only flat whole-set exclusion, bound to host preparation facts."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
import hashlib
from time import perf_counter
from .v3_turbomq import canonical_json, fingerprint
from .weighted_representation import require
from .direct_handle_focus import OUTPUT, admit, ADMISSION as BASE_ADMISSION
from .refinement_positive_schema import schema

REVISION = 'six-displayed-handles-refinement-whole-set-v1'
STATUS = 'PASS_NATIVE_REFINEMENT_WHOLE_SET'
ADMISSION = dict(BASE_ADMISSION, forbidden_native_enforcement=True,
    schema=BASE_ADMISSION['schema'] + ['no array wholly contained in an excluded six-set'],
    native_duplicate_policy='Some host-invalid duplicate arrays are blocked; host uniqueness remains required')
ACTIVE = ContextVar('refinement_exclusion_preparation', default=None)


def sources():
    here=Path(__file__).parent
    return {name:hashlib.sha256((here/name).read_bytes()).hexdigest()
            for name in ('refinement_exclusion.py','refinement_positive_schema.py')}


def context(view, certificates):
    active=view['active_run']
    require(active['stage'] in ('draft','refinement_1','refinement_2'), 'REFINEMENT_AUTHENTIC_STAGE_REQUIRED')
    require(active['focus_components']==6 and active['limits']['native_set_limit']==10, 'REFINEMENT_UNCHANGED_HORIZON')
    return dict(stage=active['stage'], round=active['round'], parent_sha256=fingerprint(view['parent']),
                active_sha256=fingerprint(active), certificates_sha256=fingerprint(certificates))


@contextmanager
def scope(view, certificates):
    token=ACTIVE.set(context(view,certificates))
    try: yield ACTIVE.get()
    finally: ACTIVE.reset(token)


def selected():
    value=ACTIVE.get()
    return value is not None and value['stage'] in ('refinement_1','refinement_2')


def check(gate, format_, universe, forbidden):
    from .negative_native import compile_schema, NativeGrammar
    ctx=ACTIVE.get();require(ctx is not None,'REFINEMENT_STAGE_UNBOUND')
    if not selected():
        result=deepcopy(gate._check_wire(format_,universe,forbidden))
        result.update(admission_context=ctx,refinement_sources=sources())
        return result
    require(format_==schema(universe,forbidden),'REFINEMENT_UNQUALIFIED_FORMAT')
    identity=dict(gate.identity,output_contract_revision=REVISION,refinement_sources=sources())
    capability=dict(revision=REVISION,admission=ADMISSION,runtime_identity=identity,maximum_excluded_sets=10)
    key=fingerprint(dict(format=format_,universe=universe,forbidden=forbidden,context=ctx,identity=identity))
    if key in gate.cache:return deepcopy(gate.cache[key])
    began=perf_counter();grammar,seconds,gid=compile_schema(gate.converter,format_)
    tick=perf_counter();native=NativeGrammar(gate.vocabulary,grammar);init=perf_counter()-tick
    u=sorted(universe);cases=[(dict(abstain=True,focus=[]),True),
        (dict(abstain=False,focus=u[:5]),False),(dict(abstain=False,focus=u[:5]+['UNKNOWN']),False),
        (dict(abstain=True,focus=u[:6]),False)]
    cases += [(dict(abstain=False,focus=list(order)),False) for b in forbidden for order in (b,list(reversed(b)))]
    if not forbidden: cases.append((dict(abstain=False,focus=u[:6]),True))
    for b in forbidden:
        legal=next((sorted(set(b)-{old}|{new}) for old in b for new in u if new not in b
                    and not any(set(b)-{old}|{new}==set(x) for x in forbidden)),None)
        if legal:cases.extend([(dict(abstain=False,focus=legal),True),(dict(abstain=False,focus=list(reversed(legal))),True)])
    try:
        for obj,want in cases:
            for pieces in (False,True):
                require(native.accepts(canonical_json(obj),byte_pieces=pieces)[0]==want,'REFINEMENT_NATIVE_LANGUAGE_MISMATCH')
    finally:native.close()
    result=dict(status=STATUS,format_sha256=fingerprint(format_),output_contract_revision=REVISION,
        host_admission=ADMISSION,host_admission_identity=fingerprint(ADMISSION),runtime_identity=identity,
        excluded_sets_sha256=fingerprint(forbidden),universe_sha256=fingerprint(sorted(universe)),
        native_exclusion_claim=True,admission_context=ctx,refinement_sources=sources(),
        capability_identity=fingerprint(capability),capability=capability,
        converter_seconds=seconds,sampler_init_seconds=init,gate_seconds=perf_counter()-began,
        schema_bytes=len(canonical_json(format_).encode()),model_calls=0,**gid)
    (gate.output/(key+'.gbnf')).write_bytes(grammar)
    (gate.output/(key+'.json')).write_text(canonical_json(result))
    gate.cache[key]=deepcopy(result)
    return result


def verify_receipt(receipt,format_value):
    from va.request_contract import REVISION as REQUEST_REVISION
    require(type(receipt) is dict and receipt.get('admission_context',{}).get('stage') in ('draft','refinement_1','refinement_2'),
            'REFINEMENT_RECEIPT_STAGE_REQUIRED')
    require(receipt.get('refinement_sources')==sources(),'REFINEMENT_RECEIPT_SOURCE_BINDING')
    if receipt['admission_context']['stage']=='draft':return False
    identity=receipt.get('runtime_identity',{})
    capability=dict(revision=REVISION,admission=ADMISSION,runtime_identity=identity,maximum_excluded_sets=10)
    require(receipt.get('status')==STATUS and receipt.get('format_sha256')==fingerprint(format_value)
        and receipt.get('output_contract_revision')==REVISION and receipt.get('host_admission')==ADMISSION
        and receipt.get('host_admission_identity')==fingerprint(ADMISSION) and receipt.get('native_exclusion_claim') is True
        and identity.get('request_contract_revision')==REQUEST_REVISION and identity.get('refinement_sources')==sources()
        and receipt.get('capability')==capability and receipt.get('capability_identity')==fingerprint(capability)
        and identity.get('direct_source_sha256')==hashlib.sha256((Path(__file__).parent/'direct_handle_focus.py').read_bytes()).hexdigest(),
        'REFINEMENT_NATIVE_RECEIPT_UNESTABLISHED')
    return True
