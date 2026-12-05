"""Pinned converter and native EOS check before each planner reservation."""
from pathlib import Path
import subprocess,time
from experiments.count_first.model import wire
from steerdec.negative_native import NativeGrammar
from steerdec.grammar_bytes import grammar_identity
from .contract import fixture,identity,sha,require

class NativeGate:
    def __init__(self,converter,vocabulary):self.converter=Path(converter);self.vocabulary=vocabulary
    def check(self,plan,stage,req,**kw):
        tick=time.perf_counter();facts=req.verify(req.profile.model)
        done=subprocess.run([str(self.converter)],input=wire(req.payload['format']),capture_output=True,timeout=60)
        require(done.returncode==0 and not done.stderr,'PINNED_V4_CONVERTER')
        grammar,binding=grammar_identity(done.stdout);native=NativeGrammar(self.vocabulary,grammar)
        body=wire(fixture(plan,stage=stage)).decode();cases=[]
        try:
            for label,text,expected in [('complete_format',body,True),('early_eof',body[:-1],False)]:
                for pieces in (False,True):
                    accepted,trace=native.accepts(text,byte_pieces=pieces)
                    require(accepted==expected,'V4_NATIVE:'+label)
                    cases.append(dict(case=label,pieces=pieces,accepted=accepted,trace=trace))
        finally:native.close()
        count=len(self.vocabulary.encode(body));require(count<=4096,'V4_MINIMAL_COMPLETE_OUTPUT_FIT')
        return dict(status='PASS',stage=stage,payload_identity=identity(req.payload),schema_identity=identity(req.payload['format']),
            **binding,input=facts,output_fixture_tokens=count,converter_sha256=sha(self.converter.read_bytes()),
            tokenizer_identity=self.vocabulary.identity,cases=cases,seconds=time.perf_counter()-tick),grammar
