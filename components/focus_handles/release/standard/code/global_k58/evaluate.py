"""Post-five-seal final-only evaluation and authenticated incremental packaging."""
import os
for n in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[n]='1'
from pathlib import Path
from collections import Counter
import argparse,time,shutil,zipfile
import numpy as np
from global_k54.affinity import canonical,validate
from global_k56.analysis import changes,full_row,compare_vectors
from global_k57.evaluate import stage_cost
from global_k57.protocol import payload,terms_result,k_result
from global_k54.protocol import template
from .protocol import k_payload
from .common import *

EXPECTED=['plants__primary','jpetstore__primary','daytrader__primary','apache-roller__primary','daytrader__fresh_repeat']
SOURCE_NAMES=('SOURCE_PROJECTION','IDENTIFIER_POOL','VOCABULARY','CAPSULES','SOURCE_CALIBRATION')
REFS=('vs_Task57','vs_Task50','vs_original_P0')

def evaluate(a):
 tick=time.perf_counter();sealed=read(a.work/'ALL_OUTPUTS_SEALED.json');require(sealed['status']=='COMPLETE' and sealed['run_count']==5 and set(sealed['seals'])==set(EXPECTED),'FIVE_SEALS_REQUIRED')
 freeze=read(a.work/'METHOD_FREEZE.json');objects={};calls={};plans={};baselines={};grounding={};terms_table={};sources={};costs={};limitations={};profiles={};prepared_as={}
 for key in EXPECTED:
  d=a.work/key;names=['SOURCE_FEATURES',*SOURCE_NAMES,'BASELINE','BASELINE_EXPORT','K_DECISION','TERM_DECISIONS','CONSTRUCTION_RECEIPT','FINAL_SEAL','SOURCE_RECEIPT','RUN_TIMING','K_PROFILE','K_PROFILE_RECEIPT','PREPARED_A'];o={n:read(d/(n+'.json')) for n in names};objects[key]=o
  s=o['SOURCE_FEATURES'];b=o['BASELINE'];e=o['BASELINE_EXPORT'];k=o['K_DECISION'];terms=o['TERM_DECISIONS'];seal=o['FINAL_SEAL'];c=o['CONSTRUCTION_RECEIPT'];v=o['VOCABULARY'];caps=o['CAPSULES'];cal=o['SOURCE_CALIBRATION'];kp=o['K_PROFILE'];pr=o['K_PROFILE_RECEIPT'];pa=o['PREPARED_A']
  require(seal==sealed['seals'][key],'BARRIER_SEAL')
  for n,h in [('SOURCE_FEATURES','source_features_sha256'),('BASELINE','baseline_sha256'),('BASELINE_EXPORT','export_sha256'),('K_DECISION','K_decision_sha256'),('TERM_DECISIONS','term_decisions_sha256'),('CONSTRUCTION_RECEIPT','construction_sha256'),('SOURCE_CALIBRATION','calibration_sha256')]:require(digest(o[n])==seal[h],'SEAL_BINDING:'+n)
  for n,h in o['SOURCE_RECEIPT']['objects'].items():require(digest(o[n])==h,'SOURCE_OBJECT_BINDING')
  z=b['canonical_assignment'];require(canonical(z)==z and len(validate(z,s['N']))==k['chosen_K']==b['occupied_K']==b['chosen_K'],'EXACT_OCCUPIED_K')
  require(b['type_order']==s['type_ids'] and digest(z)==b['canonical_partition_hash'],'FINAL_TYPE_BINDING');require([r['entity_id'] for r in e['assignment']]==s['type_ids'] and [int(r['service_id'][1:])-1 for r in e['assignment']]==z,'EXPORT_EXACT')
  require(k['sealed_UTC']<=read(d/'CONSTRUCTION_INTENT.json')['started_UTC']<=b['completed_UTC']<=seal['sealed_UTC']<=sealed['completed_UTC'],'SEAL_ORDER')
  require(c['constructor_executions']==c['refinement_executions']==c['final_baselines']==1 and c['alternative_candidates']==c['official_metric_evaluations']==0,'ONE_TRAJECTORY')
  arr=np.load(d/'PREPARED_A.npy',allow_pickle=False);require(sha(arr.tobytes())==pa['features']['A']['sha256']==pr['A_sha256']==c['features']['A']['sha256'],'SAME_PRE_K_CONSTRUCTOR_A');require(c['features']==pa['features'] and digest(pa)==c['prepared_A_sha256']==k['prepared_A_sha256'],'PREPARED_GRAPH_BINDING');require(digest(kp)==pr['profile_sha256']==k['K_profile_sha256'],'PROFILE_BINDING')
  require(pa['created_UTC']<=pr['created_UTC']<=read(d/'K/INTENT.json')['started_UTC'],'PRE_K_GRAPH_PROFILE_ORDER')
  require(pr['TYPE_coverage']==dict(N=s['N'],rows=s['N'],indices_complete=True) and [r[0] for r in kp['TYPE_rows']]==list(range(s['N'])),'FULL_PROFILE_TYPE_COVERAGE')
  plan=read(d/'PAGE_PLAN.json');blocks={r['TYPE']:r for r in caps['blocks']};rc=[];replayed={h:terms[h] for h in plan['NO_SOURCE_TERMS']};require([h for pp in plan['pages'] for h in pp['targets']]==plan['eligible_TYPEs'],'TARGETS_ONCE')
  concern_dirs=sorted((d/'concern').glob('page_*'))
  for i,cd in enumerate(concern_dirs+[d/'K']):
   stage='K' if cd.name=='K' else 'concern';req=read(cd/'REQUEST.json');ret=read(cd/'RESPONSE.json');intent=read(cd/'INTENT.json');cap=read(cd/'CAPACITY.json')
   require(digest(req)==ret['request_sha256']==intent['request_sha256'] and cap['fits'] and intent['started_UTC']<=ret['completed_UTC']<=seal['sealed_UTC'],'CALL_BINDINGS')
   framed=template(req).encode();require(sha(framed)==cap['framed_sha256'] and len(framed)==cap['input_bytes'] and len(framed)<=131072 and cap['input_tokens']+cap['output_reserve']<=32768,'FULL_NATIVE_FRAME')
   if stage=='K':require(req==k_payload(kp) and all(k[n]==x for n,x in k_result(ret['response'],k['domain']).items()),'NEW_SCALAR_K')
   else:
    pp=plan['pages'][i];bb=[blocks[h] for h in pp['targets']];require(req==payload(bb) and cap['input_tokens']<=8192 and len(bb)<=16 and plan['created_UTC']<=intent['started_UTC'] and ret['completed_UTC']<=pa['created_UTC'],'FROZEN_CONCERNS_BEFORE_A')
    valid=terms_result(ret['response'],bb);require(read(cd/'VALIDATION.json')['validation']==valid,'EXPLICIT_TERM_REPLAY');replayed.update(valid['by_TYPE'])
   rc.append(dict(kind=stage,page=cd.name,request=req,intent=intent,response=ret,capacity=cap))
  require(replayed==terms and set(terms)==set(v['TYPE_order']),'COMPLETE_TERM_DECISIONS')
  for h,r in terms.items():require(set(r['terms'])<=set(blocks[h]['allowed_terms']) and len(r['terms'])<=5,'EXACT_ALLOWED_TERMS')
  omissions={cat:{field:sum(block['identifier_omissions'][cat][field] for block in caps['blocks']) for field in ('available','selected','omitted')} for cat in ('method_names','field_names','local_declaration_type_names')}
  grounding[key]=dict(status_counts=dict(Counter(r['status'] for r in terms.values())),nonempty_TYPEs=sum(bool(r['terms']) for r in terms.values()),zero_TYPEs=sum(not r['terms'] for r in terms.values()),retained_token_count=sum(len(r['terms']) for r in terms.values()),discarded_elements=sum(len(r['discarded_elements']) for r in terms.values()),extra_keys=sum(len(read(cd/'VALIDATION.json')['validation']['extra_TYPE_keys']) for cd in concern_dirs),identifier_coverage=omissions,local_relation_audit=o['IDENTIFIER_POOL']['local_relation_audit'],source_exclusions=o['IDENTIFIER_POOL']['exclusions'],grounded_token_validity_is_not_semantic_usefulness=True)
  counts=Counter(z);zero=np.flatnonzero(arr.sum(axis=1)==0).tolist();empty_groups=[]
  for group in sorted(counts):
   indices=[i for i,g in enumerate(z) if g==group];mass=float(arr[np.ix_(indices,indices)].sum())
   if mass==0:empty_groups.append(dict(service_id=f'S{group+1:02d}',TYPE_count=len(indices),internal_A_mass=mass))
  limitations[key]=dict(exact_zero_A_TYPEs=[dict(index=i,TYPE=v['TYPE_order'][i],exact_name=blocks[v['TYPE_order'][i]]['type_name'],service_id=f'S{z[i]+1:02d}',final_group_size=counts[z[i]]) for i in zero],groups_with_zero_internal_A=empty_groups,term_status_counts=grounding[key]['status_counts'],largest_TYPEs=max(counts.values()),top_two_TYPEs=sum(sorted(counts.values(),reverse=True)[:2]),largest_share=max(counts.values())/len(z),top_two_share=sum(sorted(counts.values(),reverse=True)[:2])/len(z),report_only=True,no_alternate_assignment=True)
  terms_table[key]=[dict(TYPE=h,exact_name=blocks[h]['type_name'],**terms[h]) for h in v['TYPE_order']];calls[key]=rc;plans[key]={n:x for n,x in plan.items() if n!='pages'}|dict(pages=[{n:x for n,x in pp.items() if n!='request'} for pp in plan['pages']]);baselines[key]={n:x for n,x in b.items() if n not in ('canonical_assignment','type_order')};profiles[key]=dict(profile=kp,receipt=pr);prepared_as[key]=pa
  subject=key.rsplit('__',1)[0]
  if subject in sources:require(digest(sources[subject])==digest(s),'REPEAT_SOURCE_IDENTITY')
  else:sources[subject]=s
  costs[key]=dict(K=stage_cost(rc,'K'),concern=stage_cost(rc,'concern'),all_model=stage_cost(rc),source_seconds=o['SOURCE_RECEIPT']['source_seconds'],identifier_seconds=o['SOURCE_RECEIPT']['identifier_extraction']['seconds'],total_source_preparation_seconds=o['SOURCE_RECEIPT']['total_source_preparation_seconds'],construction_seconds=c['total_seconds'],feature_seconds=c['feature_seconds'],feature_cpu_seconds=pa['cpu_seconds'],profile_seconds=pr['profile_seconds'],profile_cpu_seconds=pr['profile_cpu_seconds'],spectrum_seconds=pr['spectrum']['seconds'],spectrum_cpu_seconds=pr['spectrum']['cpu_seconds'],concerns_to_seal_seconds=o['RUN_TIMING']['concerns_to_seal_seconds'],capacity_splits=len(plan['capacity_splits']),K_fallback=int(not k['valid']),parser_cache_reuses=1,fresh_parser_runs=0)
 # Historical results are first opened only after every fresh final output has passed verification.
 history_time=now();refs=read(a.report_references);ref=refs['Task57'];parent=Path(ref['drive_path']);body=parent.read_bytes();require(sha(body)==ref['sha256'],'PARENT_ARCHIVE_IDENTITY');archive=zipfile.ZipFile(parent);require(archive.testzip() is None,'PARENT_CRC');manifest=json.loads(archive.read('MANIFEST.json'))['files']
 def member_bytes(n):
  b=archive.read(n);m=manifest[n];require(len(b)==m['bytes'] and sha(b)==m['sha256'],'PARENT_MEMBER_HASH:'+n);return b
 def member(n):return json.loads(member_bytes(n))
 old=member('METRIC_COMPARISONS.json');oldexec=member('SOURCE_AND_EXECUTION.json');oldcost=member('COSTS.json');oldcalls=member('MODEL_CALLS.json');oldterms=member('TERM_TABLE.json');oldtraces=member('CONSTRUCTION_RECEIPTS.json');compatibility={}
 for subject,s in sources.items():
  prior=oldexec['source_feature_references'][subject];checks={n:prior[n]==value for n,value in dict(source_features_sha256=digest(s),source_binding=s['source_binding'],D_sha256=s['D_sha256'],TYPE_order_sha256=digest(s['type_ids']),descriptor_sha256=s['descriptor_sha256']).items()};require(all(checks.values()),'HISTORICAL_SOURCE_COMPATIBILITY');compatibility[subject]=checks
 from global_k54.official import measure
 evaluation_time=now();rows={};comparisons={};attribution={}
 for key in EXPECTED:
  subject=key.rsplit('__',1)[0];b=objects[key]['BASELINE'];r=full_row(measure(sources[subject],b['canonical_assignment']));r.update(candidate_id=key,canonical_partition_hash=b['canonical_partition_hash']);rows[key]=r;prior=old[subject+'__primary']
  comparisons[key]=dict(actual=r,vs_Task57=changes(prior['actual'],r),vs_Task50=changes(prior['vs_Task50']['reference_A'],r),vs_original_P0=changes(prior['vs_original_P0']['reference_A'],r),source_universe_equality=compatibility[subject],historical_comparison_only=True);costs[key]['official_evaluation_seconds']=r['evaluation_seconds']
  prior_key=key;old_selected={r['TYPE']:r['terms'] for r in oldterms[prior_key]};current_selected={h:r['terms'] for h,r in objects[key]['TERM_DECISIONS'].items()};oldf=oldtraces[prior_key]['features'];newf=objects[key]['CONSTRUCTION_RECEIPT']['features'];oldz=[int(r['service_id'][1:])-1 for r in member('exports/'+prior_key+'.json')['assignment']]
  same_a=oldf['A']['sha256']==newf['A']['sha256'];same_k=old[prior_key]['actual']['K']==r['K'];membership=compare_vectors(oldz,b['canonical_assignment'])
  if same_a and same_k:require(membership['exact_complete_membership'],'SAME_A_K_MUST_BE_NULL')
  oldreq=[x['response']['request_sha256'] for x in oldcalls[prior_key] if x['kind']=='concern'];newreq=[x['response']['request_sha256'] for x in calls[key] if x['kind']=='concern']
  attribution[key]=dict(Task57_reference_run=prior_key,source_identical=True,concern_requests_identical=oldreq==newreq,selected_terms_identical=old_selected==current_selected,changed_term_TYPEs=[h for h in current_selected if old_selected[h]!=current_selected[h]],selected_vectors_identical=oldf['selected_vectors_sha256']==newf['selected_vectors_sha256'],A_identical=same_a,old_A_sha256=oldf['A']['sha256'],new_A_sha256=newf['A']['sha256'],Task57_K=old[prior_key]['actual']['K'],Task58_K=r['K'],K_equal=same_k,membership=membership,interpretation='Exact null: same A and K, unchanged deterministic membership.' if same_a and same_k else 'K-only construction change under identical A.' if same_a else 'Fresh concern/affinity variation also changed the construction input; not a K-only attribution.',counterfactual_old_K_constructed=False)
 pk,rk='daytrader__primary','daytrader__fresh_repeat';po,ro=objects[pk],objects[rk];pf,rf=po['PREPARED_A']['features'],ro['PREPARED_A']['features'];ps={h:r['terms'] for h,r in po['TERM_DECISIONS'].items()};rs={h:r['terms'] for h,r in ro['TERM_DECISIONS'].items()};membership=compare_vectors(po['BASELINE']['canonical_assignment'],ro['BASELINE']['canonical_assignment']);membership['minimum_aligned_TYPE_moves_percent']=100*membership['minimum_aligned_TYPE_moves']/po['SOURCE_FEATURES']['N']
 rq=lambda key,stage:[r['response']['request_sha256'] for r in calls[key] if r['kind']==stage]
 repeat=dict(source_hash_comparisons={n:dict(primary=digest(po[n]),repeat=digest(ro[n]),identical=digest(po[n])==digest(ro[n])) for n in ('SOURCE_FEATURES',*SOURCE_NAMES)},primary_K=po['K_DECISION']['chosen_K'],repeat_K=ro['K_DECISION']['chosen_K'],K_request_identical=rq(pk,'K')==rq(rk,'K'),K_profile_identical=po['K_PROFILE']==ro['K_PROFILE'],concern_requests_identical=rq(pk,'concern')==rq(rk,'concern'),primary_request_hashes=[r['response']['request_sha256'] for r in calls[pk]],repeat_request_hashes=[r['response']['request_sha256'] for r in calls[rk]],selected_term_sets_identical=ps==rs,changed_term_TYPEs=[h for h in ps if ps[h]!=rs[h]],raw_selected_vectors=dict(primary_sha256=pf['selected_vectors_sha256'],repeat_sha256=rf['selected_vectors_sha256'],identical=pf['selected_vectors_sha256']==rf['selected_vectors_sha256'],equal_rows=sum(x==y for x,y in zip(pf['selected_vector_row_hashes'],rf['selected_vector_row_hashes'])),total_rows=len(ps)),A=dict(primary_sha256=pf['A']['sha256'],repeat_sha256=rf['A']['sha256'],identical=pf['A']['sha256']==rf['A']['sha256']),membership=membership,metric_changes=changes(rows[pk],rows[rk]),primary_remains_primary=True,independent_dispatch_namespaces=calls[pk][0]['intent']['dispatch_namespace']!=calls[rk][0]['intent']['dispatch_namespace'])
 require(repeat['independent_dispatch_namespaces'],'FRESH_REPEAT_CALLS');quality={}
 for name in REFS:
  cc={s:comparisons[s+'__primary'][name] for s in sources};quality[name]=dict(strict_official_improvements=[s for s,c in cc.items() if c['B_officially_dominates_A']],strictly_dominated_outputs=[s for s,c in cc.items() if c['A_officially_dominates_B']],tradeoffs=[s for s,c in cc.items() if not c['B_officially_dominates_A'] and not c['A_officially_dominates_B'] and any(abs(c['fields'][m]['signed_delta'])>EPS for m in METRICS)],null_outputs=[s for s,c in cc.items() if all(abs(c['fields'][m]['signed_delta'])<=EPS for m in METRICS)],same_K=[s for s,c in cc.items() if c['reference_A']['K']==c['current_B']['K']],per_metric={m:dict(Counter(c['fields'][m]['outcome'] for c in cc.values())) for m in METRICS})
 flat=[r for key in EXPECTED for r in calls[key]];totals=dict(K=stage_cost(flat,'K'),concern=stage_cost(flat,'concern'),all_model=stage_cost(flat),actual_scientific_elapsed_seconds=sealed['total_scientific_seconds'],initial_model_load_seconds=read(a.work/'MODEL_IDENTITY.json')['load_seconds'],setup_seconds=read(a.metadata/'SETUP_RECEIPT.json')['seconds'],final_baselines=5,quality_retries=0,alternate_Ks=0,alternative_partitions=0,catalog_calls=0,owner_calls=0,judge_calls=0,naming_calls=0,TYPE_cards=0,native_binds=0,native_consumer=0,initial_Q=0,Optimizer_R2=0,extra_warmup_inference=0)
 oldflat=[r for key in EXPECTED for r in oldcalls[key]];oldtotal=stage_cost(oldflat);newtotal=stage_cost(flat)
 costcompare=dict(run_keys=EXPECTED,Task57={stage:stage_cost(oldflat,stage) for stage in ('K','concern')},Task58={stage:stage_cost(flat,stage) for stage in ('K','concern')},Task57_all_model=oldtotal,Task58_all_model=newtotal,signed_differences={n:newtotal[n]-oldtotal[n] for n in ('calls','input_tokens','output_tokens','wall_seconds','load_seconds','inference_seconds','prompt_eval_seconds')},Task57_elapsed_seconds=oldcost['totals']['actual_scientific_elapsed_seconds'],Task58_elapsed_seconds=totals['actual_scientific_elapsed_seconds'],elapsed_signed_delta=totals['actual_scientific_elapsed_seconds']-oldcost['totals']['actual_scientific_elapsed_seconds'],Task57_initial_model_load_seconds=oldcost['totals']['initial_model_load_seconds'],Task58_initial_model_load_seconds=totals['initial_model_load_seconds'],stage_sums_are_not_elapsed=True)
 costrecord=dict(per_run=costs,totals=totals,Task57_same_five=costcompare,Task57_per_run={key:oldcost['per_run'][key] for key in EXPECTED},per_run_signed_stage_cost_changes={key:{stage:{field:costs[key][stage][field]-oldcost['per_run'][key][stage][field] for field in ('calls','input_tokens','output_tokens','wall_seconds','load_seconds','inference_seconds','prompt_eval_seconds')} for stage in ('K','concern','all_model')} for key in EXPECTED})
 a.out.mkdir(parents=True,exist_ok=False);compact_calls={};input_refs={};parent_refs={};hash_index={}
 for n,m in manifest.items():hash_index.setdefault((m['sha256'],m['bytes']),[]).append(n)
 def store_object(file,obj,allow_parent=True):
  body=raw(obj);h=sha(body);matches=hash_index.get((h,len(body)),[]) if allow_parent else []
  if matches:
   n=sorted(matches)[0];require(member_bytes(n)==body,'ACTUAL_PARENT_EQUALITY');parent_refs[file]=dict(parent_archive_sha256=ref['sha256'],member=n,bytes=len(body),sha256=h,verified_actual_bytes=True)
  else:exact(a.out/file,obj)
  return dict(file=file,sha256=h,parent_reference=file in parent_refs)
 for key in EXPECTED:
  o=objects[key];save(a.out/'exports'/(key+'.json'),o['BASELINE_EXPORT']);compact_calls[key]=[];input_refs[key]={}
  for name in SOURCE_NAMES:
   obj=o[name];input_refs[key][name]=store_object('source_objects/'+digest(obj)+'.json',obj)
  for row in calls[key]:
   row=dict(row);req=row.pop('request');file='requests/'+digest(req)+'.json';store_object(file,req);row['request_file']=file;compact_calls[key].append(row)
 for subject,s in sources.items():store_object('evaluation_inputs/'+subject+'.json',{n:s[n] for n in ('N','type_ids','graph','D_sha256','source_binding','descriptor_sha256')})
 source_map={subject:dict(source_features_sha256=digest(s),authenticated_durable_path=str(a.work/(subject+'__primary')/'SOURCE_FEATURES.json'),D_sha256=s['D_sha256'],TYPE_order_sha256=digest(s['type_ids']),source_binding=s['source_binding'],descriptor_sha256=s['descriptor_sha256']) for subject,s in sources.items()}
 execution=dict(method_freeze=freeze,all_output_seals=sealed,source_feature_references=source_map,input_object_references=input_refs,source_receipts={key:o['SOURCE_RECEIPT'] for key,o in objects.items()},run_timing={key:o['RUN_TIMING'] for key,o in objects.items()},model=read(a.work/'MODEL_IDENTITY.json'),setup=read(a.metadata/'SETUP_RECEIPT.json'),preflight=read(a.work/'PREFLIGHT_CAPACITY.json'),restoration=read(a.metadata/'RESTORATION_RECEIPT.json'),historical_reference=dict(path=ref['drive_path'],sha256=ref['sha256'],chain='Authenticated Task57 comparisons bind Task50 and P0 to the unchanged current source identities'),source_integrity=read(a.metadata/'SOURCE_INTEGRITY.json'),builder_import_audit=read(a.metadata/'BUILDER_IMPORT_AUDIT.json'),report_seconds=time.perf_counter()-tick)
 verification=dict(status='PASS',all_sealed_UTC=sealed['completed_UTC'],historical_access_UTC=history_time,evaluation_started_UTC=evaluation_time,all_five_sealed_before_evaluation=True,final_only_evaluations=5,exact_K_TYPE_coverage=True,all_requests_reconstructed=True,concerns_A_profile_K_construction_order=True,constructor_A_identical_to_pre_K_A=True,source_comparability=compatibility,metric_arithmetic_unchanged=True,complete_membership_exported_once_per_run=True)
 rec=dict(version=VERSION,primary_K={s:objects[s+'__primary']['K_DECISION']['chosen_K'] for s in sources},quality=quality,NO_NEW_RUN=['foodfrenzy','sismics-docs','spring-petclinic','acemair','ticket-monster','personal-finance'],historical_outputs_substituted=False,recommendation='Retain and report all five fresh outputs. The all-column rule is reporting only; the source-grounded K interface does not by itself establish better architecture.',Qwen_role='Fresh source-grounded concern-token extraction, followed by one scalar K from the current concern/graph/eigenvalue profile. The unchanged deterministic global constructor assigns membership.',causal_scope='This treatment changes the K decision interface and order. Equal-A results permit K-only construction attribution; there is no independent no-Qwen ablation or optimal-K demonstration.',limitations=['Static calls and bounded identifiers omit behavior','Four known development systems and one repeat are not held-out validation or a general stability theorem','The eigengap is a heuristic; no eigenvectors or spectral clustering were used','The unchanged constructor can retain neutral-node and boilerplate limitations','No native consumer validation','Both NED columns form one family; no aggregate score'])
 outputs={'METHOD_CONFIG.json':freeze['config'],'RECOMMENDATION.json':rec,'BASELINE_METADATA.json':baselines,'K_DECISIONS.json':{key:o['K_DECISION'] for key,o in objects.items()},'K_PROFILES.json':profiles,'PREPARED_A_RECEIPTS.json':prepared_as,'MODEL_CALLS.json':compact_calls,'PAGE_PLANS.json':plans,'CONSTRUCTION_RECEIPTS.json':{key:o['CONSTRUCTION_RECEIPT'] for key,o in objects.items()},'TERM_TABLE.json':terms_table,'GROUNDING_ANALYSIS.json':grounding,'MEMBERSHIP_LIMITATIONS.json':limitations,'TASK57_ATTRIBUTION.json':attribution,'METRIC_COMPARISONS.json':comparisons,'REPEAT_ANALYSIS.json':repeat,'COSTS.json':costrecord,'SOURCE_AND_EXECUTION.json':execution,'VERIFICATION.json':verification,'PARENT_REFERENCES.json':dict(parent=dict(drive_path=str(parent),laptop_path=ref['laptop_path'],bytes=len(body) if False else parent.stat().st_size,sha256=ref['sha256'],CRC='PASS'),references=parent_refs,deduplicated_members=len(parent_refs),parent_required=True,all_reference_bytes_actually_verified=True)}
 outputs['FEATURE_CALIBRATION_SUMMARY.json']={key:{n:o['SOURCE_CALIBRATION'][n] for n in ('M_S','M_0','alpha','beta','S','L_source','zero_degree_TYPEs','zero_source_vector_TYPEs','status')} for key,o in objects.items()}
 for name,value in outputs.items():save(a.out/name,value)
 shutil.copytree(Path(__file__).parent,a.out/'code/global_k58',ignore=shutil.ignore_patterns('__pycache__'))
 for name in ('REPRODUCE.txt','INHERITED_IDENTITIES.json','DEPENDENCIES.json','MODEL_PROMPTS.json','FROZEN_INHERITANCE.json','02_METHOD_SPEC.txt','03_K_PROFILE.txt','04_RUN_REPORT_DELIVERY.txt','SOURCE_LOCATIONS.json','HELPER_PREIMAGES.json','HARNESS_ORDER.json','PACKET_IDENTITY.json'):shutil.copy2(a.metadata/name,a.out/'code'/name)
 for name in ('bootstrap58.py','setup58.py'):shutil.copy2(a.metadata.parent/name,a.out/'code'/name)
 from .report import render
 (a.out/'REPORT.md').write_text(render(outputs),encoding='utf-8');archive.close();print('TASK58_EVALUATION_COMPLETE',json.dumps(dict(quality=quality,costs=totals,repeat=repeat['membership'],primary_K=rec['primary_K'])),flush=True)

def main():
 p=argparse.ArgumentParser()
 for n in ('work','metadata','out','report-references'):p.add_argument('--'+n,type=Path,required=True)
 evaluate(p.parse_args())
if __name__=='__main__':main()
