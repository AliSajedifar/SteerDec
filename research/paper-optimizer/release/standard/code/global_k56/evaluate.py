"""Five-seal barrier, then unchanged official evaluation and saved-output diagnostics."""
from pathlib import Path
from collections import Counter
import argparse,time,shutil,datetime
from global_k54.affinity import validate,canonical
from global_k55.evaluate import authenticated_archive
from .common import *
from .analysis import changes,full_row,compare_vectors,distribution,page_statistics,sample_handles
from .projection import names,local_view,render_local
from .protocol import payload,k_result,catalog_result,owners_result

EXPECTED=['plants__primary','jpetstore__primary','daytrader__primary','apache-roller__primary','daytrader__fresh_repeat']
REFS=('vs_original_P0','vs_Task50','vs_Task54','vs_Task55')

def evaluate(a):
 started=time.perf_counter();sealed=read(a.work/'ALL_OUTPUTS_SEALED.json');require(sealed['status']=='COMPLETE' and sealed['run_count']==5 and set(sealed['seals'])==set(EXPECTED),'FIVE_SEALS_REQUIRED')
 freeze=read(a.work/'METHOD_FREEZE.json');baselines={};exports={};sources={};decisions={};ks={};traces={};projections={};source_receipts={};calls={};plans={};source_paths={};run_timing={};tables={};grounding={}
 for key in EXPECTED:
  d=a.work/key;seal=sealed['seals'][key];s=read(d/'SOURCE_FEATURES.json');b=read(d/'BASELINE.json');e=read(d/'BASELINE_EXPORT.json');c=read(d/'CONSTRUCTION_RECEIPT.json');k=read(d/'K_DECISION.json');cat=read(d/'CATALOG_DECISION.json');p=read(d/'SOURCE_PROJECTION.json');handles=[x[0] for x in p['inventory']['types']]
  require(all(digest(x)==seal[h] for x,h in [(s,'source_features_sha256'),(b,'baseline_sha256'),(e,'export_sha256'),(c,'construction_sha256'),(k,'K_decision_sha256'),(cat,'catalog_decision_sha256')]),'SEAL_BINDINGS')
  z=b['canonical_assignment'];sizes=validate(z,s['N']);require(canonical(z)==z and len(sizes)==b['chosen_K']==b['occupied_K']==k['chosen_K']==cat['chosen_K'],'EXACT_K')
  require(b['type_order']==s['type_ids'] and digest(z)==b['canonical_partition_hash'],'TYPE_AND_PARTITION')
  require([x['entity_id'] for x in e['assignment']]==s['type_ids'] and [int(x['service_id'][1:])-1 for x in e['assignment']]==b['semantic_assignment'],'SEMANTIC_EXPORT')
  require(all(b['semantic_to_canonical'][f'S{v+1:02d}']==z[i] for i,v in enumerate(b['semantic_assignment'])),'CANONICAL_MAP')
  require(k['sealed_UTC']<=read(d/'catalog/INTENT.json')['started_UTC']<=cat['sealed_UTC']<=read(d/'CONSTRUCTION_INTENT.json')['started_UTC']<=b['completed_UTC']<=seal['sealed_UTC']<=sealed['completed_UTC'],'PERSISTENCE_ORDER')
  require(c['constructor_executions']==c['final_baselines']==1 and c['alternative_candidates']==c['official_metric_evaluations']==0,'ONE_OUTPUT')
  plan=read(d/'PAGE_PLAN.json') if cat['valid'] else dict(pages=[],catalog_failure=True)
  if cat['valid']:
   require(len(cat['raw_services'])==len(cat['services'])==k['chosen_K'],'EXACT_CATALOG_LENGTH')
   require(cat['services']==sorted(cat['raw_services'],key=lambda r:handles.index(r['anchor'])),'WHOLE_ENTRY_CANONICAL_ORDER');anchors=[r['anchor'] for r in cat['services']]
   require(len(set(anchors))==k['chosen_K'] and all(b['semantic_assignment'][handles.index(h)]==i for i,h in enumerate(anchors)),'FIXED_ANCHORS')
   require(plan['targets']==[h for h in handles if h not in anchors] and [h for pp in plan['pages'] for h in pp['targets']]==plan['targets'],'TARGETS_ONCE')
  rc=[]
  for cd in [d/'K',d/'catalog']+sorted((d/'ownership').glob('page_*')):
   stage=cd.name if cd.name in ('K','catalog') else 'ownership';req=read(cd/'REQUEST.json');ret=read(cd/'RESPONSE.json');intent=read(cd/'INTENT.json');cap=read(cd/'CAPACITY.json')
   require(digest(req)==ret['request_sha256']==intent['request_sha256'] and cap['fits'] and intent['started_UTC']<=ret['completed_UTC'],'CALL_BINDINGS')
   require(ret['completed_UTC']<=seal['sealed_UTC'],'RESPONSE_BEFORE_SEAL')
   if stage=='ownership':
    pp=plan['pages'][len(rc)-2];require(cat['sealed_UTC']<=plan['created_UTC']<=intent['started_UTC'] and cap['input_tokens']<=8192 and len(pp['targets'])<=16,'LOCAL_PREFLIGHT')
    view=local_view(s,p,cat['services'],pp['targets']);require(req==payload(view,'ownership',k['chosen_K'],pp['targets']),'EXACT_READABLE_LOCAL_REQUEST')
    require(not any(token in req['prompt'] for token in ('COMPLETE_INVENTORY','BEGIN_SOURCE','GRAPH_ROWS','"owners"')),'NO_GLOBAL_OR_POSITIONAL_PROMPT')
    val=read(cd/'VALIDATION.json');require(val['validation']==owners_result(ret['response'],pp['targets'],[f'S{i+1:02d}' for i in range(k['chosen_K'])]),'EXPLICIT_KEYED_VALIDATION')
   else:require(req==payload(p,stage,None if stage=='K' else k['chosen_K']),'EXACT_GLOBAL_REQUEST')
   rc.append(dict(kind=stage,page=cd.name,request=req,intent=intent,response=ret,capacity=cap))
  require(len(rc)==2+len(plan['pages']),'CALL_COUNT')
  require(all(k[n]==v for n,v in k_result(rc[0]['response']['response'],k['domain']).items()),'SCALAR_K_REPLAY')
  require(all(cat[n]==v for n,v in catalog_result(rc[1]['response']['response'],k['chosen_K'],handles).items()),'CATALOG_REPLAY')
  nm=names(p);anchor_set=set(r['anchor'] for r in cat['services']) if cat['valid'] else set();moves={x['type_index']:x for x in c['capacity_moves']};table=[]
  for i,h in enumerate(handles):
   slot=c['raw_by_TYPE'].get(h,{});owner=b['semantic_assignment'][i];origin='ANCHOR' if h in anchor_set else 'QWEN' if slot.get('owner_valid') else 'HOST_COMPLETED' if cat['valid'] else 'HOST_CONSTRUCTOR'
   table.append(dict(TYPE=h,exact_name=nm[h],final_service_id=f'S{owner+1:02d}',final_service_name=b['services'][owner]['name'],basis=slot.get('basis'),basis_issue=slot.get('basis_issue'),raw_model_service_id=slot.get('service_id'),origin=origin,forced_move=moves.get(i)))
  pages=[]
  for pp,call in zip(plan['pages'],rc[2:]):
   seq=[c['raw_by_TYPE'][h]['service_id'] for h in pp['targets']];pages.append(dict(targets=pp['targets'],request_sha256=call['response']['request_sha256'],**page_statistics(seq)))
  sample,rule=sample_handles(table);grounding[key]=dict(pages=pages,sample=sample,sampling=rule,raw_service_counts=dict(Counter(r['raw_model_service_id'] for r in table if r['raw_model_service_id'])),basis_issues=c['basis_issues'],diagnostics_not_used_for_construction=True)
  subject=key.rsplit('__',1)[0]
  if subject in sources:require(digest(sources[subject])==digest(s),'FRESH_REPEAT_SOURCE_EQUAL')
  else:sources[subject]=s;source_paths[subject]=str(d/'SOURCE_FEATURES.json')
  baselines[key]=b;exports[key]=e;ks[key]=k;decisions[key]=cat;traces[key]=c;projections[key]=p;calls[key]=rc;source_receipts[key]=read(d/'SOURCE_RECEIPT.json');run_timing[key]=read(d/'RUN_TIMING.json');tables[key]=table
  plans[key]={n:v for n,v in plan.items() if n!='pages'}|dict(pages=[{n:v for n,v in pp.items() if n!='request'} for pp in plan['pages']])
 require(len(sources)==4 and all(rc[0]['intent']['dispatch_namespace']!=calls['daytrader__primary'][0]['intent']['dispatch_namespace'] for key,rc in calls.items() if key=='daytrader__fresh_repeat'),'FOUR_SOURCES_FRESH_REPEAT')
 # Historical access happens only after complete five-output verification.
 historical_access=now();refs=read(a.report_references);ref=refs['Task55'];archive,member=authenticated_archive(ref['drive_path'],ref['sha256']);old=member('METRIC_COMPARISONS.json');oldexec=member('SOURCE_AND_EXECUTION.json');oldcost=member('COSTS.json');oldcalls=member('MODEL_CALLS.json');compatibility={}
 for subject,s in sources.items():
  prior=oldexec['source_feature_references'][subject];checks={n:prior[n]==v for n,v in dict(source_features_sha256=digest(s),source_binding=s['source_binding'],D_sha256=s['D_sha256'],TYPE_order_sha256=digest(s['type_ids']),descriptor_sha256=s['descriptor_sha256']).items()};require(all(checks.values()),'HISTORICAL_SOURCE_COMPARABILITY');compatibility[subject]=checks
 from global_k54.official import measure
 evaluation_started=now();rows={};comparisons={}
 for key,b in baselines.items():
  subject=key.rsplit('__',1)[0];r=full_row(measure(sources[subject],b['canonical_assignment']));r.update(candidate_id=key,canonical_partition_hash=b['canonical_partition_hash']);rows[key]=r;prior=old[subject+'__primary']
  comparisons[key]=dict(actual=r,vs_original_P0=changes(prior['vs_original_P0']['reference_A'],r),vs_Task50=changes(prior['vs_Task50']['reference_A'],r),vs_Task54=changes(prior['vs_Task54']['reference_A'],r),vs_Task55=changes(prior['actual'],r),historical_comparison_only=True)
 pk='daytrader__primary';rk='daytrader__fresh_repeat';preq=[x['response']['request_sha256'] for x in calls[pk]];rreq=[x['response']['request_sha256'] for x in calls[rk]]
 pcat=decisions[pk]['services'];rcat=decisions[rk]['services'];repeat=dict(source_features_identical=baselines[pk]['source_features_sha256']==baselines[rk]['source_features_sha256'],primary_K=ks[pk]['chosen_K'],repeat_K=ks[rk]['chosen_K'],K_request_identical=preq[0]==rreq[0],catalog_request_identical=preq[1]==rreq[1],raw_catalog_equal=decisions[pk]['raw_services']==decisions[rk]['raw_services'],canonical_catalog_equal=pcat==rcat,primary_catalog=pcat,repeat_catalog=rcat,anchors_equal=[r['anchor'] for r in (pcat or [])]==[r['anchor'] for r in (rcat or [])],scopes_equal=[r['scope'] for r in (pcat or [])]==[r['scope'] for r in (rcat or [])],all_requests_equal=preq==rreq,primary_request_hashes=preq,repeat_request_hashes=rreq,primary_page_targets=[p['targets'] for p in plans[pk]['pages']],repeat_page_targets=[p['targets'] for p in plans[rk]['pages']],membership=compare_vectors(baselines[pk]['canonical_assignment'],baselines[rk]['canonical_assignment']),metric_changes=changes(rows[pk],rows[rk]),primary_remains_primary=True)
 quality={}
 for refname in REFS:
  cc={s:comparisons[s+'__primary'][refname] for s in sources};quality[refname]=dict(strict_official_improvements=[s for s,c in cc.items() if c['B_officially_dominates_A']],strictly_dominated_outputs=[s for s,c in cc.items() if c['A_officially_dominates_B']],tradeoffs=[s for s,c in cc.items() if not c['B_officially_dominates_A'] and not c['A_officially_dominates_B'] and any(abs(c['fields'][m]['signed_delta'])>EPS for m in METRICS)],unchanged=[s for s,c in cc.items() if all(abs(c['fields'][m]['signed_delta'])<=EPS for m in METRICS)],per_metric={m:dict(Counter(c['fields'][m]['outcome'] for c in cc.values())) for m in METRICS})
 def stage_cost(rc,stage):
  subset=[x for x in rc if x['kind']==stage];return dict(calls=len(subset),input_tokens=sum(x['response']['response'].get('prompt_eval_count',0) for x in subset),accounted_input_tokens=sum(x['capacity']['input_tokens'] for x in subset),output_tokens=sum(x['response']['response'].get('eval_count',0) for x in subset),seconds=sum(x['response']['wall_seconds'] for x in subset),input_token_distribution=distribution([x['capacity']['input_tokens'] for x in subset]))
 costs={key:dict(**{stage:stage_cost(rc,stage) for stage in ('K','catalog','ownership')},source_reconstruction_seconds=source_receipts[key]['source_seconds'],construction_seconds=traces[key]['total_seconds'],affinity_seconds=traces[key]['affinity_seconds'],mechanical_completion_seconds=traces[key]['mechanical_completion_seconds'],capacity_seconds=traces[key]['capacity_seconds'],evaluation_seconds=rows[key]['evaluation_seconds'],export_persistence_seconds=(datetime.datetime.fromisoformat(sealed['seals'][key]['sealed_UTC'])-datetime.datetime.fromisoformat(baselines[key]['completed_UTC'])).total_seconds(),actual_K_to_seal_seconds=run_timing[key]['K_to_seal_seconds'],capacity_splits=len(plans[key].get('capacity_splits',[])),parser_cache_reuses=1,fresh_parser_runs=0,host_completed_TYPEs=traces[key]['host_completed_TYPE_count'],capacity_moves=traces[key]['capacity_move_count'],K_fallback=int(not ks[key]['valid']),catalog_fallback=int(not decisions[key]['valid']),page_failures=traces[key]['page_failures'],basis_issue_count=traces[key]['basis_issue_count']) for key,rc in calls.items()}
 totals={stage:stage_cost([c for rc in calls.values() for c in rc],stage) for stage in ('K','catalog','ownership')}
 totals.update({f:sum(c[f] for c in costs.values()) for f in next(iter(costs.values())) if f not in ('K','catalog','ownership')});totals.update(final_baselines=5,actual_scientific_elapsed_seconds=sealed['total_scientific_seconds'],model_load_seconds=read(a.work/'MODEL_IDENTITY.json')['load_seconds'],setup_seconds=read(a.metadata/'SETUP_RECEIPT.json')['seconds'],quality_retries=0,alternate_Ks=0,alternative_partitions=0,judges=0,TYPE_cards=0,native_binds=0,native_consumer=0,initial_Q=0,Optimizer_R2=0)
 oldsubset={key:oldcost['per_run'][key] for key in EXPECTED};old_flat=[c for key in EXPECTED for c in oldcalls[key]];subset={stage:stage_cost(old_flat,stage) for stage in ('catalog','ownership')}
 pattern55={key:[page_statistics([f'S{v:02d}' if type(v) is int else None for v in __import__('json').loads(c['response']['response']['response']).get('owners',[])]) for c in oldcalls[key] if c['kind']=='ownership'] for key in EXPECTED}
 likeforlike=dict(run_keys=EXPECTED,Task55_per_run=oldsubset,Task55_subset_stages=subset,Task56_stages={stage:totals[stage] for stage in ('K','catalog','ownership')},ownership_input_delta=totals['ownership']['input_tokens']-subset['ownership']['input_tokens'],ownership_input_relative_percent=100*(totals['ownership']['input_tokens']/subset['ownership']['input_tokens']-1),Task55_whole_task_ownership=oldcost['totals']['ownership'],Task55_subset_raw_patterns=pattern55,stage_sums_are_not_elapsed=True)
 a.out.mkdir(parents=True,exist_ok=False);compact_calls={}
 for key,rc in calls.items():
  compact_calls[key]=[]
  for item in rc:
   item=dict(item);req=item.pop('request');h=digest(req);exact(a.out/'requests'/f'{h}.json',req);item['request_file']='requests/'+h+'.json';compact_calls[key].append(item)
 for key,e in exports.items():save(a.out/'exports'/f'{key}.json',e)
 for subject,s in sources.items():save(a.out/'evaluation_inputs'/f'{subject}.json',{k:s[k] for k in ('N','type_ids','graph','D_sha256','source_binding','descriptor_sha256')})
 for h,p in {digest(p):p for p in projections.values()}.items():save(a.out/'projections'/f'{h}.json',p)
 source_map={s:dict(source_features_sha256=digest(x),authenticated_durable_path=source_paths[s],D_sha256=x['D_sha256'],TYPE_order_sha256=digest(x['type_ids']),source_binding=x['source_binding'],descriptor_sha256=x['descriptor_sha256']) for s,x in sources.items()}
 execution=dict(method_freeze=freeze,all_output_seals=sealed,source_receipts=source_receipts,run_timing=run_timing,source_feature_references=source_map,model=read(a.work/'MODEL_IDENTITY.json'),setup=read(a.metadata/'SETUP_RECEIPT.json'),restoration=read(a.metadata/'RESTORATION_RECEIPT.json'),preflight=read(a.work/'PREFLIGHT_CAPACITY.json'),historical_reference=dict(path=ref['drive_path'],sha256=ref['sha256'],members=['METRIC_COMPARISONS.json','SOURCE_AND_EXECUTION.json','COSTS.json','MODEL_CALLS.json'],chain='Authenticated Task55 comparisons bind P0, Task50 and Task54 rows to unchanged source identities'),source_integrity=read(a.metadata/'SOURCE_INTEGRITY.json'),builder_import_audit=read(a.metadata/'BUILDER_IMPORT_AUDIT.json'),elapsed_report_seconds=time.perf_counter()-started)
 verification=dict(status='PASS',all_sealed_UTC=sealed['completed_UTC'],historical_access_UTC=historical_access,evaluation_started_UTC=evaluation_started,all_five_sealed_before_evaluation=True,final_only_evaluations=5,exact_K_TYPE_coverage=True,anchors_retained=True,explicit_keyed_lookup=True,canonical_whole_entries=True,all_local_payloads_reconstructed=True,scalar_K_persisted_first=True,all_page_plans_preflighted=True,source_comparability=compatibility,metric_arithmetic_unchanged=True)
 rec=dict(version=VERSION,quality=quality,costs=totals,primary_K={s:ks[s+'__primary']['chosen_K'] for s in sources},NO_NEW_RUN=['foodfrenzy','sismics-docs','spring-petclinic','acemair','ticket-monster','personal-finance'],historical_outputs_substituted=False,source_route='Fresh source feature reconstruction from authenticated Parser-B caches; zero fresh Java parses',recommendation='Retain every actual output as evidence. Evaluate raw grounding and actual metrics separately. This joint change to K selection and ownership presentation does not isolate causal contributions; fewer patterns or valid JSON alone do not establish architectural quality.',limitations=['Four known development systems and one repeat do not establish generalization or SOTA','Bounded declarations and static neighbors omit runtime behavior','A plausible basis is not semantic ground truth','K and membership effects are not isolated when K differs','Both NED views form one metric family; no aggregate score'])
 outputs={'METHOD_CONFIG.json':freeze['config'],'RECOMMENDATION.json':rec,'BASELINES.json':baselines,'K_DECISIONS.json':ks,'SERVICE_PLANS.json':decisions,'MODEL_CALLS.json':compact_calls,'PAGE_PLANS.json':plans,'CONSTRUCTION_RECEIPTS.json':traces,'OWNERSHIP_TABLE.json':tables,'GROUNDING_ANALYSIS.json':grounding,'METRIC_COMPARISONS.json':comparisons,'REPEAT_ANALYSIS.json':repeat,'COSTS.json':dict(per_run=costs,totals=totals,like_for_like=likeforlike),'SOURCE_AND_EXECUTION.json':execution,'VERIFICATION.json':verification}
 for name,value in outputs.items():save(a.out/name,value)
 shutil.copytree(Path(__file__).parent,a.out/'code/global_k56',ignore=shutil.ignore_patterns('__pycache__'))
 for name in ('REPRODUCE.txt','INHERITED_IDENTITIES.json','DEPENDENCIES.json','PROMPT_TEMPLATES.txt','SOURCE_LOCATIONS.json','HELPER_PREIMAGES.json','HARNESS_ORDER.json'):shutil.copy2(a.metadata/name,a.out/'code'/name)
 for name in ('bootstrap56.py','setup56.py'):shutil.copy2(a.metadata.parent/name,a.out/'code'/name)
 from .report import render
 (a.out/'REPORT.md').write_text(render(outputs),encoding='utf-8');print('TASK56_EVALUATION_COMPLETE',__import__('json').dumps(dict(quality=quality,costs=totals)),flush=True)

def main():
 p=argparse.ArgumentParser()
 for n in ('work','metadata','out','report-references'):p.add_argument('--'+n,type=Path,required=True)
 evaluate(p.parse_args())
if __name__=='__main__':main()
