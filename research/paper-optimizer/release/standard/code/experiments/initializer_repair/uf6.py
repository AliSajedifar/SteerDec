"""Opt-in request-only R2-UF6 adapter; numerical engine source stays unchanged."""
from pathlib import Path
from contextlib import contextmanager,ExitStack
from copy import deepcopy
from time import perf_counter
import json
from unittest.mock import patch
from .uf6_language import REVISION,format_value,grammar,validate_format,normalize,wire_accepts
from steerdec.negative_focus import CapabilityError
from steerdec.negative_native import NativeGrammar,runtime_identity
from steerdec.v3_turbomq import fingerprint,canonical_json
from steerdec.weighted_pair_export import raw_json,sha
ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'uf6_runtime'
OUTPUT_SENTENCE='Serialize positive focus IDs in canonical increasing order; order only serializes the unordered set and is not a relevance rank.'

def runtime_profile():return json.loads((DATA/'RUNTIME.json').read_bytes())
def check_runtime(value):
    if value!=runtime_profile() or value['qualification']!='PASS':raise CapabilityError('UNQUALIFIED_UF6_RUNTIME_BINDING')
def generation_profile():
    return dict(revision=REVISION,focus_k=6,serialization='canonical increasing component IDs',max_excluded_sets=10,
        language_sha256=sha(Path(__file__).with_name('uf6_language.py').read_bytes()),adapter_sha256=sha(Path(__file__).read_bytes()),
        runtime_profile=runtime_profile(),native_backend_changed=False,numerical_engine_changed=False,sampling_distribution_identical_to_history=False)

def apply_format(payload,universe,certificates,*,focus_k=6):
    if focus_k!=6:raise CapabilityError('UF6_REQUIRES_F6')
    records=[c.record for c in certificates];out=deepcopy(payload);out['format']=format_value(universe,[r['focus'] for r in records])
    return out,dict(language_version=REVISION,old_format_sha256=fingerprint(payload['format']),new_format_sha256=fingerprint(out['format']),
        certificates=records,changed_fields=['format'],format_bytes=len(canonical_json(out['format']).encode()),body_bytes=len(canonical_json(out).encode()))

def require_native(receipt,value,*,focus_k=None):
    if not receipt or receipt.get('status')!='PASS' or receipt.get('format_sha256')!=fingerprint(value) or receipt.get('output_contract_revision')!=REVISION or receipt.get('focus_k')!=6 or focus_k not in (None,6):
        raise CapabilityError('UF6_NATIVE_ENFORCEMENT_UNESTABLISHED:before_reservation')

def diagnose(body,public,fmt):
    from steerdec.v3_shadow import _unique_object
    from steerdec.v3_focus_public import parse_response
    result=dict(revision=REVISION,wire_schema_valid=False,wire_error=None,contradictory_output_mode=False,protocol_error=None)
    try:
        value=json.loads(body,object_pairs_hook=_unique_object,parse_constant=lambda v:(_ for _ in ()).throw(ValueError('Nonfinite JSON')))
        result['wire_schema_valid']=wire_accepts(value,fmt)
        result['contradictory_output_mode']=type(value) is dict and value.get('abstain') is True and bool(value.get('focus'))
        if not result['wire_schema_valid']:result['wire_error']='UF6 requires empty abstention or exactly six distinct increasing in-universe IDs outside excluded whole sets'
    except (ValueError,TypeError,KeyError,RecursionError) as exc:result['wire_error']=str(exc)
    try:parse_response(body,public)
    except (ValueError,TypeError,RecursionError) as exc:result['protocol_error']=type(exc).__name__+': '+str(exc)
    return result

