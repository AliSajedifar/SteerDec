"""Bounded actual-route and saved-state checks; no Qwen calls or candidate scans."""
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
import json,sys,time,traceback,inspect
from global_k54.common import read,save,sha
from r2_pair.common import read
from steerdec.weighted_pair_export import raw_json
from steerdec.v3_turbomq import fingerprint,canonical_json
from va import channel,request_contract as rc,budgeted_history as budget,full_tables
from steerdec import direct_handle_focus as direct,verifier_refinement as vr

def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw_json(value))

def rejects(fn):
    try:fn()
    except (ValueError,TypeError,KeyError):return True
    raise AssertionError('Expected rejection')

def run(root,library):
    root=Path(root);out=root/'qualification';out.mkdir(exist_ok=True);code=root/'release/code';checks=[];start=time.perf_counter()
    def check(name,fn):
        t=time.perf_counter()
        try:detail=fn();row=dict(name=name,status='PASS',detail=detail)
        except BaseException as exc:row=dict(name=name,status='FAIL',error=repr(exc),traceback=traceback.format_exc())
        row['seconds']=time.perf_counter()-t;checks.append(row);save(out/'CHECKS.json',checks);print('QUALIFY',name,row['status'],row.get('error',''),flush=True)
    from request_smoke import prepare_saved
    from single_adapter import adapter_scope,checked_load
    m,source,auth,binding=prepare_saved(root)
    from va.evidence import assemble
    evidence=assemble(auth['descriptor'],view=budget.VIEW)
    token=channel.bind(evidence,request_contract=m['run_spec']['request_contract'])
    from steerdec.medium_capacity import NativeVocabulary,Accounting
    vocabulary=NativeVocabulary(library,code/'tokenizer/vocabulary-only.gguf',read(code/'tokenizer/BINDING.json'))
    ref=read(code/'tokenizer/TOKENIZER_REFERENCE.json');acc=Accounting(vocabulary,ref,{r['request_file']:(code/'tokenizer'/r['request_file']).read_bytes() for r in ref['calibrations']})
    converter=code/'native/schema-converter-linux';converter.chmod(0o755);native=channel.NativeGate(direct.NativeGate(converter,vocabulary,out/'native'))
    from steerdec.negative_focus import evaluation_context,reject_forbidden,require_native
    from steerdec.vgr_assessment import available
    try:
      with adapter_scope():
        bundle,cold=checked_load(m,m['arms'][0],source);name=m['project_order'][0]
        p=vr.fresh_state(bundle)['projects'][name];info=vr.current_info(bundle,name,p,{})
        public=vr.public_current(info['contract'],info['state'],0,auth['h'].get('source_cards',bundle['snapshots'][name]['input']['original']['source_cards']))
        base=vr.render(public,info,policy='vgr-sizing-only-131072-v1');context=evaluation_context(info['contract'],info['state'],0,[info['state'].state_id])
        universe=list(vr.parse_context(public).component_ids);u,b=channel.vocabulary(universe,[])
        def default_route():
            rc.validate_spec(m['run_spec']);rc.require_bundle(bundle);assert channel.focus_language() is direct
            from steerdec.weighted_assessment_p3 import implementation_identity
            assert not (code/'steerdec/optimizer_abc.py').exists()
            return dict(revision=rc.REVISION,output_revision=direct.REVISION,experiments=m['run_spec']['optimizer_experiments'],cold=cold,dispatch_closure=implementation_identity(),public_entry_sha256=sha((root/'release/implementation/single_input.py').read_bytes()))
        check('actual_default_loader_channel_controller_binding',default_route)
        def language():
            from steerdec.v3_focus_public import parse_response
            value=dict(abstain=False,focus=list(reversed(u[:6])));prop=parse_response(canonical_json(value),vr.parse_context(public))
            assert set(prop.focus_components)=={evidence['components'][h] for h in value['focus']}
            bad=[dict(abstain=False,focus=[u[0]]*6),dict(abstain=False,focus=u[:5]),dict(abstain=False,focus=u[:5]+['UNKNOWN']),dict(abstain=False,focus={'selection':{}}),dict(abstain=True,focus=u[:6]),dict(abstain=False,focus=u[:6],reason='x')]
            for obj in bad:rejects(lambda:parse_response(canonical_json(obj),vr.parse_context(public)))
            rejects(lambda:parse_response('{bad',vr.parse_context(public)))
            assert parse_response('{"abstain":true,"focus":[]}',vr.parse_context(public)).abstain
            receipts=[]
            for n in (0,1,10):
                excluded=[u[i:i+6] for i in range(n)];r=native.native.check(direct.schema(u,excluded),u,excluded);require_native(r,direct.schema(u,excluded));receipts.append(r)
            rejects(lambda:direct.schema(u,[u[i:i+6] for i in range(11)]))
            badreceipt=dict(receipts[0],status='PASS');rejects(lambda:require_native(badreceipt,direct.schema(u)))
            legacy=channel.bind(evidence)
            try:
                from steerdec import count_tree_focus
                assert channel.focus_language() is count_tree_focus
                raw=canonical_json(dict(abstain=False,focus=count_tree_focus.encode(u[:6],u)))
                assert set(parse_response(raw,vr.parse_context(public)).focus_components)==set(universe[:6])
            finally:channel.reset(legacy)
            return dict(native_receipts=receipts,host_rejections=len(bad)+1,roundtrip_lossless=True,legacy_count_tree_readable=True,scale_matrix='Historical 30/1000 function unchanged; not rerun or relabelled as v2 qualification.')
        check('pinned_native_wire_host_admission_and_legacy',language)
        def initial():
            r=dict(id=m['engine_mode']+':'+name+':1',number=1,context=context,context_id=fingerprint(context),stages=[dict(name='draft',assessment=None)],status='OPEN',incumbent_table=None,pending=None)
            req=vr.fit_evidence(base,acc,p,r,{},info,vr.schedule(bundle).limits(name),universe=universe,native=native);req.verify('qwen2.5:14b')
            save(out/'ACTUAL_DEFAULT_INITIAL.json',dict(payload=req.payload,audit=req.projection_audit,selection=req.selection))
            return dict(input_tokens=acc.measure(req.payload)[0]['input_tokens'],source_admission=req.projection_audit['source_profile'],history=req.projection_audit['budgeted_history'])
        check('actual_default_initial_request',initial)
        arm=root/'saved/fresh/optimizer/r2/arms/current_monolith--single'
        def saved_rendering():
            from steerdec.vgr_evidence_first import fit_view,profile_payload
            results=[]
            for stage in ('draft','refinement_1','refinement_2'):
                path=arm/('pre-reservation/projection/current_monolith/1/'+stage+'.json');saved=read(path);audit=saved['logical'];view=deepcopy(audit['budgeted_history_full_authoritative_view'])
                cards=base.base.public_json;cards=json.loads(cards)['source_cards']
                oldreceipt=read(arm/('pre-reservation/native-receipt/current_monolith/1/'+stage+'.json'))
                # Saved preparation wrapper contains the original certificate records in request selection.
                memory=read(arm/('memory-plan/current_monolith/1/'+stage+'.json')) if stage!='draft' else None
                records=[] if memory is None else memory['historical']+memory['current_round']
                refs=[SimpleNamespace(record=x) for x in records]
                aids=audit['feedback_observation']['exploration_aids'];pair=(aids['brief'],aids['provenance'])
                before=fingerprint(view);row=dict(stage=stage,source_path=str(path),source_sha256=sha(path.read_bytes()),incumbent_present=view['incumbent'] is not None,routes={})
                for route in (budget.VIEW,full_tables.VIEW):
                    ev=dict(evidence,version=route);rt=channel.bind(ev,request_contract=rc.REVISION)
                    try:
                        req=fit_view(base,acc,view,cards,deepcopy(audit),combined=refs,universe=universe,native=native,aids=pair);req.verify('qwen2.5:14b')
                        assert 'native finalization can commit the protected eligible incumbent' in req.payload['prompt']
                        assert 'admitted source-backed local METHOD_CALL' in req.payload['system']
                        assert fingerprint(view)==before and not req.projection_audit['omitted_source_appendix']
                        decorated=deepcopy(view);decorated['optional_structural_exploration_aids']=deepcopy(pair[0]);changed=deepcopy(decorated);changed['optional_structural_exploration_aids']['context_id']='AUDIT_ONLY_DIFFERENT'
                        a=profile_payload(base,decorated,cards,0,req.selection);b2=profile_payload(base,changed,cards,0,req.selection)
                        assert canonical_json(a)==canonical_json(b2) and fingerprint(decorated)!=fingerprint(changed)
                        for semantic in ('owner','history','policy'):
                            vv=deepcopy(decorated)
                            if semantic=='owner':vv=deepcopy(read(arm/'pre-reservation/projection/current_monolith/2/draft.json')['logical']['budgeted_history_full_authoritative_view'])
                            elif semantic=='history':vv['working_memory']['history_qualification_marker']='CHANGED_SEMANTIC_HISTORY'
                            else:vv['instruction']+=' Policy semantic change fixture.'
                            assert canonical_json(profile_payload(base,vv,cards,0,req.selection))!=canonical_json(a)
                        save(out/(stage+'_'+route+'.json'),dict(payload=req.payload,audit=req.projection_audit,selection=req.selection))
                        row['routes'][route]=dict(input_tokens=acc.measure(req.payload)[0]['input_tokens'],source_profile=req.projection_audit['source_profile'],audit_byte_invariance=True,host_id_distinct=True,meaningful_changes_visible=True,host_view_unchanged=True,
                            omissions=channel.projection_audit(decorated,cards)['request_contract_projection'])
                    finally:channel.reset(rt)
                results.append(row)
            return results
        check('saved_initial_refinement_positive_both_renderers',saved_rendering)
        def authority():
            paths=[]
            for path in sorted((arm/'checkpoints').glob('*.json')):
                cp=read(path)
                if cp['rounds'] and cp['rounds'][-1].get('pending') and not cp['rounds'][-1].get('finalization') and cp['rounds'][-1]['number']==1:
                    paths.append((path,cp))
            path,cp=paths[0];r=cp['rounds'][-1];tables={h:read(arm/('tables/'+h+'.json')) for h in {x['table_hash'] for x in cp['assessments']}}
            info2=vr.current_info(bundle,name,cp,tables);table=tables[r['incumbent_table']];focus=table['focus'];refs=[SimpleNamespace(record=dict(focus=focus))]
            assert reject_forbidden(vr.FocusProposal(focus,False),refs) is True
            assert available(cp,tables,info2,r['context'],focus)
            stale=deepcopy(r['context']);stale['parent_state_id']='STALE';assert not available(cp,tables,info2,stale,focus)
            corrupted=deepcopy(table);corrupted['complete']=False
            rejects(lambda:available(cp,{table['candidate_table_hash']:corrupted},info2,r['context'],focus))
            assert set(r['pending']['receipt'])=={'episode_protocol','domain_hash','verification'}
            wrapped=deepcopy(r['pending']);state=vr.fresh_state(bundle);state['projects'][name]=cp;state['new_starts']=cp['new_starts'];state['fresh_scans']=cp['fresh_scans'];state['commits']=cp['commits']
            r['terminal_reason']='ABSTAINED';r['stages']=[s for s in r['stages'] if s.get('assessment')]
            vr.finalize(out/'saved_finalization',state,name,info2,tables,lambda:None)
            done=state['projects'][name];assert done['status']=='ABSTAINED' and done['commits']==1 and done['states'][-1]==wrapped['child']
            prior=fingerprint(state);vr.finalize(out/'saved_finalization',state,name,info2,tables,lambda:None);assert fingerprint(state)==prior
            save(out/'SAVED_WRAPPED_FINALIZATION.json',dict(checkpoint=str(path),checkpoint_sha256=sha(path.read_bytes()),saved_pending=wrapped,finalized=done['rounds'][-1]))
            return dict(checkpoint=str(path),exact_context_reuse=True,stale_without_authority=True,corrupt_table_rejected=True,wrapped_receipt_preserved=True,abstention_committed_protected_incumbent=True,finalization_idempotent=True,new_scans=0)
        check('saved_exact_context_authority_wrapped_receipt_finalization',authority)
        def charged():
            old=vr.evaluate
            def deny(*a,**k):raise AssertionError('NO_ASSESSMENT_FOR_INVALID_OR_ABSTENTION')
            vr.evaluate=deny
            results=[]
            try:
              for label,obj,want in [('duplicate',dict(abstain=False,focus=[u[0]]*6),'MALFORMED'),('abstention',dict(abstain=True,focus=[]),'ABSTAINED')]:
                class Client:
                    calls=0
                    model='qwen2.5:14b'
                    settings=SimpleNamespace(max_retries=0)
                    transport_timeout=900
                    def complete(self,request,logical_id,record,**kw):
                        self.calls+=1;request.verify('qwen2.5:14b');record('transport_start',payload=request.payload)
                        return SimpleNamespace(usable=True,status='ok',content=canonical_json(obj),details=dict(proposal_origin='SYNTHETIC_NO_MODEL_QUALIFICATION',usage={}))
                client=Client();state=vr.run(bundle,out/('synthetic_'+label),client,acc,native=native)
                project=state['projects'][name];assert client.calls==state['new_starts']==project['new_starts']==1 and state['fresh_scans']==0 and project['status']==want
                recovered=vr.run(bundle,out/('synthetic_'+label),client,acc,native=native);assert client.calls==1 and recovered['new_starts']==1
                results.append(dict(case=label,physical_starts=1,scans=0,status=want,no_redispatch_on_recovery=True,synthetic_no_model=True))
            finally:vr.evaluate=old
            return results
        check('actual_controller_charging_invalid_abstention_and_recovery',charged)
    finally:channel.reset(token);vocabulary.close()
    result=dict(status='PASS' if checks and all(x['status']=='PASS' for x in checks) else 'FAIL',checks=checks,native_accounting=acc.identity,model_calls=0,new_candidate_scans=0,seconds=time.perf_counter()-start)
    save(out/'QUALIFICATION.json',result);return result

if __name__=='__main__':
    result=run(Path(sys.argv[1]),Path(sys.argv[2]));sys.exit(0 if result['status']=='PASS' else 1)
