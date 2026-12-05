"""No-inference native converter/grammar gate using the provider-pinned ABI.

Only a vocabulary is loaded. Candidate logits are synthetic zeros for token
mask inspection; no model context, weights, decode, or generation call exists.
"""
import ctypes as C
import hashlib
import itertools
import json
import math
from pathlib import Path
import subprocess
from time import perf_counter

from .medium_capacity import NativeVocabulary
from .negative_focus import CapabilityError, build_schema
from .v3_turbomq import fingerprint, canonical_json
from .grammar_bytes import grammar_identity
from .focus_output_contract import REVISION


def runtime_identity(converter, vocabulary):
    here=Path(__file__).parent
    return dict(generator_sha256=hashlib.sha256((here/'negative_focus.py').read_bytes()).hexdigest(),
        memory_generator_sha256=hashlib.sha256((here/'context_negative_memory.py').read_bytes()).hexdigest(),
        native_gate_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        output_contract_sha256=hashlib.sha256((here/'focus_output_contract.py').read_bytes()).hexdigest(),
        regression_fixtures_sha256=hashlib.sha256((here.parent/'native/output-contract-regressions.json').read_bytes()).hexdigest(),
        output_contract_revision=REVISION,converter_sha256=hashlib.sha256(Path(converter).read_bytes()).hexdigest(),
        **vocabulary.identity)


def check_output_modes(native, universe):
    """EOS checks for the previously untested true/nonempty complement."""
    fixtures=json.loads((Path(__file__).resolve().parents[1]/'native/output-contract-regressions.json').read_bytes())
    cases=[('valid_abstention','{"abstain":true,"focus":[]}',True),
        ('valid_abstention_whitespace','{ "abstain" : true, "focus" : [] }',True),
        ('true_one_legal',canonical_json(dict(abstain=True,focus=[universe[0]])),False),
        ('true_unknown',canonical_json(dict(abstain=True,focus=['UNKNOWN_OUTPUT_COMPONENT'])),False),
        ('true_number','{"abstain":true,"focus":[0]}',False),
        ('false_empty','{"abstain":false,"focus":[]}',False)]
    cases += [('actual_'+c['project'],c['raw_response_text'],False) for c in fixtures['cases']]
    escaped=canonical_json(dict(abstain=True,focus=[universe[0]])).replace('"'+universe[0]+'"',
        '"\\u%04x'%ord(universe[0][0])+universe[0][1:]+'"')
    cases.append(('true_escaped_id',escaped,False))
    result=[]
    for label,text,expected in cases:
        for pieces in (False,True):
            accepted,trace=native.accepts(text,byte_pieces=pieces)
            if accepted!=expected:raise CapabilityError('native_output_mode_mismatch:'+label+':pieces='+str(pieces))
            result.append(dict(case=label,character_pieces=pieces,accepted_with_eos=accepted,expected=expected,trace=trace,
                               text_sha256=hashlib.sha256(text.encode()).hexdigest()))
    return result


class TokenData(C.Structure):
    _fields_ = [('id',C.c_int32),('logit',C.c_float),('p',C.c_float)]


class TokenArray(C.Structure):
    _fields_ = [('data',C.POINTER(TokenData)),('size',C.c_size_t),('selected',C.c_int64),('sorted',C.c_bool)]


