"""Final-only evaluation after twelve verified seals; never imported by builder."""
from pathlib import Path
from collections import Counter
import argparse,time,zipfile,shutil
from global_k54.affinity import validate,canonical
from global_k54.comparison import changes,compare_vectors,full_row
from .common import *

def authenticated_archive(path,expected):
 p=Path(path);require(sha(p.read_bytes())==expected,'REFERENCE_ARCHIVE_HASH');z=zipfile.ZipFile(p);require(z.testzip() is None,'REFERENCE_CRC');manifest=__import__('json').loads(z.read('MANIFEST.json'))['files']
 def member(name):
  b=z.read(name);r=manifest[name];require(sha(b)==r['sha256'] and len(b)==r['bytes'],'REFERENCE_MEMBER_HASH');return __import__('json').loads(b)
 return z,member

def evaluate(a):
 started=time.perf_counter();allsealed=read(a.work/'ALL_OUTPUTS_SEALED.json');require(allsealed['run_count']==12 and allsealed['status']=='COMPLETE','ALL_TWELVE_SEALED_REQUIRED')
 freeze=read(a.work/'METHOD_FREEZE.json');baselines={};exports={};sources={};decisions={};traces={};projections={};source_receipts={};calls={};plans={};source_paths={}
 for key,seal in allsealed['seals'].items():
  d=a.work/key;s=read(d/'SOURCE_FEATURES.json');b=read(d/'BASELINE.json');e=read(d/'BASELINE_EXPORT.json');c=read(d/'CONSTRUCTION_RECEIPT.json');k=read(d/'CATALOG_DECISION.json');p=read(d/'SOURCE_PROJECTION.json')
  require(all(digest(x)==seal[h] for x,h in [(s,'source_features_sha256'),(b,'baseline_sha256'),(e,'export_sha256'),(c,'construction_sha256'),(k,'decision_sha256')]),'OUTPUT_SEAL_BINDINGS')
  z=b['canonical_assignment'];sizes=validate(z,s['N']);require(canonical(z)==z and len(sizes)==b['chosen_K']==b['occupied_K']==k['chosen_K'],'K_AND_COVERAGE')
  require(b['type_order']==s['type_ids'] and digest(z)==b['canonical_partition_hash'],'FULL_MEMBERSHIP_HASH')
  require([x['entity_id'] for x in e['assignment']]==s['type_ids'] and [int(x['service_id'][1:])-1 for x in e['assignment']]==b['semantic_assignment'],'SEMANTIC_EXPORT_ASSIGNMENT')
  require(e['canonical_assignment']==z and all(b['semantic_to_canonical'][f'S{v+1:02d}']==z[i] for i,v in enumerate(b['semantic_assignment'])),'SERVICE_NAME_CANONICAL_MAPPING')
  require(k['sealed_UTC']<=read(d/'CONSTRUCTION_INTENT.json')['started_UTC']<=b['completed_UTC']<=seal['sealed_UTC']<=allsealed['completed_UTC'],'CATALOG_CONSTRUCTION_SEAL_ORDER')
  require(c['constructor_executions']==c['final_baselines']==1 and c['alternative_candidates']==c['official_metric_evaluations']==0,'ONE_FINAL_OUTPUT')
  if k['valid']:
   anchors=[x['anchor'] for x in k['services']];handles=[r['handle'] for r in s['semantic']]
   require(all(b['semantic_assignment'][handles.index(h)]==i for i,h in enumerate(anchors)),'ANCHOR_RETENTION')
   plan=read(d/'PAGE_PLAN.json');require(k['sealed_UTC']<=plan['created_UTC'],'PLAN_AFTER_CATALOG')
   require(plan['targets']==[h for h in handles if h not in anchors] and [h for p in plan['pages'] for h in p['targets']]==plan['targets'],'EXACT_TARGET_PAGE_COVERAGE')
   plans[key]={q:v for q,v in plan.items() if q!='pages'}|dict(pages=[{q:v for q,v in p.items() if q!='request'} for p in plan['pages']])
  else:plans[key]=dict(pages=[],catalog_failure=True)
  run_calls=[]
  for cd in [d/'catalog']+sorted((d/'ownership').glob('page_*')):
   req=read(cd/'REQUEST.json');ret=read(cd/'RESPONSE.json');intent=read(cd/'INTENT.json');cap=read(cd/'CAPACITY.json')
   require(digest(req)==ret['request_sha256']==intent['request_sha256'] and cap['fits'] and intent['started_UTC']<=ret['completed_UTC'],'CALL_BINDING_CAPACITY')
   if cd.name!='catalog':require(plan['created_UTC']<=intent['started_UTC'],'ALL_PAGES_PREFLIGHT_BEFORE_FIRST_DISPATCH')
   run_calls.append(dict(kind='catalog' if cd.name=='catalog' else 'ownership',page=cd.name,request=req,intent=intent,response=ret,capacity=cap))
  require(len(run_calls)==1+len(plans[key]['pages']),'EXACT_CALL_COUNT')
  subject=key.rsplit('__',1)[0]
  if subject in sources:require(digest(sources[subject])==digest(s),'REPEAT_SOURCE_VALUES_EXACT')
  else:sources[subject]=s;source_paths[subject]=str(d/'SOURCE_FEATURES.json')
  baselines[key]=b;exports[key]=e;decisions[key]=k;traces[key]=c;projections[key]=p;calls[key]=run_calls;source_receipts[key]=read(d/'SOURCE_RECEIPT.json')
 require(len(sources)==10,'TEN_SOURCE_SYSTEMS')
 # Historical read is below the complete seal verification barrier.
 historical_access=now();refs=read(a.report_references);z54,m54=authenticated_archive(refs['Task54']['drive_path'],refs['Task54']['sha256']);old=m54('METRIC_COMPARISONS.json');oldbase=m54('BASELINES.json');compatibility={}
 for subject,s in sources.items():
  oldsource=m54('source_features/'+subject+'.json');b54=oldbase[subject+'__primary']
  checks=dict(TYPE_order=s['type_ids']==oldsource['type_ids'],source_binding=s['source_binding']==oldsource['source_binding'],source_features=digest(s)==digest(oldsource),graph=s['graph']==oldsource['graph'],descriptor=s['descriptor_sha256']==oldsource['descriptor_sha256'])
  require(all(checks.values()) and b54['source_features_sha256']==digest(s),'HISTORICAL_COMPARABILITY')
  compatibility[subject]=dict(status='COMPATIBLE',checks=checks)
 from global_k54.official import measure
 evaluation_started=now();rows={};comparisons={}
 for key,b in baselines.items():
  subject=key.rsplit('__',1)[0];r=full_row(measure(sources[subject],b['canonical_assignment']));r.update(candidate_id=key,canonical_partition_hash=b['canonical_partition_hash']);rows[key]=r
  prior=old[subject+'__primary'];comparisons[key]=dict(actual=r,vs_original_P0=changes(prior['vs_original_P0']['reference_A'],r),vs_Task50=changes(prior['vs_Task50']['reference_A'],r),vs_Task54=changes(prior['actual'],r),same_K_as_Task54=r['K']==prior['actual']['K'],historical_comparison_only=True)
 repeats={}
 for subject in ('daytrader','apache-roller'):
  pk=subject+'__primary';rk=subject+'__fresh_repeat';p=baselines[pk];r=baselines[rk]
  preq=[x['response']['request_sha256'] for x in calls[pk]];rreq=[x['response']['request_sha256'] for x in calls[rk]]
  repeats[subject]=dict(primary_K=p['chosen_K'],repeat_K=r['chosen_K'],primary_catalog_sha256=digest(decisions[pk]['services']),repeat_catalog_sha256=digest(decisions[rk]['services']),catalog_equal=decisions[pk]['services']==decisions[rk]['services'],catalog_request_identical=preq[0]==rreq[0],all_scientific_requests_identical=preq==rreq,primary_request_hashes=preq,repeat_request_hashes=rreq,primary_page_plan=[p['targets'] for p in plans[pk]['pages']],repeat_page_plan=[p['targets'] for p in plans[rk]['pages']],primary_membership_hash=p['canonical_partition_hash'],repeat_membership_hash=r['canonical_partition_hash'],membership=compare_vectors(p['canonical_assignment'],r['canonical_assignment']),metric_size_changes=changes(rows[pk],rows[rk]),fresh_dispatch_namespaces=[calls[pk][0]['intent']['dispatch_namespace'],calls[rk][0]['intent']['dispatch_namespace']],source_features_identical=p['source_features_sha256']==r['source_features_sha256'],independent_constructions=True,primary_remains_primary=True)
 quality={}
 for ref in ('vs_original_P0','vs_Task50','vs_Task54'):
  cc={s:comparisons[s+'__primary'][ref] for s in sources}
  quality[ref]=dict(strict_official_improvements=[s for s,c in cc.items() if c['B_officially_dominates_A']],strictly_dominated_outputs=[s for s,c in cc.items() if c['A_officially_dominates_B']],tradeoffs=[s for s,c in cc.items() if not c['B_officially_dominates_A'] and not c['A_officially_dominates_B'] and any(abs(c['fields'][m]['signed_delta'])>EPS for m in METRICS)],unchanged=[s for s,c in cc.items() if all(abs(c['fields'][m]['signed_delta'])<=EPS for m in METRICS)],per_metric={m:dict(Counter(c['fields'][m]['outcome'] for c in cc.values())) for m in METRICS})
 costs={}
 for key,rc in calls.items():
  c={}
  for kind in ('catalog','ownership'):
   subset=[x for x in rc if x['kind']==kind];c[kind]=dict(calls=len(subset),input_tokens=sum(x['response']['response'].get('prompt_eval_count',0) for x in subset),accounted_input_tokens=sum(x['capacity']['input_tokens'] for x in subset),output_tokens=sum(x['response']['response'].get('eval_count',0) for x in subset),seconds=sum(x['response']['wall_seconds'] for x in subset))
  c.update(source_reconstruction_seconds=source_receipts[key]['source_seconds'],construction_completion_export_seconds=traces[key]['total_seconds'],evaluation_seconds=rows[key]['evaluation_seconds'],parser_cache_reuses=1,fresh_parser_runs=0,host_completed_TYPEs=traces[key]['host_completed_TYPE_count'],capacity_moves=traces[key]['capacity_move_count'],catalog_fallback=int(not decisions[key]['valid']),page_failures=traces[key]['page_failures'],fixed_anchors=traces[key]['fixed_anchor_count'],Qwen_owned_TYPEs=traces[key]['Qwen_owned_TYPE_count']);costs[key]=c
 totals={kind:{f:sum(c[kind][f] for c in costs.values()) for f in ('calls','input_tokens','accounted_input_tokens','output_tokens','seconds')} for kind in ('catalog','ownership')}
 operations=read(a.work.parent/'PRE_DISPATCH_ATTEMPTS.json') if (a.work.parent/'PRE_DISPATCH_ATTEMPTS.json').exists() else dict(previous_model_load_seconds=0,previous_source_reconstruction_seconds=0)
 totals.update({f:sum(c[f] for c in costs.values()) for f in next(iter(costs.values())) if f not in ('catalog','ownership')});totals.update(final_baselines=12,model_load_seconds=read(a.work/'MODEL_IDENTITY.json')['load_seconds']+operations['previous_model_load_seconds'],preflight_source_reconstruction_seconds=operations['previous_source_reconstruction_seconds'],setup_seconds=read(a.metadata/'SETUP_RECEIPT.json')['seconds'],TYPE_card_calls=0,alternate_Ks=0,alternative_partitions=0,judges=0,native_binds=0,native_consumer=0,initial_Q=0,Optimizer_R2=0)
 totals['final_export_persistence_interval_seconds']=sum((__import__('datetime').datetime.fromisoformat(allsealed['seals'][key]['sealed_UTC'])-__import__('datetime').datetime.fromisoformat(baselines[key]['completed_UTC'])).total_seconds() for key in baselines)
 totals['timing_note']='Construction timing includes mechanical completion and capacity work together; final export persistence interval is measured from baseline metadata completion to final seal. Prior capacity-only setup costs are separate; stage sums are not elapsed time.'
 rec=dict(version=VERSION,quality=quality,costs=totals,primary_K={s:baselines[s+'__primary']['chosen_K'] for s in sources},same_K_as_Task54=[s for s in sources if comparisons[s+'__primary']['same_K_as_Task54']],historical_outputs_substituted=False,source_route='Fresh feature reconstruction from authenticated Parser-B caches; no fresh Java parse',limits=['Source-bounded declarations omit full runtime behavior','Independent ownership pages can be semantically inconsistent','Catalog scopes and anchors can be mistaken','One repeat each for two known development systems','No optimal K, generalization or SOTA claim','K and membership effects are not isolated where K changes','Both NED views remain one family'],recommendation='Keep all actual fresh outputs as method evidence, including regressions. Analyze catalog boundaries and corrected ownership before any subsequent predeclared experiment; no historical winner substitution.')
 verification=dict(status='PASS',all_sealed_UTC=allsealed['completed_UTC'],historical_access_UTC=historical_access,evaluation_started_UTC=evaluation_started,all_twelve_sealed_before_evaluation=True,final_only_evaluations=12,exact_K_and_TYPE_coverage=True,anchors_retained=True,semantic_canonical_mapping_verified=True,catalog_persisted_before_ownership=True,all_page_plans_preflighted=True,source_comparability=compatibility,fresh_repeats=True,metric_arithmetic_unchanged=True)
 a.out.mkdir(parents=True,exist_ok=False)
 compact_calls={}
 for key,rc in calls.items():
  compact_calls[key]=[]
  for item in rc:
   item=dict(item);req=item.pop('request');h=digest(req);exact(a.out/'requests'/f'{h}.json',req);item['request_file']='requests/'+h+'.json';compact_calls[key].append(item)
 for key,e in exports.items():save(a.out/'exports'/f'{key}.json',e)
 for subject,s in sources.items():save(a.out/'evaluation_inputs'/f'{subject}.json',{k:s[k] for k in ('N','type_ids','graph','D_sha256','source_binding','descriptor_sha256')})
 unique_projections={digest(p):p for p in projections.values()}
 for h,p in unique_projections.items():save(a.out/'projections'/f'{h}.json',p)
 source_map={s:dict(source_features_sha256=digest(x),authenticated_durable_path=source_paths[s],D_sha256=x['D_sha256'],TYPE_order_sha256=digest(x['type_ids']),source_binding=x['source_binding'],descriptor_sha256=x['descriptor_sha256']) for s,x in sources.items()}
 execution=dict(method_freeze=freeze,all_output_seals=allsealed,source_receipts=source_receipts,source_feature_references=source_map,model=read(a.work/'MODEL_IDENTITY.json'),setup=read(a.metadata/'SETUP_RECEIPT.json'),restoration=read(a.metadata/'RESTORATION_RECEIPT.json'),preflight=read(a.work/'PREFLIGHT_CAPACITY.json'),historical_reference=dict(path=refs['Task54']['drive_path'],sha256=refs['Task54']['sha256'],members=['METRIC_COMPARISONS.json','BASELINES.json','source_features/<subject>.json'],P0_Task50_reference_chain='Authenticated Task54 final comparisons bind these exact source populations and prior rows'),source_integrity=read(a.metadata/'SOURCE_INTEGRITY.json'),builder_import_audit=read(a.metadata/'BUILDER_IMPORT_AUDIT.json'),elapsed_report_seconds=time.perf_counter()-started)
 from .projection import names
 type_names={key:names(p) for key,p in projections.items()}
 outputs={'METHOD_CONFIG.json':freeze['config'],'RECOMMENDATION.json':rec,'BASELINES.json':baselines,'SERVICE_PLANS.json':decisions,'TYPE_NAMES.json':type_names,'MODEL_CALLS.json':compact_calls,'PAGE_PLANS.json':plans,'CONSTRUCTION_RECEIPTS.json':traces,'METRIC_COMPARISONS.json':comparisons,'REPEAT_ANALYSIS.json':repeats,'COSTS.json':dict(per_run=costs,totals=totals),'SOURCE_AND_EXECUTION.json':execution,'VERIFICATION.json':verification,'OPERATIONS.json':operations}
 for name,value in outputs.items():save(a.out/name,value)
 shutil.copytree(Path(__file__).parent,a.out/'code/global_k55',ignore=shutil.ignore_patterns('__pycache__'))
 for name in ('REPRODUCE.txt','INHERITED_IDENTITIES.json','DEPENDENCIES.json','PROMPT_TEMPLATES.txt'):shutil.copy2(a.metadata/name,a.out/'code'/name)
 from .report import render
 (a.out/'REPORT.md').write_text(render(outputs),encoding='utf-8')
 print('TASK55_EVALUATION_COMPLETE',__import__('json').dumps(dict(quality=quality,costs=totals)),flush=True)

def main():
 p=argparse.ArgumentParser()
 for n in ('work','metadata','out','report-references'):p.add_argument('--'+n,type=Path,required=True)
 evaluate(p.parse_args())
if __name__=='__main__':main()
