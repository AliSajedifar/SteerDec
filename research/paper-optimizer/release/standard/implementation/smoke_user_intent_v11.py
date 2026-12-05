"""One declared V1.1 smoke; independent semantic oracle, no response repair."""
from pathlib import Path
from collections import Counter
import sys, subprocess, time, traceback
import user_intent_adapter as a
from steerdec.user_intent import apply,validate_plan,IntentError,canonical
from global_k54.common import read,save,exact,sha,now

REQUEST='Add a service named Audit, place T0001 and T0002 in Audit and keep them there. Keep T0003 and T0005 separate.'


def run(root):
    root=Path(root);qual=read(root/'qualification/affected/QUALIFICATION.json')
    assert qual['status']=='PASS' and len(qual['checks'])==2
    gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],text=True).strip()
    assert gpu=='NVIDIA L4','ONE_L4_REQUIRED'
    text=(root/'saved/SMOKE_INTENT.txt').read_text();assert text==REQUEST
    parent=a.load_parent(root/'saved/MAKER_PARENT.json');handles={e['handle']:e['id'] for e in parent['entities']}
    expectations=dict(request=REQUEST,selected_snapshot=parent['base_snapshot_id'],TYPE_count=25,occupied_K=6,
        new_service_name='Audit',new_services=1,pinned_handles=['T0001','T0002'],separation_handles=['T0003','T0005'],
        extra_services=False,unrelated_placements=False,unrequested_pins=False,omitted_rules=False,
        scope='Smoke-only independent oracle. Not a general natural-language equivalence claim; never supplied as a model answer.')
    reservation=root/'V11_LIVE_RESERVATION.json';assert not reservation.exists(),'ONE_TRANSLATION_NO_REDISPATCH'
    exact(root/'SMOKE_EXPECTATIONS.json',expectations)
    exact(reservation,dict(started_UTC=now(),gpu=gpu,request_sha256=sha(text.encode()),parent_sha256=sha(parent['path'].read_bytes()),
        source_manifest_sha256=sha((root/'release/metadata/RELEASE_IDENTITIES.json').read_bytes()),translation_calls_max=1,native_arms_max=1,quality_retries=0))
    stage='TRANSLATION';begin=time.perf_counter();oracle_started=None
    baseline=read(root/'qualification/affected/forbid/original-consumer/bind.json')
    maker=a.state_report(parent['assignment'],parent['catalog'],parent['rules'],parent['auth'],baseline['snapshot']['start']['parent_Q'])
    save(root/'SMOKE_STATES.json',dict(ORIGINAL_MAKER_BASELINE=maker,SELECTED_PARENT=maker,USER_EDITED_START=None,OPTIMIZER_ENDPOINT=None))
    def oracle(selected,plan):
        nonlocal stage,oracle_started
        stage='SEMANTIC_COVERAGE';oracle_started=time.perf_counter()
        commands=validate_plan(plan,selected['base_snapshot_id'],selected['entities'],selected['catalog'])
        edited=apply(plan,selected['assignment'],selected['rules'],selected['catalog'],selected['entities'],
                     base_snapshot_id=selected['base_snapshot_id'],lineage=selected['lineage'])
        new=[s for s in edited['catalog'] if s['id'] not in {s['id'] for s in selected['catalog']}]
        pair=sorted(handles[h] for h in expectations['separation_handles']);pins={handles[h] for h in expectations['pinned_handles']}
        expected_pins={e:new[0]['id'] for e in pins} if len(new)==1 else {}
        checks=dict(one_new_named_service=len(new)==1 and new[0]['name']=='Audit',
            occupied_K=len(edited['catalog'])==len(set(edited['assignment'].values()))==6,
            TYPEs_preserved=len(edited['assignment'])==25 and set(edited['assignment'])==set(selected['assignment']),
            exact_pins=edited['rules']['pins']==expected_pins and bool(expected_pins),
            placed=all(edited['assignment'][e]==s for e,s in expected_pins.items()) and bool(expected_pins),
            persistent_separation=edited['rules']['separate']==[pair],
            no_unrelated_placements=all(edited['assignment'][e]==s for e,s in selected['assignment'].items() if e not in pins),
            no_extra_rules=all(edited['rules'][k]==selected['rules'][k] for k in ['allowed','forbidden','together']),
            no_unrequested_commands=all(c['op'] in ['add_service','place','separate'] for c in commands) and sum(c['op']=='add_service' for c in commands)==1,
            no_extra_place_effects=all(set(c['entities'])<=pins and not c.get('replace_prior_pin',False) for c in commands if c['op']=='place'))
        save(root/'SEMANTIC_COVERAGE.json',dict(status='PASS' if all(checks.values()) else 'SEMANTIC_TRANSLATION_FAILED',checks=checks,
            request=REQUEST,plan=plan,derived_edit=edited,seconds=time.perf_counter()-oracle_started))
        if not all(checks.values()):raise IntentError('SEMANTIC_TRANSLATION_FAILED','Declared smoke effects differ: '+str([k for k,v in checks.items() if not v]))
        stage='EDIT_ADMISSION_AND_OPTIMIZER'
    try:
        result=a.run_feature(root/'saved/MAKER_PARENT.json',root/'saved/SMOKE_INTENT.txt',root/'smoke_v11',root/'runtime_cache',plan_check=oracle)
        stage='COMPLETE';save(root/'SMOKE_STATES.json',result['states'])
        save(root/'V11_LIVE_STATUS.json',dict(status=result['status'],stage=stage,seconds=time.perf_counter()-begin,completed_UTC=now(),retry=False))
        return result
    except BaseException as exc:
        save(root/'V11_LIVE_STATUS.json',dict(status=getattr(exc,'status','FAILED'),stage=stage,error=str(exc),traceback=traceback.format_exc(),
            provisioning=getattr(exc,'r2_provisioning_diagnostics',None),seconds=time.perf_counter()-begin,retry=False,completed_UTC=now()))
        raise


if __name__=='__main__':run(Path(sys.argv[1]))
