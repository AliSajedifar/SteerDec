"""Prospective Task43 I/O adapter around sealed B6 and the unchanged R2 engine."""
from copy import deepcopy
from pathlib import Path
import json
import time
import uuid
import zipfile
from va.common import ROOT, raw, read, sha, require, exact, save
from . import sealed_b6
from .external_report import endpoint, evaluator_closure, ENDPOINT_RULE

CAMPAIGN = 'VA-B6-R2-END-TO-END-10-43'
PROFILE = 'B6_Q25_K_BEHAVIOR_EVIDENCE_V1'
VERSION = 'TASK43_SEALED_B6_LIVE_V1'


def register_original(baseline, descriptor, subject, output, durable):
    """Retain the producer's original records, without another consumer bind."""
    baseline=Path(baseline);durable=Path(durable);cell=subject+'__fresh'
    origin=read(baseline.parent/'TASK43_SUBJECT.json')
    require(origin['campaign_id']==CAMPAIGN and origin['subject']==subject
            and origin['baseline_profile']==PROFILE,'TASK43_PROSPECTIVE_SUBJECT_ORIGIN')
    state=read(baseline/'CAMPAIGN.json')
    require(state['fresh_only'] and state['subject']==subject and state['profile']==PROFILE
            and state['seed']==1730 and state['cells'][cell]['delivered'], 'TASK43_NEW_BASELINE_REQUIRED')
    require(len(state['binds'])==len(state['evaluations'])==1 and not state['selections'], 'TASK43_ONE_BASELINE_OCCURRENCE')
    prefix='cells/'+cell+'/'
    roles=dict(final='candidates/'+cell+'/FINAL.json',p0=prefix+'P0.json',seal=prefix+'SEAL.json',
        consumer=prefix+'consumer/RAW_RETURN.json',consumer_request=prefix+'consumer/REQUEST.json',
        request=prefix+'evaluation/REQUEST.json',payload=prefix+'evaluation/RAW.json',
        accepted=prefix+'evaluation/ACCEPTED.json',evidence='inputs/'+subject+'/EVIDENCE.json',
        input_identity='inputs/'+subject+'/AUTHENTICATED.json')
    records={k:read(baseline/n) for k,n in roles.items()}
    objects={}
    for k,n in roles.items():
        b=(baseline/n).read_bytes()
        require(b==raw(records[k]) and (durable/n).read_bytes()==b,'TASK43_ORIGINAL_DURABLE_COPY:'+n)
        objects[k]=dict(member=n,sha256=sha(b),bytes=len(b),original_path=str(baseline/n),durable_path=str(durable/n))
    receipt=sealed_b6.validate(records,descriptor,subject)
    provenance=dict(campaign_id=CAMPAIGN,kind='ORIGINAL_DIRECT_PRODUCER_RECORDS',cell=cell,
        baseline_root=str(baseline),durable_root=str(durable),objects=objects,
        baseline_campaign_sha256=sha((baseline/'CAMPAIGN.json').read_bytes()),
        baseline_costs='Charged by original baseline ledger; never charged as R2')
    receipt['external']['sources']=provenance
    value=dict(version=sealed_b6.VERSION,origin=sealed_b6.ORIGIN,subject=subject,
        descriptor=str(Path(descriptor).resolve()),provenance=provenance,records=records,
        static_receipt=receipt,status=sealed_b6.STATUS)
    exact(output,value)
    return value


def validate_authority(m,source):
    a=m.get('r2_execution_authority') or {};spec=m.get('run_spec') or {}
    require(m.get('live_adapter')==VERSION and m.get('maintenance_stage_only') is False
            and m.get('comparison_role')==sealed_b6.ORIGIN and m.get('outer_campaign')==CAMPAIGN,
            'TASK43_EXPLICIT_LIVE_MANIFEST')
    require(a.get('scope')=='STEERDEC-FRESH-B-INTEGRATION-1' and a.get('authorization')==CAMPAIGN
            and a.get('run_id')==m['campaign'] and a.get('input_id')==m['descriptor_input_id']
            and a.get('single_arm') is True and a.get('baseline_profile')==PROFILE,
            'TASK43_LIVE_AUTHORITY')
    from va.budgeted_history import VIEW
    require(spec.get('dispatch_authorized') is True and spec.get('view')==VIEW
            and spec.get('history_policy')==VIEW and spec.get('endpoint_rule')==ENDPOINT_RULE
            and spec.get('seed')==1730 and spec.get('initial_history')=='ZERO', 'TASK43_LIVE_SPEC')
    regpath=Path(source)/'pair_data/SEALED_B6_REGISTRATION.json'
    require(sha(regpath.read_bytes())==m['sealed_registration_sha256'],'TASK43_REGISTRATION_BINDING')
    reg=sealed_b6.registration(regpath)
    require(reg['provenance']['campaign_id']==CAMPAIGN and reg['records']['p0']['cell']['profile']==PROFILE
            and m['project_order']==[reg['subject']] and len(m['arms'])==1
            and a['original_p0_sha256']==reg['provenance']['objects']['p0']['sha256'], 'TASK43_ORIGINAL_P0_AUTHORITY')
    return reg