class NativeGate:
    def __init__(self,model,converter,vocabulary,output,*,focus_k=6,recorded=None):
        if focus_k!=6:raise CapabilityError('UF6_REQUIRES_F6')
        from experiments.focus_k.model import qualification
        if qualification(model)=='UNQUALIFIED':raise CapabilityError('UNQUALIFIED_NATIVE_PROFILE')
        self.focus_k=6;self.vocabulary=vocabulary;self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.identity=dict(runtime_identity(Path(converter),vocabulary),generation_profile=generation_profile(),model_profile_identity=model.identity)
        self.cache={};self.capability=recorded if recorded and recorded.get('runtime_identity')==self.identity and recorded.get('status')=='PASS' else None
    def qualify_memory(self):
        if self.capability:return self.capability
        u=sorted(['qualified.component_'+str(i).zfill(3) for i in range(62)]+['quote"component','back\\slash','Unicode_Ω'])
        rows=[]
        for count in (0,1,2,3,10):
            blocks=[u[:5]+[u[5+i]] for i in range(count)]
            rows.append(self.check(format_value(u,blocks),u,blocks))
        self.capability=dict(status='PASS',runtime_identity=self.identity,output_contract_revision=REVISION,focus_k=6,max_sets=10,
            checks=rows,scope='Representative native masks; exhaustive small-universe coverage separately recorded',model_calls=0,weights_loaded=False)
        (self.output/'capability.json').write_bytes(raw_json(self.capability));return self.capability
    def check(self,fmt,universe,forbidden):
        tick=perf_counter();validate_format(fmt,universe,forbidden);u,blocked=normalize(universe,forbidden);body,info=grammar(u,blocked)
        key=fingerprint(dict(format=fmt,identity=self.identity))
        if key in self.cache:return self.cache[key]
        from steerdec.transport_phase import grammar_transport_guard
        guard=grammar_transport_guard(body);native=NativeGrammar(self.vocabulary,body);cases=[]
        def test(name,value,expected,pieces=False):
            text=value if type(value) is str else canonical_json(value);accepted,trace=native.accepts(text,byte_pieces=pieces)
            cases.append(dict(case=name,expected=expected,accepted_with_eos=accepted,character_pieces=pieces,trace=trace,text_sha256=sha(text.encode())))
            if accepted!=expected:raise CapabilityError('UF6_NATIVE_CASE:'+name)
        try:
            test('abstain',dict(abstain=True,focus=[]),True);test('abstain_pieces','{ "abstain" : true, "focus" : [] }',True,True)
            test('early_eos','{"abstain":false,"focus":[',False)
            test('false_empty',dict(abstain=False,focus=[]),False);test('true_nonempty',dict(abstain=True,focus=u[:6]),False)
            test('duplicate',dict(abstain=False,focus=[u[0]]*6),False);test('unknown',dict(abstain=False,focus=['UNKNOWN']*6),False)
            for n in (5,7):test('length_'+str(n),dict(abstain=False,focus=(u+[u[-1]])[:n]),False)
            for i,b in enumerate(blocked):test('excluded_'+str(i),dict(abstain=False,focus=list(b)),False)
            legal=[]
            for i in range(len(u)-5):
                f=u[i:i+6]
                if tuple(f) not in blocked:legal.append(f)
                if len(legal)==2:break
            # Legal recombination from overlapping exclusions, not a union ban.
            for b in blocked[:2]:
                for x in u:
                    f=sorted(set(b[:-1]+(x,)))
                    if len(f)==6 and tuple(f) not in blocked and f not in legal:legal.append(f);break
            for i,f in enumerate(legal):
                test('legal_'+str(i),dict(abstain=False,focus=f),True);test('legal_pieces_'+str(i),dict(abstain=False,focus=f),True,True)
                test('reverse_'+str(i),dict(abstain=False,focus=list(reversed(f))),False)
        finally:native.close()
        target=self.output/key;target.mkdir(exist_ok=True);(target/'compiled.gbnf').write_bytes(body)
        receipt=dict(status='PASS',output_contract_revision=REVISION,focus_k=6,format_sha256=fingerprint(fmt),runtime_identity=self.identity,
            **info,cases=cases,transport=guard,grammar_member=(target/'compiled.gbnf').relative_to(self.output).as_posix(),
            total_check_seconds=perf_counter()-tick,eos_checked=True,native_uniqueness=True,host_uniqueness_defense_preserved=True,model_calls=0,weights_loaded=False)
        (target/'native-receipt.json').write_bytes(raw_json(receipt));self.cache[key]=receipt;return receipt

def native_gate(model,converter,vocab,root,*,focus_k=6,recorded=None):return NativeGate(model,converter,vocab,root,focus_k=focus_k,recorded=recorded)

@contextmanager
def scope():
    """Explicit whole-invocation profile; restored on exit, no legacy file edits."""
    from steerdec import vgr_evidence_first as ef,vgr_feedback as fb,verifier_refinement as v,transport_phase as transport
    from experiments.focus_k import model as fm,runner as fr
    from experiments.bounded_revision import host as oldhost
    with ExitStack() as stack:
        for module in (ef,fb):
            stack.enter_context(patch.object(module,'apply_format',apply_format));stack.enter_context(patch.object(module,'require_native',require_native))
        stack.enter_context(patch.object(ef,'OUTPUT',ef.OUTPUT+' '+OUTPUT_SENTENCE));stack.enter_context(patch.object(ef,'REVISION',REVISION))
        stack.enter_context(patch.object(v,'diagnose_output',diagnose))
        stack.enter_context(patch.object(transport,'DATA',DATA))
        stack.enter_context(patch.object(fm,'runtime_profile',runtime_profile));stack.enter_context(patch.object(fm,'check_runtime',check_runtime))
        stack.enter_context(patch.object(fr,'check_runtime',check_runtime));stack.enter_context(patch.object(oldhost,'check_runtime',check_runtime))
        yield
