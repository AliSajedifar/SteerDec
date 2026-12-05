"""Focused CPU qualification. Replay is a fixture, never live scientific inference."""
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
from unittest.mock import patch
import json,time,traceback
import pre_maker_runtime as rt
import pre_maker_spec as sm
import pre_maker_intent as entry
import pre_maker_construct as cc
from global_k54.common import read,save,exact,digest,sha
from steerdec.user_intent import empty_rules,IntentError,check_constraints

def rejected(fn,status):
    try:fn()
    except IntentError as e:assert e.status==status,(status,str(e));return e.detail
    raise AssertionError('Expected '+status)

def stripped(value):
    if isinstance(value,list):return [stripped(v) for v in value]
    if isinstance(value,dict):return {k:stripped(v) for k,v in value.items() if not (k.endswith('_UTC') or 'seconds' in k)}
    return value

def run(root,attempt='focused',reuse=None,repeat=()):
    root=Path(root).resolve();out=root/'qualification'/attempt;out.mkdir(parents=True,exist_ok=False)
    base=root.parent;v11=base/'intent_v11';v12=base/'intent_v12'
    descriptor=v11/'saved/preparation/projection/input/veriarch-input.json';fixture=v11/'saved/baselines/current_monolith'
    checks=[];context={};start=time.perf_counter()
    def check(name,fn):
        if reuse:
            prior=read(root/'qualification'/reuse/'QUALIFICATION.json')
            old=next(r for r in prior['checks'] if r['name']==name)
            if old['status']=='PASS' and name not in repeat:
                checks.append(dict(old,reused_from=reuse));save(out/'CHECKS.json',checks)
                print(name,'PASS (retained unchanged check)',flush=True);return
        tick=time.perf_counter()
        try:row=dict(name=name,status='PASS',detail=fn())
        except BaseException as exc:row=dict(name=name,status='FAIL',error=str(exc),traceback=traceback.format_exc())
        row['seconds']=time.perf_counter()-tick;checks.append(row);save(out/'CHECKS.json',checks);print(name,row['status'],row.get('error',''),flush=True)
    def policies():
        results=[]
        for row in read(root/'request/K_POLICY_CASES.json')['cases']:
            kwargs=dict(n=row['N'],clauses=[dict(op=o,value=v) for o,v in row['clauses']],
                required=row.get('required_distinct_services',0),units=row.get('max_inseparable_units'))
            expected=row['expected_mode']
            if expected in ('UNSUPPORTED_REQUEST','CONSTRAINT_CONFLICT'):
                detail=rejected(lambda:sm.policy(**kwargs),expected)
            else:
                answer=sm.policy(**kwargs);assert answer['allowed_K']==row['expected_domain'] and answer['origin']==expected
                detail=answer
            results.append(dict(id=row['id'],status='PASS',detail=detail))
        p=sm.policy(100,[dict(op='ge',value=8),dict(op='le',value=12)])
        response=dict(done=True,done_reason='stop',eval_count=1,response='{"k":999}')
        assert rt.k_result(response,p)['chosen_K']==10
        holes=sm.policy(100,[],allowed_support=[8,12]);assert holes['allowed_K']==[8,12]
        assert rt.k_result(dict(response,response='{"k":10}'),holes)['chosen_K']==8
        assert rt.k_result(dict(response,response='{"k":12}'),holes)['chosen_K']==12
        rejected(lambda:rt.k_result(dict(response,done=False),holes),'UNKNOWN_NOT_REISSUED')
        rejected(lambda:sm.policy(25,[dict(op='lt',value=4.8)]),'UNSUPPORTED_REQUEST')
        # Early preparation uses a domain above the old sqrt bound before any payload.
        p=sm.policy(25,[dict(op='eq',value=20)])
        items=rt.prepare(descriptor,out/'outside_prior_preparation',p)
        assert items[1]['domain']['allowed_K']==[20]
        import numpy as np
        terms=read(fixture/'TERM_DECISIONS.json');a=np.load(fixture/'PREPARED_A.npy',allow_pickle=False);features=read(fixture/'PREPARED_A.json')['features']
        spec=dict(schema_version=sm.VERSION,k_clauses=[dict(op='eq',value=20)],services=[],rules=empty_rules())
        profile,receipt=rt.profile(items[0],items[2],items[4],terms,a,features,p,spec)
        req=rt.k_payload(profile);assert req['format']['properties']['k']['enum']==[20]
        assert profile['header']['domain']['allowed_K']==[20] and len(profile['header']['spectrum']['gap_rows'])==20
        assert [r['j'] for r in profile['header']['spectrum']['gap_rows'] if r['allowed_count']]==[20]
        holep=dict(p,allowed_K=[3,5],lo=3,hi=5,fallback_k=5)
        hp,hr=rt.profile(items[0],items[2],items[4],terms,a,features,holep,spec)
        assert [r['j'] for r in hp['header']['spectrum']['gap_rows'] if r['allowed_count']]==[3,5]
        assert hr['effective_allowed_K']==rt.k_payload(hp)['format']['properties']['k']['enum']==[3,5]
        save(out/'K_POLICY_CHECKS.json',results)
        return dict(packet_cases=len(results),malformed_fallback=10,hole_membership=True,early_projection_K=20,
            spectrum_reaches=20,profile_schema_validator_fallback_receipt_agree=True)
    def constraints():
        import numpy as np
        axis=[f'e{i}' for i in range(12)];a=np.zeros((12,12),dtype=np.float64)
        for u,v,w in [(0,1,3),(1,2,2),(3,4,5),(4,5,3),(6,7,4),(7,8,2),(2,3,.2),(5,6,.1)]:a[u,v]=a[v,u]=w
        l0=np.ones_like(a);np.fill_diagonal(l0,0)
        spec=dict(schema_version=sm.VERSION,k_clauses=[dict(op='eq',value=4)],services=[dict(id='audit',name='Audit'),dict(id='zero',name='Zero')],
            rules=dict(pins={'e0':'audit','e9':'audit','e11':'zero'},together=[['e0','e1'],['e1','e9']],
                separate=[['e2','e3']],allowed={'e0':['audit'],'e11':['zero']},forbidden={'e10':['audit']}))
        result=cc.construct(a,4,l0,['p']*12,axis,spec)
        assert result==cc.construct(a.copy(),4,l0.copy(),['p']*12,axis,deepcopy(spec))
        owners,cat,trace=result;assert not check_constraints(owners,spec['rules']) and owners['e11']=='zero'
        assert any(row[0]>0 and len(core)>1 for row,core in zip(trace['initial_statistics'],trace['initial_cores']))
        assert len(set(owners.values()))==4 and max(list(owners.values()).count(s) for s in set(owners.values()))<=6
        tests=[]
        for label,mutate in [
            ('separate_inside',lambda s:s['rules']['separate'].append(['e0','e9'])),
            ('incompatible_pin',lambda s:s['rules']['pins'].update(e1='zero')),
            ('empty_domain',lambda s:s['rules']['forbidden'].update(e0=['audit'])),
            ('forced_capacity',lambda s:s['rules']['pins'].update({f'e{i}':'audit' for i in range(7)}))]:
            bad=deepcopy(spec);mutate(bad);tests.append(dict(case=label,detail=rejected(lambda:sm.forced_units(axis,bad),'CONSTRAINT_CONFLICT')))
        assert sm.matching([['a','b'],['a','b'],['a','b']]) is None
        assert sm.matching([['a','b'],['a'],['b','c']]) is not None
        # Four pairwise-separated TYPEs cannot be completed by this K=3 trajectory.
        # The constructor reports a block rather than making a general feasibility claim.
        blocked=dict(schema_version=sm.VERSION,k_clauses=[],services=[],rules=empty_rules())
        blocked['rules']['separate']=[[axis[i],axis[j]] for i in range(4) for j in range(i+1,4)]
        why=rejected(lambda:cc.construct(np.ones((12,12))-np.eye(12),3,l0,['p']*12,axis,blocked),'CONSTRUCTION_BLOCKED')
        # Full zero support, occupied named anchors, deterministic zero attachment.
        zeros=cc.construct(np.zeros_like(a),4,l0,['p']*12,axis,spec)
        assert zeros[2]['final_Q_mod'] is None and not check_constraints(zeros[0],spec['rules'])
        save(out/'CONSTRUCTOR_CHECKS.json',dict(trace=trace,conflicts=tests,blocked=why,zero_trace=zeros[2]))
        return dict(all_five_rules=True,transitive_and_same_pin_units=True,mixed_active_zero=True,pure_zero_named_anchor=True,
            original_TYPE_cap=True,deterministic=True,joint_matching=True,proven_conflicts=len(tests),unresolved_block=why['stage'])
    def translation_contract():
        import optimizer_partition as p
        import pre_maker_translate as tr
        from global_k54.protocol import template
        from r2_pair.runtime_support.model import Client
        auth=p.authenticate_source(descriptor);cat=sm.catalog(auth)
        commands=[dict(op='set_k',comparison='lt',value=5),dict(op='declare_service',name='Audit',ref='new:audit'),
            dict(op='place',entities=['T0001','T0002'],service='new:audit'),dict(op='separate',entities=['T0003','T0004'])]
        value=dict(status='OK',specification=dict(schema_version=sm.VERSION,catalog_id=cat['catalog_id'],commands=commands))
        response=dict(done=True,done_reason='stop',eval_count=40,response=json.dumps(value))
        body=[]
        class Reply:
            def __init__(self,obj):self.obj=obj
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self):return json.dumps(self.obj).encode()
        def open_request(req,timeout):
            q=json.loads(req.data);body.append(req.data)
            return Reply(dict(_debug_info=dict(rendered_template=template(q))) if q.get('_debug_render_only') else response)
        acc=SimpleNamespace(verified=True,tokenizer=SimpleNamespace(encode=lambda s:[0]*100))
        resources=SimpleNamespace(client=Client());guard=SimpleNamespace(live=lambda:dict(fixture=True))
        with patch('urllib.request.urlopen',open_request):result=tr.translate('A fictional contract fixture',cat,out/'translation_fixture',resources,guard,acc)
        actual=(out/'translation_fixture/TRANSPORTED_REQUEST.json').read_bytes();assert actual==body[-1]
        wire=json.loads(actual);assert list(wire['format']['oneOf'][0]['properties'])==['status','specification']
        assert all(list(c['properties'])[0]=='op' for c in wire['format']['oneOf'][0]['properties']['specification']['properties']['commands']['items']['oneOf'])
        assert json.dumps(wire['format'],ensure_ascii=False,indent=2) in wire['prompt']
        assert sm.choose_policy(auth['type_order'],result)['allowed_K']==[3,4]
        assert len(result['rules']['pins'])==2 and not result['rules']['together']
        bad=deepcopy(value);bad['specification']['catalog_id']='wrong'
        rejected(lambda:tr.compile_response(dict(response,response=json.dumps(bad)),cat),'TRANSLATION_INVALID')
        rejected(lambda:tr.compile_response(dict(response,response='{"status":"NEEDS_CLARIFICATION","reason":"Absolute target required"}'),cat),'AMBIGUOUS_REFERENCE')
        context.update(auth=auth,cat=cat,spec=result)
        return dict(actual_request_bytes_captured=True,model_visible_schema=True,ordered_wire=True,catalog_bound=True,
            fixture_HTTP_generations=1,new_model_calls=0,sparse_owners=True,scope='Host and exact inherited transport fixture; live wire retained separately')
    def parity():
        import baseline_maker_v1.run as frozen
        from global_k54.protocol import template
        captured=[]
        for d in sorted((fixture/'concern').iterdir())+[fixture/'K']:
            captured.append((read(d/'REQUEST.json'),read(d/'CAPACITY.json'),read(d/'RESPONSE.json')['response']))
        by_frame={template(req):cap['input_tokens'] for req,cap,response in captured}
        class Tokenizer:
            def encode(self,text):assert text in by_frame,'Unexpected fixture prompt';return range(by_frame[text])
        all_calls=[]
        def fake_provider(*args):
            calls=[];all_calls.append(calls)
            class Client:
                def post(self,path,request,timeout=0):
                    if request.get('_debug_render_only'):return dict(_debug_info=dict(rendered_template=template(request)))
                    index=len(calls);expected,cap,response=captured[index];assert request==expected,'Captured response must bind exact request'
                    calls.append(json.dumps(request,ensure_ascii=False,separators=(',',':')));return deepcopy(response)
            return (SimpleNamespace(client=Client(),runtime={'fixture':'captured-response'},close=lambda:None),
                SimpleNamespace(live=lambda:dict(fixture=True)),SimpleNamespace(verified=True,identity={'fixture':'exact captured counts'},tokenizer=Tokenizer()),dict(fixture=True))
        names=['pinned','omitted','blank','empty_structured'];outputs=[]
        for label in names:
            dest=out/('parity_'+label)
            args=SimpleNamespace(descriptor=descriptor,config=rt.STANDARD/'metadata/METHOD_CONFIG.json',out=dest,
                provider_data=rt.STANDARD/'code',cache=out/'NO_MODEL_CACHE',source_root=None)
            with patch.object(frozen,'provider',fake_provider),patch.object(frozen.subprocess,'check_output',return_value='NVIDIA L4, fixture, fixture'):
                if label=='pinned':frozen.execute(args,[dict(run_id='current_monolith',descriptor=str(descriptor),**{'pass':'primary'})])
                elif label=='omitted':entry.execute(args)
                elif label=='blank':entry.execute(args,intent=' \n\t ')
                else:entry.execute(args,specification=dict(schema_version=sm.VERSION,k_clauses=[],services=[],rules=empty_rules()))
            assert read(dest/'ALL_OUTPUTS_SEALED.json')['status']=='COMPLETE'
            outputs.append(dest/'current_monolith')
        assert all(c==all_calls[0] for c in all_calls)
        save(out/'PARITY_WIRE_SEQUENCE.json',dict(routes=names,requests=all_calls,fixture_response_events=sum(map(len,all_calls))))
        import numpy as np
        fields=['canonical_assignment','chosen_K','occupied_K','sizes','type_order','D_sha256','A_sha256','L0_sha256','package_mapping_sha256','method_config_sha256']
        equality={}
        for filename in ['PREPARED_A.npy','L0.npy']:
            values=[p.joinpath(filename).read_bytes() for p in outputs];assert len(set(values))==1;equality[filename]=sha(values[0])
        for filename in ['TERM_DECISIONS.json','K_DECISION.json','K_PROFILE.json','SOURCE_CALIBRATION.json']:
            values=[stripped(read(p/filename)) for p in outputs]
            if filename=='K_DECISION.json':
                # The referenced prepared receipt contains wall/cpu seconds and UTC.
                # Verify each exact reference first, then compare its scientific content.
                for p,v in zip(outputs,values):
                    prepared=read(p/'PREPARED_A.json');assert v.pop('prepared_A_sha256')==digest(prepared)
                    v['prepared_A_nonvolatile']=stripped(prepared)
            assert all(v==values[0] for v in values),filename
            equality[filename]=digest(values[0])
        traces=[stripped(read(p/'CONSTRUCTION_RECEIPT.json')['construction']) for p in outputs];assert all(t==traces[0] for t in traces)
        baselines=[{k:read(p/'BASELINE.json')[k] for k in fields} for p in outputs];assert all(b==baselines[0] for b in baselines)
        features=[read(p/'PREPARED_A.json')['features'] for p in outputs];assert all(f==features[0] for f in features)
        record=dict(routes=names,exact_prompt_wire_options=True,calls_each=len(captured),translation_calls=0,
            fixture_response_events=sum(map(len,all_calls)),new_model_calls=0,scientific_hashes=equality,
            construction_trace_sha256=digest(traces[0]),baseline_fields=fields,features_equal=True,
            excluded='UTC timestamps, elapsed seconds, output paths, and receipt hashes transitively containing those operational values',
            limitation='Identical captured responses/configuration; no claim that independent neural generations are identical')
        save(out/'NO_INTENT_PARITY.json',record);return record
    def interoperability():
        import numpy as np
        import optimizer_partition as p
        import user_intent_adapter as bridge
        from steerdec.vgr_import import restore
        from steerdec.weighted_assessment_p3 import PreparedAssessment
        from steerdec.pilot_proposals import TransferOperation
        auth=context['auth'];axis=auth['type_order'];spec=context['spec'];n=len(axis)
        owners,cat,trace=cc.construct(np.ones((n,n),dtype=np.float64)-np.eye(n),4,np.ones((n,n)),['fixture']*n,axis,spec)
        payload=dict(schema_version=p.VERSION,project=p.project_identity(auth),services=[dict(s,entities=[e for e in axis if owners[e]==s['id']]) for s in cat],constraints=spec['rules'])
        exact(out/'fixture_partition.json',payload);parent=p.admit(descriptor,out/'fixture_partition.json',out/'new_root')
        assert parent['assignment']==owners and parent['rules']==spec['rules']
        public=p.export(parent['path'],out/'roundtrip.json');loaded=p.validate(descriptor,out/'roundtrip.json')['parent']
        assert loaded['assignment']==owners and loaded['rules']==spec['rules'] and loaded['catalog']==cat and loaded['Q_exact']==parent['Q_exact']
        start=p.publish_start(parent,out/'direct_start',digest('pre-maker-cpu'))
        m,source,bundle,cold=bridge.prepare_native(start,out/'native_cold')
        assert cold['zero_used'] and cold['whole_components'] and cold['component_count']==n
        assert m['budgets']['starts']==45 and m['budgets']['rounds']==m['budgets']['commits']==m['budgets']['movements']==15
        info=restore(read(parent['derived_binding'])['snapshot'],{});c,state=info['contract'],info['state']
        prepared=PreparedAssessment.prepare(c,state);pinned=next(iter(parent['rules']['pins']));destination=next(s['id'] for s in cat if s['id']!=owners[pinned])
        operation=TransferOperation(c.graph.config.entity_to_component[pinned],destination)
        _,diag,_,_,_=prepared.materialize_generated(prepared.record(operation));assert 'user_pin' in diag
        # A later explicit edit resolves from the actual selected native endpoint; no episode.
        from qualify_user_intent_v12 import select_request
        from qualify_user_intent import plan
        choice=select_request(parent);edited=bridge.publish_edit(parent,plan(parent,dict(op='place',entities=[choice['entity']],service=choice['destination'])),out/'later_edit')
        for e,sid in parent['rules']['pins'].items():assert edited['rules']['pins'][e]==sid
        assert edited['catalog']==parent['catalog'] and edited['record']['parent_revision']==parent['revision_id']
        paths=[v11/'saved/MAKER_PARENT.json',v12/'continuation/OPTIMIZER_RESULT_STATE.json',
            base/'standard_partition/qualification/focused/constrained_root/EXTERNAL_ROOT.json',
            base/'standard_partition/qualification/focused/direct_start/PARTITION_START.json',
            base/'standard_partition/qualification/focused/external_edit/EDITED_START.json',
            base/'standard_partition/qualification/focused/direct_closed/OPTIMIZER_RESULT_STATE.json',
            base/'standard_partition/qualification/focused/external_edit/OPTIMIZER_RESULT_STATE.json']
        compatibility=[]
        for path in paths:
            before=sha(path.read_bytes());state=bridge.load_parent(path);assert sha(path.read_bytes())==before
            compatibility.append(dict(path=str(path.relative_to(base)),sha256=before,revision_id=state['revision_id'],Q_exact=state['Q_exact']))
        save(out/'COMPATIBILITY.json',compatibility)
        return dict(standard_admitted=True,exact_roundtrip=True,native_cold=cold,Q_exact=parent['Q_exact'],
            native_rule_gate=diag,later_edit_retains_rules=True,pinned_readers=compatibility,optimizer_episodes=0)
    check('K_policy_and_all_domain_seams',policies)
    check('constrained_transitions',constraints)
    check('translation_contract_and_actual_wire',translation_contract)
    check('exact_no_intent_replay_parity',parity)
    check('standard_native_compatibility',interoperability)
    result=dict(status='PASS' if all(c['status']=='PASS' for c in checks) else 'FAIL',checks=checks,
        seconds=time.perf_counter()-start,new_model_calls=0,optimizer_episodes=0,qualification='CPU; synthetic/replay events are explicitly separate')
    save(out/'QUALIFICATION.json',result);return result

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('root',type=Path);ap.add_argument('--attempt',default='focused');ap.add_argument('--reuse');ap.add_argument('--repeat',default='');args=ap.parse_args()
    raise SystemExit(0 if run(args.root,args.attempt,args.reuse,args.repeat.split(','))['status']=='PASS' else 1)
