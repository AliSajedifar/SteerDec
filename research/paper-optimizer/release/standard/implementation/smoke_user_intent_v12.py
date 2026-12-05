"""One declared continuation, followed by read-only prospective next-parent load."""
from pathlib import Path
from copy import deepcopy
import sys,subprocess,time,traceback
import user_intent_adapter as a
import user_intent_state as s
from steerdec.user_intent import apply,validate_plan,IntentError
from global_k54.common import read,save,exact,sha,now


def run(root):
    root=Path(root).resolve();assert read(root/'qualification/focused/QUALIFICATION.json')['status']=='PASS'
    gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],text=True).strip();assert gpu=='NVIDIA L4'
    choice=read(root/'CONTINUATION_SELECTION.json');text=(root/'CONTINUATION_INTENT.txt').read_text(encoding='utf-8')
    assert text==choice['instruction'];parent=a.load_parent(root/'imported/OPTIMIZER_RESULT_STATE.json')
    assert parent['revision_id']==choice['selected_revision'] and parent['Q_exact']=='13221737/3999930'
    reservation=root/'V12_LIVE_RESERVATION.json';assert not reservation.exists(),'ONE_CONTINUATION_NO_REDISPATCH'
    exact(reservation,dict(started_UTC=now(),gpu=gpu,parent_revision=parent['revision_id'],request_sha256=sha(text.encode()),
                          maximum_translation_calls=1,maximum_native_arms=1,quality_retries=0,source_sha256=sha((a.RELEASE/'metadata/RELEASE_IDENTITIES.json').read_bytes())))
    expected_owners=dict(parent['assignment']);expected_owners[choice['entity']]=choice['destination']
    expected_rules=deepcopy(parent['rules']);expected_rules['pins'][choice['entity']]=choice['destination']
    exact(root/'CONTINUATION_EXPECTATIONS.json',dict(selected_revision=parent['revision_id'],instruction=text,assignment=expected_owners,rules=expected_rules,
          catalog=parent['catalog'],TYPE_count=25,occupied_K=6,oracle='Host harness only; never provided to translator as a plan or repaired output'))
    tick=time.perf_counter();stage='TRANSLATION'
    def oracle(selected,plan):
        nonlocal stage
        stage='SEMANTIC_COVERAGE';start=time.perf_counter()
        commands=validate_plan(plan,selected['base_snapshot_id'],selected['entities'],selected['catalog'])
        derived=apply(plan,selected['assignment'],selected['rules'],selected['catalog'],selected['entities'],base_snapshot_id=selected['base_snapshot_id'],lineage=selected['lineage'])
        checks=dict(exact_assignment=derived['assignment']==expected_owners,exact_rules=derived['rules']==expected_rules,
                    unchanged_catalog=derived['catalog']==parent['catalog'],all_TYPEs=len(derived['assignment'])==25,occupied_K=len(set(derived['assignment'].values()))==6,
                    exact_command=len(commands)==1 and commands[0]==dict(op='place',entities=[choice['entity']],service=choice['destination']))
        save(root/'CONTINUATION_COVERAGE.json',dict(status='PASS' if all(checks.values()) else 'SEMANTIC_TRANSLATION_FAILED',checks=checks,plan=plan,seconds=time.perf_counter()-start))
        if not all(checks.values()):raise IntentError('SEMANTIC_TRANSLATION_FAILED','Declared continuation effects differ')
        stage='EDIT_AND_NATIVE_ARM'
    try:
        result=a.run_feature(parent['path'],root/'CONTINUATION_INTENT.txt',root/'continuation',root/'runtime_cache',plan_check=oracle)
        stage='NEXT_PARENT_RELOAD';t=time.perf_counter();next_parent=a.load_parent(result['next_state']['path'])
        end=result['states']['OPTIMIZER_ENDPOINT']
        assert next_parent['assignment']==end['assignment'] and next_parent['Q_exact']==end['Q_exact'] and next_parent['rules']==expected_rules
        assert next_parent['catalog']==end['catalog'] and next_parent['revision_id']==result['next_state']['revision_id']
        duplicate=a.run_feature(parent['path'],root/'CONTINUATION_INTENT.txt',root/'continuation',root/'runtime_cache')
        assert duplicate['status']=='REUSED_COMPLETE' and duplicate['translation_calls']==0 and not duplicate['optimizer_started']
        save(root/'NEXT_PARENT_RELOAD.json',dict(status='PASS',revision_id=next_parent['revision_id'],snapshot_id=next_parent['base_snapshot_id'],Q_exact=next_parent['Q_exact'],
              assignment_equal=True,rules_equal=True,catalog_equal=True,additional_model_calls=0,additional_scans=0,duplicate=duplicate,seconds=time.perf_counter()-t))
        stage='COMPLETE';save(root/'V12_LIVE_STATUS.json',dict(status='COMPLETE',stage=stage,seconds=time.perf_counter()-tick,completed_UTC=now(),retry=False))
    except BaseException as exc:
        save(root/'V12_LIVE_STATUS.json',dict(status=getattr(exc,'status','FAILED'),stage=stage,error=str(exc),traceback=traceback.format_exc(),
             provisioning=getattr(exc,'r2_provisioning_diagnostics',None),seconds=time.perf_counter()-tick,completed_UTC=now(),retry=False));raise


if __name__=='__main__':run(sys.argv[1])