class NativeGrammar:
    def __init__(self, vocabulary, grammar):
        self.vocabulary=vocabulary;lib=self.lib=vocabulary.lib
        lib.llama_sampler_init_grammar.argtypes=[C.c_void_p,C.c_char_p,C.c_char_p]
        lib.llama_sampler_init_grammar.restype=C.c_void_p
        lib.llama_sampler_apply.argtypes=[C.c_void_p,C.POINTER(TokenArray)]
        lib.llama_sampler_accept.argtypes=[C.c_void_p,C.c_int32]
        lib.llama_sampler_reset.argtypes=[C.c_void_p]
        lib.llama_sampler_free.argtypes=[C.c_void_p]
        lib.llama_vocab_eos.argtypes=[C.c_void_p];lib.llama_vocab_eos.restype=C.c_int32
        lib.llama_token_to_piece.argtypes=[C.c_void_p,C.c_int32,C.c_char_p,C.c_int32,C.c_int32,C.c_bool]
        lib.llama_token_to_piece.restype=C.c_int32
        self.eos=lib.llama_vocab_eos(vocabulary.vocab)
        self.sampler=lib.llama_sampler_init_grammar(vocabulary.vocab,grammar,b'root')
        if not self.sampler: raise CapabilityError('native_grammar_compile_failed')

    def allowed(self, token):
        data=(TokenData*1)(TokenData(token,0.,0.))
        values=TokenArray(data,1,-1,False)
        self.lib.llama_sampler_apply(self.sampler,C.byref(values))
        return math.isfinite(data[0].logit)

    def accepts(self, text, *, byte_pieces=False):
        self.lib.llama_sampler_reset(self.sampler)
        tokens=[]
        if byte_pieces:
            for c in text:
                ids=self.vocabulary.encode(c)
                tokens.extend(ids)
        else: tokens=self.vocabulary.encode(text)
        for position,token in enumerate(tokens):
            if not self.allowed(token):return False,{'blocked_token_position':position,'eos_allowed':False}
            self.lib.llama_sampler_accept(self.sampler,token)
        return self.allowed(self.eos),{'tokens':len(tokens),'eos_allowed':self.allowed(self.eos)}

    def close(self):
        if self.sampler:self.lib.llama_sampler_free(self.sampler);self.sampler=None


def compile_schema(converter, schema):
    start=perf_counter()
    result=subprocess.run([str(converter)],input=canonical_json(schema).encode(),capture_output=True,timeout=120)
    if result.returncode or result.stderr:
        raise CapabilityError('native_converter_failure_or_warning:'+result.stderr.decode(errors='replace'))
    grammar,identity=grammar_identity(result.stdout)
    return grammar,perf_counter()-start,identity


