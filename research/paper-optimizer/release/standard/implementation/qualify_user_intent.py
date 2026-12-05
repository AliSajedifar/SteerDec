"""Six compact host groups. Run in Colab before any model load; no live inference."""
from pathlib import Path
from copy import deepcopy
from fractions import Fraction
from collections import Counter
import argparse, json, time, traceback
import user_intent_adapter as a
from steerdec.user_intent import *
from global_k54.common import read, sha
from steerdec.weighted_pair_export import raw_json
from steerdec.v3_turbomq import fingerprint


def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    part=path.with_name(path.name+'.part');part.write_bytes(raw_json(value));part.replace(path)


def rejects(fn, status=None):
    try: fn()
    except (ValueError, KeyError, TypeError) as exc:
        if status: assert getattr(exc, 'status', None) == status, repr(exc)
        return str(exc)
    raise AssertionError('Expected rejection')


def plan(parent, *commands):
    return dict(schema_version=VERSION,base_snapshot_id=parent['base_snapshot_id'],commands=list(commands))


def edited(parent, *commands):
    return apply(plan(parent,*commands),parent['assignment'],parent['rules'],parent['catalog'],parent['entities'],
                 base_snapshot_id=parent['base_snapshot_id'],lineage=parent['lineage'])


def run(root, only=None, attempt='initial'):
    root=Path(root);out=root/'qualification'/attempt;out.mkdir(parents=True,exist_ok=False)
    checks=[];began=time.perf_counter()
    maker=root/'saved/MAKER_PARENT.json'
    a.make_maker_manifest(root/'saved/preparation/projection/input/veriarch-input.json',root/'saved/baselines/current_monolith',maker)
    parent=a.load_parent(maker);entities=parent['entities'];ids_=[e['id'] for e in entities];owners=parent['assignment']
    # Source ownership alone fixes this instruction, before any live response or optimizer table.
    assert len(ids_)==25 and len(parent['catalog'])==5
    e0,e1,e2,e3,e4=ids_[:5]
    assert owners[e0]!=owners[e1] and owners[e2]!=owners[e4]
    mixed=(dict(op='add_service',ref='new:audit',name='Audit'),
           dict(op='place',entities=['T0001','T0002'],service='new:audit'),
           dict(op='separate',entities=['T0003','T0005']))
    instruction='Add a service named Audit, place T0001 and T0002 in Audit and keep them there. Keep T0003 and T0005 separate.'
    frozen=root/'saved/SMOKE_INTENT.txt'
    if frozen.exists():assert frozen.read_text()==instruction
    else:frozen.write_text(instruction,encoding='utf-8')
    a.exact(root/'saved/SMOKE_SELECTION.json',dict(parent=a.reference(maker,root/'saved/SMOKE_SELECTION.json'),
        source_owners={e:owners[e] for e in (e0,e1,e2,e4)},instruction_sha256=sha(frozen.read_bytes()),
        selection_basis='Canonical TYPE handles and source ownership/capacity only; no historical candidate outcome',
        maximum_translation_calls=1,maximum_native_arms=1,quality_retry=False))
    def check(name, fn):
        if only and name not in only:return
        t=time.perf_counter()
        try:detail=fn();row=dict(name=name,status='PASS',detail=detail)
        except BaseException as exc:row=dict(name=name,status='FAIL',error=repr(exc),traceback=traceback.format_exc())
        row['seconds']=time.perf_counter()-t;checks.append(row);save(out/'CHECKS.json',checks)
        print('QUALIFY',name,row['status'],row.get('error',''),flush=True)

    def default():
        blank=out/'blank.txt';blank.write_text(' \n\t')
        result=a.run_feature(maker,blank,out/'must-not-exist',out/'no-provider')
        assert result['status']=='NO_INTENT' and result['translation_calls']==0 and not (out/'must-not-exist').exists()
        preservation=read(root/'SOURCE_PRESERVATION.json')
        for n,h in preservation['unchanged_successor_files'].items():assert sha((root/'release'/n).read_bytes())==h,n
        from va.request_contract import EXPERIMENTS,REVISION
        assert REVISION=='steerdec-default-request-direct-v1'
        import jsonschema
        from types import SimpleNamespace
        schema=a.command_schema(parent['base_snapshot_id']);jsonschema.Draft202012Validator.check_schema(schema)
        valid=dict(status='OK',plan=plan(parent,*mixed));jsonschema.validate(valid,schema)
        bad=deepcopy(valid);bad['plan']['commands'][0]['ref']='Audit'
        stale=deepcopy(valid);stale['plan']['base_snapshot_id']='STALE'
        duplicate=deepcopy(valid);duplicate['plan']['commands'].append(deepcopy(duplicate['plan']['commands'][0]))
        for value in (bad,stale,duplicate):
            assert not jsonschema.Draft202012Validator(schema).is_valid(value)
        class AccountingStub:
            def measure(self,payload):return (dict(input_tokens=1,origin='SYNTHETIC_HOST_STUB_NOT_CAPACITY_EVIDENCE'),[])
        class ClientStub:
            calls=0
            def complete(self,request,logical,record,**kw):
                self.calls+=1;request.verify('qwen2.5:14b');record('synthetic_no_inference',logical_id=logical)
                return SimpleNamespace(status='complete',usable=True,content=canonical(valid),details=dict(usage={},synthetic=True))
        client=ClientStub();acc=AccountingStub();translated=a.translate(instruction,parent,out/'translation-stub',client,acc)
        assert translated==valid['plan']
        assert a.translate(instruction,parent,out/'translation-stub',client,acc)==translated and client.calls==1
        pending=out/'translation-pending';pending.mkdir();a.exact(pending/'RESERVATION.json',dict(status='UNKNOWN_SYNTHETIC_FIXTURE'))
        rejects(lambda:a.translate(instruction,parent,pending,client,acc),'UNKNOWN_NOT_REISSUED');assert client.calls==1
        native_result=None
        libraries=sorted({p.resolve() for p in (root/'runtime_cache').rglob('libllama.so')})
        if libraries:
            from steerdec.medium_capacity import NativeVocabulary
            from steerdec.negative_native import compile_schema,NativeGrammar
            code=root/'release/code';converter=code/'native/schema-converter-linux';converter.chmod(0o755)
            vocab=NativeVocabulary(libraries[0],code/'tokenizer/vocabulary-only.gguf',read(code/'tokenizer/BINDING.json'))
            grammar,seconds,identity=compile_schema(converter,schema);native=NativeGrammar(vocab,grammar)
            try:
                receipts=[]
                for label,value,want in [('valid_mixed',valid,True),('invalid_new_ref',bad,False),('stale_parent',stale,False)]:
                    # Pinned converter emits required properties before optional ones.
                    # Preserve that native wire order while checking the same decoded object.
                    commands=[]
                    for command in value['plan']['commands']:
                        required=FIELDS[command['op']][0] | {'op'}
                        commands.append({k:command[k] for k in sorted(required)+sorted(set(command)-required)})
                    wire=json.dumps(dict(plan=dict(base_snapshot_id=value['plan']['base_snapshot_id'],commands=commands,schema_version=VERSION),
                                         status=value['status']),ensure_ascii=False,separators=(',',':'))
                    assert decode(wire)==value
                    for pieces in (False,True):
                        accepted,trace=native.accepts(wire,byte_pieces=pieces)
                        assert accepted==want,(label,pieces,trace)
                        receipts.append(dict(case=label,character_pieces=pieces,accepted=accepted,trace=trace))
                native_result=dict(receipts=receipts,converter_seconds=seconds,identity=identity,vocabulary=vocab.identity,
                                   inference_calls=0,tensors_loaded=False,uniqueness='Host-enforced; no native uniqueness claim')
                (out/'TRANSLATION_SCHEMA.gbnf').write_bytes(grammar)
            finally:native.close();vocab.close()
        return dict(blank=result,unchanged_files=len(preservation['unchanged_successor_files']),experiments=EXPERIMENTS,models_loaded=0,
                    translator_schema_valid=True,synthetic_translation_calls=client.calls,saved_response_reused=True,unknown_not_redispatched=True,native_schema=native_result)
    check('1_default_no_intent',default)

    def edits():
        before=canonical(parent['assignment']);x=edited(parent,*mixed);y=edited(parent,*mixed)
        assert x==y and len(x['catalog'])==6 and set(x['assignment'])==set(owners)
        assert len(x['rules']['pins'])==2 and not check_constraints(x['assignment'],x['rules'])
        bare=edited(parent,dict(op='add_service',ref='new:auto'))
        assert not bare['rules']['pins'] and bare['initialization'] and bare==edited(parent,dict(op='add_service',ref='new:auto'))
        remove=edited(parent,dict(op='remove_service',service=owners[e0]))
        reduction=edited(parent,dict(op='reduce_count',count=1))
        group=edited(parent,dict(op='together',entities=[e1,e2]),dict(op='forbid',entities=[e0],services=[owners[e1]]),
                     dict(op='allow_only',entities=[e4],services=[owners[e4]]))
        for value in (x,bare,remove,reduction,group):
            counts=Counter(value['assignment'].values())
            assert set(counts)=={s['id'] for s in value['catalog']} and all(1<=n<=12 for n in counts.values())
            assert set(value['assignment'])==set(owners) and not check_constraints(value['assignment'],value['rules'])
        assert canonical(parent['assignment'])==before
        return dict(mixed_K=6,removed_K=4,reduced_K=4,auto_seed=bare['initialization'],auto_pins=bare['rules']['pins'],conserved_TYPEs=25)
    check('2_atomic_deterministic_edits',edits)

    def persist():
        prior=canonical([parent[k] for k in ('assignment','rules','catalog','lineage')])
        p=plan(parent,dict(op='place',entities=[e0],service=owners[e0]),dict(op='separate',entities=[e2,e4]))
        first=a.publish_edit(parent,p,out/'rule-only')
        assert first['assignment']==owners and first['rules']['pins']=={e0:owners[e0]}
        restored=a.load_parent(first['path']);assert restored['rules']==first['rules']
        errors={}
        errors['same_batch']=rejects(lambda:edited(parent,dict(op='place',entities=[e0],service=owners[e0]),dict(op='place',entities=[e0],service=owners[e1])),'CONFLICT')
        errors['together_separate']=rejects(lambda:edited(parent,dict(op='together',entities=[e0,e1]),dict(op='separate',entities=[e0,e1])),'CONFLICT')
        errors['pin_retirement']=rejects(lambda:edited(first,dict(op='remove_service',service=owners[e0])),'CONFLICT')
        stale=dict(p,base_snapshot_id='changed')
        errors['stale']=rejects(lambda:a.publish_edit(parent,stale,out/'stale'),'STALE_BASE')
        assert not (out/'stale').exists() and not (out/'stale.staging').exists()
        a.exact(first['path'].parent/'EPISODE.json',dict(status='ACTIVE'))
        errors['active']=rejects(lambda:a.load_parent(first['path']),'ACTIVE_EPISODE_NOT_EDITABLE')
        endpoint=out/'endpoint-only.json';save(endpoint,dict(state={},Q={}))
        errors['endpoint']=rejects(lambda:a.load_parent(endpoint),'ENDPOINT_EDIT_UNSUPPORTED_IN_V1')
        assert canonical([parent[k] for k in ('assignment','rules','catalog','lineage')])==prior
        return dict(errors=errors,persistent_rule=restored['rules'],parent_unchanged=True)
    check('3_persistence_conflicts',persist)

    def bound(name, commands):
        item=a.publish_edit(parent,plan(parent,*commands),out/name)
        from steerdec.vgr_import import restore
        obj=read(item['derived_binding']);info=restore(obj['snapshot'],{})
        return item,obj,info

    def tables():
        from steerdec import weighted_assessment_p3 as p3,weighted_assessment_p1 as p1,weighted_pilot as ref
        from steerdec.v3_focus_public import FocusProposal
        from steerdec.v3_shadow import FocusRequest
        from steerdec.v3_focus import focused_operations
        from steerdec.pilot_v2_protocol import operation_record
        from steerdec.v3_engine import select_best
        from steerdec.pilot_contracts import PilotConfig
        first,obj,info=bound('table-rules',[dict(op='place',entities=[e0],service=owners[e0]),dict(op='together',entities=[e1,e2]),dict(op='separate',entities=[e2,e4])])
        c,s=info['contract'],info['state'];assert all(len(x.entity_ids)==1 for x in c.graph.config.components)
        # Three source-colocated TYPEs ensure GroupMove3, plus other services for Exchange.
        focus_ids=[e1,e2,e3,e0,e4,ids_[5]]
        component={e:part.component_id for part in c.graph.config.components for e in part.entity_ids}
        proposal=FocusProposal(tuple(sorted(component[e] for e in focus_ids)),False)
        fast=p3.scan_focus(c,s,proposal,seen_state_ids=[s.state_id],edits_used=0)
        slow=p1.scan_focus(c,s,proposal,seen_state_ids=[s.state_id],edits_used=0)
        reference=ref.scan_focus(c,s,proposal,seen_state_ids=[s.state_id],edits_used=0)
        assert fast['complete'] and slow['complete'] and reference['complete']
        keys=('operation_id','child_state_id','q','gain','hard_valid','guard','progress','within_budget','no_cycle','admissible')
        assert len(fast['candidates'])==len(slow['candidates'])==len(reference['candidates'])
        for x,y,z in zip(fast['candidates'],slow['candidates'],reference['candidates']):
            assert all(x[k]==y[k]==z[k] for k in keys),(x['operation'],x,y,z)
        assert fast['selected']==slow['selected']==reference['selected']
        kinds=Counter(r['kind'] for r in fast['candidates']);assert len(kinds)==4,kinds
        # One legal simultaneous Exchange is also separate before/after. Sequential intermediate checks would reject it.
        sep,sepobj,si=bound('exchange-rules',[dict(op='separate',entities=[e0,e4])])
        sc,ss=si['contract'],si['state'];prepared=p3.PreparedAssessment.prepare(sc,ss)
        operations=list(focused_operations(FocusRequest.from_context(sc.graph,ss,focus_count=6),proposal))
        exchange=next(op for kind,op in operations if type(op).__name__=='ExchangeOperation' and set(operation_record(op,ss,sc.graph.config)['affected_entity_ids'])=={e0,e4})
        child,diagnostics,*_=prepared.materialize_generated(prepared.record(exchange));assert not diagnostics and sc.hard_valid(child)
        illegal=next(r for r in fast['candidates'] if not r['hard_valid'] and 'user_pin' in r['diagnostics'])
        legal=next(r for r in fast['candidates'] if r['hard_valid'] and r['guard'])
        # Selector receives an illegal higher-Q row plus a legal runner-up; fake scores test ranking only, never a scientific claim.
        high=dict(illegal,q=Fraction(100),admissible=False);runner=dict(legal,q=Fraction(1),admissible=True)
        assert select_best([high,runner])==runner
        forged=deepcopy(fast);bad=next(r for r in forged['candidates'] if r['operation_id']==illegal['operation_id'])
        bad.update(q=Fraction(100),gain=Fraction(99),hard_valid=True,guard=True,progress=True,within_budget=True,no_cycle=True,admissible=True)
        forged['selected']=bad;forged['candidate_table_hash']=fingerprint({k:v for k,v in forged.items() if k!='candidate_table_hash'})
        forged_error=rejects(lambda:ref.confirm(c,s,forged,edits_used=0,revision=1))
        assert 'selected_child_constraints' in forged_error
        confirmed=None
        if fast['selected']:confirmed=ref.confirm(c,s,fast,edits_used=0,revision=1)[1]
        from r2_pair.common import exact
        exact(out/'P3_TABLE.json',fast);exact(out/'P1_TABLE.json',slow);exact(out/'REFERENCE_TABLE.json',reference)
        return dict(domain_counts=dict(kinds),rows=len(fast['candidates']),invalid=sum(not r['hard_valid'] for r in fast['candidates']),
            independent_confirmation=confirmed,forged_error=forged_error,simultaneous_exchange_valid=True,illegal_winner_filtered=True)
    check('4_P3_reference_enforcement',tables)

    def binding():
        from steerdec.negative_focus import evaluation_context,validate_complete_table
        from steerdec import verifier_refinement as vr
        from steerdec.weighted_assessment_p3 import scan_focus
        from steerdec.v3_focus_public import FocusProposal
        first,obj,info=bound('binding-edited',mixed)
        rule,obj2,info2=bound('binding-rule-only',[dict(op='place',entities=[e0],service=owners[e0])])
        plain,obj3,info3=bound('binding-no-owner-change',[dict(op='separate',entities=[e2,e4])])
        assert info2['state'].state_id==info3['state'].state_id
        ctx2=evaluation_context(info2['contract'],info2['state'],0,[info2['state'].state_id])
        ctx3=evaluation_context(info3['contract'],info3['state'],0,[info3['state'].state_id])
        assert fingerprint(ctx2)!=fingerprint(ctx3) and info2['contract'].contract_hash!=info3['contract'].contract_hash
        focus=FocusProposal(tuple(c.component_id for c in info2['contract'].graph.config.components[:6]),False)
        table=scan_focus(info2['contract'],info2['state'],focus,seen_state_ids=[info2['state'].state_id],edits_used=0)
        stale=rejects(lambda:validate_complete_table(table,info3['contract'],info3['state'],0,[info3['state'].state_id]))
        m,source,bundle,cold=a.prepare_native(first,out/'binding-native')
        with a.adapter_scope():
            state=vr.fresh_state(bundle);project=state['projects'][m['project_order'][0]]
        assert state['new_starts']==state['fresh_scans']==state['commits']==0
        assert not project['rounds'] and not project['assessments']
        assert m['maximum_new_project_starts']==45 and m['budgets']['candidate_rows']==max(220,41*5)
        tampered=deepcopy(m);tampered['budgets']['candidate_rows']=0
        rejects(lambda:a.validate_authority(tampered,source),'BINDING_ERROR')
        assert obj['snapshot']['own_records']==[] and obj['snapshot']['start']['remaining_movement_allowance']==15
        assert len(info['contract'].graph.config.service_ids)==6 and info['contract'].edit_budget==15
        return dict(cold=cold,budgets=m['budgets'],effective_profile=m['effective_profile'],same_owners_new_context=True,stale_table_error=stale,
                    used=dict(starts=0,scans=0,commits=0,assessments=0,rounds=0),source_arrays_preserved=True)
    check('5_context_limits_binding',binding)

    def display_report():
        from steerdec.weighted_episode_public import public_current,recover_tables
        from va import channel
        from va.evidence import assemble
        from va.budgeted_history import VIEW
        first,obj,info=bound('second-parent',mixed)
        p2=plan(first,dict(op='place',entities=[e0],service=owners[e0],replace_prior_pin=True))
        second=a.publish_edit(first,p2,out/'second-edit');b2=read(second['derived_binding'])
        assert second['lineage']==parent['lineage'] and second['assignment'][e1]==first['assignment'][e1]
        assert second['record']['selected_base_snapshot_id']==first['base_snapshot_id']
        assert second['rules']['separate']==first['rules']['separate'] and second['rules']['pins'][e0]==owners[e0]
        public=public_current(info['contract'],info['state'],0,obj['snapshot']['input']['original']['source_cards'])
        recovered=recover_tables(public);assert recovered['constraints']==info['contract'].graph.config.to_dict()['constraints']
        evidence=assemble(parent['auth']['descriptor'],view=VIEW);evidence['user_service_catalog']=first['catalog']
        token=channel.bind(evidence,request_contract='steerdec-default-request-direct-v1')
        try:
            rendered=channel.display(recovered['constraints'])
            assert first['assignment'][e0] in canonical(rendered) and 'T0001' in canonical(rendered)
        finally:channel.reset(token)
        maker_q=read(first['original_bind'])['snapshot']['start']['parent_Q']
        maker=a.state_report(owners,parent['catalog'],parent['rules'],parent['auth'],maker_q)
        prior=a.state_report(first['assignment'],first['catalog'],first['rules'],parent['auth'],obj['snapshot']['start']['parent_Q'])
        after=a.state_report(second['assignment'],second['catalog'],second['rules'],parent['auth'],b2['snapshot']['start']['parent_Q'])
        immediate=a.difference(prior,after);cumulative=a.difference(maker,after)
        assert immediate['moved_TYPEs']==[e0] and e1 in cumulative['moved_TYPEs'] and maker['K']==5 and prior['K']==after['K']==6
        assert a.difference(after,after)['Q_exact']=='0'
        save(out/'STATE_ATTRIBUTION.json',dict(MAKER=maker,SELECTED_PARENT=prior,EDITED_START=after,immediate=immediate,cumulative=cumulative))
        return dict(typed_roundtrip=True,selected_parent=first['base_snapshot_id'],second_edit=second['base_snapshot_id'],immediate=immediate,
                    cumulative=cumulative,each_catalog_K=[maker['K'],prior['K'],after['K']],model_calls=0)
    check('6_display_second_edit_attribution',display_report)
    result=dict(status='PASS' if checks and all(c['status']=='PASS' for c in checks) else 'FAIL',checks=checks,
                seconds=time.perf_counter()-began,model_calls=0,models_loaded=0,attempt=attempt,scope='six bounded host groups; offline scans are qualification only')
    save(out/'QUALIFICATION.json',result);return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--only',nargs='*');p.add_argument('--attempt',default='initial')
    args=p.parse_args();r=run(args.root,args.only,args.attempt);raise SystemExit(0 if r['status']=='PASS' else 1)
