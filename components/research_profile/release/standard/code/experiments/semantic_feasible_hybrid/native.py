"""Inherited vocabulary-only native implementation with explicit per-request ceilings."""
from experiments.catalog_bound_keyed_v5.native import Gate as BaseGate, wire, witness
from steerdec.negative_native import NativeGrammar
from .contract import require, identity, sha
from .profile import PROFILE, template

class Gate(BaseGate):
    def measure(self, req):
        text=template(req);ids=self.vocab.encode(text);bytes_=len((req['system']+req['prompt']).encode())
        reserve=req['options']['num_predict'];limit=req['options']['num_ctx']-reserve
        require(len(ids)<=limit,'INPUT_TOKEN_CAPACITY')
        require(bytes_<=PROFILE['input_bytes'],'INPUT_BYTE_CAPACITY')
        return dict(input_tokens=len(ids),input_limit=limit,template_bytes=len(text.encode()),
            system_prompt_bytes=bytes_,schema_bytes=len(wire(req['format'])),wire_bytes=len(wire(req)),
            output_reserve=reserve,context=32768,token_ids_sha256=identity(ids))
    def check(self, plan, stage, req, tx):
        from steerdec.transport_phase import grammar_transport_guard
        facts=self.measure(req);grammar=self.compile(req['format']);transport=grammar_transport_guard(grammar)
        native=NativeGrammar(self.vocab,grammar);body=wire(witness(req['format'])).decode()
        try:
            require(native.accepts(body)[0],'COMPLETE_SCHEMA_WITNESS')
            require(not native.accepts(body[:-1])[0],'EARLY_EOS_REJECTED')
        finally:native.close()
        count=len(self.vocab.encode(body));require(count<req['options']['num_predict'],'OUTPUT_WITNESS_FIT')
        return dict(status='PASS',stage=stage,payload_identity=identity(req),schema_identity=identity(req['format']),
            grammar_sha256=sha(grammar),transport=transport,input=facts,output_witness_tokens=count,
            scope='Minimum native witness; maximal prospective fixtures are in offline qualification',
            runtime_identity=self.identity,hybrid_profile_identity=identity(PROFILE)),grammar
