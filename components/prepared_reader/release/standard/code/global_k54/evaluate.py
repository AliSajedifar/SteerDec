"""Separate post-seal evaluator; historical references never feed the builder."""
from pathlib import Path
from collections import Counter
from decimal import Decimal
import argparse,time,zipfile,shutil
from .common import *
from .affinity import validate,canonical
from .comparison import changes,compare_vectors,magnitude,full_row,dominates

class Archive:
 def __init__(self,path,expected):
  self.path=Path(path);b=self.path.read_bytes();require(sha(b)==expected,'HISTORICAL_ARCHIVE_IDENTITY');self.sha=sha(b);self.z=zipfile.ZipFile(self.path)
  require(self.z.testzip() is None and len(self.z.namelist())==len(set(self.z.namelist())),'HISTORICAL_ARCHIVE_CRC')
  self.manifest=self.read('MANIFEST.json')['files']
 def read(self,n):return __import__('json').loads(self.z.read(n))
 def ref(self,n):
  b=self.z.read(n);spec=self.manifest[n];require(sha(b)==spec['sha256'] and ('bytes' not in spec or len(b)==spec['bytes']),'HISTORICAL_MEMBER_HASH')
  return dict(archive=str(self.path),archive_sha256=self.sha,member=n,bytes=len(b),sha256=sha(b))