def prepare_live(registration, study, plan_path):
    """Keep the offline preparation immutable; create a separate live manifest."""
    study=Path(study);source=study/'live';stage=study/'offline'
    if (source/'pair_data/CAMPAIGN.json').exists():
        from .loader import campaign
        m=campaign(source,code_source=ROOT);validate_authority(m,source);return m,source
    if not stage.exists():sealed_b6.prepare(registration,stage)
    from .maintenance import offline_only
    with offline_only():receipt=sealed_b6.qualify(stage)
    old=read(stage/'pair_data/CAMPAIGN.json');reg=sealed_b6.registration(registration)
    from .loader import load_arm
    try:load_arm(old,old['arms'][0],stage)
    except ValueError as exc:require(str(exc)=='MAINTENANCE_STAGE_ONLY_NO_DISPATCH','TASK43_OFFLINE_GUARD_ERROR')
    else:raise ValueError('TASK43_OFFLINE_GUARD_BROKEN')
    plan=read(plan_path);subject=reg['subject'];row=next(r for r in plan['schedule'] if r['subject']==subject)
    require(plan['campaign_id']==CAMPAIGN and plan['method']['baseline_profile']==PROFILE
            and row['baseline_attempts']==row['r2_arms']==1 and row['r2_model_start_ceiling']==45,'TASK43_PLAN')
    for p in (stage/'pair_data').iterdir():
        if p.name!='CAMPAIGN.json':
            dest=source/'pair_data'/p.name;dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.exists():require(dest.read_bytes()==p.read_bytes(),'TASK43_HANDOFF_BYTES')
            else:dest.write_bytes(p.read_bytes())
    m=deepcopy(old);m.pop('data_only_adapter',None)
    m.update(campaign=CAMPAIGN+'--'+subject,outer_campaign=CAMPAIGN,live_adapter=VERSION,
        maintenance_stage_only=False,default_enabled=False,R2_status='AUTHORIZED_NOT_STARTED',
        experiment=CAMPAIGN,description='Fresh behavior-informed sealed B6 P0 followed by fixed-K R2',
        baseline_labels='ORIGINAL_B6_CATALOG_LABELS',focus_output_revision='six-distinct-count-tree-v2',
        lineage=dict(origin=sealed_b6.ORIGIN,campaign_id=CAMPAIGN,baseline_profile=PROFILE,
                     original_p0_sha256=reg['provenance']['objects']['p0']['sha256']),
        r2_execution_authority=dict(scope='STEERDEC-FRESH-B-INTEGRATION-1',authorization=CAMPAIGN,
            run_id=CAMPAIGN+'--'+subject,input_id=old['descriptor_input_id'],single_arm=True,
            baseline_profile=PROFILE,original_p0_sha256=reg['provenance']['objects']['p0']['sha256'],
            run_plan_sha256=sha(Path(plan_path).read_bytes())))
    m['run_spec'].update(dispatch_authorized=True,seed=1730,initial_history='ZERO',baseline_profile=PROFILE)
    exact(source/'pair_data/CAMPAIGN.json',m)
    from .loader import campaign
    checked=campaign(source,code_source=ROOT);bundle,cold=load_arm(checked,checked['arms'][0],source)
    require(cold['zero_used'] and cold['state_id']==receipt['state_id'],'TASK43_EXACT_COLD_IMPORT')
    exact(study/'LIVE_HANDOFF_RECEIPT.json',dict(status='PASS',offline_guard='PRESERVED',
        offline_manifest_sha256=sha((stage/'pair_data/CAMPAIGN.json').read_bytes()),
        live_manifest_sha256=sha((source/'pair_data/CAMPAIGN.json').read_bytes()),cold_import=cold,
        original_snapshot_sha256=reg['static_receipt']['snapshot_sha256'],generations=0,scans=0,binds=0,evaluations=0))
    return m,source


