"""Targeted CPU fixtures. Captured responses are never fresh model inference."""
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
from unittest.mock import patch
import argparse,json,time,traceback,subprocess,cProfile,pstats
import numpy as np
import pre_maker_runtime as rt
import pre_maker_spec as sm
import pre_maker_construct as cc
import pre_maker_intent as entry
import pre_maker_recovery as recovery
import pre_maker_translate as tr
import optimizer_partition as part
import user_intent_adapter as bridge
from global_k54.common import read,save,exact,digest,sha
from steerdec.user_intent import empty_rules,check_constraints,IntentError

def rejected(fn,status):
    try:fn()
    except Exception as e:
        assert getattr(e,'status',None)==status,(status,str(e));return e.detail
    raise AssertionError('Expected '+status)

def fixture_provider(base,counters):
    from global_k54.protocol import template
    fixture=base/'intent_v11/saved/baselines/current_monolith'
    rows=[(read(d/'REQUEST.json'),read(d/'CAPACITY.json'),read(d/'RESPONSE.json')['response']) for d in sorted((fixture/'concern').iterdir())+[fixture/'K']]
    frames={template(req):cap['input_tokens'] for req,cap,res in rows}
    class Tokenizer:
        def encode(self,text):return range(frames.get(text,max(1,len(text.encode())//4)))
    def provider(*args):
        counters['provider_setups']+=1
        class Client:
            def post(self,path,request,timeout=0):
                if request.get('_debug_render_only'):return dict(_debug_info=dict(rendered_template=template(request)))
                for expected,cap,response in rows:
                    if request==expected:
                        counters['fixture_generations']+=1
                        counters['K_generations' if 'k' in request.get('format',{}).get('properties',{}) else 'concern_generations']+=1
                        return deepcopy(response)
                if request.get('format',{}).get('properties',{}).get('k'):
                    counters['fixture_generations']+=1;counters['K_generations']+=1
                    return dict(done=True,done_reason='stop',response=json.dumps({'k':request['format']['properties']['k']['enum'][0]}),eval_count=6,prompt_eval_count=100)
                raise AssertionError('Unexpected captured request')
        return (SimpleNamespace(client=Client(),runtime={'fixture':'CPU captured'},close=lambda:None),
            SimpleNamespace(live=lambda:dict(identity={'fixture':'captured'})),
            SimpleNamespace(verified=True,identity={'fixture':'captured counts'},tokenizer=Tokenizer()),dict(identity={'fixture':'captured'}))
    return provider

def counters():return dict(provider_setups=0,fixture_generations=0,concern_generations=0,K_generations=0,translations=0,constructor_invocations=0)

def run(root,attempt='cpu_01',only=None):
    root=Path(root).resolve();base=root.parent;old=base/'pre_maker_v1'
    out=root/'qualification'/attempt;out.mkdir(parents=True,exist_ok=False)
    descriptor=base/'intent_v11/saved/preparation/projection/input/veriarch-input.json'
    auth=part.authenticate_source(descriptor);cat=sm.catalog(auth);axis=auth['type_order'];checks=[];tick=time.perf_counter()
    def args(dest):return SimpleNamespace(descriptor=descriptor,config=rt.STANDARD/'metadata/METHOD_CONFIG.json',out=dest,provider_data=rt.STANDARD/'code',cache=root/'NO_MODEL_CACHE',source_root=None)
    def spec(k=None,services=None,rules=None):return dict(schema_version=sm.VERSION,catalog_id=cat['catalog_id'],k_clauses=[] if k is None else [dict(op='eq',value=k)],services=services or [],rules=rules or empty_rules())
    def response(commands,catalog=cat):return dict(done=True,done_reason='stop',eval_count=100,response=json.dumps(dict(status='OK',specification=dict(schema_version=sm.VERSION,catalog_id=catalog['catalog_id'],commands=commands))))
    def check(name,fn):
        if only and name not in only:return
        started=time.perf_counter();cpu=time.process_time()
        try:row=dict(id=name,status='PASS',detail=fn())
        except BaseException as e:row=dict(id=name,status='FAIL',error=str(e),traceback=traceback.format_exc())
        row.update(host_seconds=time.perf_counter()-started,cpu_seconds=time.process_time()-cpu)
        checks.append(row);save(out/'REGRESSION_RESULTS.json',checks);print(name,row['status'],row.get('error',''),flush=True)
    def r01():
        case=read(root/'request/REGRESSION_CASES.json')['cases'][0];a=np.array(case['A'],dtype=np.float64);l0=np.array(case['L0'],dtype=np.float64)
        s=spec(3,case['declared_services'],case['rules']);s.pop('catalog_id')
        result=cc.construct(a,3,l0,case['packages'],case['axis'],s);owners,services,trace=result
        assert not check_constraints(owners,s['rules']) and len(set(owners.values()))==3
        assert any(owners[e]=='B' for e in ('e4','e5')) and len(trace['zero_support_seeds'])==1
        assert result==cc.construct(a.copy(),3,l0.copy(),case['packages'],case['axis'],deepcopy(s))
        # Retained zero cases, executed with this new constructor only.
        n=12;ax=[f'e{i}' for i in range(n)];a=np.zeros((n,n),dtype=np.float64)
        for u,v,w in [(0,1,3),(1,2,2),(3,4,5),(4,5,3),(6,7,4),(7,8,2),(2,3,.2),(5,6,.1)]:a[u,v]=a[v,u]=w
        rules=dict(pins={'e0':'audit','e9':'audit','e11':'zero'},together=[['e0','e1'],['e1','e9']],separate=[['e2','e3']],allowed={},forbidden={'e10':['audit']})
        retained=spec(4,[dict(id='audit',name='Audit'),dict(id='zero',name='Zero')],rules)
        mixed=cc.construct(a,4,np.ones_like(a),['p']*n,ax,retained)
        assert mixed[0]['e11']=='zero' and mixed[0]['e0']==mixed[0]['e1']==mixed[0]['e9']
        assert any(v[0]>0 and len(c)>1 for v,c in zip(mixed[2]['initial_statistics'],mixed[2]['initial_cores']))
        zero=cc.construct(np.zeros_like(a),4,np.zeros_like(a),[None]*n,ax,retained)
        assert zero[2]['M']==0 and zero[2]['final_Q_mod'] is None and not check_constraints(zero[0],rules)
        bad=deepcopy(retained);bad['rules']['separate'].append(['e0','e9']);rejected(lambda:cc.construct(a,4,a,[None]*n,ax,bad),'CONSTRAINT_CONFLICT')
        save(out/'R01_TRACE.json',trace)
        return dict(witness_case_owners=owners,one_pending_unit_reserved=True,deterministic=True,pinned_zero=True,mixed_zero=True,all_zero=True,conflict_retained=True,donor_volume_guard='Unchanged; no reachable legal-improving counterexample established')
    def r02():
        work=old/'smoke/maker';source=read(work/'SOURCE_FEATURES.json');pool=read(work/'IDENTIFIER_POOL.json')
        pool['rows'][0]['type_name']=pool['rows'][1]['type_name']='Duplicate'
        custom=deepcopy(cat)
        for i,row in enumerate(custom['entities']):row['handle']=f'T{len(axis)-i:04d}'
        custom['entities'][0]['name']=custom['entities'][1]['name']='Duplicate'
        raw=dict(schema_version=sm.VERSION,catalog_id=custom['catalog_id'],k_clauses=[dict(op='lt',value=5)],services=[dict(id='audit',name='Audit')],rules=empty_rules())
        raw['rules']['pins']={'T0001':'audit'};raw['rules']['separate']=[['T0002','T0003']]
        normalized=sm.compile_spec(raw,custom);policy=sm.choose_policy(axis,normalized)
        profile,receipt=rt.profile(source,pool,read(work/'CAPSULES.json'),read(work/'TERM_DECISIONS.json'),np.load(work/'PREPARED_A.npy'),read(work/'PREPARED_A.json')['features'],policy,normalized)
        request=rt.k_payload(profile)
        from global_k58.prompts import K_PREFIX
        header,visible=request['prompt'][len(K_PREFIX):].split('\nTYPE_ROWS\n');header=json.loads(header);rows=[json.loads(s) for s in visible.splitlines()]
        mapping=header['user_restrictions']['constrained_TYPE_mapping'];byid={r['canonical_id']:r['row_index'] for r in mapping}
        assert byid[axis[-1]]==24 and len(byid)==3 and len(mapping)==3
        assert all(rows[index][0]==index and source['type_ids'][index]==eid for eid,index in byid.items())
        assert rows[0][1]==rows[1][1]=='Duplicate'
        assert header['domain']['allowed_K']==request['format']['properties']['k']['enum']==policy['allowed_K']==[3,4]
        assert rt.k_result(dict(done=True,done_reason='stop',eval_count=6,response='{"k":999}'),policy)['chosen_K'] in [3,4]
        save(out/'R02_RENDERED_REQUEST.json',request);save(out/'R02_MAPPING.json',dict(mapping=mapping,canonical_source_order_sha256=digest(axis),request_sha256=digest(request)))
        return dict(final_request_checked=True,mapping=mapping,handle_T0001_profile_row=24,duplicate_simple_names=True,canonical_ids_authoritative=True,domain_preserved=True)
    def r05_06():
        e=cat['entities'][0];decl=[dict(op='declare_service',name='Audit',ref='new:audit'),dict(op='declare_service',name='Billing',ref='new:billing')]
        cmds=decl+[dict(op='place',entities=[e['handle']],service='new:audit'),dict(op='place',entities=[e['fqn']],service='Audit')]
        s=tr.compile_response(response(cmds),cat);assert len(s['rules']['pins'])==1
        rejected(lambda:tr.compile_response(response(cmds+[dict(op='place',entities=[e['id']],service='Billing')]),cat),'CONSTRAINT_CONFLICT')
        sets=tr.compile_response(response(decl+[dict(op='allow_only',entities=[e['handle']],services=['Audit','Billing']),dict(op='allow_only',entities=[e['fqn']],services=['new:audit']),dict(op='forbid',entities=[cat['entities'][1]['handle']],services=['Audit']),dict(op='forbid',entities=[cat['entities'][1]['fqn']],services=['Billing'])]),cat)
        assert len(sets['rules']['allowed'][e['id']])==1 and len(sets['rules']['forbidden'][axis[1]])==2
        raw=spec(3,[dict(id='A',name='Audit'),dict(id='B',name='Billing')]);raw['rules']['pins']={e['handle']:'A',e['fqn']:'Audit'}
        assert len(sm.compile_spec(raw,cat)['rules']['pins'])==1
        raw['rules']['pins'][e['fqn']]='B';rejected(lambda:sm.compile_spec(raw,cat),'CONSTRAINT_CONFLICT')
        namespace=spec(3,[dict(id='__unconstrained_generated__',name='Named')]);namespace['rules']['forbidden']={'e0':['__unconstrained_generated__']}
        assert len(sm.forced_units([f'e{i}' for i in range(6)],namespace))==6
        names=sm.service_catalog(spec(3,[dict(id='billing',name='Service S01')]),3)
        assert len({s['name'] for s in names})==3 and next(s for s in names if s['id']=='billing')['name']=='Service S01'
        return dict(alias_pins_coalesce=True,conflicting_pins_rejected=True,allowed_intersection=True,forbidden_union=True,structured_aliases=True,sentinel_safe=True,generated_names=names)
    def r03():
        import global_k54.provider as pm
        import baseline_maker_v1.run as frozen
        c=counters();fake=fixture_provider(base,c);a=args(out/'delegated')
        def empty_translation(text,cat,directory,*_):
            c['translations']+=1;directory.mkdir(parents=True,exist_ok=True);req=tr.payload(text,cat);res=response([])
            exact(directory/'REQUEST.json',req);save(directory/'TRANSPORTED_REQUEST.json',req)
            save(directory/'RESPONSE.json',dict(request_sha256=digest(req),response=res));compiled=tr.compile_response(res,cat)
            save(directory/'VALIDATION.json',dict(status='VALID',specification_sha256=digest(compiled)));return compiled
        with patch.object(pm,'provider',fake),patch.object(frozen,'provider',fake),patch.object(tr,'translate',empty_translation),patch.object(subprocess,'check_output',return_value='NVIDIA L4'):
            result=entry.execute(a,intent='No additional restrictions.');first=deepcopy(c)
            with patch.object(pm,'provider',side_effect=AssertionError('Duplicate provider')),patch.object(entry,'legacy',side_effect=AssertionError('Duplicate legacy')),patch.object(tr,'translate',side_effect=AssertionError('Duplicate translator')):
                assert entry.execute(a,intent='No additional restrictions.')==result
            assert c==first
            try:entry.execute(a,intent='Changed request')
            except Exception as e:assert 'EXISTING' in str(e).upper() or 'MISMATCH' in str(e).upper() or 'CONFLICT' in str(e).upper() or 'DRIFT' in str(e).upper()
            else:raise AssertionError('Changed request accepted')
            child=a.out/'legacy/current_monolith/BASELINE.json';original=child.read_bytes();child.write_bytes(original+b' ')
            try:rejected(lambda:entry.execute(a,intent='No additional restrictions.'),'BINDING_ERROR')
            finally:child.write_bytes(original)
            incomplete=args(out/'delegated_incomplete');incomplete.out.mkdir();(incomplete.out/'legacy').mkdir()
            rejected(lambda:entry.execute(incomplete,intent='No additional restrictions.'),'INCOMPLETE_DELEGATED_RUN')
            assert c==first
        return dict(first=c,duplicate_additional_provider_setups=0,duplicate_additional_generations=0,changed_submission_rejected=True,changed_child_rejected=True,incomplete_child_rejected=True,completion_sha256=sha((a.out/'DELEGATED_COMPLETION.json').read_bytes()))
    def r04():
        import global_k54.provider as pm
        c=counters();fake=fixture_provider(base,c);original_construct=cc.construct;original_exact=recovery.exact;a=args(out/'recovered');s=spec(4)
        def construct(*a,**kw):c['constructor_invocations']+=1;return original_construct(*a,**kw)
        def interrupt(path,value):
            original_exact(path,value)
            if path.name=='CONSTRAINED_SEAL.json':raise RuntimeError('INJECTED_AFTER_SEAL')
        with patch.object(pm,'provider',fake),patch.object(cc,'construct',construct),patch.object(subprocess,'check_output',return_value='NVIDIA L4'):
            with patch.object(recovery,'exact',interrupt):
                try:entry.execute(a,specification=s)
                except RuntimeError as e:assert str(e)=='INJECTED_AFTER_SEAL'
                else:raise AssertionError('Injection did not fire')
            first=deepcopy(c)
            with patch.object(pm,'provider',side_effect=AssertionError('Sealed resume provider')),patch.object(cc,'construct',side_effect=AssertionError('Sealed reconstruction')):
                receipt=entry.execute(a,specification=s)
            assert c==first and receipt['constructor_executions']==receipt['unique_baselines']==1
            parent=entry.verify_receipt(a.out/'PRODUCTION_RECEIPT.json');loaded=part.validate(descriptor,a.out/'FINAL_PARTITION.json')['parent']
            assert all(parent[k]==loaded[k] for k in ('assignment','rules','catalog','revision_id'))
            # A pre-seal deterministic invocation can fail; retain it and count both.
            b=args(out/'preseal_retry');calls=[0]
            def fail_once(*aa,**kw):
                calls[0]+=1
                if calls[0]==1:raise RuntimeError('INJECTED_BEFORE_CONSTRUCT_RETURN')
                return construct(*aa,**kw)
            with patch.object(cc,'construct',fail_once):
                try:entry.execute(b,specification=s)
                except RuntimeError as e:assert str(e)=='INJECTED_BEFORE_CONSTRUCT_RETURN'
                before=deepcopy(c);retry=entry.execute(b,specification=s)
            assert retry['constructor_executions']==2 and retry['unique_baselines']==1 and calls[0]==2
            assert c['fixture_generations']==before['fixture_generations']
        return dict(after_seal_first=first,after_seal_resume_additions=dict(provider_setups=0,generations=0,constructor_invocations=0),sealed_actual_invocations=1,
            preseal_actual_invocations=2,preseal_unique_baselines=1,total_fixture_counters=c,failures_preserved=True,exact_roundtrip=True)
    def r07():
        from steerdec.vgr_import import restore
        from steerdec.weighted_assessment_p3 import PreparedAssessment
        from steerdec.pilot_proposals import TransferOperation
        catalog=[dict(id=s,name='Gate '+s) for s in ('A','B','C','D')];owners={e:catalog[min(i//6,3)]['id'] for i,e in enumerate(axis)}
        def native(rules,name):
            payload=dict(schema_version=part.VERSION,project=part.project_identity(auth),services=[dict(s,entities=[e for e in axis if owners[e]==s['id']]) for s in catalog],constraints=rules)
            path=out/f'{name}.json';save(path,payload);parent=part.admit(descriptor,path,out/name)
            info=restore(read(parent['derived_binding'])['snapshot'],{});prepared=PreparedAssessment.prepare(info['contract'],info['state'])
            def gate(e,d):return prepared.materialize_generated(prepared.record(TransferOperation(info['contract'].graph.config.entity_to_component[e],d)))[1]
            return parent,gate
        cases={'pin':dict(pins={axis[0]:'A'}),'together':dict(together=[axis[:2]]),'separate':dict(separate=[[axis[0],axis[6]]]),'allowed':dict(allowed={axis[0]:['A','C']}),'forbidden':dict(forbidden={axis[0]:['B']})}
        gates=[]
        for name,field in cases.items():
            rules=empty_rules();rules.update(field);parent,gate=native(rules,'gate_'+name)
            diag=gate(axis[0],'B');legal=gate(axis[4],'C')
            assert diag==['user_'+name] and legal==[],(name,diag,legal)
            gates.append(dict(rule=name,violating_diagnostics=diag,legal_control=legal,native_materialization=True,nonredundant=True))
        rules=dict(pins={axis[0]:'A'},together=[axis[1:3]],separate=[[axis[3],axis[6]]],allowed={axis[7]:['B','C']},forbidden={axis[12]:['B']})
        parent,gate=native(rules,'combined');part.export(parent['path'],out/'combined_roundtrip.json');loaded=part.validate(descriptor,out/'combined_roundtrip.json')['parent']
        assert all(parent[k]==loaded[k] for k in ('assignment','rules','catalog','revision_id'))
        from qualify_user_intent import plan
        edited=bridge.publish_edit(parent,plan(parent,dict(op='place',entities=[axis[4]],service='D')),out/'later_explicit_edit')
        assert edited['catalog']==parent['catalog'] and edited['record']['parent_revision']==parent['revision_id']
        for field in ('together','separate','allowed','forbidden'):assert edited['rules'][field]==parent['rules'][field]
        assert edited['rules']['pins'][axis[0]]=='A' and edited['rules']['pins'][axis[4]]=='D'
        # Nonredundant constructor domains despite a strong prohibited affinity.
        ax=[f'e{i}' for i in range(12)];a=np.ones((12,12),dtype=np.float64);np.fill_diagonal(a,0)
        a[0,1]=a[1,0]=100.;a[0,2]=a[2,0]=90.
        rr=dict(pins={'e0':'A','e4':'B','e8':'C'},together=[],separate=[],allowed={'e1':['B','C']},forbidden={'e2':['A']})
        ss=spec(3,[dict(id=s,name=s) for s in ('A','B','C')],rr)
        co,ca,ct=cc.construct(a,3,np.zeros_like(a),[None]*12,ax,ss)
        assert co['e1'] in ('B','C') and co['e2']!='A' and not check_constraints(co,rr)
        save(out/'R07_NATIVE_GATES.json',gates)
        return dict(native_gates=gates,all_fields_roundtrip=True,stable_IDs_names=True,later_explicit_edit=True,constructor_allowed_only=True,constructor_forbidden_only=True,prohibited_edges=[100,90],fixture=True,optimizer_episodes=0,search_scans=0)
    def r08():
        import global_k54.provider as pm
        import baseline_maker_v1.run as frozen
        c=counters();fake=fixture_provider(base,c);old_construct=cc.construct
        def construct(*a,**kw):c['constructor_invocations']+=1;return old_construct(*a,**kw)
        with patch.object(pm,'provider',fake),patch.object(frozen,'provider',fake),patch.object(cc,'construct',construct),patch.object(tr,'translate',side_effect=AssertionError('No structured translation')),patch.object(subprocess,'check_output',return_value='NVIDIA L4'):
            before=deepcopy(c);exact_receipt=entry.execute(args(out/'exact8'),specification=spec(8));exact_counts={k:c[k]-before[k] for k in c}
            assert exact_counts['constructor_invocations']==1 and exact_counts['K_generations']==exact_counts['translations']==0 and exact_receipt['K']==8
            membership=spec();membership['rules']['together']=[axis[:2]];before=deepcopy(c)
            mem=entry.execute(args(out/'membership'),specification=membership);mem_counts={k:c[k]-before[k] for k in c}
            assert mem_counts['constructor_invocations']==1 and mem_counts['K_generations']==1 and mem_counts['translations']==0
            bypass=[]
            for label,kwargs in [('omitted',{}),('blank',dict(intent=' \n ')),('empty',dict(specification=dict(schema_version=sm.VERSION,k_clauses=[],services=[],rules=empty_rules())))]:
                before=deepcopy(c)
                with patch.object(rt,'prepare',side_effect=AssertionError('No-intent constrained prepare')),patch.object(rt,'profile',side_effect=AssertionError('No-intent profile')),patch.object(cc,'construct',side_effect=AssertionError('No-intent constructor')):
                    entry.execute(args(out/label),**kwargs)
                baseline=read(out/label/'current_monolith/BASELINE.json');prior=read(old/'qualification/cpu_02/parity_omitted/current_monolith/BASELINE.json')
                assert baseline['canonical_assignment']==prior['canonical_assignment'] and baseline['A_sha256']==prior['A_sha256'] and baseline['L0_sha256']==prior['L0_sha256']
                bypass.append(dict(route=label,counts={k:c[k]-before[k] for k in c},scientific_membership_A_L0_equal=True))
        prior=entry.verify_receipt(old/'smoke/PRODUCTION_RECEIPT.json')
        standard=bridge.load_parent(base/'standard_partition/qualification/focused/constrained_root/EXTERNAL_ROOT.json')
        v12=bridge.load_parent(base/'intent_v12/continuation/OPTIMIZER_RESULT_STATE.json')
        return dict(exact8_counts=exact_counts,membership_only_counts=mem_counts,no_intent_routes=bypass,total_fixture_counters=c,
            V1_receipt_revision=prior['revision_id'],standard_root_revision=standard['revision_id'],V12_revision=v12['revision_id'],
            prior_no_intent_full_wire_parity_retained=dict(path=str(old/'qualification/cpu_02/NO_INTENT_PARITY.json'),sha256=sha((old/'qualification/cpu_02/NO_INTENT_PARITY.json').read_bytes())))
    def r09():
        n=48;k=6;ax=[f'e{i}' for i in range(n)];a=np.zeros((n,n),dtype=np.float64)
        for i in range(n):
            for j in range(i+1,n):a[i,j]=a[j,i]=1+((17*i+11*j)%7)/10
        s=spec(k);prof=cProfile.Profile();start=time.perf_counter();cpu=time.process_time()
        prof.enable();owners,services,trace=cc.construct(a,k,np.zeros_like(a),[None]*n,ax,s);prof.disable()
        elapsed=time.perf_counter()-start;cpusec=time.process_time()-cpu;stats=pstats.Stats(prof)
        counts=[dict(file=Path(key[0]).name,line=key[1],function=key[2],primitive_calls=value[0],total_calls=value[1],internal_seconds=value[2],cumulative_seconds=value[3]) for key,value in stats.stats.items() if key[2] in ('core_domain','statistics','matching','feasible','local')]
        assert len(services)==k and len(owners)==n and not check_constraints(owners,s['rules'])
        save(out/'R09_TRACE.json',trace)
        value=dict(N=n,K=k,instrumented_host_seconds=elapsed,instrumented_CPU_seconds=cpusec,counts=counts,merge_pair_iterations=sum(j*(j-1)//2 for j in range(k+1,n+1)),
            numerical_A_sha256=sha(a.tobytes()),winner_and_tie_trace_sha256=digest(trace),trace='R09_TRACE.json',measurement_runs=1,profiling_overhead_included=True)
        save(out/'R09_MEASUREMENT.json',value);return value
    for name,fn in [('R01',r01),('R02',r02),('R05_R06',r05_06),('R03',r03),('R04',r04),('R07',r07),('R08',r08),('R09',r09)]:check(name,fn)
    result=dict(status='PASS' if all(c['status']=='PASS' for c in checks) else 'FAIL',checks=checks,seconds=time.perf_counter()-tick,new_model_calls=0,optimizer_episodes=0)
    save(out/'QUALIFICATION.json',result);return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--attempt',default='cpu_01');p.add_argument('--only');a=p.parse_args()
    raise SystemExit(0 if run(a.root,a.attempt,a.only.split(',') if a.only else None)['status']=='PASS' else 1)