def check_native(converter, vocabulary, schema, universe, forbidden, output):
    """Check real forbidden permutations, overlaps, EOS and multi-piece tokens."""
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    grammar,seconds,identity=compile_schema(converter,schema)
    (output/'compiled.gbnf').write_bytes(grammar)
    native=NativeGrammar(vocabulary,grammar)
    rejected=allowed=0;piece_counts=[]
    try:
        for block in forbidden:
            for vals in itertools.permutations(block):
                text=json.dumps({'abstain':False,'focus':list(vals)},separators=(',',':'))
                accept,_=native.accepts(text)
                if accept:raise CapabilityError('native_forbidden_permutation_completed')
                rejected+=1
        for block in forbidden:
            for new in sorted(set(universe)-set(block))[:1]:
                for position in range(6):
                    vals=list(block);vals[position]=new
                    if any(set(vals)==set(b) for b in forbidden):continue
                    for order in (vals,list(reversed(vals))):
                        text=json.dumps({'abstain':False,'focus':order},separators=(',',':'))
                        ok,details=native.accepts(text)
                        if not ok:raise CapabilityError('native_legal_overlap_rejected')
                        piece_counts.append(details['tokens']);allowed+=1
        for text,expected in [(json.dumps({'abstain':True,'focus':[]}),True),
            (json.dumps({'abstain':False,'focus':[]}),False),
            (json.dumps({'abstain':False,'focus':['UNKNOWN']*6}),False)]:
            if native.accepts(text)[0] != expected:raise CapabilityError('native_basic_language_mismatch')
        if forbidden:
            text=json.dumps({'abstain':False,'focus':forbidden[0]},indent=1)
            if native.accepts(text)[0]:raise CapabilityError('native_whitespace_evasion')
            text=json.dumps({'abstain':False,'focus':forbidden[0]},separators=(',',':'))
            first_id=forbidden[0][0]
            escaped=text.replace(first_id, '\\u%04x'%ord(first_id[0])+first_id[1:])
            if native.accepts(escaped)[0]:raise CapabilityError('native_escape_evasion')
            if native.accepts(text,byte_pieces=True)[0]:raise CapabilityError('native_character_piece_evasion')
        if not native.accepts('{"abstain":true,"focus":[]}',byte_pieces=True)[0]:
            raise CapabilityError('native_character_piece_abstention')
        receipt={'status':'PASS','format_sha256':fingerprint(schema),**identity,
            'converter_seconds':seconds,
            'converter_sha256':hashlib.sha256(Path(converter).read_bytes()).hexdigest(),
            'native_library_sha256':vocabulary.identity['native_library_sha256'],
            'vocabulary_sha256':vocabulary.identity['vocabulary_sha256'],
            'forbidden_permutations_rejected':rejected,'legal_overlaps_with_eos':allowed,
            'native_token_piece_and_character_sequences':True,'eos_checked':True,
            'compile_warnings':'none','model_contexts':0,'model_calls':0,'weights_loaded':False,
            'scope':'Pinned converter plus eager native grammar masks; no empirical completion or usefulness claim.'}
        (output/'native-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
        return receipt
    finally:native.close()


class NativeGate:
    """One capability fixture per runtime; one compile per actual schema identity."""
    def __init__(self, converter, vocabulary, output, *, focused=False):
        self.converter, self.vocabulary, self.output = Path(converter), vocabulary, Path(output)
        self.cache = {}
        self.memory_capability = None
        self.identity = runtime_identity(self.converter,vocabulary)
        universe = list('ABCDEFGH'); blocks = [list('ABCDEF'), list('ABCDEG')]
        if focused:
            # This repair qualifies the missing branch and builder boundaries,
            # without repeating the historical 1,440-permutation matrix.
            self.capability={'status':'QUALIFYING_OUTPUT_CONTRACT'}
            checks=[self.check(build_schema({},universe,blocks[:n]),universe,blocks[:n]) for n in (0,1,2)]
            self.capability=dict(status='PASS',runtime_identity=self.identity,output_contract_revision=REVISION,
                boundary_formats=[dict(exclusions=n,format_sha256=r['format_sha256'],grammar_member=r['grammar_member']) for n,r in enumerate(checks)],
                full_permutation_campaign=False,model_calls=0,weights_loaded=False)
            self.cache.clear()
            self.output.mkdir(parents=True,exist_ok=True)
            (self.output/'focused-capability.json').write_text(json.dumps(self.capability,indent=2)+'\n',encoding='utf-8')
            self.qualify_memory()
            return
        self.capability = check_native(self.converter, vocabulary, build_schema({}, universe, blocks),
                                       universe, blocks, self.output/'capability')
        # The legal set inside the union is an essential positive control.
        grammar = (self.output/'capability/compiled.gbnf').read_bytes()
        native = NativeGrammar(vocabulary, grammar)
        try:
            if not native.accepts('{"abstain":false,"focus":["A","B","C","D","F","G"]}')[0]:
                raise CapabilityError('native_union_exclusion_defect')
        finally: native.close()

    def qualify_memory(self):
        """One bounded >2 capability receipt per gate identity; no permutation campaign."""
        if self.memory_capability is not None: return self.memory_capability
        universe = ['A','B','C','D','E','F','G','H','I','J','K','L','M','N','O"piece','P\\piece']
        blocks = [list('ABCDE')+[x] for x in universe[5:15]]
        checks = []
        for count in (3,10):
            chosen = blocks[:count]; schema = build_schema({},universe,chosen)
            receipt = self.check(schema,universe,chosen)
            grammar = (self.output/receipt['grammar_member']).read_bytes()
            native = NativeGrammar(self.vocabulary,grammar)
            try:
                for block in chosen:
                    for order in (block,list(reversed(block))):
                        text = canonical_json(dict(abstain=False,focus=order))
                        if native.accepts(text)[0] or native.accepts(text,byte_pieces=True)[0]:
                            raise CapabilityError('memory_native_forbidden_piece_sequence')
                    escaped = canonical_json(dict(abstain=False,focus=block)).replace('"A"','"\\u0041"')
                    if native.accepts(escaped)[0]: raise CapabilityError('memory_native_escape_evasion')
                for focus in (list('ABCDFG'), ['A','B','C','D','O"piece','P\\piece']):
                    text = canonical_json(dict(abstain=False,focus=focus))
                    if not native.accepts(text)[0] or not native.accepts(text,byte_pieces=True)[0]:
                        raise CapabilityError('memory_native_overlap_or_escape_rejected')
                if native.accepts('{"abstain":true,"focus":[')[0]: raise CapabilityError('memory_native_early_eos')
                if not native.accepts('{"abstain":true,"focus":[]}',byte_pieces=True)[0]:
                    raise CapabilityError('memory_native_abstention')
            finally: native.close()
            checks.append(dict(exclusions=count, format_sha256=receipt['format_sha256'],
                schema_bytes=len(canonical_json(schema).encode()), grammar_bytes=receipt['grammar_bytes'],
                converter_seconds=receipt['converter_seconds'], grammar_member=receipt['grammar_member']))
        self.memory_capability = dict(status='PASS', policy='steerdec-context-negative-proposal-memory-v1',
            runtime_identity=self.identity, output_contract_revision=REVISION, fixtures=checks, reverse_orders=True, token_and_character_pieces=True,
            escaped_ids=True, whole_set_union_positive_control=True, eos=True, max_sets=10,
            model_calls=0, weights_loaded=False, full_permutation_campaign=False)
        self.output.mkdir(parents=True,exist_ok=True)
        (self.output/'memory-capability.json').write_text(json.dumps(self.memory_capability,indent=2)+'\n',encoding='utf-8',newline='\n')
        return self.memory_capability

    def check(self, schema, universe, forbidden):
        forbidden = [list(b) for b in sorted({tuple(sorted(b)) for b in forbidden})]
        key = fingerprint(dict(identity=self.identity, schema=schema, forbidden=forbidden))
        if key in self.cache: return self.cache[key]
        grammar, seconds, identity = compile_schema(self.converter, schema)
        native = NativeGrammar(self.vocabulary, grammar)
        try:
            mode_checks=check_output_modes(native,universe)
            if not forbidden:
                for values in (list(universe[:6]),list(reversed(universe[:6]))):
                    if not native.accepts(canonical_json(dict(abstain=False,focus=values)))[0]:
                        raise CapabilityError('native_unmasked_six_rejected')
            for block in forbidden:
                if native.accepts(canonical_json(dict(abstain=False, focus=block)))[0]:
                    raise CapabilityError('native_forbidden_representative_completed')
                legal = next((list(block[:i])+[new]+list(block[i+1:])
                    for new in sorted(set(universe)-set(block)) for i in range(6)
                    if not any(set(block[:i]+[new]+block[i+1:]) == set(b) for b in forbidden)), None)
                if legal and not native.accepts(canonical_json(dict(abstain=False, focus=legal)))[0]:
                    raise CapabilityError('native_legal_representative_rejected')
            if not native.accepts('{"abstain":true,"focus":[]}')[0]:
                raise CapabilityError('native_abstention_rejected')
        finally: native.close()
        target = self.output/key; target.mkdir(parents=True, exist_ok=True)
        (target/'compiled.gbnf').write_bytes(grammar)
        receipt = dict(status='PASS', format_sha256=fingerprint(schema), **identity,
            output_contract_revision=REVISION, output_mode_checks=mode_checks,
            runtime_identity=self.identity, capability_identity=fingerprint(self.capability),
            converter_seconds=seconds, grammar_member=(target/'compiled.gbnf').relative_to(self.output).as_posix(),
            schema_bytes=len(canonical_json(schema).encode()), excluded_distinct_sets=len({tuple(sorted(b)) for b in forbidden}),
            representative_checks=True, full_permutation_matrix_per_request=False)
        (target/'native-receipt.json').write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf-8', newline='\n')
        self.cache[key] = receipt
        return receipt
