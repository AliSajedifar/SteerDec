"""Actual pinned converter and native token masks; host enforces hard semantics."""
from copy import deepcopy
from pathlib import Path
import subprocess,time,json
from experiments.count_first.model import NativeGate as OriginalGate,wire
from steerdec.negative_native import NativeGrammar
from steerdec.grammar_bytes import grammar_identity
from .contract import keys,labels,require,identity,sha

class NativeGate:
    def __init__(self,converter,vocabulary):self.converter=Path(converter);self.vocabulary=vocabulary
    def check(self,plan,stage,req,*,catalog=None,transaction=None):
        # A's actual payload and B's complete output language use unchanged qualification.
        if stage!='DELTA':return OriginalGate(self.converter,self.vocabulary).check(plan,stage,req,catalog=catalog)
        from .repair import verify
        verify(plan,catalog,transaction,request_binding=identity(req.payload));tick=time.perf_counter();req.verify(req.profile.model)
        done=subprocess.run([str(self.converter)],input=wire(req.payload['format']),capture_output=True,timeout=60)
        require(done.returncode==0 and not done.stderr,'PATCH_NATIVE_CONVERTER:'+done.stderr.decode(errors='replace')[:400])
        grammar,binding=grammar_identity(done.stdout)
        require(len(grammar)<60_000_000 and len(json.dumps(grammar.decode()).encode())<60_000_000,'GRAMMAR_TRANSPORT_LIMIT')
        kk=keys(plan);ll=labels(catalog);samples=[]
        destinations={k:[g for g in ll if g!=transaction['base_mapping'][k]] for k in kk}
        for count in sorted({1,min(29,len(kk)),len(kk)}):
            samples.append(('updates_'+str(count),wire(dict(reassign={k:destinations[k][i%len(destinations[k])] for i,k in enumerate(kk[:count])})).decode(),True))
        # Optional properties deliberately permit empty syntax; semantic NO_EFFECT is host-owned.
        samples.append(('empty_host_rejects',wire(dict(reassign={})).decode(),True))
        samples.append(('unknown_key',wire(dict(reassign={'not_an_original_component':ll[0]})).decode(),False))
        samples.append(('unknown_owner',wire(dict(reassign={kk[0]:'not_an_original_service'})).decode(),False))
        samples.append(('current_owner',wire(dict(reassign={kk[0]:transaction['base_mapping'][kk[0]]})).decode(),False))
        one=wire(dict(reassign={kk[0]:destinations[kk[0]][0]})).decode();key=json.dumps(kk[0],ensure_ascii=False);owner=json.dumps(destinations[kk[0]][0],ensure_ascii=False)
        samples.append(('duplicate_key',one.replace(key+':',key+':'+owner+','+key+':',1),False))
        samples.append(('early_eof',one[:-1],False))
        native=NativeGrammar(self.vocabulary,grammar);cases=[]
        try:
            for name,body,expected in samples:
                for pieces in (False,True):
                    accepted,trace=native.accepts(body,byte_pieces=pieces);cases.append(dict(case=name,expected=expected,accepted=accepted,pieces=pieces,trace=trace))
                    require(accepted==expected,'PATCH_NATIVE:'+name+':'+str(pieces))
        finally:native.close()
        outputs={name:len(self.vocabulary.encode(body)) for name,body,expected in samples if expected};require(max(outputs.values())<=4096,'PATCH_FULL_UNIVERSE_OUTPUT_FIT')
        facts,_=req.accounting.measure(req.payload)
        return dict(status='PASS',stage=stage,payload_identity=identity(req.payload),ordered_wire_sha256=sha(wire(req.payload)),schema_identity=identity(req.payload['format']),
            ordered_schema_sha256=sha(wire(req.payload['format'])),**binding,input=facts,output_fixture_tokens=outputs,cases=cases,
            converter_sha256=sha(self.converter.read_bytes()),tokenizer_identity=self.vocabulary.identity,seconds=time.perf_counter()-tick,
            scope='Native/EOS patch representation for one, 29 (where available), all original keys; no host uniqueness assumption from unsupported keywords. Empty syntax remains possible and host-rejected. Full hard semantics and request-local capacity remain host checks; no inference or efficacy claim.'),grammar
