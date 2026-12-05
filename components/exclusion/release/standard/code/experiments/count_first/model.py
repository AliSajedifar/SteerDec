"""Count-first profile and per-request native qualification, without inference."""
import subprocess,time,json
from pathlib import Path
from experiments.boundary_planner.model import Request,PlannerClient,wire,accounting as old_accounting
from experiments.focus_k.model import registered_profile,runtime_profile,ROOT
from steerdec.lexical_ablation_model import ModelProfile
from steerdec.negative_native import NativeGrammar
from steerdec.grammar_bytes import grammar_identity
from .contract import *

def profile():
    value=registered_profile().value;value['id']='count-first-initializer-4096-v1';value['options'].update(seed=2718,num_predict=4096);value['capacity']['input_tokens']=28672
    return ModelProfile.from_dict(value)
def accounting(vocab):
    acc=old_accounting(vocab);p=profile();acc.profile=p;acc.profile_identity=p.identity;acc.identity={**acc.identity,'profile_identity':p.identity,'initializer_policy':REVISION};return acc
def request(plan,stage,acc,*,catalog=None,permuted=False,repair=None):
    p=profile();require(plan['model_profile']==p.value,'COUNT_FIRST_PROFILE')
    format=catalog_schema(plan,permuted) if stage=='A' else assignment_schema(plan,catalog)
    return Request(p,p.build_request(SYSTEM,prompt(plan,stage,catalog=catalog,permuted=permuted,repair=repair),format),acc)

class NativeGate:
    def __init__(self,converter,vocabulary):self.converter=Path(converter);self.vocabulary=vocabulary
    def check(self,plan,stage,req,*,catalog=None,permuted=False):
        started=time.perf_counter();req.verify(req.profile.model)
        result=subprocess.run([str(self.converter)],input=wire(req.payload['format']),capture_output=True,timeout=60)
        require(result.returncode==0 and not result.stderr,'COUNT_FIRST_CONVERTER:'+result.stderr.decode(errors='replace')[:500])
        grammar,binding=grammar_identity(result.stdout)
        require(len(grammar)<60_000_000 and len(json.dumps(grammar.decode()).encode())<60_000_000,'GRAMMAR_TRANSPORT_LIMIT')
        cases=[]
        if stage=='A':
            for n in (3,6,9):cases.append(('catalog_'+str(n),sample_catalog(plan,n),True))
            missing=sample_catalog(plan);missing['services'][0].pop('examples');cases.append(('missing_examples',missing,False))
        else:
            fixture=sample_assignment(plan,catalog);cases.append(('complete_assignment',fixture,True))
            bad=deepcopy(fixture);bad['assignment'][keys(plan)[-1]]='__outside_selected_catalog__';cases.append(('unselected_owner',bad,False))
            bad=deepcopy(fixture);bad['assignment'].pop(keys(plan)[-1]);cases.append(('missing_component',bad,False))
        cases.append(('input_issue',dict(input_issue=dict(code='MISSING_ESSENTIAL_INPUT',detail='Synthetic native fixture')),True))
        encoded=[(n,wire(v).decode(),expected) for n,v,expected in cases]
        encoded.append(('early_eof',encoded[0][1][:-1],False))
        native=NativeGrammar(self.vocabulary,grammar);checks=[]
        try:
            for name,body,expected in encoded:
                for pieces in (False,True):
                    accepted,trace=native.accepts(body,byte_pieces=pieces)
                    checks.append(dict(case=name,pieces=pieces,accepted=accepted,expected=expected,trace=trace))
                    require(accepted==expected,'COUNT_FIRST_NATIVE:'+name+':'+str(pieces))
        finally:native.close()
        facts,_=req.accounting.measure(req.payload);outputs={n:len(self.vocabulary.encode(body)) for n,body,expected in encoded if expected}
        require(max(outputs.values())<=4096,'MINIMAL_NATIVE_OUTPUT_FIT')
        return dict(status='PASS',stage=stage,schema_identity=identity(req.payload['format']),ordered_schema_sha256=sha(wire(req.payload['format'])),
            payload_identity=identity(req.payload),ordered_wire_sha256=sha(wire(req.payload)),**binding,
            converter_sha256=sha(self.converter.read_bytes()),tokenizer_identity=self.vocabulary.identity,input=facts,output_fixture_tokens=outputs,
            cases=checks,seconds=time.perf_counter()-started,scope='Native format/EOS and measured fit, not semantic truth. Dynamic schemas rechecked before every reservation.'),grammar
