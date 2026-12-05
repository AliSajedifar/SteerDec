"""Single-input authority/serialization adapter; frozen scientific code is imported.

No cohort registration, historical snapshot, partition reconstruction, provider,
candidate assessment or official evaluation occurs here.
"""
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from global_k54.common import read, raw, sha, digest, exact, require, now
from va.request_contract import REVISION as REQUEST_REVISION,EXPERIMENTS,validate_spec
from steerdec.direct_handle_focus import REVISION as OUTPUT_REVISION

VERSION='STEERDEC_GENERIC_SINGLE_INPUT_V1'
ORIGIN='CURRENT_SEALED_BASELINE_MAKER_OUTPUT'
FIELDS={'BASELINE.json':'baseline_sha256','CONSUMER_HANDOFF.json':'handoff_sha256',
 'SOURCE_FEATURES.json':'source_features_sha256','K_DECISION.json':'K_decision_sha256',
 'TERM_DECISIONS.json':'term_decisions_sha256'}

def authenticate(descriptor,base,run_id):
    descriptor,base=Path(descriptor).resolve(),Path(base).resolve()
    d=read(descriptor);seal=read(base/'FINAL_SEAL.json')
    require(d['schema']=='veriarch-java-b-input-v1' and d['baseline_required'] and d['chosen_k'] is None,'UNASSIGNED_ADMITTED_SOURCE')
    for n,v in read(descriptor.parent/'manifest.json')['members'].items():
        p=(descriptor.parent/n).resolve();require(p.is_relative_to(descriptor.parent),'SOURCE_PATH_BOUNDARY')
        require(p.stat().st_size==v['bytes'] and sha(p.read_bytes())==v['sha256'],'SOURCE_MEMBER:'+n)
    values={n:read(base/n) for n in FIELDS}
    require(seal['status']=='SEALED_BEFORE_EVALUATION','SEALED_BASELINE_REQUIRED')
    for n,field in FIELDS.items(): require(digest(values[n])==seal[field],'SEALED_OUTPUT_DRIFT:'+n)
    if (base/'BASELINE_EXPORT.json').exists():
        require(digest(read(base/'BASELINE_EXPORT.json'))==seal['export_sha256'],'EXPORT_SEAL')
    b,h,f=values['BASELINE.json'],values['CONSUMER_HANDOFF.json'],values['SOURCE_FEATURES.json']
    require(b['descriptor_sha256']==f['descriptor_sha256']==sha(descriptor.read_bytes()),'DESCRIPTOR_BASELINE_MISMATCH')
    require(b['source_binding']==f['source_binding']==d['scientific_binding']==h['provenance']['source_binding'],'SOURCE_BINDING')
    require(b['source_preparation_id']==f['input_id']==d['preparation_id'],'PREPARATION_ID')
    require(b['type_order']==f['type_ids']==h['configuration']['entity_ids'],'EXACT_TYPE_ORDER')
    require(b['type_order_sha256']==digest(b['type_order']) and b['source_features_sha256']==digest(f),'TYPE_FEATURE_BINDING')
    n,k=b['N'],b['chosen_K'];services=h['configuration']['service_ids'];owners=h['assignment']
    require(n==f['N']==h['N']==len(b['type_order']) and len(set(b['type_order']))==n,'TYPE_COVERAGE')
    require(k==b['occupied_K']==h['chosen_K']==h['occupied_K']==h['configuration']['num_services']==len(services),'OCCUPIED_K')
    require(services==[f'S{i:02d}' for i in range(1,k+1)],'MAKER_LABELS')
    require(len(owners)==n and [r['entity_id'] for r in owners]==b['type_order'],'LABELLED_TYPE_AXIS')
    require([services.index(r['service_id']) for r in owners]==b['canonical_assignment'],'LOSSLESS_LABELLED_ROUNDTRIP')
    require(digest(b['canonical_assignment'])==b['canonical_partition_hash']==h['canonical_partition_hash']==seal['canonical_partition_hash'],'PARTITION_BINDING')
    counts=Counter(r['service_id'] for r in owners)
    require(set(counts)==set(services) and min(counts.values())>0 and max(counts.values())<=n//2,'NATIVE_MASS_BOUNDS')
    require([counts[s] for s in services]==b['sizes_in_service_order'],'SERVICE_COUNTS')
    producer=base.parent;model=read(producer/'MODEL_IDENTITY.json');dispatch=read(producer/'DISPATCH_FREEZE.json');barrier=read(producer/'ALL_OUTPUTS_SEALED.json')
    require(b['model_identity_sha256']==digest(model)==dispatch['model_identity_sha256'],'ACTUAL_MAKER_MODEL_BINDING')
    require(dispatch['all_dispatch_namespaces_initially_empty'] and not dispatch['historical_results_opened'],'MAKER_DISPATCH_PROVENANCE')
    require(barrier['status']=='COMPLETE' and barrier['seals'][run_id]==seal,'PRODUCER_COMPLETION_SEAL')
    require(any(r['run_id']==run_id for r in dispatch['runs']),'ACTUAL_MAKER_RUN_ID')
    require(dispatch['created_UTC']<=seal['sealed_UTC']<=barrier['completed_UTC'],'PRODUCER_TIME_CHAIN')
    return dict(descriptor=descriptor,d=d,base=base,b=b,h=h,f=f,seal=seal,dispatch=dispatch,barrier=barrier)

def validate_registration(reg):
    require(reg['version']==VERSION and reg['origin']==ORIGIN,'SINGLE_INPUT_REGISTRATION')
    a=authenticate(reg['descriptor'],reg['baseline'],reg['baseline_run_id'])
    plan=read(Path(reg['plan']));require(digest(plan)==reg['plan_sha256'] and plan['version']==VERSION,'SINGLE_INPUT_PLAN')
    release=Path(reg['release'])
    require(sha((release/'metadata/RELEASE_IDENTITIES.json').read_bytes())==plan['release_manifest_sha256'],'REGISTERED_RELEASE')
    for name,value in plan['bridge_files'].items():
        require(Path(name).name==name and sha((Path(__file__).parent/name).read_bytes())==value,'REGISTERED_BRIDGE:'+name)
    require(plan['mode'] in ('FRESH_RAW_COMPOSITE','SAVED_BINDING_ONLY','SAVED_BASELINE_OPTIMIZER_SMOKE') and plan['source_fallback_v2']==plan['experimental_repair']=='OFF','DECLARED_MODE_AND_FLAGS')
    validate_spec(plan)
    if plan['mode']=='SAVED_BASELINE_OPTIMIZER_SMOKE':
        require(a['b']['N']==25 and a['b']['chosen_K']==5 and a['b']['sizes_in_service_order']==[4,9,5,2,5], 'AUTHORIZED_SMOKE_BASELINE')
        require(sha(a['descriptor'].read_bytes())==plan['saved_descriptor_sha256'] and digest(a['seal'])==plan['saved_seal_sha256'], 'AUTHORIZED_SAVED_INPUT')
    if plan['mode']=='FRESH_RAW_COMPOSITE':
        require(plan['created_UTC']<=a['dispatch']['created_UTC'],'PROSPECTIVE_SINGLE_INPUT_PLAN')
        completion=read(Path(reg['completion_status']))
        require(completion['status']=='BASELINE_SEALED_SUCCESS' and completion['completion']['seal_sha256']==digest(a['seal']),'V1_3_ACTUAL_COMPLETION')
        require(a['barrier']['run_count']==a['barrier']['final_baselines']==1,'ONE_FRESH_BASELINE')
    require(digest(a['seal'])==reg['seal_sha256'] and sha(a['descriptor'].read_bytes())==reg['descriptor_sha256'],'REGISTRATION_CURRENT_INPUT')
    study=Path(reg['study']);bound=read(study/'native/bind.json');receipt=read(study/'native/bind-receipt.json');request=read(study/'NATIVE_REQUEST.json')
    require(sha((study/'native/bind.json').read_bytes())==reg['bind_sha256']==receipt['output_sha256'],'ACTUAL_BIND_BYTES')
    require(receipt['returncode']==0 and receipt['descriptor_sha256']==reg['descriptor_sha256'],'ACTUAL_CONSUMER_RECEIPT')
    snapshot=bound['snapshot'];inp=snapshot['input'];state=inp['original']['parent'];cfg=inp['original']['context']['configuration']
    published=lambda role:read(a['descriptor'].parent/a['d']['roles'][role])
    want=deepcopy(published('context')['configuration'])
    require(want['constraints']==a['h']['configuration']['constraints']==[],'UNCHANGED_CONSTRAINTS')
    want.update(service_ids=a['h']['configuration']['service_ids'],num_services=a['b']['chosen_K'])
    require(cfg==want==request['configuration'] and state['assignments']==request['assignment']==a['h']['assignment'],'EXACT_OWNER_CONFIGURATION_BIND')
    require(bound['used_budgets']==dict(starts=0,scans=0,rounds=0,commits=0,movements=0) and not snapshot['own_records'],'ZERO_OWN_WORK')
    require(snapshot['start']['inherited_movements']==snapshot['start']['inherited_recorded_attempts']==0 and snapshot['start']['inherited_confirmed_state_ids']==[state['state_id']] and inp['original']['seen_state_ids']==[state['state_id']],'ZERO_INHERITED_WORK')
    require(inp['original']['source_cards']==published('cards'),'ORIGINAL_CARDS_UNCHANGED')
    for actual,expected,excluded in (
      (inp['original']['context'],published('context'),{'configuration','context_id','evidence_sha256'}),
      (inp['weighted_graph'],published('weighted_graph'),{'configuration','old_context_id','old_evidence_sha256'}),
      (bound['metric_view'],published('metric_view'),{'configuration','binding','evaluation_view_id'})):
        require({k:v for k,v in actual.items() if k not in excluded}=={k:v for k,v in expected.items() if k not in excluded},'UNCHANGED_SOURCE_GRAPH')
    from steerdec.v3_turbomq import fingerprint
    require(snapshot['start']['original_arm_binding']['input_hash']==fingerprint(inp),'NATIVE_INPUT_FINGERPRINT')
    return a,bound,plan

def validate_authority(m,source):
    source=Path(source);path=source/'pair_data/SINGLE_REGISTRATION.json'
    require(m['live_adapter']==VERSION and sha(path.read_bytes())==m['single_registration_sha256'],'SINGLE_INPUT_AUTHORITY')
    reg=read(path);a,bound,plan=validate_registration(reg);auth=m['r2_execution_authority'];spec=m['run_spec']
    require(m['project_order']==[a['d']['subject_id']] and len(m['arms'])==1,'ONE_DESCRIPTOR_SUBJECT')
    require(auth['scope']=='STEERDEC-FRESH-B-INTEGRATION-1' and auth['authorization']==VERSION and auth['run_id']==m['campaign']==plan['run_id'] and auth['input_id']==m['descriptor_input_id']==a['d']['preparation_id'],'NEW_TRUTHFUL_AUTHORITY')
    require(auth['single_arm'] and m['maximum_new_project_starts']==45 and auth['plan_sha256']==digest(plan),'ONE_ARM_BUDGET')
    from va.budgeted_history import VIEW
    require(spec['view']==spec['history_policy']==VIEW and spec['initial_history']=='ZERO' and spec['endpoint_rule']=='LAST_CONFIRMED_NO_METRIC_SELECTION' and spec['seed']==1730,'FROZEN_EXECUTION_RULES')
    validate_spec(spec)
    require(spec['request_contract']==plan['request_contract'] and m['focus_output_revision']==OUTPUT_REVISION,'EXPLICIT_DEFAULT_REQUEST_CONTRACT')
    require(spec['dispatch_authorized']==(plan['mode'] in ('FRESH_RAW_COMPOSITE','SAVED_BASELINE_OPTIMIZER_SMOKE')),'EXPLICIT_DISPATCH_AUTHORITY')
    cap=max(220,41*(a['b']['chosen_K']-1))
    require(m['budgets']['candidate_rows']==m['budgets']['candidate_rows_per_assessment']==m['effective_profile']['candidate_rows']==cap,'DYNAMIC_K_CAPACITY')
    require(m['arms'][0]['k']==a['b']['chosen_K'],'SEALED_K')
    template=read(Path(reg['release'])/'metadata/R2_TEMPLATE.json')
    for field in ('budgets','effective_profile'):
        expected=deepcopy(template[field]);expected['candidate_rows']=cap
        if field=='budgets':expected['candidate_rows_per_assessment']=cap
        require(m[field]==expected,'FROZEN_NATIVE_LIMITS:'+field)
    from r2_pair.baseline import check_manifest
    check_manifest(m,source)
    return reg,a,bound

@contextmanager
def adapter_scope():
    """Scoped initial-observation/report adapters only; restored on every exit."""
    from r2_pair import baseline,native_export
    from steerdec import final_reference
    old=baseline.observation;publish=native_export.publish;policy=final_reference.SCHEDULE
    def observation(m,row,artifact,source,role='B4'):
        if m.get('live_adapter')!=VERSION:return old(m,row,artifact,source,role)
        reg,a,bound=validate_authority(m,source)
        if role=='FQN_K':return dict(status='UNAVAILABLE_NOT_REQUESTED',observation=None,Q=None)
        saved=read(Path(source)/'pair_data/METRICS.jsonl')
        require(role=='B4' and artifact['snapshot']==bound['snapshot'] and saved['state']==bound['snapshot']['input']['original']['parent'] and saved['Q']['exact']==bound['snapshot']['start']['parent_Q'],'CURRENT_BIND_INITIAL_Q')
        return dict(status='LEGACY_OBSERVATION_NOT_REQUESTED',observation=None,Q=saved['Q'],role=role,origin=ORIGIN)
    def report(members,audit,*args,**kwargs):
        if audit.get('campaign_manifest',{}).get('live_adapter')==VERSION:
            members=dict(members);members['REPORT.md']=members['REPORT.md'].replace(b'Task66: one fresh Baseline Maker v1 output',b'Generic single-input: one fresh Baseline Maker v1 output')
        return publish(members,audit,*args,**kwargs)
    baseline.observation=observation;native_export.publish=report
    try:yield
    finally:baseline.observation=old;native_export.publish=publish;final_reference.SCHEDULE=policy

def checked_load(m,row,source):
    validate_authority(m,source)
    from r2_pair.loader import campaign,load_arm
    # Frozen code directories are symlinked into this input root. The original
    # loader verifies every declared code byte and all ordinary manifest guards.
    require(campaign(Path(source))==m,'ORIGINAL_LOADER_MANIFEST')
    return load_arm(m,row,Path(source))

def prepare(descriptor,base,run_id,study,release,plan_path,completion_status=None):
    study,release=Path(study).resolve(),Path(release).resolve();code=release/'code'
    require(not study.exists(),'FRESH_BIND_NAMESPACE');study.mkdir(parents=True)
    a=authenticate(descriptor,base,run_id);plan=read(Path(plan_path));subject=a['d']['subject_id']
    cfg=deepcopy(read(a['descriptor'].parent/a['d']['roles']['context'])['configuration'])
    require(cfg['entity_ids']==a['h']['configuration']['entity_ids'] and cfg['constraints']==a['h']['configuration']['constraints']==[],'ADMITTED_CONFIGURATION')
    cfg.update(service_ids=a['h']['configuration']['service_ids'],num_services=a['b']['chosen_K'])
    request=dict(configuration=cfg,assignment=a['h']['assignment']);exact(study/'NATIVE_REQUEST.json',request)
    from va.receiver import invoke
    bound,receipt=invoke(a['descriptor'],study/'native','bind',runtime_root=code/'consumer_runtime',**request)
    reg=dict(version=VERSION,origin=ORIGIN,descriptor=str(a['descriptor']),baseline=str(a['base']),baseline_run_id=run_id,
      study=str(study),release=str(release),plan=str(Path(plan_path).resolve()),plan_sha256=digest(plan),
      completion_status=None if completion_status is None else str(Path(completion_status).resolve()),
      seal_sha256=digest(a['seal']),descriptor_sha256=sha(a['descriptor'].read_bytes()),bind_sha256=receipt['output_sha256'])
    validate_registration(reg)
    # This ordinary route selects validated atomic components, one displayed handle each.
    from steerdec.pilot_contracts import PilotConfig
    native_config=PilotConfig.from_dict(bound['snapshot']['input']['original']['context']['configuration'])
    required=read(release/'metadata/R2_TEMPLATE.json')['effective_profile']['focus_components']
    require(len(native_config.components)>=required,
      f'NATIVE_NOT_APPLICABLE: ordinary focus requires {required} selectable components; got {len(native_config.components)}; sealed Maker baseline retained; native optimization not started')
    exact(study/'REGISTRATION.json',reg)
    snapshot=bound['snapshot'];inp=snapshot['input'];state=inp['original']['parent'];k=a['b']['chosen_K'];q=snapshot['start']['parent_Q']
    source=study/'input';data=source/'pair_data'
    envelope=dict(origin=ORIGIN,project=subject,k=k,validated_state=state,validated_configuration=cfg,lineage=reg)
    envelope['record_hash']=digest(envelope);exact(data/'P0.jsonl',envelope);exact(data/'SINGLE_REGISTRATION.json',reg)
    exact(data/'METRICS.jsonl',dict(project=subject,role='B4',status='VALID',state=state,configuration=cfg,Q=dict(exact=q),observation=None,origin=ORIGIN))
    exact(data/'OBSERVATION_RECEIPT.json',dict(origin='CURRENT_CONSUMER_BIND_Q_ONLY_NO_OFFICIAL_EVALUATION',registration_sha256=digest(reg),native_snapshot_sha256=digest(snapshot)))
    exact(data/'BOUNDARY_SIDECAR.json',dict(projects={subject:dict(status='NOT_APPLICABLE',reason='No boundary annotations supplied')}))
    from steerdec.pilot_replication import FORMULA_PROFILE
    view=deepcopy(bound['metric_view']);view['coverage']=dict(enriched=view['coverage'])
    view.update(source_revision=a['d']['scientific_binding']['commit'],source_binding=a['d']['scientific_binding'],formula_profile=FORMULA_PROFILE,
      implementation={n:sha((code/'steerdec'/n).read_bytes()) for n in ('postrun_evaluation.py','pilot_replication.py','pilot_contracts.py')})
    member='pair_data/CURRENT_ARM.json';exact(source/member,dict(bound,arm='B4',metric_view=view))
    row=dict(project=subject,arm='B4',arm_id=subject+'--single',member=member,sha256=sha((source/member).read_bytes()),k=k,state_id=state['state_id'],record_hash=envelope['record_hash'],
      graph_payload_sha256=digest({n:v for n,v in inp['weighted_graph'].items() if n not in ('configuration','old_evidence_sha256')}),
      directed_sha256=digest({n:view[n] for n in ('calls','coverage','source_revision','source_binding','formula_profile','implementation')}),source_cards_sha256=digest(inp['original']['source_cards']))
    template=read(release/'metadata/R2_TEMPLATE.json');frozen=read(release/'metadata/RELEASE_IDENTITIES.json')
    m={n:deepcopy(template[n]) for n in ('budgets','effective_profile','engine_mode','engineering_extension','engineering_revision','infrastructure_plan','maximum_new_project_starts')}
    from va.budgeted_history import VIEW
    m.update(campaign=plan['run_id'],outer_campaign=VERSION,live_adapter=VERSION,comparison_role='BASELINE_MAKER_V1_P0',
      arms=[row],project_order=[subject],descriptor_input_id=a['d']['preparation_id'],maintenance_stage_only=False,default_enabled=False,
      experiment=VERSION,baseline_labels='EXACT_CURRENT_MAKER_LABELLED_OWNERS',focus_output_revision=OUTPUT_REVISION,
      run_spec=dict(P0_origin=ORIGIN,view=VIEW,history_policy=VIEW,endpoint_rule='LAST_CONFIRMED_NO_METRIC_SELECTION',
        dispatch_authorized=plan['mode'] in ('FRESH_RAW_COMPOSITE','SAVED_BASELINE_OPTIMIZER_SMOKE'),seed=1730,initial_history='ZERO',request_contract=REQUEST_REVISION,optimizer_experiments=EXPERIMENTS),
      r2_execution_authority=dict(scope='STEERDEC-FRESH-B-INTEGRATION-1',authorization=VERSION,run_id=plan['run_id'],
        input_id=a['d']['preparation_id'],single_arm=True,plan_sha256=digest(plan)))
    cap=max(220,41*(k-1));m['budgets'].update(candidate_rows=cap,candidate_rows_per_assessment=cap);m['effective_profile']['candidate_rows']=cap
    for field,prefixes in [('engine_sources',('code/steerdec/',)),('maintenance_sources',('code/r2_pair/','code/va/')),('b6_sources',('code/b6_q25_rc1/',))]:
        m[field]={n.removeprefix('code/'):h for n,h in frozen['files'].items() if n.startswith(prefixes)}
    for directory in ('steerdec','r2_pair','va','b6_q25_rc1'):(source/directory).symlink_to(code/directory,target_is_directory=True)
    for field,name in [('p0_sha256','P0.jsonl'),('initial_metrics_sha256','METRICS.jsonl'),('observation_receipt_sha256','OBSERVATION_RECEIPT.json'),('boundary_sidecar_sha256','BOUNDARY_SIDECAR.json'),('single_registration_sha256','SINGLE_REGISTRATION.json')]:m[field]=sha((data/name).read_bytes())
    exact(data/'R2_SETTINGS.json',read(code/'pair_data/R2_SETTINGS.json'));exact(data/'CAMPAIGN.json',m)
    with adapter_scope():
        bundle,cold=checked_load(m,row,source)
        from steerdec.verifier_refinement import fresh_state
        fresh=fresh_state(bundle);p=fresh['projects'][subject]
        require(p['status']=='READY' and not p['rounds'] and not p['assessments'] and not fresh['tables'],'COLD_READY')
        require(all(p[n]==0 for n in ('edits','new_starts','fresh_scans','commits','inherited_movements','inherited_attempts','inherited_history_events','inherited_revisions')),'ZERO_NATIVE_COUNTERS')
        require(cold['Q_fixed_state_verification']==q and cold['zero_used'],'NATIVE_INITIAL_Q_MATCH')
    result=dict(status='READY',subject=subject,N=a['b']['N'],K=k,candidate_rows=cap,baseline_run_id=run_id,
      baseline_partition_sha256=a['b']['canonical_partition_hash'],initial_state_id=state['state_id'],initial_Q=q,
      cold=cold,source_binding=a['d']['scientific_binding'],provider_calls=0,candidate_assessments=0,official_evaluations=0,
      zero_native_history_tables=True,original_consumer_rebound=True,registration_sha256=digest(reg))
    exact(study/'BINDING_CHECK.json',result)
    return m,source,a,result
