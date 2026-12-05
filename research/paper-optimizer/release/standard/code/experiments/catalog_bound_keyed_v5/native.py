"""Exact b11232 tokenizer and converter. Vocabulary and synthetic grammar masks only."""
import json,subprocess,os
from pathlib import Path
from .contract import require,sha,identity
from .profile import PROFILE,ASSETS,ROOT,template
from steerdec.medium_capacity import NativeVocabulary
from steerdec.negative_native import NativeGrammar

def wire(value):return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()

def witness(s):
    if 'oneOf' in s:return witness(s['oneOf'][0])
    if 'enum' in s:return s['enum'][0]
    t=s.get('type')
    if t=='object':return {k:witness(s['properties'][k]) for k in s['required']}
    if t=='array':return [witness(s['items']) for _ in range(s.get('minItems',0))]
    if t=='null':return None
    if t=='string':return 'x'
    raise ValueError('WITNESS_SCHEMA_TYPE')

class Gate:
    def __init__(self,library=None,converter=None):
        self.converter=Path(converter or ROOT/'native/schema-converter-linux')
        require(library is not None,'EXACT_PINNED_RUNTIME_LIBRARY_REQUIRED')
        library=Path(library)
        if os.name!='nt':self.converter.chmod(0o755)
        binding=json.loads((ROOT/'tokenizer/BINDING.json').read_bytes())
        from experiments.focus_k.model import registered_profile
        registered_profile().validate_assets(ROOT)
        self.vocab=NativeVocabulary(library,ROOT/'tokenizer/vocabulary-only.gguf',binding)
        from experiments.count_first.model import accounting
        self.accounting=accounting(self.vocab)
        require(self.vocab.encode(binding['boundary_fixture']['text'])==binding['boundary_fixture']['ids'],'EXACT_TOKENIZER_BOUNDARY')
        # Native ABI in b10760 is field-for-field equal to the reused wrapper.
        self.identity=dict(profile_identity=identity(PROFILE),tokenizer=self.vocab.identity,converter_sha256=sha(self.converter.read_bytes()))
    def measure(self,req):
        text=template(req);ids=self.vocab.encode(text);byte_count=len((req['system']+req['prompt']).encode())
        require(len(ids)<=PROFILE['input_tokens'],'INPUT_TOKEN_CAPACITY')
        require(byte_count<=PROFILE['input_bytes'],'INPUT_BYTE_CAPACITY')
        return dict(input_tokens=len(ids),template_bytes=len(text.encode()),system_prompt_bytes=byte_count,schema_bytes=len(wire(req['format'])),
                    wire_bytes=len(wire(req)),output_reserve=PROFILE['options']['num_predict'],context=PROFILE['options']['num_ctx'],token_ids_sha256=identity(ids))
    def compile(self,schema):
        done=subprocess.run([str(self.converter)],input=wire(schema),capture_output=True,timeout=60)
        require(done.returncode==0 and not done.stderr,'PINNED_CONVERTER:'+done.stderr.decode(errors='replace'))
        return done.stdout
    def check(self,plan,stage,req,tx):
        from steerdec.transport_phase import grammar_transport_guard
        facts=self.measure(req);grammar=self.compile(req['format']);transport=grammar_transport_guard(grammar);native=NativeGrammar(self.vocab,grammar)
        body=wire(witness(req['format'])).decode()
        try:
            require(native.accepts(body)[0],'COMPLETE_SCHEMA_WITNESS')
            require(not native.accepts(body[:-1])[0],'EARLY_EOS_REJECTED')
        finally:native.close()
        count=len(self.vocab.encode(body));require(count<PROFILE['options']['num_predict'],'OUTPUT_WITNESS_FIT')
        return dict(status='PASS',stage=stage,payload_identity=identity(req),schema_identity=identity(req['format']),
                    grammar_sha256=sha(grammar),transport=transport,input=facts,output_witness_tokens=count,runtime_identity=self.identity),grammar
    def close(self):self.vocab.close()
