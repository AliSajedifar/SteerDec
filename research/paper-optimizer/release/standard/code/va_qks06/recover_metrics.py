"""Detached, create-once processing of authenticated saved metric returns.

This entry point has no evaluator dispatch. A pinned plan and original archive
bind occurrences; new processing identity never replaces original method bytes.
"""
import argparse,datetime,json,os,stat,time,traceback,zipfile
from pathlib import Path
from va.common import raw,read,sha,require
from va import external_eval
from va_struct_core import metric_contract,storage

REVISION='VA-B6-METRIC-RECOVERY-06B-1'
SOURCE=Path(__file__).resolve().parents[1]
PROCESSING_FILES=('va/common.py','va/external_eval.py','va_struct_core/storage.py','va_struct_core/metric_contract.py',
                  'va_struct_core/sidecar.py','va_qks06/study.py','va_qks06/recover_metrics.py')


def code_identity():
    return {n:sha((SOURCE/n).read_bytes()) for n in PROCESSING_FILES}


def signed(value):return dict(value,receipt_sha256=sha(raw(value)))


def verify_receipt(value):
    require(isinstance(value,dict) and value.get('receipt_sha256')==sha(raw({k:v for k,v in value.items() if k!='receipt_sha256'})),'RECOVERY_RECEIPT_DIGEST')
    return value


def archive_files(parent):
    p=Path(parent['path']);body=p.read_bytes()
    require(len(body)==parent['bytes'] and sha(body)==parent['sha256'],'RECOVERY_PARENT_ARCHIVE')
    with zipfile.ZipFile(p) as z:
        names=z.namelist();require(len(names)==len({n.casefold() for n in names}),'RECOVERY_ARCHIVE_DUPLICATE')
        for info in z.infolist():
            n=info.filename
            require(not n.startswith('/') and ':' not in n and '\\' not in n and '..' not in Path(n).parts and not stat.S_ISLNK(info.external_attr>>16),'RECOVERY_ARCHIVE_PATH')
        require(z.testzip() is None,'RECOVERY_ARCHIVE_CRC');manifest=json.loads(z.read('MANIFEST.json'))
        require(len(manifest['files'])==len(names)-1 and set(names)=={'MANIFEST.json'}|{r['path'] for r in manifest['files']},'RECOVERY_ARCHIVE_COVERAGE')
        files={}
        for r in manifest['files']:
            b=z.read(r['path']);require(len(b)==r['bytes'] and sha(b)==r['sha256'],'RECOVERY_ARCHIVE_MEMBER');files[r['path']]=b
    return files


def source_bytes(spec,archive):
    body=Path(spec['path']).read_bytes()
    require(len(body)==spec['bytes'] and sha(body)==spec['sha256'],'RECOVERY_SOURCE_HASH:'+spec['path'])
    if spec.get('archive_member'):
        require(archive[spec['archive_member']]==body,'RECOVERY_SOURCE_ARCHIVE_JOIN')
    return body


def authenticate_context(item,archive):
    """Re-derive expectations from original endpoint/request/evidence, not RAW."""
    sources=item['sources'];body={n:source_bytes(sources[n],archive) for n in ('REQUEST.json','METHOD.json','P0.jsonl','SEAL.json','EVALUATION_INPUT.json')}
    request,method,p0,seal,ev=[json.loads(body[n]) for n in ('REQUEST.json','METHOD.json','P0.jsonl','SEAL.json','EVALUATION_INPUT.json')]
    require(method['subject']==item['subject'] and method['profile']==item['profile'] and method['occurrence_id']==item['endpoint_occurrence_id'],'RECOVERY_ENDPOINT_OCCURRENCE')
    require(method['condition']=='VA-B6-QUALITY-K-06' and p0['arm']==item['profile'] and p0['project']==item['subject'],'RECOVERY_PROFILE')
    require(seal['P0_sha256']==sha(body['P0.jsonl']) and p0['record_hash']==sha(raw({k:v for k,v in p0.items() if k!='record_hash'}))==seal['record_hash'],'RECOVERY_SEAL_HASH')
    require(p0['lineage']['method_sha256']==sha(body['METHOD.json']) and p0['lineage']['condition']==method['condition'],'RECOVERY_METHOD_LINEAGE')
    require(p0['lineage']['occurrence_id']==seal['occurrence_id']==method['occurrence_id'],'RECOVERY_SEAL_OCCURRENCE')
    state=p0['validated_state'];assignments=state['assignments'];membership=sha(raw(assignments))
    require(p0['lineage']['assignment_sha256']==seal['assignment_sha256']==membership and seal['state_id']==state['state_id'],'RECOVERY_MEMBERSHIP_STATE')
    require(p0['k']==method['selected_K'],'RECOVERY_SELECTED_K')
    require(ev['evidence_id']==sha(raw({k:v for k,v in ev.items() if k!='evidence_id'})),'RECOVERY_EVIDENCE_SELF_ID')
    require(ev['descriptor_sha256']==method['input']['descriptor_sha256']==p0['lineage']['descriptor_sha256'],'RECOVERY_DESCRIPTOR')
    require(ev['manifest_sha256']==method['input']['manifest_sha256'] and ev['subject']==item['subject'],'RECOVERY_EVIDENCE_INPUT')
    require(sha(raw(sorted(ev['population'])))==method['input']['population_sha256'] and len(ev['population'])==method['input']['N'],'RECOVERY_POPULATION')
    expected_request=dict(state_id=state['state_id'],condition=method['condition']+'/'+item['profile'],parent=sha(body['METHOD.json']),evidence_id=ev['evidence_id'],assignment_sha256=membership)
    require(request==expected_request,'RECOVERY_ORIGINAL_REQUEST')
    producer=external_eval.code_closure();frozen=json.loads(archive['CODE_BINDINGS.json'])
    require(all(method['code_bindings'][n]==frozen[n]==h for n,h in producer.items()),'RECOVERY_ORIGINAL_PRODUCER_CODE')
    context=metric_contract.from_membership(ev,assignments,state_id=state['state_id'],parent=request['parent'],condition=request['condition'],code_closure=producer,K=p0['k'])
    require(context==item['expected_context'],'RECOVERY_EXPECTED_CONTEXT')
    return context


