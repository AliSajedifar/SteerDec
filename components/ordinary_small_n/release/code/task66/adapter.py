"""Prospective Baseline Maker v1 -> existing R2 integration, with no kernel changes."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
import json,time
from global_k54.common import read,raw,sha,digest,save,exact,require,now
from va.common import ROOT

VERSION='TASK66_BASELINE_MAKER_LIVE_V1'
ORIGIN='BASELINE_MAKER_V1_P0'
CAMPAIGN='VA-TASK66-FRESH-MAKER-R2-10-V1'

from va.receiver import original_text_digest

def verify_freeze(root):
 root=Path(root);original=read(root/'metadata/TASK66_FREEZE.json');f=deepcopy(original)
 amendment_path=root/'metadata/TASK66_INTEGRATION_AMENDMENT.json'
 if amendment_path.exists():
  amendment=read(amendment_path)
  require(amendment['kind']=='NORMALIZED_NATIVE_LEGACY_FINGERPRINT_READBACK' and amendment['base_freeze_sha256']==digest(original),'TASK66_AMENDMENT_ANCHOR')
  allowed={'code/task66/adapter.py','code/task66/campaign.py'}
  require(set(amendment['replacement_sha256'])==set(amendment['original_sha256'])==allowed and all(original['files'][n]==h for n,h in amendment['original_sha256'].items()),'TASK66_ADAPTER_ONLY_AMENDMENT')
  barrier=read(Path(amendment['durable_root'])/'baselines/ALL_OUTPUTS_SEALED.json')
  require(digest(barrier)==amendment['baseline_barrier_sha256'] and barrier['final_baselines']==barrier['run_count']==10,'TASK66_PRESERVED_SEALED_BASELINES')
  f.update(files={**original['files'],**amendment['replacement_sha256']},base_freeze_sha256=digest(original),integration_amendment_sha256=digest(amendment),integration_amended_UTC=amendment['created_UTC'])
 for n,h in f['files'].items():require(sha((root/n).read_bytes())==h,'TASK66_FROZEN_FILE:'+n)
 plan=read(root/'metadata/TASK66_PLAN.json')
 require(plan['campaign_id']==CAMPAIGN and plan['baseline_attempts_per_subject']==plan['R2_arms_per_subject']==1,'TASK66_PLAN')
 require(plan['R2_limits']==dict(starts=45,scan_entries=45,rounds=15,commits=15,movements=15,focus_components=6,native_excluded_sets=10,candidate_rows='max(220,41*(K-1))'),'TASK66_FIXED_BUDGETS')
 return plan,f

def authenticate_descriptor(descriptor,subject,root):
 descriptor=Path(descriptor);d=read(descriptor);row=next(r for r in read(root/'metadata/COHORT66.json') if r['subject']==subject)
 require(sha(descriptor.read_bytes())==row['descriptor_sha256'] and d['scientific_binding']==row['scientific_source_binding'] and d['preparation_id']==row['preparation_id'],'TASK66_EXACT_SOURCE')
 require(d['baseline_required'] and d['chosen_k'] is None,'TASK66_UNASSIGNED_DESCRIPTOR')
 for n,v in read(descriptor.parent/'manifest.json')['members'].items():
  p=(descriptor.parent/n).resolve();require(p.is_relative_to(descriptor.parent.resolve()),'TASK66_SAFE_MEMBER');b=p.read_bytes()
  require(len(b)==v['bytes'] and sha(b)==v['sha256'],'TASK66_SOURCE_MEMBER:'+n)
 return d

def validate_registration(reg):
 require(reg['version']==VERSION and reg['origin']==ORIGIN and reg['campaign_id']==CAMPAIGN,'TASK66_REGISTRATION_SCHEMA')
 root=Path(reg['release_root']);plan,freeze=verify_freeze(root)
 require(reg['plan_sha256']==digest(plan) and reg['freeze_sha256']==digest(freeze),'TASK66_PROSPECTIVE_AUTHORITY')
 d=authenticate_descriptor(reg['descriptor'],reg['subject'],root)
 base=Path(reg['baseline_root']);b=read(base/'BASELINE.json');h=read(base/'CONSUMER_HANDOFF.json');seal=read(base/'FINAL_SEAL.json')
 require(digest(b)==seal['baseline_sha256']==reg['baseline_sha256'] and digest(h)==seal['handoff_sha256'],'TASK66_SEALED_BASELINE')
 require(digest(seal)==reg['baseline_seal_sha256'] and b['descriptor_sha256']==sha(Path(reg['descriptor']).read_bytes()),'TASK66_BASELINE_SOURCE_BINDING')
 require(b['model_identity_sha256']==digest(read(base.parent/'MODEL_IDENTITY.json')),'TASK66_FRESH_MODEL_BINDING')
 require(digest(read(base/'K_DECISION.json'))==seal['K_decision_sha256'] and digest(read(base/'TERM_DECISIONS.json'))==seal['term_decisions_sha256'],'TASK66_FRESH_DECISIONS')
 require(read(base.parent/'TASK66_ORIGIN.json')['campaign_id']==CAMPAIGN,'TASK66_FRESH_NAMESPACE')
 dispatch=read(base.parent/'DISPATCH_FREEZE.json')
 require(dispatch['all_dispatch_namespaces_initially_empty'] and not dispatch['historical_results_opened'] and reg['prospective_created_UTC']<=dispatch['created_UTC']<=seal['sealed_UTC'],'TASK66_BEFORE_DISPATCH_REGISTRATION')
 bound=reg['bound'];snapshot=bound['snapshot'];inp=snapshot['input'];state=inp['original']['parent'];cfg=inp['original']['context']['configuration']
 descriptor=Path(reg['descriptor']);published=lambda role:read(descriptor.parent/d['roles'][role])
 expected=deepcopy(published('context')['configuration']);require(expected['constraints']==h['configuration']['constraints']==[],'TASK66_CONSTRAINT_COMPATIBILITY')
 expected.update(service_ids=h['configuration']['service_ids'],num_services=h['chosen_K'])
 require(cfg==expected==reg['consumer_request']['configuration'] and cfg['entity_ids']==b['type_order'],'TASK66_ORDERED_CONFIGURATION')
 require(state['assignments']==reg['consumer_request']['assignment']==h['assignment'],'TASK66_EXACT_LABELLED_OWNERS')
 counts=Counter(r['service_id'] for r in state['assignments']);k=b['chosen_K'];n=b['N']
 require(list(cfg['service_ids'])==[f'S{i:02d}' for i in range(1,k+1)] and set(counts)==set(cfg['service_ids']) and len(counts)==k and max(counts.values())<=n//2,'TASK66_OCCUPANCY_AND_MASS')
 require([counts[s] for s in cfg['service_ids']]==b['sizes_in_service_order'],'TASK66_SERVICE_COUNTS')
 require(bound['used_budgets']==dict(starts=0,scans=0,rounds=0,commits=0,movements=0) and not snapshot['own_records'],'TASK66_ZERO_OWN_WORK')
 require(snapshot['start']['inherited_movements']==snapshot['start']['inherited_recorded_attempts']==0 and snapshot['start']['inherited_confirmed_state_ids']==[state['state_id']] and inp['original']['seen_state_ids']==[state['state_id']],'TASK66_ZERO_INHERITED_WORK')
 require(inp['original']['source_cards']==published('cards'),'TASK66_SOURCE_CARDS')
 for actual,expected,excluded in ((inp['original']['context'],published('context'),{'configuration','context_id','evidence_sha256'}),(inp['weighted_graph'],published('weighted_graph'),{'configuration','old_context_id','old_evidence_sha256'}),(bound['metric_view'],published('metric_view'),{'configuration','binding','evaluation_view_id'})):
  require({a:v for a,v in actual.items() if a not in excluded}=={a:v for a,v in expected.items() if a not in excluded},'TASK66_SOURCE_GRAPH_BINDING')
 runtime_members=published('runtime_binding')['members']
 for name,hsh in inp['original']['source_implementation'].items():
  expected=runtime_members.get('steerdec/'+name)
  if expected is not None:require(hsh==expected['sha256'],'TASK66_NATIVE_IMPLEMENTATION:'+name)
  else:
   require(name=='v3_legacy_fingerprints.json' and hsh==original_text_digest(ROOT/'consumer_runtime',name),'TASK66_NATIVE_LEGACY_CLOSURE')
 from steerdec.v3_turbomq import fingerprint
 require(snapshot['start']['original_arm_binding']['input_hash']==fingerprint(inp),'TASK66_NATIVE_SNAPSHOT')
 receipt=reg['consumer_receipt'];require(receipt['returncode']==0 and receipt['output_sha256']==sha(raw(bound)) and receipt['descriptor_sha256']==sha(descriptor.read_bytes()),'TASK66_ACTUAL_CONSUMER')
 require(read(Path(reg['study'])/'native/bind.json')==bound,'TASK66_NATIVE_READBACK')
 initial=read(Path(reg['study'])/'INITIAL_OFFICIAL.json')
 require(digest(initial)==reg['initial_official_sha256'] and initial['seal_sha256']==digest(seal) and initial['evaluated_UTC']>=seal['sealed_UTC'],'TASK66_INITIAL_EVALUATION_SEAL')
 return reg

def registration(path):return validate_registration(read(path))

def validate_authority(m,source):
 require(m.get('live_adapter')==VERSION and m.get('comparison_role')==ORIGIN and m.get('outer_campaign')==CAMPAIGN and m.get('maintenance_stage_only') is False,'TASK66_EXPLICIT_LIVE_MANIFEST')
 path=Path(source)/'pair_data/TASK66_REGISTRATION.json';require(sha(path.read_bytes())==m['task66_registration_sha256'],'TASK66_REGISTRATION_BINDING')
 reg=registration(path);a=m['r2_execution_authority'];spec=m['run_spec']
 from va.budgeted_history import VIEW
 require(a['scope']=='STEERDEC-FRESH-B-INTEGRATION-1' and a['authorization']==CAMPAIGN and a['run_id']==m['campaign'] and a['input_id']==m['descriptor_input_id'] and a['single_arm'] is True and a['baseline_seal_sha256']==reg['baseline_seal_sha256'],'TASK66_LIVE_AUTHORITY')
 require(a['run_plan_sha256']==reg['plan_sha256'] and spec['view']==spec['history_policy']==VIEW and spec['dispatch_authorized'] is True and spec['seed']==1730 and spec['initial_history']=='ZERO' and spec['endpoint_rule']=='LAST_CONFIRMED_NO_METRIC_SELECTION','TASK66_LIVE_SPEC')
 require(m['project_order']==[reg['subject']] and len(m['arms'])==1 and m['maximum_new_project_starts']==45,'TASK66_ONE_ARM')
 return reg

def observation(m,row,artifact,source,role):
 reg=validate_authority(m,source);saved=read(Path(source)/'pair_data/METRICS.jsonl')
 require(role=='B4' and saved['state']==reg['bound']['snapshot']['input']['original']['parent'] and artifact['snapshot']==reg['bound']['snapshot'],'TASK66_ORIGINAL_NATIVE_SNAPSHOT')
 require(saved['Q']['exact']==artifact['snapshot']['start']['parent_Q'] and saved['observation'] is None,'TASK66_NATIVE_Q_ENTRY')
 return dict(status='LEGACY_OBSERVATION_NOT_REQUESTED',observation=None,Q=saved['Q'],role=role,official_evaluation_sha256=reg['initial_official_sha256'])

def initial_official(base,study):
 from global_k54.official import measure
 source=read(base/'SOURCE_FEATURES.json');b=read(base/'BASELINE.json');seal=read(base/'FINAL_SEAL.json');path=study/'INITIAL_OFFICIAL.json'
 binding=dict(source_sha256=digest(source),assignment_sha256=digest(b['canonical_assignment']),seal_sha256=digest(seal))
 if path.exists():result=read(path);require(all(result[k]==v for k,v in binding.items()),'TASK66_INITIAL_SCORE_BINDING');return result
 require(not (study/'INITIAL_EVALUATION_RESERVED.json').exists(),'TASK66_UNKNOWN_INITIAL_EVALUATION_NO_RETRY')
 exact(study/'INITIAL_EVALUATION_RESERVED.json',dict(**binding,started_UTC=now()))
 result=dict(**binding,row=measure(source,b['canonical_assignment']),evaluated_UTC=now(),evaluator='global_k54.official.measure')
 exact(path,result);return result

def prepare(base,descriptor,study,root):
 base=Path(base);descriptor=Path(descriptor);study=Path(study);root=Path(root);source=study/'live';plan,freeze=verify_freeze(root)
 if (source/'pair_data/CAMPAIGN.json').exists():
  from r2_pair.loader import campaign
  return campaign(source,code_source=ROOT),source
 b=read(base/'BASELINE.json');h=read(base/'CONSUMER_HANDOFF.json');seal=read(base/'FINAL_SEAL.json');d=authenticate_descriptor(descriptor,descriptor.parent.name,root);subject=d['subject_id']
 require(digest(b)==seal['baseline_sha256'] and digest(h)==seal['handoff_sha256'],'TASK66_SEAL_BEFORE_BIND')
 cfg=deepcopy(read(descriptor.parent/d['roles']['context'])['configuration']);require(cfg['constraints']==h['configuration']['constraints']==[] and cfg['entity_ids']==h['configuration']['entity_ids'],'TASK66_NATIVE_CONFIGURATION_COMPATIBLE')
 cfg.update(service_ids=h['configuration']['service_ids'],num_services=h['chosen_K'])
 request=dict(configuration=cfg,assignment=h['assignment']);exact(study/'NATIVE_REQUEST.json',request)
 from va.receiver import invoke
 tick=time.perf_counter()
 if (study/'native/bind.json').exists():bound=read(study/'native/bind.json');receipt=read(study/'native/bind-receipt.json')
 else:bound,receipt=invoke(descriptor,study/'native','bind',runtime_root=ROOT/'consumer_runtime',**request)
 if not (study/'NATIVE_TIMING.json').exists():exact(study/'NATIVE_TIMING.json',dict(seconds=time.perf_counter()-tick,scope='native consumer bind, source validation and initial exact Q',ended_UTC=now()))
 initial=initial_official(base,study)
 reg=dict(version=VERSION,origin=ORIGIN,campaign_id=CAMPAIGN,subject=subject,descriptor=str(descriptor),baseline_root=str(base),study=str(study),release_root=str(root),plan_sha256=digest(plan),freeze_sha256=digest(freeze),prospective_created_UTC=plan['created_UTC'],baseline_sha256=digest(b),baseline_seal_sha256=digest(seal),bound=bound,consumer_request=request,consumer_receipt=receipt,initial_official_sha256=digest(initial))
 validate_registration(reg);exact(study/'REGISTRATION.json',reg)
 snapshot=bound['snapshot'];state=snapshot['input']['original']['parent'];k=b['chosen_K'];q=snapshot['start']['parent_Q'];data=source/'pair_data'
 envelope=dict(origin=ORIGIN,project=subject,k=k,validated_state=state,validated_configuration=cfg,lineage=dict(campaign_id=CAMPAIGN,baseline_seal_sha256=digest(seal)))
 envelope['record_hash']=digest(envelope);exact(data/'P0.jsonl',envelope);exact(data/'TASK66_REGISTRATION.json',reg)
 exact(data/'METRICS.jsonl',dict(project=subject,role='B4',status='VALID',state=state,configuration=cfg,Q=dict(exact=q),observation=None,origin=ORIGIN))
 exact(data/'OBSERVATION_RECEIPT.json',dict(origin=ORIGIN,official_evaluation_sha256=digest(initial),native_snapshot_sha256=digest(snapshot)))
 exact(data/'BOUNDARY_SIDECAR.json',dict(projects={subject:dict(status='NOT_APPLICABLE',reason='Task66 has no boundary annotation input')}))
 from steerdec.pilot_replication import FORMULA_PROFILE
 view=deepcopy(bound['metric_view']);view['coverage']=dict(enriched=view['coverage']);view.update(source_revision=d['scientific_binding']['commit'],source_binding=d['scientific_binding'],formula_profile=FORMULA_PROFILE,implementation={n:sha((ROOT/'steerdec'/n).read_bytes()) for n in ('postrun_evaluation.py','pilot_replication.py','pilot_contracts.py')})
 member='pair_data/TASK66_ARM.json';exact(source/member,dict(bound,arm='B4',metric_view=view));inp=snapshot['input']
 row=dict(project=subject,arm='B4',arm_id=subject+'--TASK66',member=member,sha256=sha((source/member).read_bytes()),k=k,state_id=state['state_id'],record_hash=envelope['record_hash'],graph_payload_sha256=digest({n:v for n,v in inp['weighted_graph'].items() if n not in ('configuration','old_evidence_sha256')}),directed_sha256=digest({n:view[n] for n in ('calls','coverage','source_revision','source_binding','formula_profile','implementation')}),source_cards_sha256=digest(inp['original']['source_cards']))
 from va.budgeted_history import VIEW
 template=read(root/'metadata/R2_TEMPLATE.json')
 m={key:deepcopy(template[key]) for key in ('budgets','effective_profile','engine_mode','engineering_extension','engineering_revision','infrastructure_plan','maximum_new_project_starts')}
 m.update(campaign=CAMPAIGN+'--'+subject,outer_campaign=CAMPAIGN,live_adapter=VERSION,comparison_role=ORIGIN,arms=[row],project_order=[subject],descriptor_input_id=d['preparation_id'],maintenance_stage_only=False,default_enabled=False,experiment=CAMPAIGN,baseline_labels='EXACT_FRESH_BASELINE_MAKER_SERVICE_IDS',focus_output_revision='six-distinct-count-tree-v2',run_spec=dict(P0_origin=ORIGIN,view=VIEW,history_policy=VIEW,endpoint_rule='LAST_CONFIRMED_NO_METRIC_SELECTION',dispatch_authorized=True,seed=1730,initial_history='ZERO'),r2_execution_authority=dict(scope='STEERDEC-FRESH-B-INTEGRATION-1',authorization=CAMPAIGN,run_id=CAMPAIGN+'--'+subject,input_id=d['preparation_id'],single_arm=True,baseline_seal_sha256=digest(seal),run_plan_sha256=digest(plan)))
 cap=max(220,41*(k-1));m['budgets'].update(candidate_rows=cap,candidate_rows_per_assessment=cap);m['effective_profile']['candidate_rows']=cap
 allhash=freeze['files'];m['engine_sources']={n.removeprefix('code/'):h for n,h in allhash.items() if n.startswith('code/steerdec/')};m['maintenance_sources']={n.removeprefix('code/'):h for n,h in allhash.items() if n.startswith(('code/r2_pair/','code/va/','code/task66/'))};m['b6_sources']={n.removeprefix('code/'):h for n,h in allhash.items() if n.startswith('code/b6_q25_rc1/')}
 for field,name in [('p0_sha256','P0.jsonl'),('initial_metrics_sha256','METRICS.jsonl'),('observation_receipt_sha256','OBSERVATION_RECEIPT.json'),('boundary_sidecar_sha256','BOUNDARY_SIDECAR.json'),('task66_registration_sha256','TASK66_REGISTRATION.json')]:m[field]=sha((data/name).read_bytes())
 exact(data/'R2_SETTINGS.json',read(ROOT/'pair_data/R2_SETTINGS.json'));exact(data/'CAMPAIGN.json',m)
 from r2_pair.loader import campaign,load_arm
 checked=campaign(source,code_source=ROOT);bundle,cold=load_arm(checked,row,source)
 from steerdec.verifier_refinement import fresh_state
 fresh=fresh_state(bundle);p=fresh['projects'][subject]
 require(p['status']=='READY' and all(p[n]==0 for n in ('edits','new_starts','fresh_scans','commits','inherited_movements','inherited_attempts','inherited_history_events','inherited_revisions')) and not p['rounds'] and not p['assessments'] and not fresh['tables'],'TASK66_EXACT_COLD_START')
 require(cold['Q_fixed_state_verification']==q and cold['zero_used'],'TASK66_ENTRY_Q_EQUAL')
 exact(study/'LIVE_HANDOFF_RECEIPT.json',dict(status='PASS',exact_labelled_owners=True,canonical_partition_hash=b['canonical_partition_hash'],native_state_id=state['state_id'],hash_schemes_distinct=True,initial_Q=q,cold_import=cold,live_manifest_sha256=digest(m),registration_sha256=digest(reg),existing_offline_guard='PRESERVED',new_live_authority=CAMPAIGN))
 return checked,source
