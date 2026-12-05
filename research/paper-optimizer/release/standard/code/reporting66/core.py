"""Authenticate sealed B/O endpoints and use the unchanged official evaluator."""
import numpy as np
import time,zipfile,json
from .common import *
from global_k54.official import measure
from global_k54.affinity import validate

def terminal_readback(study,result,barrier):
 """Recheck an incomplete closing read without weakening any identity guard."""
 from r2_pair.native_export import read_audit_arms
 arms,evidence_verification=read_audit_arms(result,evidence_root=study/'r2')
 require(len(arms)==1,'ONE_NATIVE_ARM_AUDIT')
 arm_id,arm=next(iter(arms.items()));original=arm['terminal']
 record=dict(original_terminal_audit=original,original_closure=arm.get('closure'),original_projection_issues=arm.get('projection_issues'),post_seal_readback=None,evidence_verification=evidence_verification)
 allowed_errors={'Journal metadata changed during closing read','ValueError: Final project reference identity or stability mismatch: '+study.name}
 eligible=original.get('status')=='INCOMPLETE' and bool(original.get('errors')) and set(original['errors'])<=allowed_errors and bool(original.get('expected_scientific_sha256')) and arm.get('closure',{}).get('confirmed_prefix_available') and not arm.get('closure',{}).get('prefix_errors')
 if eligible:
  folder=study/'r2/arms'/arm_id;journal=folder/'campaign.jsonl';binding=dict(original_journal_sha256=original['journal']['source_sha256'],original_scientific_sha256=original['expected_scientific_sha256'],endpoint_seal_sha256=sha((study/'ENDPOINT_SEAL.json').read_bytes()),all_endpoints_fixed_sha256=digest(barrier));target=study/'POST_SEAL_TERMINAL_READBACK.json'
  require(sha(journal.read_bytes())==binding['original_journal_sha256'],'UNCHANGED_JOURNAL_BEFORE_READBACK')
  if target.exists():later=read(target);require(later['binding']==binding,'READBACK_BINDING')
  else:
   from steerdec import verifier_refinement as engine
   from steerdec.final_reference_audit import audit_export
   _,state=engine.read_journal(journal);started=now();captured=audit_export(folder,state);audit=json.loads(captured['TERMINAL_AUDIT.json'])
   require(audit['journal']['source_sha256']==binding['original_journal_sha256'] and audit['expected_scientific_sha256']==binding['original_scientific_sha256'],'UNCHANGED_NATIVE_EVIDENCE_READBACK')
   later=dict(binding=binding,started_UTC=started,completed_UTC=now(),audit=audit,additional_model_calls=0,additional_native_scans=0,additional_commits=0,scientific_artifact_mutations=0,scope='One detached post-seal stable-read verification of exactly the original journal; original wrapper status and endpoint seal remain unchanged')
   exact(target,later)
  record['post_seal_readback']=later
 return record

