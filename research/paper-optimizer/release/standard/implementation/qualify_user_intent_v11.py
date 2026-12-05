"""Affected V1.1 checks only; Colab, no inference or model tensor load."""
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
import json, os, subprocess, sys, time, traceback
import user_intent_adapter as a
from steerdec.user_intent import FIELDS, VERSION, canonical, decode, digest, apply
from global_k54.common import read, sha, exact, save


class Captured(BaseException):pass


class AccountingStub:
    def measure(self,payload):return (dict(input_tokens=1,origin='SYNTHETIC_HOST_STUB'),[])


def transported(base):
    """Exercise actual ReplayOllamaClient.complete serialization; intercept before HTTP."""
    from steerdec.pilot_model_replay_provider import ReplayOllamaClient
    from steerdec.pilot_runtime import PilotRuntime
    from steerdec.medium_capacity import MediumPayload,MODEL_DIGEST
    from steerdec import pilot_readiness
    class Capture:
        origin='mock_transport'
        def request(self,method,url,body,timeout):
            assert method=='POST' and url.endswith('/api/generate')
            self.body=body;raise Captured()
    transport=Capture();client=ReplayOllamaClient(PilotRuntime(max_retries=0).to_dict(),'qwen2.5:14b',transport=transport)
    original=pilot_readiness.observe_identity
    pilot_readiness.observe_identity=lambda *args,**kw:dict(ready=True)
    try:
        try:
            with a.translation_transport(client,base.payload):
                client.complete(MediumPayload(base,AccountingStub()),'host-capture',lambda *args,**kw:None,expected_digest=MODEL_DIGEST)
        except Captured:pass
        else:raise AssertionError('No transport capture')
    finally:pilot_readiness.observe_identity=original
    assert client.transport is transport
    return transport.body


def wire(value,schema):
    """Expected pinned required-then-optional order, from the actual transported schema."""
    if 'oneOf' in schema:
        import jsonschema
        choice=next(c for c in schema['oneOf'] if jsonschema.Draft202012Validator(c).is_valid(value))
        return wire(value,choice)
    if schema.get('type')=='object':
        props=schema['properties'];required=set(schema['required'])
        keys=[k for k in props if k in required]+[k for k in props if k in value and k not in required]
        return {k:wire(value[k],props[k]) for k in keys}
    if schema.get('type')=='array':return [wire(v,schema['items']) for v in value]
    return value


