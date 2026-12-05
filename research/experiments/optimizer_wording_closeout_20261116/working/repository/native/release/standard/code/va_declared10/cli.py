"""Explicit Task10 placement requests; no hierarchy or retry route."""
import argparse
import copy
import json
import sys
import traceback
from pathlib import Path
from va.common import raw,sha,read,require
from va import receiver,external_eval
from va_struct_core import storage,baseline_only,metric_contract
from . import METHOD
from .policy import place
from .evidence import Inputs
from .runtime import Ledger,guard,capture,verify_bound,write_zip

ORDER=('jpetstore','plants','spring-petclinic','daytrader','acemair')

def check_code(task):
    m=read(task/'METHOD.json')
    for name,h in m['code_closure'].items():require(sha((task.parent/name).read_bytes())==h,'FROZEN_CODE:'+name)
    require(str(Path(sys.executable).resolve())==m['interpreter']['path'] and sha(Path(sys.executable).read_bytes())==m['interpreter']['sha256'],'EXACT_EXISTING_INTERPRETER')
    require(m['method']==METHOD,'FROZEN_METHOD')
    return m

def execute(task,subject,ordinal):
    task=Path(task).resolve();m=check_code(task);require(subject in ORDER and ordinal in (1,2,3,4),'DECLARED_REQUEST')
    checks=read(task/'CHECKS.json');require(checks['passed'] and checks['qualified_code']==m['qualified_code'],'FINAL_QUALIFICATION_REQUIRED')
    if ordinal>1:require(read(task/'STAGE1_GATE.json')['passed'] and read(task/'ROBUSTNESS.json')['passed'],'LATER_GATES_REQUIRED')
    occurrence=f'r{ordinal}-{subject}';root=task/'requests'/occurrence
    require(not root.exists(),'FRESH_REQUEST_ROOT_REQUIRED');ledger=Ledger(task/'activity')
    ledger.reserve('placement',occurrence);root.mkdir(parents=True)
    state=dict(subject=subject,occurrence=occurrence,parent_baseline_available=True,placement_status='INCOMPLETE',
        validation_status='NOT_ENTERED',delivery_status='INCOMPLETE',consumer_status='NOT_SCHEDULED',external_status='NOT_SCHEDULED',
        method_sha256=sha(raw(m)),new_hierarchies=0,errors=[])
    inp=None
    try:
        ledger.event('placement',occurrence,'ENTERED')
        inp=Inputs(task);d=inp.subject(subject);desc=Path(d['anchor']['input']['descriptor'])
        meta=baseline_only.input_metadata(desc,subject,d['anchor']['input']['descriptor_sha256'],d['anchor']['input']['manifest_sha256'])
        require(meta==d['anchor']['input'],'BOUND_PUBLISHED_INPUT')
        command=[sys.executable,'-I','-B',str(desc.parent/read(desc)['roles']['consumer']),'bind','--input-dir',str(desc.parent),
            '--runtime-root',str(task.parent/'workflows/fresh_b/source/consumer_runtime'),'--output',str(root/'consumer/bind.json'),
            '--configuration',str(root/'consumer/configuration.json'),'--assignment',str(root/'consumer/assignment.json')]
        guard(task,command)
        baseline_only.storage_probe(root/'preflight')
        decision=place(d['types'],d['graph']['pairs'],d['cut']['assignments'],d['evidence'],d['graph']['cap'])
        ledger.event('placement',occurrence,'RETURNED',changed=decision['changed'])
        decision.update(subject=subject,occurrence=occurrence,A_P0_sha256=d['seal']['P0_sha256'],A_K=d['cut']['K'],
            authentication=d['authentication'],labels={u:t['label'] for u,t in d['types'].items()})
        storage.publish(root/'DECISIONS.json',decision)
        state.update(membership_sha256=decision['membership_sha256'],K=decision['K'],placement_status='CHANGED' if decision['changed'] else 'UNCHANGED_POLICY_OUTPUT')
        if ordinal==1:
            zeros={u for u,v in d['degree'].items() if v==0}
            subset=[e for e in d['evidence'] if e['source_type_id'] in zeros or e.get('target_type_id') in zeros or e.get('bound_unknown_target') in zeros]
            storage.publish(root/'CONTEXT_SUBSET.json',dict(complete_parent=inp.deps['Task09_complete_contextual_member'],
                zero_degree_types=sorted(zeros),records=subset,all_subject_records=len(d['evidence']),
                globally_unbound_unknown=[e['evidence_id'] for e in d['evidence'] if e['category']=='UNKNOWN' and e.get('target_type_id') is None]))
            storage.publish(root/'PARENT.json',dict(archive=inp.deps['archives']['Task06'],member=f'endpoints/{subject}/A_CURRENT/selected/P0.jsonl',
                P0_sha256=d['seal']['P0_sha256'],assignments=d['cut']['assignments'],metric_observation=f'Task06:metrics/{subject}-A_CURRENT/RAW.json',
                repaired_acceptance=d['parent_metric_acceptance'],original_live_status='FAILED',saved_recovery='Task06B:RECOVERY_RESULTS.jsonl'))
        request_method=dict(method=METHOD,frozen_method_sha256=sha(raw(m)),occurrence=occurrence,subject=subject,
            input_id=meta['input_id'],descriptor_sha256=meta['descriptor_sha256'],consumer_command=command,original_K=decision['K'],
            parent_P0_sha256=d['seal']['P0_sha256'],assignment_sha256=sha(raw(decision['assignments'])),automatic_promotion=False)
        storage.publish(root/'METHOD.json',request_method)
        if decision['changed']:
            cut=dict(K=decision['K'],assignments=decision['assignments']);services=storage.host_validate(d['data'],cut)
            config=copy.deepcopy(d['data']['configuration']);config.update(num_services=cut['K'],service_ids=[s['id'] for s in services])
            ledger.reserve('consumer',occurrence);ledger.event('consumer',occurrence,'ENTERED')
            bound,receipt=receiver.invoke(desc,root/'consumer','bind',configuration=config,assignment=cut['assignments'])
            ledger.event('consumer',occurrence,'RETURNED');parent=bound['snapshot']['input']['original']['parent']
            require(parent['assignments']==cut['assignments'],'CONSUMER_CHANGED_ASSIGNMENT')
            p0=dict(project=subject,arm=METHOD,origin='CPU_FIXED_K_PLACEMENT',k=cut['K'],validated_state=parent,
                validated_configuration=config,catalog=services,lineage=dict(condition=METHOD,method_sha256=sha(raw(request_method)),
                frozen_method_sha256=sha(raw(m)),occurrence_id=occurrence,descriptor_sha256=meta['descriptor_sha256'],
                parent_P0_sha256=d['seal']['P0_sha256'],assignment_sha256=sha(raw(cut['assignments'])),model_starts=0,R2_starts=0))
            p0['record_hash']=sha(raw(p0));h=storage.publish(root/'selected/P0.jsonl',p0)
            storage.publish(root/'selected/SEAL.json',dict(P0_sha256=h,record_hash=p0['record_hash'],state_id=parent['state_id'],
                consumer_receipt=receipt,downstream_R2_qualified=False))
            proof=verify_bound(root,request_method);storage.publish(root/'BOUND_VERIFIED.json',proof)
            ledger.event('consumer',occurrence,'ACCEPTED');state.update(consumer_status='ACCEPTED',state_id=parent['state_id'])
            if ordinal==1:
                ev=external_eval.evidence(desc)
                require(sorted([list(p) for p in ev['graph']['positive_pairs'] if p[0]!=p[1]])==sorted(d['graph']['pairs']),'EVALUATOR_ORIGINAL_CALL_GRAPH')
                require(ev['evidence_id']==d['parent_metric']['binding']['evidence_id'],'EVALUATOR_ORIGINAL_EVIDENCE')
                context=metric_contract.from_membership(ev,cut['assignments'],state_id=parent['state_id'],parent=sha(raw(request_method)),
                    condition=METHOD,code_closure=external_eval.code_closure(),K=cut['K'])
                ledger.reserve('external',occurrence);ledger.event('external',occurrence,'ENTERED')
                result=capture(root/'evaluation',context,lambda:external_eval.measure(ev,cut['assignments'],
                    state_id=parent['state_id'],condition=METHOD,parent=sha(raw(request_method))))
                if result['returned']:ledger.event('external',occurrence,'RETURNED',raw_preserved=result['raw_preserved'])
                require(result['accepted'],'EXTERNAL_ACCEPTANCE_FAILED')
                payload=read(root/'evaluation/RAW.json')
                for name in ('Static_ICP','IFN'):
                    require(abs(payload['metrics'][name]['value']-d['parent_metric']['metrics'][name]['value'])<=1e-12,'EXTERNAL_ZERO_DEGREE_INVARIANT:'+name)
                ledger.event('external',occurrence,'ACCEPTED');state['external_status']='ACCEPTED'
            else:state['external_observation_reference']=f'r1-{subject}/evaluation/RAW.json'
        else:
            state['parent_state_id']=d['p0']['validated_state']['state_id']
            state['external_observation_reference']=f'Task06:metrics/{subject}-A_CURRENT/RAW.json (Task06B saved acceptance)'
        state['validation_status']='PASS'
        storage.publish(root/'INPUT_READS.json',inp.reads)
        files={p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file() and p.suffix not in ('.zip','.part')}
        delivery=write_zip(root/'delivery.zip',files)
        storage.publish(root/'DELIVERY.json',delivery);state['delivery_status']='VERIFIED'
        ledger.event('placement',occurrence,'ACCEPTED' if decision['changed'] else 'NOOP')
    except BaseException as exc:
        state['validation_status']='FAILED';state['errors'].append(dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc()))
        ledger.event('placement',occurrence,'FAILED',error=str(exc));traceback.print_exc()
    finally:
        if inp:inp.close()
    storage.publish(root/'RESULT.json',state)
    return state

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('run','fixture'))
    p.add_argument('--task',type=Path);p.add_argument('--subject');p.add_argument('--ordinal',type=int)
    p.add_argument('--input',type=Path);p.add_argument('--output',type=Path);args=p.parse_args()
    if args.command=='fixture':
        require(not args.output.exists(),'FRESH_FIXTURE_OUTPUT');guard(args.output.parent)
        f=read(args.input);result=place(**f);storage.publish(args.output,result)
    else:result=execute(args.task,args.subject,args.ordinal)
    print(json.dumps({k:v for k,v in result.items() if k not in ('decisions','assignments')},sort_keys=True),flush=True)
    if args.command=='run' and result['delivery_status']!='VERIFIED':raise SystemExit(1)

if __name__=='__main__':main()