def collect(root,durable):
 barrier=read(durable/'ALL_ENDPOINTS_FIXED.json');require(barrier['all_endpoints_fixed'] and len(barrier['terminals'])==10,'ALL_ENDPOINTS_FIXED_BEFORE_EVALUATION')
 work=durable/'baselines';bb=read(work/'ALL_OUTPUTS_SEALED.json');require(bb['run_count']==10,'TEN_BASELINES_TERMINAL')
 output={};members={};native={};decisions={};arrays={};array_index={};bindings={};cost={};new_scores=0
 for row in read(root/'metadata/COHORT66.json'):
  subject=row['subject'];key=subject+'__primary';base=work/key;study=durable/'subjects'/subject;terminal=barrier['terminals'][subject]
  if not (base/'FINAL_SEAL.json').exists():output[subject]=dict(status='BASELINE_BLOCKED',terminal=terminal);continue
  b=read(base/'BASELINE.json');seal=read(base/'FINAL_SEAL.json');source=read(base/'SOURCE_FEATURES.json');export=read(base/'BASELINE_EXPORT.json');handoff=read(base/'CONSUMER_HANDOFF.json');construct=read(base/'CONSTRUCTION_RECEIPT.json');k=read(base/'K_DECISION.json');terms=read(base/'TERM_DECISIONS.json')
  require(seal==bb['seals'][key] and digest(b)==seal['baseline_sha256'] and digest(export)==seal['export_sha256'] and digest(handoff)==seal['handoff_sha256'] and digest(construct)==seal['construction_sha256'],'BASELINE_SEAL_BINDINGS')
  z=b['canonical_assignment'];require(canonical(z)==z and digest(z)==seal['canonical_partition_hash'],'BASELINE_CANONICAL_MAP')
  sizes=validate(z,source['N']);require(len(sizes)==k['chosen_K']==b['chosen_K'] and max(sizes)<=source['N']//2,'BASELINE_K_AND_CAP')
  require(construct['constructor_executions']==construct['final_baselines']==1 and construct['alternative_candidates']==construct['official_metric_evaluations']==0,'ONE_BASELINE')
  require(digest(terms)==seal['term_decisions_sha256'] and digest(k)==seal['K_decision_sha256'],'FRESH_DECISIONS')
  initial=maybe(study/'INITIAL_OFFICIAL.json')
  if initial is None:
   # Safe report-only observation after the final barrier for an integration-blocked B.
   from task66.adapter import initial_official
   initial=initial_official(base,study)
  require(initial['source_sha256']==digest(source) and initial['assignment_sha256']==digest(z) and initial['seal_sha256']==digest(seal) and initial['evaluated_UTC']>=seal['sealed_UTC'],'CURRENT_INITIAL_EVALUATION')
  require(initial['evaluated_UTC']>=bb['completed_UTC'],'TEN_BASELINES_SEALED_BEFORE_INITIAL_EVALUATION')
  a=full_row(initial['row']);a.update(canonical_partition_hash=digest(z))
  ids=b['type_order'];services=handoff['configuration']['service_ids'];bz=[r['service_id'] for r in handoff['assignment']]
  require(ids==source['type_ids'] and handoff['assignment']==export['assignment'],'EXACT_BASELINE_EXPORT')
  member=dict(type_order=ids,service_ids=services,B=dict(owners=bz,assignment_sha256=digest(handoff['assignment']),canonical_partition_hash=digest(z),sizes_in_service_order=b['sizes_in_service_order']))
  ep=terminal.get('endpoint');o=None;oz=None;states=[];transitions=[];movement_components=set();changed_ever=set()
  result=maybe(study/'R2_RESULT.json');native_record=dict(status=terminal['status'],baseline_seal=seal,initial_official_evaluation=initial,live_handoff=maybe(study/'LIVE_HANDOFF_RECEIPT.json'),native_timing=maybe(study/'NATIVE_TIMING.json'),terminal=terminal)
  if (study/'native/bind.json').exists():
   bound=read(study/'native/bind.json');consumer_receipt=read(study/'native/bind-receipt.json');request=read(study/'NATIVE_REQUEST.json');snapshot=bound['snapshot'];parent=snapshot['input']['original']['parent'];cfg=snapshot['input']['original']['context']['configuration']
   require(consumer_receipt['returncode']==0 and consumer_receipt['output_sha256']==sha((study/'native/bind.json').read_bytes()),'REAL_NATIVE_CONSUMER_READBACK')
   require(parent['assignments']==handoff['assignment']==request['assignment'] and cfg==request['configuration'],'NATIVE_EXACT_LABELLED_BINDING')
   native_record['actual_native_bind']=dict(consumer_receipt=consumer_receipt,bind_file=ref(study/'native/bind.json'),configuration=cfg,assignment_sha256=digest(parent['assignments']),native_state_id=parent['state_id'],initial_Q=fraction(snapshot['start']['parent_Q']),snapshot_start=compact(snapshot['start']),used_budgets=bound['used_budgets'],own_records_count=len(snapshot['own_records']),native_input_sha256=digest(snapshot['input']),weighted_graph_sha256=digest(snapshot['input']['weighted_graph']),metric_view_sha256=digest(bound['metric_view']),registration=ref(study/'REGISTRATION.json') if (study/'REGISTRATION.json').exists() else None)
  if result:
   require(read(study/'ENDPOINT_SEAL.json')==terminal and digest(result)==terminal['result_sha256'],'ENDPOINT_BARRIER_AND_RESULT_BINDINGS')
   archive_ref=ref(result['review']['path']);require(archive_ref['bytes']==result['review']['bytes'] and archive_ref['sha256']==result['review']['sha256'],'UNCHANGED_VERIFIED_R2_ARCHIVE')
   native_record['review_archive']={**archive_ref,'CRC_verification':'Reused unchanged original exporter CRC/member roundtrip checks, authenticated by the sealed archive byte size and SHA-256'}
   native_record['terminal_verification']=terminal_readback(study,result,barrier)
   with zipfile.ZipFile(result['review']['path']) as zz:
    states=[json.loads(line) for line in zz.read('STATES.jsonl').splitlines() if line]
  if ep and ep.get('endpoint_available'):
   state=ep['state'];assignment=state['assignments'];require([r['entity_id'] for r in assignment]==ids,'FINAL_TYPE_AXIS')
   oz=[r['service_id'] for r in assignment];require(set(oz)==set(services),'FINAL_FIXED_K')
   labels=[services.index(s) for s in oz];binding=dict(source_sha256=digest(source),assignment_sha256=digest(labels),endpoint_seal_sha256=digest(terminal),all_endpoints_fixed_sha256=digest(barrier))
   cache=study/'FINAL_OFFICIAL.json'
   if cache.exists():saved=read(cache);require(saved['binding']==binding,'FINAL_EVAL_CACHE_BINDING')
   else:
    require(not (study/'FINAL_EVALUATION_RESERVED.json').exists(),'UNKNOWN_FINAL_EVALUATION_NO_RETRY')
    exact(study/'FINAL_EVALUATION_RESERVED.json',dict(binding=binding,started_UTC=now()))
    reused=oz==bz;score=initial['row'] if reused else measure(source,labels);new_scores+=not reused
    saved=dict(binding=binding,row=score,evaluated_UTC=now(),reused_current_B=reused,reused_from_sha256=digest(initial) if reused else None,evaluator='global_k54.official.measure');exact(cache,saved)
   require(saved['evaluated_UTC']>=terminal['sealed_UTC'] and saved['evaluated_UTC']>=barrier['completed_UTC'],'ALL_ENDPOINTS_FIXED_BEFORE_SCORE');o=full_row(saved['row']);o['canonical_partition_hash']=digest(canonical(labels));native_record['final_official_evaluation']=saved
   member['O']=dict(reference='B',native_state_id=state['state_id']) if oz==bz else dict(owners=oz,assignment_sha256=digest(assignment),canonical_partition_hash=o['canonical_partition_hash'],sizes_in_service_order=[oz.count(s) for s in services],native_state_id=state['state_id'])
   require(states and states[0]['state']['assignments']==handoff['assignment'] and states[-1]['state']==state,'R2_EXACT_B_TO_O')
   prior=states[0];seenowners=dict(zip(ids,bz))
   for current in states[1:]:
    q0=Fraction(prior['Q']['exact']);q1=Fraction(current['Q']['exact']);require(q1>q0,'POSITIVE_EXACT_NATIVE_DELTA')
    ops=current['commit_provenance'];verification=ops['receipt']['verification'];require(Fraction(fraction(verification['parent_Q_w'])['exact'])==q0 and Fraction(fraction(verification['Q_w'])['exact'])==q1 and Fraction(fraction(verification['gain_Q_w'])['exact'])==q1-q0,'EXACT_NATIVE_COMMIT_Q_LINKAGE');oldmap={r['entity_id']:r['service_id'] for r in prior['state']['assignments']};newmap={r['entity_id']:r['service_id'] for r in current['state']['assignments']}
    delta=[dict(TYPE=t,from_service=oldmap[t],to_service=newmap[t]) for t in ids if oldmap[t]!=newmap[t]]
    for change in delta:require(seenowners[change['TYPE']]==change['from_service'],'TRANSITION_RECONSTRUCTION');seenowners[change['TYPE']]=change['to_service'];changed_ever.add(change['TYPE'])
    transitions.append(dict(parent_state_id=prior['state']['state_id'],child_state_id=current['state']['state_id'],initial_Q=fraction(q0),final_Q=fraction(q1),delta_Q=fraction(q1-q0),TYPE_changes=delta,native_commit={k:v for k,v in ops.items() if k!='child'},child_assignment_sha256=digest(current['state']['assignments'])));prior=current
   require([seenowners[t] for t in ids]==oz,'RECONSTRUCTED_ENDPOINT')
   native_record['accepted_transitions']=transitions
   native_record['native_Q']=dict(B=fraction(states[0]['Q']),O=fraction(states[-1]['Q']),delta=fraction(Fraction(states[-1]['Q']['exact'])-Fraction(states[0]['Q']['exact'])))
   native_record['transition_audit']=dict(strict_positive_exact_deltas=True,reconstructed_exact_O=True,confirmed_commits=len(transitions),unique_TYPEs_ever_changed=len(changed_ever))
  else:member['O']=dict(status='UNAVAILABLE_NOT_ASSUMED_UNCHANGED')
  paired=dict(subject=subject,status=terminal['status'],B=a,O=o,B_NED_operands=bands(a),O_NED_operands=bands(o) if o else None,official_changes=effects(a,o) if o else None,native_Q=native_record.get('native_Q'),final_labelled_TYPE_changes=sum(x!=y for x,y in zip(bz,oz)) if oz else None,unique_TYPEs_ever_changed=len(changed_ever) if oz else None,canonical_membership_change=compare_vectors(z,canonical(oz)) if oz else None,source_binding=source['source_binding'],terminal_arm=terminal.get('arm'),baseline_sealed_UTC=seal['sealed_UTC'],endpoint_sealed_UTC=terminal.get('sealed_UTC'))
  output[subject]=paired;members[subject]=member;native[subject]=native_record
  # Exact owner maps occur once in MEMBERSHIPS; endpoint seal remains verifiable in raw index.
  native_record['terminal']={key:value for key,value in terminal.items() if key!='endpoint'}
  native_record['endpoint_seal_file']=ref(study/'ENDPOINT_SEAL.json') if (study/'ENDPOINT_SEAL.json').exists() else None
  array_index[subject]={}
  for label,filename in [('A','PREPARED_A.npy'),('L0','L0.npy')]:
   arr=np.load(base/filename,allow_pickle=False);h=sha(arr.tobytes());require(arr.dtype==np.float64 and arr.shape==(source['N'],source['N']) and h==seal[label+'_sha256'],'EXACT_NEW_ARRAY');arrkey='array_'+h
   if arrkey in arrays:require(np.array_equal(arrays[arrkey],arr),'ARRAY_DEDUP_EQUALITY')
   else:arrays[arrkey]=np.ascontiguousarray(arr)
   array_index[subject][label]=dict(npz_key=arrkey,raw_sha256=h,dtype=str(arr.dtype),shape=list(arr.shape),serialized_order='C',npy_parent=ref(base/filename))
  decisions[subject]=dict(K_decision=k,K_profile=read(base/'K_PROFILE.json'),K_profile_receipt=read(base/'K_PROFILE_RECEIPT.json'),K_request=read(base/'K/REQUEST.json'),K_response=compact(read(base/'K/RESPONSE.json')),term_decisions=terms,concern_validation=read(base/'CONCERN_RESULTS.json'),prepared_A=read(base/'PREPARED_A.json'),construction=construct)
  bindings[subject]=dict(source_receipt=read(base/'SOURCE_RECEIPT.json'),source_features_sha256=digest(source),type_order_sha256=digest(ids),descriptor_sha256=source['descriptor_sha256'],D_sha256=source['D_sha256'],source_binding=source['source_binding'],source_objects={n:ref(base/(n+'.json')) for n in ('SOURCE_FEATURES','SOURCE_PROJECTION','IDENTIFIER_POOL','VOCABULARY','CAPSULES','SOURCE_CALIBRATION')})
  cost[subject]=dict(source_cache_authentication_and_feature_rebuild_seconds=read(base/'SOURCE_RECEIPT.json')['total_source_preparation_seconds'],baseline_pipeline=read(base/'RUN_TIMING.json'),A_assembly_seconds=read(base/'PREPARED_A.json')['seconds'],K_profile_seconds=read(base/'K_PROFILE_RECEIPT.json')['profile_seconds'],construction_wrapper_seconds=construct['total_seconds'],L0_recovery_nested_seconds=construct['L0_recovery_seconds'],native_bind=maybe(study/'NATIVE_TIMING.json'),initial_evaluation_seconds=a['evaluation_seconds'],final_evaluator_executed=bool(o and not native_record['final_official_evaluation']['reused_current_B']),final_evaluation_seconds=o['evaluation_seconds'] if o and not native_record['final_official_evaluation']['reused_current_B'] else 0,r2_wall_seconds=terminal.get('r2_wall_seconds'),r2_native_timing=terminal.get('arm',{}).get('timings'))
 np.savez_compressed(durable/'CURRENT_MATRICES.npz',**arrays)
 return dict(systems=output,memberships=members,native=native,decisions=decisions,arrays=array_index,bindings=bindings,times=cost,barrier=barrier,baseline_barrier=bb,new_final_evaluations=new_scores)
