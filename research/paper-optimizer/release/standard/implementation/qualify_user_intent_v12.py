"""Focused continuation checks. Colab CPU only; no model, scans or campaigns."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
import json,sys,time,traceback
import user_intent_adapter as a
import user_intent_state as s
from steerdec.user_intent import apply,snapshot_id,empty_rules,digest,check_constraints
from global_k54.common import read,save,exact,sha
from qualify_user_intent import plan,rejects


def select_request(parent):
    """Handle/service lexical order and current legality only. No Q/metric input."""
    from steerdec.user_intent import groups
    counts=Counter(parent['assignment'].values());cap=len(parent['entities'])//2
    units={e:len(g) for g in groups(parent['assignment'],parent['rules']['together']) for e in g}
    for entity in parent['entities']:
        e=entity['id'];old=parent['assignment'][e]
        if e in parent['rules']['pins'] or units[e]!=1 or counts[old]<2:continue
        for service in sorted(parent['catalog'],key=lambda r:r['id']):
            dest=service['id']
            if dest==old or counts[dest]>=cap:continue
            trial=dict(parent['assignment']);trial[e]=dest
            if check_constraints(trial,parent['rules']):continue
            return dict(instruction='Place '+entity['handle']+' in '+dest+' and keep it there.',entity=e,handle=entity['handle'],destination=dest,
                        previous_service=old,selection_basis='Lexical TYPE handle then existing service ID; unpinned singleton, occupied donor, capacity and current rules only. No Q/metric selection.')
    raise ValueError('No independently movable unpinned TYPE; declare alternate feasibility choice before inference')


def zero_fixture(edited,out,complete=True):
    """One synthetic terminal native journal, not a model/optimizer trajectory.

    Native checkpoint, export, closure audit and result readers stay real.
    There are zero rounds, provider calls, assessments and commits.
    """
    from steerdec import verifier_refinement as engine
    from steerdec.v3_journal import JournalWriter
    from r2_pair.report import export
    from r2_pair.native_export import read_endpoint
    m,source,bundle,receipt=a.prepare_native(edited,out/'optimizer');r=out/'optimizer/r2';r.mkdir()
    exact(r/'PAIR.json',m);row=m['arms'][0];folder=r/'arms'/row['arm_id'];folder.mkdir(parents=True)
    state=engine.fresh_state(bundle);state['status']='COMPLETE' if complete else 'READY'
    state['projects'][row['project']]['status']='ABSTAINED' if complete else 'READY'
    with JournalWriter(folder/'campaign.jsonl') as writer:engine.checkpoint(folder,state,writer)
    exact(out/'EPISODE.json',dict(fixture='SYNTHETIC_HOST_ONLY_ZERO_ROUND_JOURNAL',model_calls=0,scans=0))
    with a.adapter_scope():
        result=export(m,r,{row['arm_id']:bundle},{row['arm_id']:receipt},None,[],source=source,export_mode='compact-v1')
    exact(out/'optimizer/R2_RESULT.json',result)
    endpoint,verified=read_endpoint(result,evidence_root=r)
    exact(out/'optimizer/ENDPOINT_SEAL.json',dict(endpoint=endpoint,verification=verified,result_sha256=a.file_digest(result),official_evaluation=False))
    return result,endpoint


def run(root,attempt='focused'):
    root=Path(root).resolve();out=root/'qualification'/attempt;out.mkdir(parents=True,exist_ok=False)
    legacy=root.parent/'_user_intent_v1_1_20261102';checks=[];tick=time.perf_counter();context={}
    def check(name,fn):
        t=time.perf_counter()
        try:detail=fn();row=dict(name=name,status='PASS',detail=detail)
        except BaseException as e:row=dict(name=name,status='FAIL',error=repr(e),traceback=traceback.format_exc())
        row['seconds']=time.perf_counter()-t;checks.append(row);save(out/'CHECKS.json',checks);print(name,row['status'],row.get('error',''),flush=True)

    def original():
        selected=s.publish_result(legacy/'smoke_v11/EDITED_START.json',legacy/'smoke_v11/optimizer/R2_RESULT.json',legacy/'smoke_v11/optimizer/ENDPOINT_SEAL.json',root/'imported/OPTIMIZER_RESULT_STATE.json')
        old=a.load_parent(legacy/'smoke_v11/EDITED_START.json')
        seal=read(legacy/'smoke_v11/optimizer/ENDPOINT_SEAL.json')['endpoint']
        assert selected['assignment']=={r['entity_id']:r['service_id'] for r in seal['state']['assignments']}
        changed=sorted(e for e in selected['assignment'] if selected['assignment'][e]!=old['assignment'][e])
        assert len(changed)==5 and len(selected['catalog'])==len(set(selected['assignment'].values()))==6 and len(selected['assignment'])==25
        assert selected['Q_exact']=='13221737/3999930' and old['Q_exact']=='1180874/477411'
        assert len(selected['rules']['pins'])==2 and len(selected['rules']['separate'])==1 and selected['rules']==old['rules']
        assert selected['kind']==s.RESULT_ORIGIN and old['kind']==a.ORIGIN
        context.update(selected=selected,old=old)
        return dict(endpoint_snapshot=selected['base_snapshot_id'],revision=selected['revision_id'],Q_exact=selected['Q_exact'],retained_changed_TYPEs=changed,
                    original_EditStart_still_distinct=True,legacy_IDs_and_binding_preserved=True)

    def next_edit():
        parent=context['selected'];choice=select_request(parent);context['choice']=choice
        exact(root/'CONTINUATION_SELECTION.json',dict(choice,selected_revision=parent['revision_id'],selected_snapshot=parent['base_snapshot_id']))
        (root/'CONTINUATION_INTENT.txt').write_text(choice['instruction'],encoding='utf-8')
        p=plan(parent,dict(op='place',entities=[choice['handle']],service=choice['destination']))
        edited=a.publish_edit(parent,p,out/'new_edit');context['edited']=edited
        owners=dict(parent['assignment']);owners[choice['entity']]=choice['destination']
        rules=deepcopy(parent['rules']);rules['pins'][choice['entity']]=choice['destination']
        assert edited['assignment']==owners and edited['rules']==rules and edited['catalog']==parent['catalog']
        m,src,bundle,receipt=a.prepare_native(edited,out/'fresh_admission')
        bound=read(edited['derived_binding']);prior=read(parent['derived_binding'])
        assert bound['used_budgets']==dict(starts=0,scans=0,rounds=0,commits=0,movements=0) and not bound['snapshot']['own_records']
        assert bound['snapshot']['start']['inherited_movements']==bound['snapshot']['start']['inherited_recorded_attempts']==0
        st=bound['snapshot']['input']['original']['parent']['state_id']
        assert bound['snapshot']['start']['inherited_confirmed_state_ids']==[st] and bound['snapshot']['input']['original']['seen_state_ids']==[st]
        assert bound['derivation']['edited_snapshot_id']==edited['revision_id'] and bound['snapshot']['start']['original_arm_binding']!=prior['snapshot']['start']['original_arm_binding']
        assert m['budgets']['starts']==45 and m['budgets']['rounds']==m['budgets']['commits']==m['budgets']['movements']==15 and m['budgets']['focus_components']==6
        assert m['budgets']['candidate_rows']==max(220,41*(len(edited['catalog'])-1)) and m['campaign'].endswith(edited['revision_id'])
        assert receipt['zero_used'] and receipt['whole_components']
        return dict(request=choice,old_rules_retained=True,unrequested_owners_retained=True,fresh_campaign=m['campaign'],limits=m['budgets'],zero_used=True)

    def closed():
        parent=context['selected'];p=plan(parent,dict(op='place',entities=['T0001'],service=parent['rules']['pins'][parent['entities'][0]['id']]))
        edited=a.publish_edit(parent,p,out/'synthetic_zero_commit');result,endpoint=zero_fixture(edited,out/'synthetic_zero_commit')
        final=s.publish_result(edited['path'],out/'synthetic_zero_commit/optimizer/R2_RESULT.json',out/'synthetic_zero_commit/optimizer/ENDPOINT_SEAL.json',out/'synthetic_zero_commit/OPTIMIZER_RESULT_STATE.json')
        assert final['assignment']==edited['assignment'] and final['Q_exact']==edited['Q_exact'] and result['arms'][0]['commits']==0
        bad=a.publish_edit(parent,p,out/'synthetic_active');zero_fixture(bad,out/'synthetic_active',False)
        active=rejects(lambda:s.publish_result(bad['path'],out/'synthetic_active/optimizer/R2_RESULT.json',out/'synthetic_active/optimizer/ENDPOINT_SEAL.json',out/'synthetic_active/OPTIMIZER_RESULT_STATE.json'))
        assert not (out/'synthetic_active/OPTIMIZER_RESULT_STATE.json').exists()
        wrong=read(final['path']);wrong['state']['Q_exact']='0';wrong['revision_id']=s.revision_hash(wrong);wrong['record_hash']=digest({k:v for k,v in wrong.items() if k!='record_hash'})
        forged=out/'synthetic_zero_commit/MISMATCH.json';exact(forged,wrong)
        mismatch=rejects(lambda:a.load_parent(forged))
        context.update(zero=(edited,result,endpoint,final))
        return dict(zero_commit_selectable=True,fixture='Synthetic zero-round native journal; real native checkpoint/export/audit/readback, no model or candidate scan',
                    active_rejected=active,mismatched_endpoint_rejected=mismatch)

    def lineage():
        current=context['selected'];ids=[];content=current['base_snapshot_id']
        with s.validation_scope() as memo:
            for i in range(40):
                current=a.publish_edit(current,plan(current,dict(op='place',entities=['T0001'],service=current['rules']['pins'][current['entities'][0]['id']])),out/('chain_%02d'%i))
                assert current['base_snapshot_id']==content;ids.append(current['revision_id'])
        assert len(set(ids))==40
        with s.validation_scope() as memo:
            loaded=a.load_parent(current['path']);before=dict(memo.counts);again=a.load_parent(current['path']);after=dict(memo.counts)
            assert loaded['revision_id']==again['revision_id']==ids[-1] and before==after
        bad=deepcopy(current['record']);marker=out/'cycle.json';bad['selected_parent']=dict(path=marker.name,sha256='0'*64)
        bad['record_hash']=digest({k:v for k,v in bad.items() if k!='record_hash'});exact(marker,bad)
        cycle=rejects(lambda:a.load_parent(marker));assert 'Cyclic resolved' in cycle
        bad['selected_parent']['path']='chain_39/EDITED_START.json';bad['record_hash']=digest({k:v for k,v in bad.items() if k!='record_hash'});exact(out/'tampered.json',bad)
        tamper=rejects(lambda:a.load_parent(out/'tampered.json'))
        return dict(valid_new_records=40,unique_revisions=40,repeated_content=True,memoization=before,second_load_extra_reads=after['file_reads']-before['file_reads'],cycle_rejected=cycle,tamper_rejected=tamper)

    def allocation():
        # Equal-sized host-only initializer fixture, no source/optimizer claim.
        entities=[dict(id='e'+str(i),fqn='e'+str(i),handle='T'+str(i)) for i in range(6)]
        catalog=[dict(id='S01',name='S01'),dict(id='S02',name='S02')];owners={e['id']:'S01' if i<3 else 'S02' for i,e in enumerate(entities)}
        lineage={'fixture':'SYNTHETIC_HOST_ONLY'};rules=empty_rules();base=snapshot_id(owners,catalog,rules,lineage)
        add=dict(schema_version=a.VERSION,base_snapshot_id=base,commands=[dict(op='add_service',ref='new:repeated',name='Repeated')])
        def go(p,own,cat,scope):return apply(p,own,rules,cat,entities,base_snapshot_id=p['base_snapshot_id'],lineage=lineage,creation_scope=scope)
        first=go(add,owners,catalog,digest('request1'));same=go(add,owners,catalog,digest('request1'));assert first==same
        retired=first['temporary_refs']['new:repeated'];mid=snapshot_id(first['assignment'],first['catalog'],rules,lineage)
        remove=dict(schema_version=a.VERSION,base_snapshot_id=mid,commands=[dict(op='remove_service',service=retired)])
        back=go(remove,first['assignment'],first['catalog'],digest('request2'))
        assert back['assignment']==owners and back['catalog']==catalog
        last=go(add,back['assignment'],back['catalog'],digest('request3'));assert last['temporary_refs']['new:repeated']!=retired
        return dict(returned_to_same_content=True,same_submission_identical=True,retired_id=retired,later_id=last['temporary_refs']['new:repeated'])

    def reporting():
        parent=context['selected'];edited,result,endpoint,final=context['zero']
        report=a.report(out/'synthetic_zero_commit',parent,edited,result,endpoint,final)
        assert report['states']['SELECTED_PARENT']['Q_exact']=='13221737/3999930'
        assert set(report['deltas'])=={'current_user','current_optimizer','cumulative_net'}
        blank=out/'blank.txt';blank.write_text(' \n');answer=a.run_feature(parent['path'],blank,out/'blank_out',out/'NO_PROVIDER')
        assert answer['translation_calls']==0 and not answer['optimizer_started'] and not (out/'blank_out').exists()
        intent=out/'completed.txt';intent.write_text('Host fixture completed request',encoding='utf-8');dest=out/'synthetic_zero_commit'
        exact(dest.with_name(dest.name+'.translation')/'SUBMISSION.json',dict(selected_revision=parent['revision_id'],intent_sha256=sha(intent.read_bytes()),producer_sha256=sha((a.RELEASE/'metadata/RELEASE_IDENTITIES.json').read_bytes()),request_id=edited['record']['request_id']))
        dup=a.run_feature(parent['path'],intent,dest,out/'NO_PROVIDER');assert dup['status']=='REUSED_COMPLETE' and dup['translation_calls']==0
        pending=out/'pending.translation';exact(pending/'RESERVATION.json',dict(status='UNKNOWN_HOST_FIXTURE'))
        uncertain=rejects(lambda:a.run_feature(parent['path'],intent,out/'pending',out/'NO_PROVIDER'),'UNKNOWN_NOT_REISSUED')
        intent.write_text('Different request');duplicate=rejects(lambda:a.run_feature(parent['path'],intent,dest,out/'NO_PROVIDER'),'DUPLICATE_MISMATCH')
        # Exact translator source AST bodies are also compared by laptop packaging.
        return dict(selected_Q_exact=parent['Q_exact'],labels=sorted(report['deltas']),blank=answer,completed_duplicate=dup,changed_duplicate=duplicate,uncertain=uncertain,
                    default_cycle_count=1,additional_model_calls=0)

    check('A_saved_V11_endpoint',original)
    if checks[-1]['status']=='PASS':
        check('B_fresh_edit_and_limits',next_edit);check('C_closed_result_admission',closed)
        check('D_iterative_lineage_and_memoization',lineage);check('E_revision_scoped_creation',allocation)
        if 'zero' in context:check('F_cycle_reporting_and_no_redispatch',reporting)
    result=dict(status='PASS' if len(checks)==6 and all(r['status']=='PASS' for r in checks) else 'FAIL',checks=checks,seconds=time.perf_counter()-tick,neural_generation_calls=0,candidate_scans=0)
    save(out/'QUALIFICATION.json',result);return result


if __name__=='__main__':
    result=run(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else 'focused');raise SystemExit(0 if result['status']=='PASS' else 1)
