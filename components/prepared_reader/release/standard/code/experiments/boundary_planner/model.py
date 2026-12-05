"""Separate planner envelope and native proof; never changes the R2 registry."""
from copy import deepcopy
from dataclasses import dataclass
import json, subprocess, time
from pathlib import Path
from steerdec.lexical_ablation_model import ModelProfile, ProfileAccounting, reconcile
from steerdec.negative_native import NativeGrammar
from steerdec.grammar_bytes import grammar_identity
from experiments.focus_k.model import registered_profile, runtime_profile, check_runtime, ROOT
from .contract import require, sha, identity, raw, schema, prompt, SYSTEM, sample

def planner_profile():
    p=registered_profile().value
    p['id']='boundary-planner-4096-v1';p['options'].update(seed=2718,num_predict=4096);p['capacity']['input_tokens']=28672
    return ModelProfile.from_dict(p)

def accounting(tokenizer):
    base=registered_profile();_,reference=base.validate_assets(ROOT)
    acc=ProfileAccounting(base,tokenizer,reference,{c['request_file']:(ROOT/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
    p=planner_profile();acc.profile=p;acc.profile_identity=p.identity
    acc.identity={**tokenizer.identity,'profile_identity':p.identity,'calibration_profile_identity':base.identity,
        'adaptation':'unchanged exact template, model, tokenizer, native assets and runtime; seed 2718; 4096 reserved of 32768'}
    return acc

@dataclass
class Request:
    profile: object
    payload: dict
    accounting: object
    @property
    def identity(self):return dict(profile=self.profile.identity,payload=identity(self.payload))
    def verify(self,model):
        require(model==self.profile.model,'PLANNER_MODEL_IDENTITY');self.profile.verify_payload(self.payload)
        facts,_=self.accounting.measure(self.payload);self.profile.envelope(self.payload,facts['input_tokens'])
        return facts
    def reconcile(self,provider):
        if provider.get('done_reason')!='length':return reconcile(self,provider)
        # Output-cap exhaustion is an independent terminal job result. Verify
        # input/context exactly without promoting the truncated output to usable.
        facts,ids=self.accounting.measure(self.payload);self.profile.envelope(self.payload,facts['input_tokens'])
        require(type(provider.get('prompt_eval_count')) is int and provider['prompt_eval_count']==len(ids),'provider_full_prompt_count_mismatch')
        cached=provider.get('prompt_eval_cached_count')
        require(cached is None or type(cached) is int and 0<=cached<=len(ids),'provider_cached_count_invalid')
        require(not provider.get('truncated') and type(provider.get('response')) is str,'provider_input_truncation_or_missing_response')
        expected=self.accounting.tokenizer.encode(self.profile.text(self.payload)+provider['response'])
        require(provider.get('context')==expected and expected[:len(ids)]==ids,'provider_context_ids_mismatch')
        return dict(status='MATCHED_INPUT_OUTPUT_CAP_EXHAUSTED',input_tokens=len(ids),output_usable=False,context_ids_equal=True)

def request(plan,job,acc):
    p=planner_profile();require(plan['model_profile']==p.value,'PLANNER_PROFILE_PIN')
    return Request(p,p.build_request(SYSTEM,prompt(plan,job),schema(plan,job)),acc)

class NativeGate:
    """Real native converter + vocabulary sampler. No model context or generation."""
    def __init__(self,converter,vocabulary):self.converter=Path(converter);self.vocabulary=vocabulary
    def check(self,plan,job,req):
        start=time.perf_counter()
        result=subprocess.run([str(self.converter)],input=wire(req.payload['format']),capture_output=True,timeout=60)
        require(result.returncode==0 and not result.stderr,'PLANNER_CONVERTER_WARNING_OR_FAILURE:'+result.stderr.decode(errors='replace')[:500])
        grammar,binding=grammar_identity(result.stdout)
        require(len(grammar)<60_000_000 and len(json.dumps(grammar.decode()).encode())<60_000_000,'GRAMMAR_TRANSPORT_BOUND')
        native=NativeGrammar(self.vocabulary,grammar)
        full=sample(plan,job); abstain=dict(status='ABSTAIN',assignment=None,reason='Synthetic qualification')
        fulltext=wire(full).decode();abstaintext=wire(abstain).decode()
        cases=[('complete_map',fulltext,True),('abstain',abstaintext,True),('early_eof',fulltext[:-1],False),
            ('missing_map_key',wire({**full,'assignment':dict(list(full['assignment'].items())[1:])}).decode(),False),
            ('unknown_label',wire({**full,'assignment':{**full['assignment'],next(iter(full['assignment'])):'g99'}}).decode(),False),
            ('wrong_assignment_type',wire({**full,'assignment':[]}).decode(),False)]
        if job['condition']=='FREE_S3_9':
            cases.extend(('complete_map_s'+str(s),wire(sample(plan,job,count=s)).decode(),True) for s in (3,9))
        enriched=sample(plan,job,count=6 if job['condition']=='FIXED_S6' else 9)
        enriched['pivotal_claims']=[dict(claim=('Bounded synthetic citation text. '*6)[:160],evidence_ids=[plan['evidence']['records'][0]['id']]*3) for _ in range(6)]
        enriched['uncertain_components']=list(enriched['assignment'])[:12]
        enriched['assumptions']=[('Bounded synthetic assumption. '*6)[:160]]*4
        for purpose in enriched['group_purposes']:purpose['purpose']=('Bounded synthetic group purpose. '*3)[:80]
        enriched['reason']=('Bounded synthetic reason. '*10)[:240]
        cases.append(('full_bounded_fields',wire(enriched).decode(),True))
        checks=[]
        try:
            for label,body,expected in cases:
                for pieces in (False,True):
                    ok,trace=native.accepts(body,byte_pieces=pieces)
                    checks.append(dict(case=label,character_pieces=pieces,accepted=ok,expected=expected,trace=trace))
                    require(ok==expected,'PLANNER_NATIVE_SEMANTICS:'+label+':'+str(pieces))
        finally:native.close()
        facts,_=req.accounting.measure(req.payload);req.profile.envelope(req.payload,facts['input_tokens'])
        output_counts={name:len(self.vocabulary.encode(body)) for name,body,ok in cases if ok}
        require(max(output_counts.values())<4096,'PLANNER_MINIMAL_RESPONSE_FIT')
        return dict(status='PASS',schema_sha256=identity(req.payload['format']),payload_sha256=identity(req.payload),
            ordered_schema_sha256=sha(wire(req.payload['format'])),ordered_wire_sha256=sha(wire(req.payload)),
            **binding,converter_sha256=sha(self.converter.read_bytes()),tokenizer=self.vocabulary.identity,
            checks=checks,token_accounting=facts,synthetic_output_tokens=output_counts,
            scope='native shape and EOS; strict host validates count/occupancy/constraints/citations; no semantic truth or completion guarantee',
            seconds=time.perf_counter()-start),grammar

def wire(payload):return json.dumps(payload,ensure_ascii=False,sort_keys=False,separators=(',',':'),allow_nan=False).encode()

class PlannerClient:
    """Reuse pinned provider checks; preserve only declared schema key ordering."""
    def __init__(self,client):self.client=client
    def complete(self,req,logical_id,record,**kwargs):
        original=self.client.transport
        class OrderedTransport:
            def request(inner,method,url,body,timeout):
                if method=='POST' and url.endswith('/api/generate'):
                    require(json.loads(body)==req.payload,'WIRE_SEMANTIC_IDENTITY')
                    body=wire(req.payload)
                    record('ordered_wire',sha256=sha(body),utf8=body.decode(),bytes=len(body))
                return original.request(method,url,body,timeout)
        self.client.transport=OrderedTransport()
        try:return self.client.complete(req,logical_id,record,**kwargs)
        finally:self.client.transport=original