def evaluate_endpoint(m, source, study, result):
    reg=validate_authority(m,source);records=reg['records'];subject=reg['subject']
    with zipfile.ZipFile(result['review']['path']) as z:
        states=[json.loads(l) for l in z.read('STATES.jsonl').splitlines()]
    retained=[r for r in states if r.get('retained_endpoint') and r.get('endpoint_available')]
    require(len(retained)<=1,'TASK43_UNIQUE_ENDPOINT')
    initial=dict(reg['static_receipt']['external'],evaluation_status='EXECUTED_FRESH_THIS_CAMPAIGN')
    if not retained:
        value=dict(initial=initial,endpoint=None,status='CONFIRMED_ENDPOINT_UNAVAILABLE')
        exact(study/'EXTERNAL_ENDPOINTS.json',value);return value
    end=retained[0];state=end['state'];p0=records['p0']['validated_state'];arm=result['arms'][0]
    require(len(set(r['service_id'] for r in state['assignments']))==initial['K'],'TASK43_FIXED_K')
    from va import external_eval
    from va_struct_core import metric_contract
    ev=external_eval.evidence(reg['descriptor']);closure=evaluator_closure()
    folder=Path(study)/'endpoint_evaluation'
    if state==p0:
        request,payload,accepted=(records[k] for k in ('request','payload','accepted'))
        status='REUSED_EXACT_THIS_CAMPAIGN_P0'
    else:
        parent=sha(raw(dict(campaign=m['campaign'],state=state,initial_state_id=p0['state_id'],
                            arm_input_sha256=m['arms'][0]['sha256'])))
        context=metric_contract.from_membership(ev,state['assignments'],state_id=state['state_id'],
            parent=parent,condition=m['campaign']+':LAST_CONFIRMED',code_closure=closure,K=initial['K'])
        request=dict(context=context,assignments=state['assignments']);exact(folder/'REQUEST.json',request)
        reservation=folder/'RESERVED.json'
        if reservation.exists():
            require((folder/'RAW.json').exists(),'UNKNOWN_ENDPOINT_EVALUATION_NO_RETRY')
            payload=read(folder/'RAW.json')
        else:
            exact(reservation,dict(started=time.time(),request_sha256=sha(raw(request))))
            payload=external_eval.measure(ev,state['assignments'],state_id=state['state_id'],parent=parent,
                                         condition=context['binding']['condition'])
            exact(folder/'RAW.json',payload)
            exact(folder/'RETURNED.json',dict(ended=time.time(),raw_sha256=sha(raw(payload))))
        accepted=metric_contract.validate(payload,context);exact(folder/'ACCEPTED.json',accepted)
        status='EXECUTED_NEW_CONFIRMED_ENDPOINT'
    final=endpoint(subject=subject,role='LAST_CONFIRMED',state=state,request=request,payload=payload,
        accepted=accepted,evidence=ev,closure=closure,p0_origin=sealed_b6.ORIGIN,
        terminal_status=arm['status'],stop_reason=arm.get('stop'),q_exact=end['Q']['exact'],
        evaluation_status=status,sources=dict(campaign_id=CAMPAIGN,original_p0=reg['provenance']['objects']['p0']))
    require(not final['contradictions'],'TASK43_EXTERNAL_CONTRADICTION')
    value=dict(initial=initial,endpoint=final,endpoint_state=state,status='MEASURED',r2=arm)
    exact(study/'EXTERNAL_ENDPOINTS.json',value);return value


def run(registration, study, plan, runtime, *, resume=False):
    study=Path(study);m,source=prepare_live(registration,study,plan)
    marker=study/'R2_ENTRY.json';result_path=study/'R2_RESULT.json'
    if result_path.exists():
        result=read(result_path)
        if not (study/'EXTERNAL_ENDPOINTS.json').exists():evaluate_endpoint(m,source,study,result)
        return result
    require(not marker.exists() or resume,'TASK43_EXPLICIT_SAME_ARM_RESUME')
    if marker.exists() and not any((study/'r2/arms').glob('*/campaign.jsonl')):
        require(not (study/'r2/PAIR.json').exists(),'TASK43_R2_ENTRY_WITHOUT_JOURNAL_INSPECT_BEFORE_RESUME')
    from va.evidence import assemble
    from va.budgeted_history import VIEW
    from va.channel import bind,reset,NativeGate,focus_language
    reg=validate_authority(m,source);e=assemble(reg['descriptor'],view=VIEW)
    exact(study/'MODEL_EVIDENCE.json',e)
    token=bind(e)
    try:
        def provider():
            from .cli import provider as maintained
            invocation=study/'infrastructure/invocations'/uuid.uuid4().hex
            invocation.mkdir(parents=True,exist_ok=False)
            exact(invocation/'INVOCATION.json',dict(campaign=m['campaign'],directory=str(invocation),
                source_manifest_sha256=sha(raw(m)),scientific_budget_reset=False))
            resources=maintained(Path(runtime),invocation)
            client,accounting,native,close=resources[:4]
            try:gate=NativeGate(focus_language().NativeGate(native.converter,native.vocabulary,invocation/'native-focus'))
            except BaseException:close();raise
            return client,accounting,gate,close
        exact(marker,dict(campaign=m['campaign'],manifest_sha256=sha(raw(m))))
        from .runner import run_pair
        result=run_pair(m,study/'r2',resume=(study/'r2/PAIR.json').exists(),provider_factory=provider,source=source)
        exact(result_path,result)
    finally:reset(token)
    evaluate_endpoint(m,source,study,result)
    return result
