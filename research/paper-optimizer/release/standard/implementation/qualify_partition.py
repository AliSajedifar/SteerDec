"""Focused CPU qualification only. No model generation or candidate search.

Synthetic zero-round native journals are explicitly fixtures. Checkpoint,
export, closure auditing, endpoint verification, and cold import remain real.
"""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import json,sys,time,traceback
import optimizer_partition as p
import user_intent_adapter as a
import user_intent_state as s
from global_k54.common import read,save,exact,sha
from steerdec.user_intent import empty_rules,check_constraints,digest
from qualify_user_intent import plan
from qualify_user_intent_v12 import zero_fixture,select_request


def rejects(fn,status=None):
    import jsonschema
    try:fn()
    except (ValueError,KeyError,TypeError,OSError,jsonschema.ValidationError) as exc:
        if status:assert getattr(exc,'status',None)==status,repr(exc)
        return str(getattr(exc,'message',str(exc)))[:1200]
    raise AssertionError('Expected rejection')


def run(root,attempt='focused'):
    root=Path(root).resolve();out=root/'qualification'/attempt;out.mkdir(parents=True,exist_ok=False)
    old=root.parent/'_user_intent_v1_2_20261103';v11=root.parent/'_user_intent_v1_1_20261102'
    descriptor=v11/'saved/preparation/projection/input/veriarch-input.json'
    checks=[];data={};tick=time.perf_counter()
    def check(name,fn):
        t=time.perf_counter()
        try:detail=fn();row=dict(name=name,status='PASS',detail=detail)
        except BaseException as e:row=dict(name=name,status='FAIL',error=repr(e),traceback=traceback.format_exc())
        row['seconds']=time.perf_counter()-t;checks.append(row);save(out/'CHECKS.json',checks);print(name,row['status'],row.get('error',''),flush=True)
    def no_provider(*args,**kw):raise AssertionError('Unexpected provider setup in deterministic operation')
    def no_maker(*args,**kw):raise AssertionError('External route must not authenticate or run Maker')
    def cold(parent,folder):
        m,source,bundle,receipt=a.prepare_native(parent,folder)
        b=read(parent['derived_binding']);state=b['snapshot']['input']['original']['parent']
        assert {r['entity_id']:r['service_id'] for r in state['assignments']}==parent['assignment']
        assert b['used_budgets']==dict(starts=0,scans=0,rounds=0,commits=0,movements=0) and not b['snapshot']['own_records']
        assert b['snapshot']['start']['inherited_confirmed_state_ids']==[state['state_id']]
        assert b['snapshot']['input']['original']['seen_state_ids']==[state['state_id']]
        assert b['snapshot']['start']['inherited_movements']==b['snapshot']['start']['inherited_recorded_attempts']==0
        assert receipt['zero_used'] and receipt['whole_components'] and receipt['component_count']==len(parent['assignment'])
        assert receipt['Q_fixed_state_verification']==parent['Q_exact']
        assert m['budgets']['starts']==45 and m['budgets']['rounds']==m['budgets']['commits']==m['budgets']['movements']==15 and m['budgets']['focus_components']==6
        assert m['budgets']['candidate_rows']==max(220,41*(len(parent['catalog'])-1))
        assert a.validate_authority(m,source)[0]['revision_id']==parent['revision_id']
        return dict(receipt=receipt,manifest_sha256=sha((source/'pair_data/CAMPAIGN.json').read_bytes()))

    def known():
        final=a.load_parent(old/'continuation/OPTIMIZER_RESULT_STATE.json')
        assert final['revision_id']=='599bdff9b96d506d832f36a8bdd2f402d7fb25df6f8d33f41570cc5c97143456'
        assert final['Q_exact']=='7302359/2528988' and len(final['assignment'])==25 and len(final['catalog'])==6
        payload=p.export(final['path'],out/'v12_endpoint.json');loaded=p.admit(descriptor,out/'v12_endpoint.json',out/'unused')
        for field in ('assignment','catalog','rules','Q_exact','lineage','revision_id','base_snapshot_id','maker_manifest'):assert loaded[field]==final[field]
        assert not (out/'unused').exists()
        edited=a.load_parent(old/'continuation/EDITED_START.json')
        assert final['assignment']!=edited['assignment']
        p.export(edited['path'],out/'v12_edited.json');assert p.validate(descriptor,out/'v12_edited.json')['parent']['assignment']==edited['assignment']
        prior=a.load_parent(old/'imported/OPTIMIZER_RESULT_STATE.json');assert prior['Q_exact']=='13221737/3999930'
        legacy_edit=a.load_parent(v11/'smoke_v11/EDITED_START.json');assert legacy_edit['Q_exact']=='1180874/477411'
        maker=a.load_parent(final['maker_manifest']);p.export(maker['path'],out/'maker.json')
        imported=p.admit(descriptor,out/'maker.json',out/'unused_maker')
        for field in ('assignment','catalog','rules','Q_exact','lineage','revision_id'):assert imported[field]==maker[field]
        start=p.publish_start(imported,out/'maker_start',digest('maker-exact-roundtrip'))
        receipt=cold(start,out/'maker_cold')
        assert start['assignment']==maker['assignment'] and start['Q_exact']==maker['Q_exact']=='2582702/1019337'
        data.update(final=final,maker=maker,payload=payload)
        return dict(v12=p.summary(final),v11=p.summary(prior),maker=p.summary(maker),edited_start_distinct=True,exact_roundtrips=True,maker_cold=receipt)

    def external():
        auth=p.authenticate_source(descriptor);axis=auth['type_order']
        # Declared lexical round-robin fixture, deliberately not derived from Maker.
        services=['svc-billing','svc-core','svc-data','svc-front','svc-support']
        fixture=dict(schema_version=p.VERSION,project=p.project_identity(auth),producer=dict(name='Declared external CPU fixture',version='1'),
            services=[dict(id=sid,name='External '+sid[4:],entities=[e for i,e in enumerate(axis) if i%5==j]) for j,sid in enumerate(services)])
        exact(out/'external.json',fixture)
        with patch('single_adapter.authenticate',no_maker):
            parent=p.admit(descriptor,out/'external.json',out/'external_root')
            assert parent['rules']==empty_rules() and 'maker_manifest' not in parent and not {'b','h','seal','dispatch'}&set(parent['auth'])
            assert parent['assignment']=={e:services[i%5] for i,e in enumerate(axis)}
            constrained=deepcopy(fixture);rules=empty_rules()
            rules['pins'][axis[0]]=services[0];rules['together']=[[axis[0],axis[5]]];rules['separate']=[[axis[0],axis[1]]]
            rules['allowed'][axis[2]]=[services[2],services[3]];rules['forbidden'][axis[3]]=[services[0]]
            constrained['constraints']=rules;exact(out/'constrained.json',constrained)
            ruled=p.admit(descriptor,out/'constrained.json',out/'constrained_root')
            assert ruled['rules']==rules and ruled['assignment']==parent['assignment'] and ruled['catalog']==parent['catalog']
            assert ruled['Q_exact']==parent['Q_exact'] and not check_constraints(ruled['assignment'],ruled['rules'])
            start=p.publish_start(ruled,out/'direct_start',digest('direct-no-translation'))
            receipt=cold(start,out/'direct_cold')
            template=p.catalog(descriptor);exact(out/'CATALOG.json',template)
            assert template['project']==fixture['project'] and {r['id'] for r in template['entities']}==set(axis)
            names={r['id']:r['fqn'] for r in template['entities']}
            mapping=dict(services=[dict(row,entities=[names[e] for e in row['entities']]) for row in fixture['services']]);exact(out/'fqn_mapping.json',mapping)
            converted=p.convert_fqn(descriptor,out/'fqn_mapping.json',out/'converted.json')
            assert p.normalize(converted,auth)==p.normalize(fixture,auth)
            bad=deepcopy(mapping);bad['services'][0]['entities'][0]='T0001';exact(out/'bad_fqn.json',bad)
            fqn_reject=rejects(lambda:p.convert_fqn(descriptor,out/'bad_fqn.json',out/'must_not_exist.json'))
            assert not (out/'must_not_exist.json').exists()
        data.update(external=parent,ruled=ruled,fixture=fixture,constrained=constrained,auth=auth)
        return dict(unconstrained=p.summary(parent),constrained=p.summary(ruled),exact_owners=True,no_implicit_rules=True,
                    no_maker_dependency=True,all_rule_classes=True,IDs_names_preserved=True,native_cold=receipt,exact_fqn_roundtrip=True,bad_fqn_rejected=fqn_reject)

    def invalid():
        mutations=[];base=data['fixture'];axis=data['auth']['type_order']
        def case(name,mutate):
            value=deepcopy(base);mutate(value);path=out/('invalid_'+name+'.json');exact(path,value)
            error=rejects(lambda:p.run(descriptor,path,out/('rejected_'+name),out/'NO_PROVIDER'))
            assert not (out/('rejected_'+name)).exists() and not (out/('rejected_'+name+'.input')).exists()
            mutations.append(dict(name=name,rejected=error))
        case('missing',lambda v:v['services'][0]['entities'].pop())
        case('duplicate_inside',lambda v:v['services'][0]['entities'].append(v['services'][0]['entities'][0]))
        case('duplicate_across',lambda v:v['services'][1]['entities'].append(v['services'][0]['entities'][0]))
        case('duplicate_service',lambda v:v['services'][1].update(id=v['services'][0]['id']))
        case('unknown_TYPE',lambda v:v['services'][0]['entities'].__setitem__(0,'TYPE:unknown'))
        case('empty_service',lambda v:v['services'].append(dict(id='empty',entities=[])))
        case('wrong_project',lambda v:v['project'].update(descriptor_sha256='0'*64))
        case('unsupported_rule',lambda v:v.update(constraints=dict(empty_rules(),maximum_latency=3)))
        case('contradictory_rules',lambda v:v.update(constraints=dict(empty_rules(),together=[[axis[0],axis[5]]],separate=[[axis[0],axis[5]]])))
        case('violated_pin',lambda v:v.update(constraints=dict(empty_rules(),pins={axis[0]:'svc-core'})))
        case('unknown_rule_service',lambda v:v.update(constraints=dict(empty_rules(),allowed={axis[0]:['missing']})))
        case('score_override',lambda v:v.update(Q_exact='999999'))
        case('mass_guard',lambda v:v.update(services=[dict(id='one',entities=axis)]))
        # Every TYPE in its own service is legal natively; no Maker K ceiling.
        many=dict(schema_version=p.VERSION,project=base['project'],services=[dict(id='external-'+str(i),entities=[e]) for i,e in enumerate(axis)])
        exact(out/'K_equals_N.json',many)
        with patch('single_adapter.authenticate',no_maker):
            parent=p.admit(descriptor,out/'K_equals_N.json',out/'K_equals_N_root')
            start=p.publish_start(parent,out/'K_equals_N_start',digest('K-equals-N'))
            receipt=cold(start,out/'K_equals_N_cold')
        assert len(parent['catalog'])==25 and receipt['receipt']['budgets']['candidate_rows']==984
        # Agreement and broken references must fail closed, including omitted rules.
        for name,mutate in [('payload',lambda v:v['services'][0].update(name='Changed name')),
                            ('revision',lambda v:v['native_state'].update(revision_id='0'*64)),
                            ('missing_native',lambda v:v['native_state'].update(path='missing-state.json')),
                            ('omitted_rules',lambda v:v.pop('constraints'))]:
            value=deepcopy(data['payload']);mutate(value);path=out/('bad_native_'+name+'.json');exact(path,value)
            mutations.append(dict(name='native_'+name,rejected=rejects(lambda:p.admit(descriptor,path,out/('native_fallback_'+name)))))
            assert not (out/('native_fallback_'+name)).exists()
        return dict(rejections=mutations,all_before_provider=True,derived_K=25,native_K_limit_not_Maker_prior=True,cold=receipt)

    def continuation():
        parent=data['ruled']
        with patch('single_adapter.authenticate',no_maker):
            choice=select_request(parent);command=plan(parent,dict(op='place',entities=[choice['entity']],service=choice['destination']))
            edited=a.publish_edit(parent,command,out/'external_edit')
            expected=dict(parent['assignment']);expected[choice['entity']]=choice['destination'];assert edited['assignment']==expected
            rules=deepcopy(parent['rules']);rules['pins'][choice['entity']]=choice['destination'];assert edited['rules']==rules
            result,endpoint=zero_fixture(edited,out/'external_edit')
            final=s.publish_result(edited['path'],out/'external_edit/optimizer/R2_RESULT.json',out/'external_edit/optimizer/ENDPOINT_SEAL.json',out/'external_edit/OPTIMIZER_RESULT_STATE.json')
            report=a.report(out/'external_edit',parent,edited,result,endpoint,final)
            assert final['assignment']==edited['assignment'] and final['rules']==rules and final['Q_exact']==edited['Q_exact']
            assert final['root_manifest']==parent['path'] and final['root_kind']==p.EXTERNAL and 'original_maker' not in final['record']
            assert set(report['states'])=={p.EXTERNAL,'SELECTED_PARENT',a.ORIGIN,'OPTIMIZER_ENDPOINT'} and 'original_maker' not in report
            assert report['states'][p.EXTERNAL]['constraints']==parent['rules'] and report['deltas']['current_optimizer']['Q_exact']=='0'
            p.export(final['path'],out/'external_endpoint.json');loaded=p.admit(descriptor,out/'external_endpoint.json',out/'no_fallback')
            assert loaded['revision_id']==final['revision_id'] and loaded['catalog']==parent['catalog']
            later=select_request(loaded);next_edit=a.publish_edit(loaded,plan(loaded,dict(op='place',entities=[later['entity']],service=later['destination'])),out/'subsequent_edit')
            assert all(next_edit['rules']['pins'][e]==svc for e,svc in rules['pins'].items())
            later_cold=cold(next_edit,out/'subsequent_cold')
            # Readback in a fresh scope (no cached parent or native endpoint).
        token=s._scope.set(None)
        try:
            with s.validation_scope():
                reload=a.load_parent(final['path']);assert reload['revision_id']==final['revision_id'] and reload['assignment']==expected
        finally:s._scope.reset(token)
        # Existing V1.2 duplicate/uncertain protections on an external root.
        intent=out/'fixture_intent.txt';intent.write_text('Deterministic CPU fixture request',encoding='utf-8')
        exact((out/'external_edit').with_name('external_edit.translation')/'SUBMISSION.json',dict(selected_revision=parent['revision_id'],intent_sha256=sha(intent.read_bytes()),producer_sha256=sha((a.RELEASE/'metadata/RELEASE_IDENTITIES.json').read_bytes()),request_id=edited['record']['request_id']))
        duplicate=a.run_feature(parent['path'],intent,out/'external_edit',out/'NO_PROVIDER');assert duplicate['status']=='REUSED_COMPLETE'
        exact(out/'uncertain.translation/RESERVATION.json',dict(fixture='Unknown acknowledgement'))
        uncertain=rejects(lambda:a.run_feature(parent['path'],intent,out/'uncertain',out/'NO_PROVIDER'),'UNKNOWN_NOT_REISSUED')
        blank=out/'blank.txt';blank.write_text(' \n');assert a.run_feature(parent['path'],blank,out/'blank',out/'NO_PROVIDER')['status']=='NO_INTENT'
        # Direct native-start fixture exercises the other origin through real closure.
        dest=out/'direct_closed';request_id=digest(dict(route=p.VERSION,selected_revision=parent['revision_id'],namespace=str(dest.resolve()),producer=s.producer(s._scope.get())[1]))
        direct=p.publish_start(parent,dest,request_id);dr,de=zero_fixture(direct,dest)
        df=s.publish_result(direct['path'],dest/'optimizer/R2_RESULT.json',dest/'optimizer/ENDPOINT_SEAL.json',dest/'OPTIMIZER_RESULT_STATE.json')
        direct_report=a.report(dest,parent,direct,dr,de,df)
        assert a.PARTITION_START in direct_report['states'] and a.ORIGIN not in direct_report['states']
        assert p.run_state(parent['path'],dest,out/'NO_PROVIDER')['status']=='REUSED_COMPLETE'
        # Stop exactly at the provider boundary: bind/authority are real, no provider or model runs.
        reached=[]
        def boundary(*args,**kw):reached.append(True);raise ValueError('CPU_PROVIDER_BOUNDARY_NO_INFERENCE')
        with patch('r2_pair.cli.provider',boundary):
            error=rejects(lambda:p.run(descriptor,out/'constrained.json',out/'provider_boundary',out/'NO_PROVIDER'))
        assert len(reached)==1 and 'CPU_PROVIDER_BOUNDARY_NO_INFERENCE' in error
        uncertain_direct=rejects(lambda:p.run(descriptor,out/'constrained.json',out/'provider_boundary',out/'NO_PROVIDER'),'UNKNOWN_NOT_REISSUED')
        return dict(fixture='SYNTHETIC_ZERO_ROUND_NATIVE_CLOSURE_NOT_LIVE_PERFORMANCE',model_calls=0,candidate_scans=0,
            external_endpoint=p.summary(final),subsequent_edit=p.summary(next_edit),later_cold=later_cold,
            direct_endpoint=p.summary(df),direct_provider_boundary_once=True,subsequent_unknown_not_reissued=uncertain_direct,
            retained_rules=rules,retained_catalog=final['catalog'],truthful_external_root=True,
            completed_duplicate=duplicate,uncertain_request=uncertain,fresh_scope_reload=True)

    # Global sentinels cover all conversion/admission paths; only the explicit
    # boundary fixture above substitutes a non-executing provider sentinel.
    with patch('r2_pair.cli.provider',no_provider),patch.object(a,'translate',no_provider),s.validation_scope():
        check('A_C_known_Maker_V11_V12_exact_roundtrips',known)
        check('A_external_exact_binding_and_explicit_rules',external)
        if 'fixture' in data:check('B_rejections_and_native_K_guards',invalid)
        if 'ruled' in data:check('D_external_continuation_and_direct_entry',continuation)
    result=dict(status='PASS' if len(checks)==4 and all(r['status']=='PASS' for r in checks) else 'FAIL',checks=checks,
        seconds=time.perf_counter()-tick,model_generation_calls=0,translator_calls=0,Maker_calls=0,parser_runs=0,candidate_scans=0,
        live_external_route_exercised=False,qualification='CPU only; synthetic closure is not a live performance result')
    save(out/'QUALIFICATION.json',result);return result


if __name__=='__main__':
    result=run(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else 'focused');raise SystemExit(0 if result['status']=='PASS' else 1)
