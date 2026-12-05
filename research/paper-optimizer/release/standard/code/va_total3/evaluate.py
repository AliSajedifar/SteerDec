"""Post-close seven metrics and separate saved-P0 comparisons; no selector."""
from pathlib import Path
from va.common import ROOT,read,raw,sha,save,require,decode
from va_k12.evaluate import primary_support,comparison,PRIMARY
from .protocol import PROBE_KS

def evaluate(root,plan):
    from va.report import archive_members
    from va.external_eval import evidence,measure,COLS,code_closure
    from mono2micro_eval.contracts import outcome
    from va.joint_audit import observe
    root=Path(root);state=read(root/'BATCH.json')
    require(state['status']=='COMPLETE' and len(state['cells'])==9 and all(x['status']=='FINISHED' for x in state['cells'].values()),'TOTAL_ALL_NINE_CLOSE_BEFORE_EVALUATION')
    require(plan['automatic_selection'] is False,'TOTAL_NO_SELECTION')
    closure={**code_closure(),'va_total3/evaluate.py':sha(Path(__file__).read_bytes()),'va_k12/evaluate.py':sha((ROOT/'va_k12/evaluate.py').read_bytes()),'va/joint_audit.py':sha((ROOT/'va/joint_audit.py').read_bytes())}
    parents={k:v['result_sha256'] for k,v in state['cells'].items()};path=root/'EVALUATION.json'
    if path.exists():
        old=read(path);require(old['parents']==parents and old['code_closure']==closure,'TOTAL_SAVED_EVALUATION_IDENTITY');return old
    def unavailable(reason):return {metric:outcome('UNAVAILABLE',reason) for metric in COLS}
    subjects=[]
    for s in plan['subjects']:
        name=s['subject'];refs=read(root/'_bindings'/(name+'-references.json'));require(sha(raw(refs))==s['references']['sha256'],'TOTAL_REFERENCE_BYTES')
        rows=[];bindings=[];ev=None;observations={};partitions={};source_index={}
        for k in PROBE_KS:
            arm=f'K{k:02d}';key=name+'-'+arm;body,audit=archive_members(root/'_results'/key/'va_result.zip')
            states=[decode(x) for x in body['STATES.jsonl'].splitlines()];p0=next((x['record'] for x in states if x['record_type']=='SEALED_NATIVE_MODEL_P0'),None)
            init=next(x['record'] for x in states if x['record_type']=='INITIALIZER_STATE')
            base=dict(label=key,arm=arm,probe=True,accepted=p0 is not None,comparison_scope='NEW_PROBE',method_status=audit['state']['status'],K=k)
            if p0 is None or (init.get('P0') or {}).get('source')=='SCRIPTED_PROVIDER_FIXTURE':
                rows.append(dict(base,evaluation_status='UNAVAILABLE',metrics=unavailable('NO_ACCEPTED_P0' if p0 is None else 'SCRIPTED_FIXTURE_NOT_SCORED')));continue
            try:
                if ev is None:ev=evidence(ROOT/s['descriptor_member'])
                require(ev['evidence_id']==refs['evidence_id'],'TOTAL_SAME_EVIDENCE')
                v=p0['validated_state'];partitions[arm]=v['assignments']
                metric=measure(ev,v['assignments'],state_id=v['state_id'],condition=plan['condition']+'/'+arm,parent=parents[key])
                metric['primary_support']=primary_support(ev,v['assignments'],metric)
                rows.append(dict(base,**{a:b for a,b in metric.items() if a!='K'},evaluation_status='EXECUTED'))
                bindings.append(dict(arm=arm,record_hash=p0['record_hash'],state_id=v['state_id'],catalog=p0['catalog'],assignments=v['assignments']))
                a=observe(root/key,dict(evidence=ev));e=read(root/key/'initializer/evidence.json');owners=init['P0']['owners']
                source_index={eid:e['witnesses'][h] for h,ids in e['component_entities'].items() for eid in ids}
                a['nested_placements']=[dict(n,child_owner=owners[n['child']],parent_owner=owners[n['parent']],interpretation='Declared nesting, not a co-location constraint') for n in e['appendix']['N']]
                a['mixed_body_supplement_homes']=[dict(TYPE=h,owner=owners[h],source=e['witnesses'][h],shown_bodies=[x for x in e['appendix']['X']['bodies'] if x['TYPE']==h]) for h in e['appendix']['X']['selected_TYPEs']]
                a['responsibility_citation_scope']='Descriptions follow owners; they are model claims, not validated architectural evidence. Source-linked members and dependency observations are review cues, not gold.'
                observations[arm]=a
            except Exception as exc:
                if not any(r['label']==key for r in rows):rows.append(dict(base,evaluation_status='UNAVAILABLE',metrics=unavailable('POST_SEAL_EVALUATION_FAILURE')))
                observations[arm]=dict(status='UNAVAILABLE',error=type(exc).__name__+': '+str(exc))
        historical=[dict(r['evaluation'],label=r['label'],reference=True,comparison_scope='PREDESIGNATED_HISTORICAL_P0') for r in refs['records']]
        same=[]
        for r in refs['same_k_k12']:
            if r['accepted']:
                same.append(dict(r['evaluation'],label=r['label'],reference=True,accepted=True,comparison_scope='SAME_K_K12_P0',raw_status=r['raw_status']))
            else:same.append(dict(label=r['label'],K=r['K'],accepted=False,reference=False,comparison_scope='SAME_K_K12_FAILURE_NOT_BASELINE',raw_status=r['raw_status'],metrics=unavailable('ARCHIVED_CELL_HAS_NO_VALID_P0')))
        comparisons=[dict(comparison(x,r),scope='SAME_K_K12_P0') for x in rows for r in same if r['accepted'] and x['K']==r['K']]
        comparisons += [dict(comparison(x,r),scope='PREDESIGNATED_HISTORICAL_P0') for x in rows for r in historical]
        disagreements=[]
        for arm,assignment in partitions.items():
            owner={r['entity_id']:r['service_id'] for r in assignment}
            for ref in refs['records']+[r for r in refs['same_k_k12'] if r['accepted'] and r['K']==int(arm[1:])]:
                reference=ref.get('state',{}).get('assignments')
                if reference:
                    ro={r['entity_id']:r['service_id'] for r in reference};require(set(ro)==set(owner),'TOTAL_COMPARATOR_TYPE_AXIS');ids=sorted(owner)
                    disagreements.append(dict(probe=name+'-'+arm,reference=ref['label'],interpretation='Label-independent co-membership disagreement; no accuracy or must-link claim',
                        pairs=[dict(a=a,b=b,source_a_ref=a,source_b_ref=b,probe_together=owner[a]==owner[b],reference_together=ro[a]==ro[b]) for i,a in enumerate(ids) for b in ids[i+1:] if (owner[a]==owner[b])!=(ro[a]==ro[b])]))
        subjects.append(dict(subject=name,rows=rows+same+historical,comparisons=comparisons,predesignated_references=refs,exact_P0s=bindings,boundary_observations=observations,
            source_index=source_index,source_member_disagreements=disagreements,selection='NOT_SCHEDULED',primary=list(PRIMARY),background_metrics='Retained without gates',source_accuracy='NO_ARCHITECTURAL_GOLD_OR_PERCENTAGE'))
    result=dict(version='total-owner-post-close-saved-P0-evaluation-v1',status='POST_RUN_SAVED_P0_ONLY',parents=parents,code_closure=closure,subjects=subjects,
        all_cells_closed_at=state['all_cells_closed_at'],automatic_followup=False,selection='NOT_SCHEDULED',R2_starts=0)
    save(path,result);return result