def run(root,attempt='affected'):
    root=Path(root);out=root/'qualification'/attempt;out.mkdir(parents=True,exist_ok=False)
    begin=time.perf_counter();checks=[]
    a.make_maker_manifest(root/'saved/preparation/projection/input/veriarch-input.json',root/'saved/baselines/current_monolith',root/'saved/MAKER_PARENT.json')
    parent=a.load_parent(root/'saved/MAKER_PARENT.json')
    def check(name,fn):
        started=time.perf_counter()
        try:row=dict(name=name,status='PASS',detail=fn())
        except BaseException as e:row=dict(name=name,status='FAIL',error=repr(e),traceback=traceback.format_exc())
        row['seconds']=time.perf_counter()-started;checks.append(row);save(out/'CHECKS.json',checks)
        print(name,row['status'],row.get('error',''),flush=True)

    def contract():
        import jsonschema
        from steerdec.medium_capacity import template,NativeVocabulary
        from steerdec.negative_native import compile_schema,NativeGrammar
        text=(root/'saved/SMOKE_INTENT.txt').read_text();base=a.translation_payload(text,parent)
        body=transported(base);payload=decode(body);schema=payload['format'];visible=template(payload)
        assert payload==base.payload and body==a.translation_wire(base.payload)
        assert body!=canonical(base.payload).encode() and list(schema['oneOf'][0]['properties'])==['status','plan']
        assert all(list(c['properties'])[0]=='op' for c in schema['oneOf'][0]['properties']['plan']['properties']['commands']['items']['oneOf'])
        for op,(required,optional) in FIELDS.items():
            assert op+':' in payload['prompt']
            assert all(k in payload['prompt'] for k in required|optional)
        example=a.generic_example();ex=canonical(example)
        assert 'Audit' not in ex and all(h not in ex for h in ['T0001','T0002','T0003','T0005'])
        assert parent['base_snapshot_id'] not in ex and 'Q_exact' not in visible
        assert all(x in payload['system'] for x in ['every explicit clause','minimal necessary commands','Never repeat a creation','Stop as soon'])
        (out/'TRANSPORTED_REQUEST.json').write_bytes(body)
        (out/'VISIBLE_REQUEST.txt').write_text(visible)
        # Different hash seeds must produce identical construction AND actual wire.
        code="import user_intent_adapter as a,json;print(json.dumps(a.command_schema('fixture'),separators=(',',':')))"
        versions=[subprocess.check_output([sys.executable,'-c',code],env=dict(os.environ,PYTHONHASHSEED=s)) for s in ['1','731']]
        assert versions[0]==versions[1]
        ids=[x['handle'] for x in parent['entities']];services=[x['id'] for x in parent['catalog']]
        def result(commands):return dict(status='OK',plan=dict(schema_version=VERSION,base_snapshot_id=parent['base_snapshot_id'],commands=commands))
        valid=result([dict(op='add_service',ref='new:hostfixture',name='HostFixture'),dict(op='place',entities=ids[7:9],service='new:hostfixture'),dict(op='separate',entities=[ids[10],ids[11]])])
        nonadd=[dict(op='remove_service',service=services[-1]),dict(op='reduce_count',count=1),dict(op='together',entities=ids[7:9]),
                dict(op='forbid',entities=[ids[8]],services=[services[-1]]),dict(op='allow_only',entities=[ids[9]],services=services[:2])]
        wires=[('mixed',wire(valid,schema),True)]+[(c['op'],wire(result([c]),schema),True) for c in nonadd]
        validwire=wire(valid,schema)
        bad=deepcopy(validwire);bad['plan']['commands'][0]['ref']='hostfixture';wires.append(('malformed_new_ref',bad,False))
        stale=deepcopy(validwire);stale['plan']['base_snapshot_id']='STALE';wires.append(('wrong_snapshot',stale,False))
        longname=deepcopy(validwire);longname['plan']['commands'][0]['name']='X'*121
        assert not jsonschema.Draft202012Validator(schema).is_valid(longname)
        # Record pinned sampler behavior rather than claim every JSON-schema bound
        # is natively enforced. The unchanged host semantic/schema gates are final.
        wires.append(('long_name_host_rejected_native_observation',longname,None))
        for op,entities in [('together',[ids[0]]),('separate',ids[:3])]:
            malformed=wire(result([dict(op=op,entities=ids[:2])]),schema);malformed['plan']['commands'][0]['entities']=entities
            wires.append((op+'_arity',malformed,False))
        discriminator=deepcopy(valid);wires.append(('status_and_operation_first',discriminator,True))
        legacy=deepcopy(validwire)
        legacy=dict(plan=dict(base_snapshot_id=legacy['plan']['base_snapshot_id'],commands=[
            {k:c[k] for k in sorted(FIELDS[c['op']][0]|{'op'})+sorted(set(c)-(FIELDS[c['op']][0]|{'op'}))} for c in legacy['plan']['commands']],schema_version=VERSION),status='OK')
        wires.append(('old_canonical_wire',legacy,False))
        duplicate=deepcopy(validwire);duplicate['plan']['commands'].append(deepcopy(duplicate['plan']['commands'][1]))
        assert not jsonschema.Draft202012Validator(schema).is_valid(duplicate)
        converter=root/'release/code/native/schema-converter-linux';converter.chmod(0o755)
        # The shared helper canonicalizes again, so compile the exact transported
        # schema bytes directly with the SAME pinned converter executable.
        from steerdec.grammar_bytes import grammar_identity
        started=time.perf_counter()
        compiled=subprocess.run([str(converter)],input=a.translation_wire(schema),capture_output=True,check=True)
        assert not compiled.stderr
        grammar,identity=grammar_identity(compiled.stdout);secs=time.perf_counter()-started
        (out/'TRANSLATION_SCHEMA.gbnf').write_bytes(grammar)
        # Direct insertion-order input is inspected, without pretending it is the provider wire.
        insertion=json.dumps(a.command_schema(parent['base_snapshot_id']),separators=(',',':')).encode()
        probe=subprocess.run([str(converter)],input=insertion,capture_output=True,check=True)
        (out/'INSERTION_PROBE.gbnf').write_bytes(probe.stdout)
        libraries=sorted({p.resolve() for p in (root/'runtime_cache').rglob('libllama.so')});assert len(libraries)==1
        vocab=NativeVocabulary(libraries[0],root/'release/code/tokenizer/vocabulary-only.gguf',read(root/'release/code/tokenizer/BINDING.json'))
        native=NativeGrammar(vocab,grammar);receipts=[]
        try:
            for label,value,want in wires:
                raw=json.dumps(value,ensure_ascii=False,separators=(',',':'))
                for pieces in (False,True):
                    accepted,trace=native.accepts(raw,byte_pieces=pieces)
                    receipts.append(dict(case=label,wire=raw,character_pieces=pieces,accepted=accepted,expected=want,trace=trace))
                    if want is not None:assert accepted==want,(label,pieces,trace)
            duplicate_native=native.accepts(json.dumps(duplicate,separators=(',',':')))[0]
            insertion_native=NativeGrammar(vocab,probe.stdout)
            try:insertion_accepts_first=insertion_native.accepts(json.dumps(discriminator,separators=(',',':')))[0]
            finally:insertion_native.close()
            native_identity=vocab.identity
        finally:native.close();vocab.close()
        save(out/'WIRE_CASES.json',receipts)
        class Client:
            calls=0
            def complete(self,*args,**kwargs):
                self.calls+=1;return SimpleNamespace(status='complete',usable=True,content=canonical(valid),details=dict(synthetic=True,usage={}))
        client=Client();acc=AccountingStub()
        first=a.translate(text,parent,out/'saved-response',client,acc)
        assert a.translate(text,parent,out/'saved-response',client,acc)==first and client.calls==1
        def fails(fn,status):
            try:fn()
            except (ValueError,TypeError) as e:assert getattr(e,'status',None)==status,(status,str(e));return str(e)
            raise AssertionError('Required rejection missing')
        changed=fails(lambda:a.translate(text+' ',parent,out/'saved-response',client,acc),'BINDING_ERROR')
        pending=out/'uncertain';pending.mkdir();exact(pending/'RESERVATION.json',dict(status='UNKNOWN'))
        unknown=fails(lambda:a.translate(text,parent,pending,client,acc),'UNKNOWN_NOT_REISSUED')
        assert client.calls==1
        assert probe.stdout==grammar and insertion_accepts_first
        identity=dict(identity,transported_request_sha256=sha(body),transported_schema_wire_sha256=sha(a.translation_wire(schema)),
            converter_sha256=sha(converter.read_bytes()),native=native_identity,insertion_input_sha256=sha(insertion),
            insertion_grammar_sha256=sha(probe.stdout),insertion_accepts_discriminator_first=insertion_accepts_first,
            production_order='Status first, then plan; operation first, then remaining required fields, then optional fields',
            ordering_change=True,reason='Translator-only exact-body dispatch wrapper preserves schema order after shared canonicalization. Shared provider and decoder unchanged; wrapper restored after call.',
            duplicate_native_accepted=duplicate_native,duplicate_host_rejected=True,uniqueItems_claim='Host-enforced, no native guarantee',
            long_name_host_rejected=True,long_name_native_observations=[r for r in receipts if r['case'].startswith('long_name')],
            construction_deterministic_across_hash_seeds=True,saved_response_identical_reused=True,changed_request_rejected=changed,unknown_not_reissued=unknown,
            converter_seconds=secs,inference_calls=0,model_tensors_loaded=False)
        save(out/'TRANSLATOR_IDENTITY.json',identity);return identity

    check('translation_contract_wire_reservation',contract)

    def domains():
        from steerdec.vgr_import import restore
        from steerdec.weighted_assessment_p3 import PreparedAssessment
        from steerdec.pilot_proposals import TransferOperation
        from steerdec.pilot_v2_protocol import materialize
        from steerdec.weighted_representation import verify_weighted_endpoint
        e=parent['entities'][0]['id'];origin=parent['assignment'][e]
        others=sorted(s['id'] for s in parent['catalog'] if s['id']!=origin);bad,good=others[:2]
        commands=[dict(op='forbid',entities=[e],services=[bad]),dict(op='allow_only',entities=[e],services=[origin,good])]
        receipts=[]
        for command in commands:
            plan=dict(schema_version=VERSION,base_snapshot_id=parent['base_snapshot_id'],commands=[command])
            edited=a.publish_edit(parent,plan,out/command['op']);assert edited['assignment']==parent['assignment'] and not edited['rules']['pins']
            bound=read(edited['derived_binding']);info=restore(bound['snapshot'],{});c,s=info['contract'],info['state']
            prepared=PreparedAssessment.prepare(c,s);component=c.graph.config.entity_to_component[e]
            for dest,want in [(bad,False),(good,True)]:
                op=TransferOperation(component,dest);child,diag,owners,sizes,moved=prepared.materialize_generated(prepared.record(op))
                reference=materialize(op,s,c.graph.config)
                reference_valid=reference.valid and c.hard_valid(reference.candidate)
                assert (not diag)==reference_valid==want
                expected='user_forbidden' if command['op']=='forbid' else 'user_allowed'
                assert diag==([] if want else [expected]),diag
                assert prepared.guard_valid(sizes) and set(owners)==set(parent['assignment'])
                if want:assert prepared.primary(owners,sizes,moved)['q']==verify_weighted_endpoint(c.graph,child)
                receipts.append(dict(rule=command['op'],entity=e,destination=dest,expected_hard_valid=want,P3_hard_valid=not diag,reference_hard_valid=reference_valid,
                                     diagnostics=diag,reference_diagnostics=[d.code for d in reference.diagnostics],pins={},guard_valid=True))
        save(out/'DOMAIN_GATES.json',receipts)
        return dict(cases=receipts,scope='Two unpinned rule-specific forbidden moves and legal controls; no table search or optimization')
    check('allowed_forbidden_native_gates',domains)
    result=dict(status='PASS' if all(c['status']=='PASS' for c in checks) else 'FAIL',checks=checks,seconds=time.perf_counter()-begin,
                retained_V1=read(root/'prior/FINAL_QUALIFICATION.json')['status'],model_calls=0)
    save(out/'QUALIFICATION.json',result);return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--attempt',default='affected');args=p.parse_args()
    raise SystemExit(0 if run(args.root,args.attempt)['status']=='PASS' else 1)