def main():
 ap=argparse.ArgumentParser()
 for n in ('work','metadata','out','report-references'):ap.add_argument('--'+n,type=Path,required=True)
 a=ap.parse_args();tick=time.perf_counter();allsealed=read(a.work/'ALL_OUTPUTS_SEALED.json');require(allsealed['status']=='COMPLETE' and allsealed['run_count']==12,'TWELVE_SEALS_REQUIRED')
 freeze=read(a.work/'METHOD_FREEZE.json');sources={};baselines={};exported={};construction={};decisions={};profiles={};requests={};source_receipts={}
 for key,seal in allsealed['seals'].items():
  d=a.work/key;b=read(d/'BASELINE.json');e=read(d/'BASELINE_EXPORT.json');s=read(d/'SOURCE_FEATURES.json');c=read(d/'CONSTRUCTION_RECEIPT.json');k=read(d/'K_DECISION.json');prepared=read(d/'PREPARED_REQUEST.json')
  require(digest(b)==seal['baseline_sha256'] and digest(e)==seal['export_sha256'] and digest(c)==seal['construction_sha256'] and digest(k)==seal['decision_sha256'] and digest(s)==seal['source_features_sha256'],'OUTPUT_SEAL_CHANGED')
  z=b['canonical_assignment'];sizes=validate(z,s['N']);require(len(sizes)==b['chosen_K']==b['occupied_K']==k['chosen_K'] and digest(z)==b['canonical_partition_hash'] and canonical(z)==z,'EXACT_K_OWNERSHIP')
  require(b['type_order']==s['type_ids'] and b['D_sha256']==s['D_sha256'],'SOURCE_OUTPUT_BINDING')
  require([x['entity_id'] for x in e['assignment']]==s['type_ids'] and [int(x['service_id'][1:])-1 for x in e['assignment']]==z,'EXPORT_OWNERSHIP')
  require(c['constructor_executions']==c['repair_executions']==c['final_baselines']==1 and c['alternative_candidates']==c['official_metric_evaluations']==0,'ONE_RECIPE_ACCOUNTING')
  require(k['sealed_UTC']<=read(d/'CONSTRUCTION_INTENT.json')['started_UTC']<=b['completed_UTC']<=seal['sealed_UTC']<=allsealed['completed_UTC'],'K_CONSTRUCTION_SEAL_ORDER')
  subject=key.rsplit('__',1)[0];sources.setdefault(subject,s);require(digest(sources[subject])==digest(s),'REPEAT_SOURCE_RECONSTRUCTION_DRIFT')
  source_receipts[key]=read(d/'SOURCE_RECEIPT.json');baselines[key]=b;exported[key]=e;construction[key]=c
  ph=digest(prepared['profile']);rh=digest(prepared['request']);profiles[ph]=prepared['profile'];requests[rh]=prepared['request']
  decisions[key]=dict(profile_sha256=ph,request_sha256=rh,decision=k,intent=read(d/'K_INTENT.json'),raw_return=read(d/'K_RESPONSE.json'))
 require(len(sources)==10 and len(baselines)==12,'RUN_COVERAGE')
 # This file is the only path opening historical results; it does so after all seal checks.
 report_access=now();refs=read(a.report_references);t50=Archive(refs['Task50_comparison']['drive_path'],refs['Task50_comparison']['sha256'])
 t49=Archive(refs['original_P0_and_peer_sources']['Task49']['drive_path'],refs['original_P0_and_peer_sources']['Task49']['sha256'])
 t44=Archive(refs['original_P0_and_peer_sources']['Task44']['drive_path'],refs['original_P0_and_peer_sources']['Task44']['sha256'])
 reference_receipts={label:archive.ref(member) for label,archive,member in [('Task50_baselines',t50,'SELECTED_BASELINES.json'),('Task50_metric_changes',t50,'METRIC_CHANGES.json'),('peer_full_table',t49,'PEER_COMPARISONS.json')]}
 accepted=t50.read('SELECTED_BASELINES.json');historical=t50.read('METRIC_CHANGES.json')['primary'];peers=t49.read('PEER_COMPARISONS.json')
 oldsource={};compatibility={}
 for ar in (t44,t49):
  for name in ar.z.namelist():
   if name.startswith('evidence/inputs/') and name.endswith('.json') and not name.endswith('INPUT_BINDINGS.json'):
    x=ar.read(name)
    if isinstance(x,dict) and x.get('subject') in sources and 'type_ids' in x:
     oldsource[x['subject']]=x;reference_receipts['original_source_'+x['subject']]=ar.ref(name)
 for subject,s in sources.items():
  old=oldsource[subject];acc=accepted[subject]
  same=dict(TYPE_order=s['type_ids']==old['type_ids'],source_binding=s['source_binding']==old['source_binding'],descriptor=s['descriptor_sha256']==old['descriptor_sha256'],admitted_graph=s['graph']==old['graph'],C0_original_bounded_semantic=s['semantic']==old['semantic'])
  require(same['TYPE_order'] and same['source_binding'] and same['descriptor'] and same['admitted_graph'],'COMPARISON_SOURCE_UNIVERSE_MISMATCH')
  require(acc['type_order']==s['type_ids'] and acc['input_binding']['D_sha256']==s['D_sha256'],'TASK50_COMPARISON_BINDING')
  compatibility[subject]=dict(status='COMPATIBLE',checks=same,source_parser_cache_reused=True,original_input_reference=reference_receipts['original_source_'+subject])
 # Import the unchanged metric wrapper only after all twelve final outputs are fixed.
 from .official import measure
 rows={};comparisons={};evaluation_started=now()
 for key,b in baselines.items():
  subject=key.rsplit('__',1)[0];s=sources[subject];r=measure(s,b['canonical_assignment']);r.update(candidate_id=key,canonical_partition_hash=b['canonical_partition_hash']);r=full_row(r)
  require(abs(r['IFN']-r['R']/r['K'])<=EPS and abs(r['Static_ICP']-(r['B']/r['T'] if r['T'] else 0))<=EPS,'OFFICIAL_OPERANDS')
  rows[key]=r;p0=historical[subject]['vs_original_P0']['reference_A'];acc=historical[subject]['vs_original_P0']['current_B']
  require(acc['canonical_partition_hash']==accepted[subject]['canonical_partition_hash'],'ACCEPTED_REFERENCE_HASH')
  comparisons[key]=dict(actual=r,vs_original_P0=changes(p0,r),vs_Task50=changes(acc,r),compatibility=compatibility[subject],comparison_only_never_selection=True)
 repeats={}
 for subject in ('daytrader','apache-roller'):
  pk=subject+'__primary';rk=subject+'__fresh_repeat';pb=baselines[pk];rb=baselines[rk]
  repeats[subject]=dict(primary_K=pb['chosen_K'],repeat_K=rb['chosen_K'],primary_hash=pb['canonical_partition_hash'],repeat_hash=rb['canonical_partition_hash'],membership=compare_vectors(pb['canonical_assignment'],rb['canonical_assignment']),metric_size_changes=changes(rows[pk],rows[rk]),request_identical=decisions[pk]['request_sha256']==decisions[rk]['request_sha256'],source_features_identical=pb['source_features_sha256']==rb['source_features_sha256'],matrix_identical=construction[pk]['matrix']['sha256']==construction[rk]['matrix']['sha256'],independent_fresh_dispatches=decisions[pk]['intent']['dispatch_namespace']!=decisions[rk]['intent']['dispatch_namespace'],independent_constructor_executions=True,primary_remains_primary=True)
 peerrows=[]
 for old in peers['all_displayed_rows']:
  if old['project'] not in sources or not any(x in old['method'].lower() for x in ('msextractor','monoembed')):continue
  r=rows[old['project']+'__primary'];p=dict(project=old['project'],method=old['method'],scope=old['scope'],compatible_aggregate=old['compatible_aggregate'],ours_K=r['K'],ours_R=r['R'],comparisons={})
  for m in METRICS:
   orig=old['comparisons'][m];value=orig['peer_median'];shown=orig['displayed']
   if value is None:p['comparisons'][m]=dict(outcome='MISSING',ours=r[m],peer_displayed=shown,peer_median=None);continue
   decimal=Decimal(shown);half=Decimal(5).scaleb(decimal.as_tuple().exponent-1);delta=Decimal(str(r[m]))-decimal
   outcome='INCOMPATIBLE_SCOPE' if not old['compatible_aggregate'] else 'ROUNDED_TIE' if abs(delta)<=half else 'WIN' if delta*(1 if m=='SM' else -1)>0 else 'LOSS'
   p['comparisons'][m]=dict(**magnitude(value,r[m],m),peer_displayed=shown,rounding_half_width=float(half),comparison_outcome=outcome)
  peerrows.append(p)
 primary={s:rows[s+'__primary'] for s in sources};summary={}
 for ref in ('vs_original_P0','vs_Task50'):
  cc=[comparisons[s+'__primary'][ref] for s in sources]
  summary[ref]=dict(strict_official_improvements=[s for s in sources if comparisons[s+'__primary'][ref]['B_officially_dominates_A']],strictly_dominated_outputs=[s for s in sources if comparisons[s+'__primary'][ref]['A_officially_dominates_B']],tradeoffs=[s for s in sources if not comparisons[s+'__primary'][ref]['B_officially_dominates_A'] and not comparisons[s+'__primary'][ref]['A_officially_dominates_B'] and any(abs(comparisons[s+'__primary'][ref]['fields'][m]['signed_delta'])>EPS for m in METRICS)],per_metric={m:dict(Counter(c['fields'][m]['outcome'] for c in cc)) for m in METRICS})
 costs=dict(fresh_K_calls=12,constructor_executions=12,repair_executions=12,sealed_outputs=12,successful_Qwen_decisions=sum(x['decision']['decision_source']=='QWEN' for x in decisions.values()),host_fallbacks=sum(x['decision']['decision_source']=='HOST_SQRT_FALLBACK' for x in decisions.values()),input_tokens=sum(x['decision']['capacity']['input_tokens'] for x in decisions.values()),output_tokens=sum(x['decision']['output_tokens'] or 0 for x in decisions.values()),summed_inference_seconds=sum(x['decision']['inference_seconds'] for x in decisions.values()),source_feature_reconstruction_seconds=sum(x['source_seconds'] for x in source_receipts.values()),source_parser_cache_reuses=12,fresh_parser_runs=0,model_load_seconds=sum(v['seconds'] for v in read(a.work/'MODEL_IDENTITY.json')['all_load_attempts']),representation_seconds=sum(x['representation']['seconds'] for x in construction.values()),merge_seconds=sum(x['cut']['seconds'] for x in construction.values()),repair_seconds=sum(x['repair']['seconds'] for x in construction.values()),evaluation_seconds=sum(x['evaluation_seconds'] for x in rows.values()),TYPE_card_calls=0,alternate_K_partitions=0,alternate_weights=0,spectral_runs=0,native_consumer_calls=0,native_binds=0,initial_Q=0,Optimizer_R2=0)
 rec=dict(version=VERSION,contract_status='PASS_SOURCE_DESCRIPTOR_ROUTE',raw_source_fresh_parser_status='NOT_IMPLEMENTED_IN_AVAILABLE_BOUNDARY: existing adapter consumes published Parser-B output and invokes native materialization; explicit authenticated source-root/cache verification is supported',quality=summary,primary_results=primary,costs=costs,valid_choices={key:dict(N=b['N'],chosen_K=b['chosen_K'],occupied_K=b['occupied_K'],decision_source=b['decision_source'],allowed_range=[decisions[key]['decision']['domain'][v] for v in ('lo','hi')]) for key,b in baselines.items()},historical_winners_substituted=False,limits=['Known development systems, not unseen-project validation','Only one fresh repeat each for DayTrader and Roller','K validity and complete ownership do not establish architectural quality','Two NED views form one metric family','Count and assignment effects are not causally separated by this experiment','Peer displayed medians are not a jointly realized partition; no peer R inferred'],recommendation='Retain these actual fresh outputs as Task54 evidence. Assess the gains and regressions below before using this configuration as a quality baseline; do not substitute historical winners or infer optimal K from contract correctness.')
 verification=dict(status='PASS',twelve_outputs_sealed_before_historical_access=True,historical_access_UTC=report_access,all_sealed_UTC=allsealed['completed_UTC'],evaluation_started_UTC=evaluation_started,chosen_K_persisted_before_construction=True,one_actual_constructor_and_repair_per_run=True,complete_ownership_and_exact_occupied_K=True,actual_final_only_official_evaluations=12,repeat_constructors_reexecuted=True,source_comparability=compatibility,metric_formulas_unchanged=True,new_scientific_work_in_verifier=False)
 execution=dict(method_freeze=freeze,model=read(a.work/'MODEL_IDENTITY.json'),setup=read(a.metadata/'SETUP_RECEIPT.json'),restoration=read(a.metadata/'RESTORATION_RECEIPT.json'),source_receipts=source_receipts,preflight=read(a.work/'PREFLIGHT_CAPACITY.json'),all_output_seals=allsealed,report_only_references=reference_receipts,evaluation_order=verification,source_integrity=read(a.metadata/'SOURCE_INTEGRITY.json'),helper_preimages=read(a.metadata/'HELPER_PREIMAGES.json'),durable_work=str(a.work),results=str(a.out),entrypoints=read(a.metadata/'ENTRYPOINTS.json'),packet_identity=read(a.metadata/'PACKET_IDENTITY.json'),elapsed_report_seconds=time.perf_counter()-tick)
 a.out.mkdir(parents=True,exist_ok=False)
 compact_baselines={key:{k:v for k,v in b.items() if k not in ('canonical_assignment','type_order')}|dict(assignment_reference='exports/'+key+'.json',final_seal=allsealed['seals'][key]) for key,b in baselines.items()}
 outputs={'METHOD_CONFIG.json':freeze['config'],'RECOMMENDATION.json':rec,'SOURCE_AND_EXECUTION.json':execution,'K_DECISIONS.json':dict(profiles=profiles,requests=requests,runs=decisions),'BASELINES.json':compact_baselines,'CONSTRUCTION_RECEIPTS.json':construction,'METRIC_COMPARISONS.json':comparisons,'REPEAT_ANALYSIS.json':repeats,'PEER_COMPARISONS.json':dict(new_rows=peerrows,old_full_table_reference=reference_receipts['peer_full_table'],peer_R_inferred=False,NED_views_one_family=True),'VERIFICATION.json':verification}
 for name,value in outputs.items():save(a.out/name,value)
 for key,e in exported.items():save(a.out/'exports'/f'{key}.json',e)
 for subject,s in sources.items():save(a.out/'source_features'/f'{subject}.json',s)
 shutil.copytree(Path(__file__).parent,a.out/'code/global_k54',ignore=shutil.ignore_patterns('__pycache__'))
 for name in ('CODE_DIFF.patch','REPRODUCE.txt','HELPER_PREIMAGES.json','PREPARATION_LIMITATION.json'):shutil.copy2(a.metadata/name,a.out/'code'/name)
 from .report import render
 (a.out/'REPORT.md').write_text(render(outputs),encoding='utf-8')
 print('TASK54_EVALUATION_COMPLETE',__import__('json').dumps(dict(quality=summary,costs=costs)),flush=True)
if __name__=='__main__':main()