def process_one(item,archive,output,processing,plan_sha256):
    started=time.perf_counter();folder=output/item['occurrence_id'];source_identity=sha(raw(item))
    identity=dict(schema=REVISION,occurrence_id=item['occurrence_id'],source_identity=source_identity,processing_identity=sha(raw(processing)),plan_sha256=plan_sha256)
    validated=folder/'VALIDATED.json';result_path=folder/'RESULT.json'
    # Re-entry authenticates source bytes again; a committed receipt cannot hide
    # later source corruption. Never overwrite a previous outcome on conflict.
    context=authenticate_context(item,archive)
    sources=item['sources'];events_body=source_bytes(sources['EVENTS.jsonl'],archive)
    require(not events_body or events_body.endswith(b'\n'),'RECOVERY_TORN_ORIGINAL_JOURNAL')
    events=[json.loads(line) for line in events_body.splitlines()]
    starts=[r for r in events if r.get('kind')=='EVALUATOR_START']
    require(len(starts)==1 and len(events)==1,'RECOVERY_ORIGINAL_EVENT_CONTRADICTION')
    raw_path=Path(sources['RAW.json']['path'])
    original_result_path=Path(sources['RESULT.json']['path'])
    if not raw_path.exists():
        prior=item.get('original_accounting',{})
        return signed(dict(identity,subject=item['subject'],profile=item['profile'],status='UNKNOWN_MISSING_SAVED_RETURN',
            original_live_status='FAILED' if prior.get('returned') else 'UNKNOWN',original_live_accepted=False,original_charged_occurrences=1,
            original_evaluator_invocations=prior.get('evaluator_invocations'),original_invocation_bounds=[1,1] if prior.get('evaluator_invocations')==1 else [0,1],new_real_evaluator_calls=0,prior_unmeasured_cost=None)),False
    raw_body=source_bytes(sources['RAW.json'],archive);payload=json.loads(raw_body)
    old=read(original_result_path) if original_result_path.exists() else None
    if old is not None:
        source_bytes(sources['RESULT.json'],archive)
        require(old.get('entered') is True and old.get('returned') is True and old.get('raw_preserved') is True and old.get('accepted') is False,'RECOVERY_ORIGINAL_RESULT')
    verification=metric_contract.validate(payload,context)
    base=dict(identity,subject=item['subject'],profile=item['profile'],status='ACCEPTED_SAVED_RETURN',
        original_live_status='FAILED' if old else 'UNKNOWN_CAPTURE_PROCESSING_STATUS',original_live_accepted=False,
        original_charged_occurrences=1,original_evaluator_invocations=1,new_real_evaluator_calls=0,
        original_evaluation_id=payload['evaluation_id'],original_binding=payload['binding'],expected_K=context['K'],verification=verification,
        source_references=sources,original_producer_code=payload['binding']['code_closure'],
        original_failed_consumer_sha256=json.loads(archive['CODE_BINDINGS.json'])['va_qks06/study.py'],processing_code=processing,
        original_capture_wall_seconds=old.get('wall_seconds') if old else None,original_evaluator_only_cost=None,
        cost_note='Old wall includes capture and failed processing, not separately metered evaluator time. New processing cost is separate.')
    reused=False
    if validated.exists():
        receipt=verify_receipt(read(validated));require(all(receipt.get(k)==v for k,v in base.items()),'RECOVERY_VALIDATED_CONFLICT');reused=True
    else:
        receipt=signed(dict(base,processed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),processing_wall_seconds=time.perf_counter()-started))
        storage.publish(validated,receipt)
    # The validated record is enough to finish after interrupted final publication.
    if result_path.exists():require(read(result_path)==receipt,'RECOVERY_FINAL_CONFLICT');reused=True
    else:storage.publish(result_path,receipt)
    return receipt,reused


