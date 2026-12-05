"""One no-format treatment versus its exact ordinary saved control per subject."""
from pathlib import Path
from va.common import ROOT,read,raw,sha,save,require,decode
from va_k12.evaluate import primary_support,comparison,PRIMARY
from .observations import diagnose

def evaluate(root,plan,*,saved_output=None,source_root=None,parent_binding=None):
    from va.report import archive_members
    from va.external_eval import evidence,measure,COLS,code_closure
    from mono2micro_eval.contracts import outcome
    root=Path(root);state=read(root/'BATCH.json');source_root=Path(source_root or ROOT)
    post_run=saved_output is not None
    if post_run:
        require(state['status'] in ('COMPLETE','HALTED_SHARED_OR_UNKNOWN'),'DECODE_SAVED_RUN_NOT_TERMINAL')
        require(not Path(saved_output).resolve().is_relative_to(root.resolve()),'DECODE_SIDECAR_OUTSIDE_HISTORY')
    else:require(state['status']=='COMPLETE' and len(state['cells'])==3 and all(x['status']=='FINISHED' for x in state['cells'].values()),'DECODE_ALL_THREE_CLOSE_BEFORE_EVALUATION')
    require(plan['automatic_selection'] is False,'DECODE_NO_SELECTION')
    closure={**code_closure(),**{n:sha((ROOT/n).read_bytes()) for n in ('va_decode3/evaluate.py','va_decode3/observations.py','va_decode3/saved_state.py','va_k12/evaluate.py')}}
    parents={k:v.get('result_sha256') for k,v in state['cells'].items()};path=Path(saved_output) if post_run else root/'EVALUATION.json'
    from .saved_state import authenticate_child
    authenticated={s['subject']:authenticate_child(root,plan,s,source_root) for s in plan['subjects']} if post_run else {}
    saved_binding=dict(version='decode3-independent-sealed-child-report-v1',parent=parent_binding,batch_sha256=sha((root/'BATCH.json').read_bytes()),plan_sha256=sha(raw(plan)),
        children={n:x['binding'] for n,x in authenticated.items()},original_aggregate_status=state['status'],generation_eligible=False) if post_run else None
    if path.exists():
        old=read(path);require(old['parents']==parents and old['code_closure']==closure and old.get('saved_state_binding')==saved_binding,'DECODE_SAVED_EVALUATION_IDENTITY')
        if post_run:require(old.get('evaluation_sha256')==sha(raw({k:v for k,v in old.items() if k!='evaluation_sha256'})),'DECODE_SIDECAR_CONTENT_INTEGRITY')
        return old
    def unavailable(reason):return {m:outcome('UNAVAILABLE',reason) for m in COLS}
    subjects=[]
    for s in plan['subjects']:
        name=s['subject'];key=name+'-K03';study=root/key
        refs=read(root/'_bindings'/(name+'-references.json'));require(sha(raw(refs))==s['references']['sha256'],'DECODE_SAVED_REFERENCE_BYTES')
        control=refs['ordinary_total3'];e=read(study/'initializer/evidence.json');child=root/'_results'/key/'va_result.zip'
        require(sha(child.read_bytes())==parents[key],'DECODE_RAW_CHILD_UNCHANGED');body,audit=archive_members(child)
        states=[decode(x) for x in body['STATES.jsonl'].splitlines()];p0=next((x['record'] for x in states if x['record_type']=='SEALED_NATIVE_MODEL_P0'),None)
        init=read(study/'initializer/INIT.json');row=init['calls'][0] if init['calls'] else {};diag=diagnose(row.get('raw_response'),e,3,row)
        candidate=dict(label=key,arm='K03',K=3,condition=plan['condition'],accepted=p0 is not None,method_status=audit['state']['status'],comparison_scope='NEW_NO_FORMAT_TREATMENT',diagnostics=diag)
        eligible=authenticated[name]['eligibility'] if post_run else None
        if eligible:candidate['saved_state_eligibility']=eligible
        if p0 is None or (init.get('P0') or {}).get('source')=='SCRIPTED_PROVIDER_FIXTURE' or (post_run and not eligible['evaluation_eligible']):
            candidate.update(evaluation_status='UNAVAILABLE',metrics=unavailable('NO_ACCEPTED_P0' if p0 is None else 'SCRIPTED_FIXTURE_NOT_SCORED' if (init.get('P0') or {}).get('source')=='SCRIPTED_PROVIDER_FIXTURE' else 'SAVED_CHILD_GENERATION_INTEGRITY_UNVERIFIED'))
        else:
            try:
                ev=evidence(source_root/s['descriptor_member']);require(ev['evidence_id']==refs['evidence_id'],'DECODE_SAME_FULL_B_EVIDENCE')
                v=p0['validated_state'];m=measure(ev,v['assignments'],state_id=v['state_id'],condition=plan['condition'],parent=parents[key]);m['primary_support']=primary_support(ev,v['assignments'],m)
                candidate.update(m,evaluation_status='EXECUTED',P0_record_hash=p0['record_hash'],assignments=v['assignments'])
            except Exception as exc:candidate.update(evaluation_status='UNAVAILABLE',metrics=unavailable('POST_SEAL_EVALUATION_FAILURE'),evaluation_failure=str(exc))
        cd=diagnose(control['raw_response'],e,3,control['call']);cv=control['binding']['original_validation']['valid']
        require(cd['host_valid']==cv,'DECODE_ORDINARY_CONTROL_VALIDITY')
        cr=dict(label='SAVED_TOTAL3_ORDINARY_'+key,K=3,accepted=cv,reference=True,comparison_scope='EXACT_SAVED_ORDINARY_CONTROL',binding=control['binding'],diagnostics=cd)
        if cv:
            require(control['P0'] is not None and control['evaluation'] is not None,'DECODE_VALID_CONTROL_BINDING')
            cr.update({k:v for k,v in control['evaluation'].items() if k not in ('label','arm','comparison_scope','binding')},evaluation_status='REUSED_SAVED_COMPATIBLE_RECORD',
                external_evaluator_binding=control['evaluation'].get('binding'))
        else:
            require(control['P0'] is None and control['evaluation'] is None,'DECODE_INVALID_CONTROL_NOT_CORRECTED_ENDPOINT')
            cr.update(evaluation_status='UNAVAILABLE',metrics=unavailable('ORDINARY_CONTROL_HARD_INVALID'))
        historical=[dict(r['evaluation'],label=r['label'],reference=True,comparison_scope='PREDESIGNATED_HISTORICAL_P0',historical_condition=r['condition']) for r in refs['records']]
        comparisons=[dict(comparison(candidate,cr),scope='EXACT_ORDINARY_CONTROL')]+[dict(comparison(candidate,r),scope='PREDESIGNATED_HISTORICAL_P0') for r in historical]
        subjects.append(dict(subject=name,rows=[candidate,cr]+historical,comparisons=comparisons,predesignated_references=refs,primary=list(PRIMARY),selection='NOT_SCHEDULED',
            interpretation='INVALID_TREATMENT_DOES_NOT_SUPPORT_FORMAT_ONLY_FIX' if p0 is None else 'ACCEPTED_MAP_REQUIRES_SOURCE_REVIEW_NO_AUTOMATIC_SUCCESS_CLAIM',
            limitations='One seed, three subjects and noncontemporaneous saved controls. Positional patterns and metrics are not architectural gold or a clean causal/statistical proof.'))
    result=dict(version='decode3-independent-sealed-child-report-v1' if post_run else 'decode3-post-close-ordinary-control-evaluation-v1',status='POST_RUN_SAVED_STATE_EVALUATION' if post_run else 'POST_RUN_SAVED_P0_ONLY',parents=parents,code_closure=closure,subjects=subjects,all_cells_closed_at=state.get('all_cells_closed_at'),saved_state_binding=saved_binding,
        automatic_followup=False,selection='NOT_SCHEDULED',R2_starts=0,
        decision_rules=['Weak/invalid outputs do not support removing format alone fixes B6; stop this format-change loop.',
            'More valid and source-coherent outputs with favorable primary comparisons are limited development evidence, not proof of a universal native-runtime bug.',
            'Mixed outcomes stay mixed; no statistical or causal certification from one seed/noncontemporaneous controls/three subjects.',
            'No automatic sweep, MAIN promotion, selected K, R2 or cohort expansion.'])
    if post_run:result['evaluation_sha256']=sha(raw(result))
    save(path,result);return result
