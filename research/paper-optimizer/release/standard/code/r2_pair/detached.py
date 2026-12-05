"""Fixed-state reporting only. Imported by report after the online runner ends."""
import json,hashlib,time
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sha(x):return hashlib.sha256(canon(x).encode()).hexdigest()

def observe(partition, view_name, frozen):
 from steerdec.pilot_contracts import PilotConfig,PilotState
 from steerdec.pilot_proposals import state_dict
 from steerdec.v3_contract import context_from_record,context_record
 from steerdec.v3_turbomq import fingerprint
 from steerdec.weighted_representation import WeightedGraph,measure_weighted
 from steerdec.postrun_evaluation import EvaluationView,evaluate
 t=time.perf_counter();cpu=time.process_time()
 cfg=PilotConfig.from_dict(partition['configuration']);original=partition['state'];ctx=deepcopy(frozen['context'])
 assert cfg.entity_ids==tuple(ctx['configuration']['entity_ids'])
 ctx['configuration']=cfg.to_dict();ctx['evidence_sha256']=fingerprint({k:v for k,v in ctx.items() if k!='evidence_sha256'})
 context=context_from_record(ctx);ctx=context_record(context)
 g=deepcopy(frozen['graph']);old_g=sha(g['edges']);g.update(configuration=cfg.to_dict(),old_context_id=context.context_id,old_evidence_sha256=ctx['evidence_sha256'])
 graph=WeightedGraph(cfg,context.preparation_id,tuple((e['a'],e['b'],e['weight']) for e in g['edges']),canon(g))
 state=PilotState.from_candidate(context.preparation_id,original['assignments'],cfg);sd=state_dict(state)
 v=deepcopy(frozen['view']);calls=tuple(map(tuple,v['calls']));binding=v['binding'];binding.update(service_ids=list(cfg.service_ids))
 coverage=v['coverage'].get('enriched',v['coverage'])
 ev=EvaluationView(context.preparation_id,canon(cfg.to_dict()),calls,canon(binding),canon(coverage))
 assert sha(g['edges'])==old_g and list(map(list,calls))==frozen['view']['calls']
 m=measure_weighted(graph,state);q=m['q'];ob=evaluate(ev,sd)
 owner={x['entity_id']:x['service_id'] for x in sd['assignments']}
 cut=[e for e in g['edges'] if owner[e['a']]!=owner[e['b']]]
 identity=dict(original_state_id=original['state_id'],evaluated_state_id=state.state_id,configuration_id=fingerprint(cfg.to_dict()),graph_id=graph.context_id,view_id=ev.identity,formula_implementation=frozen['implementation'])
 return dict(namespace='DETACHED_COMPARISON',partition=partition['name'],view=view_name,k=cfg.k,identity=identity,observation_id=fingerprint(identity),state=sd,original_state=original,configuration=cfg.to_dict(),Q=dict(exact=str(q),decimal=float(q)),observation=ob,sizes=ob['service_sizes'],cut_weight=m['crossing_weight'],cut_edge_count=len(cut),cut_edges=cut,numeric_graph_sha256=old_g,directed_calls_sha256=sha(frozen['view']['calls']),origin='FRESH_CPU_FIXED_STATE',invocation='post-seal detached observer',reuse=False,observed_at=datetime.now(timezone.utc).isoformat(),wall_seconds=time.perf_counter()-t,cpu_seconds=time.process_time()-cpu,target_inference=0,scans=0)

def owner_comparisons(source, states, root):
 """Optional failures are caught per view by the reporter; never govern closure."""
 from steerdec.v3_turbomq import fingerprint
 data=Path(source)/'detached';saved=json.loads((data/'comparisons.json').read_bytes());rows=list(saved['observations']);issues=list(saved.get('unavailable',[]))
 endpoints=[r for r in states if r.get('retained_endpoint') and r.get('scientifically_closed')]
 for endpoint in endpoints:
  st=endpoint['state'];cfg=json.loads((Path(source)/'pair_data/P0.jsonl').read_bytes())['validated_configuration']
  p=dict(name='B_FINAL',state=st,configuration=cfg)
  for name in ['B','A']:
   try:
    frozen=json.loads((data/(name+'-view.json')).read_bytes())
    # Exact state/owner/view reuse, not a state label match.
    found=next((r for r in rows if r['view']==name and r['original_state']['assignments']==st['assignments'] and r['configuration']==cfg),None)
    if found:
     rows.append(dict(found,partition='B_FINAL',origin='REUSED_EXACT_PARTITION_VIEW_CONFIGURATION',reuse=True,reused_observation_id=found['observation_id'],wall_seconds=0,cpu_seconds=0))
    else:
     key=fingerprint(dict(state=st,view=frozen,configuration=cfg));cache=Path(root)/'detached-comparison-cache'/(key+'.json')
     if cache.exists():
      record=json.loads(cache.read_bytes());assert record['request_key']==key
      result=dict(record['observation'],reuse=True,origin='REUSED_EXACT_DETACHED_CACHE')
     else:
      result=observe(p,name,frozen);cache.parent.mkdir(parents=True,exist_ok=True);cache.write_text(canon(dict(request_key=key,observation=result))+'\n',encoding='utf-8')
     rows.append(result)
   except Exception as exc:issues.append(dict(partition='B_FINAL',view=name,status='UNAVAILABLE',error=type(exc).__name__+': '+str(exc)))
 archived=None
 try:
  record=json.loads((data/'archived-A.json').read_bytes())
  archived=dict(namespace='ARCHIVED_A_NONCONCURRENT',archive_sha256=record['archive_sha256'],preparation_locator=record['locator'],results=record.get('results'),timings=record['audit']['timings'],arms=record['audit']['arms'],model_runtime_policy=record['audit']['campaign_manifest']['infrastructure_plan'])
 except Exception as exc:issues.append(dict(partition='ARCHIVED_A_COSTS',status='UNAVAILABLE',error=str(exc)))
 return dict(namespace='DETACHED_COMPARISON',archived_A_status=saved['archived_A_status'],archived_A=archived,observations=rows,unavailable=issues,model_prompt_access=False,new_R2_arms=0,claim='Archived nonconcurrent single-seed comparator. Raw Q across counts cannot establish architecture superiority or pure parser causality.')