def recover(plan_path,expected_plan_sha256,output):
    plan_path=Path(plan_path);body=plan_path.read_bytes();require(sha(body)==expected_plan_sha256,'RECOVERY_PLAN_HASH');plan=json.loads(body)
    processing=code_identity();require(processing==plan['processing_code'],'RECOVERY_PROCESSING_CODE_CHANGED')
    output=Path(output).resolve();allowed=Path(plan['task_output_root']).resolve()
    require(output.is_relative_to(allowed) and output!=allowed,'RECOVERY_DETACHED_OUTPUT_ROOT')
    require(len(plan['occurrences'])==len({r['occurrence_id'] for r in plan['occurrences']}),'RECOVERY_DUPLICATE_OCCURRENCE')
    for item in plan['occurrences']:
        key=item['occurrence_id'];require(key and '/' not in key and '\\' not in key and ':' not in key and key not in ('.','..'),'RECOVERY_OCCURRENCE_PATH')
        require(all(not output.is_relative_to(Path(s['path']).resolve().parent) for s in item['sources'].values()),'RECOVERY_OUTPUT_IS_SOURCE')
    archive=archive_files(plan['parent_archive']);output.mkdir(parents=True,exist_ok=True)
    binding=dict(schema=REVISION,plan_sha256=expected_plan_sha256,processing_identity=sha(raw(processing)),parent_archive_sha256=plan['parent_archive']['sha256'])
    storage.publish(output/'PROCESSING_BINDING.json',binding)
    rows=[];reused=0;processed=0
    for item in plan['occurrences']:
        try:
            row,was_reused=process_one(item,archive,output,processing,expected_plan_sha256)
            reused+=int(was_reused);processed+=int(row['status']=='ACCEPTED_SAVED_RETURN' and not was_reused)
        except Exception as exc:
            prior=item.get('original_accounting',{})
            row=signed(dict(schema=REVISION,occurrence_id=item['occurrence_id'],subject=item['subject'],profile=item['profile'],
                source_identity=sha(raw(item)),status='REJECTED_SAVED_RECORD',original_live_status='FAILED_OR_UNKNOWN',original_live_accepted=False,
                original_charged_occurrences=prior.get('charged_occurrences'),original_evaluator_invocations=prior.get('evaluator_invocations'),original_invocation_bounds=[1,1] if prior.get('evaluator_invocations')==1 else [0,1],new_real_evaluator_calls=0,prior_unmeasured_cost=None,
                processing_identity=sha(raw(processing)),error=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())))
            storage.publish(output/item['occurrence_id']/'REJECTION.json',row)
        rows.append(row)
    # Aggregate results use immutable original-occurrence rows, never a new charge.
    storage.publish(output/'RECOVERY_RESULTS.json',dict(schema=REVISION,records=rows))
    return dict(status='PASS_SAVED_RETURN_RECOVERY_SCOPED' if all(r['status']=='ACCEPTED_SAVED_RETURN' for r in rows) else 'INCOMPLETE_SAVED_RECOVERY',
        planned=len(rows),accepted=sum(r['status']=='ACCEPTED_SAVED_RETURN' for r in rows),rejected=sum(r['status']=='REJECTED_SAVED_RECORD' for r in rows),
        unknown=sum(r['status']=='UNKNOWN_MISSING_SAVED_RETURN' for r in rows),session_processed=processed,session_reused=reused,
        original_occurrences=len(rows),new_real_evaluator_calls=0,results_sha256=sha(raw(rows)),processing_identity=sha(raw(processing)))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan',type=Path,required=True);p.add_argument('--expected-plan-sha256',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();result=recover(a.plan,a.expected_plan_sha256,a.output);print(raw(result).decode(),end='')
    if result['status']!='PASS_SAVED_RETURN_RECOVERY_SCOPED':raise SystemExit(1)


if __name__=='__main__':main()
