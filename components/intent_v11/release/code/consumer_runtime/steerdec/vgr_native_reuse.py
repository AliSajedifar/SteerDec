"""Reuse the archived capability only under its complete native runtime identity."""
from copy import deepcopy
from pathlib import Path
from .negative_native import NativeGate, runtime_identity
from .focus_output_contract import REVISION
from .weighted_pair_export import sha,raw_json
from .v3_turbomq import fingerprint


def qualified_gate(converter, vocabulary, output, recorded):
    converter,output=Path(converter),Path(output)
    identity=runtime_identity(converter,vocabulary)
    memory=recorded.get('memory',{});cap=recorded.get('capability',{})
    matched=(memory.get('runtime_identity')==identity and memory.get('status')=='PASS' and memory.get('max_sets')==10 and
        all(memory.get(k) is True for k in ('reverse_orders','token_and_character_pieces','escaped_ids','whole_set_union_positive_control','eos')) and
        cap.get('status')=='PASS' and cap.get('runtime_identity')==identity and
        cap.get('output_contract_revision')==memory.get('output_contract_revision')==REVISION)
    output.mkdir(parents=True,exist_ok=True)
    (output/'capability-reuse.json').write_bytes(raw_json(dict(status='REUSED_IDENTICAL_CAPABILITY' if matched else 'RUNTIME_CHANGED_REQUALIFY',
        runtime_identity=identity,recorded_capability_sha256=fingerprint(recorded),source=recorded.get('source'),
        actual_format_checks='Still required for every distinct request format.')))
    if not matched:return NativeGate(converter,vocabulary,output,focused=True)
    gate=NativeGate.__new__(NativeGate)
    gate.converter=converter;gate.vocabulary=vocabulary;gate.output=output;gate.cache={};gate.identity=identity
    gate.capability=deepcopy(cap);gate.memory_capability=deepcopy(memory)
    (output/'reused-capability.json').write_bytes(raw_json(recorded))
    return gate
