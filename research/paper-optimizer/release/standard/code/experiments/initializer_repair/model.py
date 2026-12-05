"""Unchanged pinned profile with actual bounded-revision native qualification."""
import subprocess,time,json
from experiments.count_first.model import profile,accounting,PlannerClient,Request,wire,ROOT,registered_profile
from experiments.count_first.model import NativeGate as CatalogGate
from steerdec.negative_native import NativeGrammar
from steerdec.grammar_bytes import grammar_identity
from .contract import *

def request(plan,stage,acc,*,catalog=None,mode='FLEX_FIXED',repair=None):
    p=profile();require(plan['model_profile']==p.value,'UNCHANGED_PLANNER_PROFILE')
    schema=base.catalog_schema(plan) if stage=='A' else assignment_schema(plan,catalog,mode)
    return Request(p,p.build_request(SYSTEM,prompt(plan,stage,catalog=catalog,mode=mode,repair=repair),schema),acc)

class NativeGate:
    def __init__(self,converter,vocabulary):self.converter=converter;self.vocabulary=vocabulary
    def check(self,plan,stage,req,*,catalog=None,mode='FLEX_FIXED'):
        if stage=='A' or mode=='BASE_V1':return CatalogGate(self.converter,self.vocabulary).check(plan,stage,req,catalog=catalog)
        tick=time.perf_counter();req.verify(req.profile.model)
        result=subprocess.run([str(self.converter)],input=wire(req.payload['format']),capture_output=True,timeout=60)
        require(result.returncode==0 and not result.stderr,'BOUNDED_NATIVE_CONVERTER:'+result.stderr.decode(errors='replace')[:500])
        grammar,binding=grammar_identity(result.stdout)
        require(len(grammar)<60_000_000 and len(json.dumps(grammar.decode()).encode())<60_000_000,'GRAMMAR_TRANSPORT_LIMIT')
        cases=[]
        for action in actions(catalog,mode):
            fixture=sample_assignment(plan,catalog,mode,action)
            # Representative complete output includes actual key lengths and a
            # support note for each prospective final owner, not a tiny stub.
            used=list(dict.fromkeys(fixture['assignment'].values()))
            fixture['support_ownership']=[dict(service_id=g,components=[k for k,v in fixture['assignment'].items() if v==g],basis='Synthetic shared stewardship; source interpretation is unassessed.') for g in used]
            cases.append(('complete_'+action,fixture,True))
        fixture=sample_assignment(plan,catalog,mode)
        bad=deepcopy(fixture);bad['assignment'].pop(keys(plan)[-1]);cases.append(('missing_component',bad,False))
        bad=deepcopy(fixture);bad['assignment'][keys(plan)[-1]]='outside_pool';cases.append(('outside_pool',bad,False))
        if mode=='KEEP_FIXED':
            bad=deepcopy(fixture);bad['catalog_decision']['action']='ADD_ONE';cases.append(('wrong_mode',bad,False))
        for action in actions(catalog,mode):
            bad=sample_assignment(plan,catalog,mode,action);bad['catalog_decision']['added_responsibility']='Inactive extra';cases.append(('inactive_extra_'+action,bad,False))
        if mode=='KEEP_FIXED' and new_id(catalog):
            bad=deepcopy(fixture);bad['assignment'][keys(plan)[0]]=new_id(catalog);cases.append(('reserved_owner_not_exposed',bad,False))
        cases.append(('input_issue',dict(input_issue=dict(code='MISSING_ESSENTIAL_INPUT',detail='Synthetic native fixture')),True))
        encoded=[(name,wire(body).decode(),expected) for name,body,expected in cases]
        encoded.append(('early_eof',encoded[0][1][:-1],False))
        native=NativeGrammar(self.vocabulary,grammar);checks=[]
        try:
            for name,body,expected in encoded:
                for pieces in (False,True):
                    accepted,trace=native.accepts(body,byte_pieces=pieces);checks.append(dict(case=name,pieces=pieces,accepted=accepted,expected=expected,trace=trace))
                    require(accepted==expected,'BOUNDED_NATIVE:'+name+':'+str(pieces))
        finally:native.close()
        facts,_=req.accounting.measure(req.payload);outputs={name:len(self.vocabulary.encode(body)) for name,body,expected in encoded if expected}
        require(max(outputs.values())<=4096,'REPRESENTATIVE_COMPLETE_OUTPUT_FIT')
        return dict(status='PASS',stage=stage,mode=mode,schema_identity=identity(req.payload['format']),ordered_schema_sha256=sha(wire(req.payload['format'])),
            payload_identity=identity(req.payload),ordered_wire_sha256=sha(wire(req.payload)),**binding,input=facts,output_fixture_tokens=outputs,cases=checks,
            converter_sha256=sha(__import__('pathlib').Path(self.converter).read_bytes()),tokenizer_identity=self.vocabulary.identity,seconds=time.perf_counter()-tick,
            scope='Actual changed grammar/EOS and representative full output; syntax is not semantic truth or all-output capacity guarantee.'),grammar
