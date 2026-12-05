"""Generic unassigned Parser-B descriptor route; source features rebuilt every run."""
from pathlib import Path
from collections import Counter,defaultdict
import json,time
from va.full_evidence import EvidenceStore
from .common import read,raw,sha,digest,require,save
from .source_graph import call_graph
from .declarations import prepare as declarations,POLICY

def source_root_adapter(source_root,descriptor):
 """Authenticate an explicit immutable Parser-B cache against its exact source slice.

 The installed historical preparer requires a published native Parser-B package and
 invokes consumer materialization; it is deliberately not called. A raw checkout
 without a compatible unassigned cache returns an explicit limitation, never an
 invented parse or a different Java parser/universe.
 """
 require(descriptor is not None,'RAW_PARSER_ADAPTER_UNAVAILABLE: supply an unassigned Parser-B descriptor; existing preparation requires published parser output and native materialization')
 root=Path(source_root).resolve();d=read(descriptor);store=EvidenceStore(Path(descriptor).parent)
 try:
  expected=set()
  for row in store.files.values():
   p=(root/row['path']).resolve();require(p.is_relative_to(root),'RAW_SOURCE_PATH_ESCAPE');b=p.read_bytes()
   require(len(b)==row['bytes'] and sha(b)==row['sha256'],'RAW_SOURCE_CACHE_MISMATCH:'+row['path']);expected.add(row['path'])
  actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
  require(actual==expected,'SOURCE_ROOT_MUST_BE_EXACT_AUTHENTICATED_SOURCE_SLICE')
 finally:store.close()
 return Path(descriptor),dict(route='SOURCE_ROOT_WITH_EXPLICIT_AUTHENTICATED_PARSER_CACHE',parser_executed=False,source_parser_cache_reused=True,source_files_verified=len(expected))

def prepare(descriptor):
 tick=time.perf_counter();descriptor=Path(descriptor).resolve();d=read(descriptor)
 require(d.get('baseline_required') is True and d.get('chosen_k') is None and d.get('universe_mode')=='B_FULL_SOURCE_TYPES_V1','UNASSIGNED_FULL_TYPE_SOURCE_REQUIRED')
 s=EvidenceStore(descriptor.parent)
 try:
  s.bound_bytes(s.index['facts']);binding=d['scientific_binding']
  require(sha(s.bound_bytes(s.index['source_index']))==binding['source_index_sha256'],'SOURCE_INDEX_BINDING')
  atoms=json.loads(s.bound_bytes(d['roles']['components']));atoms=sorted(atoms,key=lambda r:r['component_id'])
  require(all(r['entity_mass']==1 and len(r['entity_ids'])==1 and r['component_id']==r['entity_ids'][0] for r in atoms),'CANONICAL_SINGLE_TYPE_COMPONENTS')
  ids=[r['component_id'] for r in atoms];require(set(ids)==set(s.types) and len(ids)==len(set(ids)) and ids,'FULL_TYPE_POPULATION')
  width=max(4,len(str(len(ids))));aliases={f'T{i:0{width}d}':t for i,t in enumerate(ids,1)};reverse={v:k for k,v in aliases.items()}
  families=defaultdict(list);record_cache={}
  for n,loc in enumerate(s.index['records']):
   if loc['family'] in {'entities','invocation_sites','relations','coverage','java.declarations'}:
    rr=s.record(n)['record'];families[loc['family']].append(rr);record_cache[n]=rr
  entities={r['id']:r for r in families['entities']};require(len(entities)==len(families['entities']),'DUPLICATE_ENTITIES')
  sites={r['id']:r for r in families['invocation_sites']};require(len(sites)==len(families['invocation_sites']),'DUPLICATE_SITES')
  invocations={r['id']:r for r in families['relations'] if r['kind']=='INVOKES_DECLARED'}
  covered=[x for c in families['coverage'] for x in c.get('events',[]) if x['candidate']['kind']=='relation.invocation']
  coverage_ok=(len(families['coverage'])==1 and families['coverage'][0].get('conservation_checks',{}).get('relation.invocation') is True
   and len({x['candidate']['source_key'] for x in covered})==len(covered)
   and {x['candidate']['source_key'] for x in covered if x['terminal_state'] in ('EMITTED','EMITTED_PARTIAL','EMITTED_UNRESOLVED')}==set(invocations))
  refs={k for k,r in sites.items() if r.get('kind') in ('METHOD_REFERENCE','CONSTRUCTOR_REFERENCE')}
  require(coverage_ok and {r['site_id'] for r in invocations.values()}==set(sites)-refs,'INVOCATION_COVERAGE')
  for r in invocations.values():
   site=sites[r['site_id']];require(r['source_id']==site['caller_id'] and r['declared_target']['status']==site['declared_target']['status'],'INVOCATION_MIRROR')
   if site['declared_target']['status']=='RESOLVED_LOCAL':require(r['target_reference']['stable_id']==site['declared_target']['target']['stable_id'],'LOCAL_TARGET_MIRROR')
  graph,ga=call_graph(list(sites.values()),entities,set(ids),binding['canonical_sha256'])
  ga.update(producer_coverage_bound=True,coverage_terminals=dict(Counter(x['terminal_state'] for x in covered)),relation_mirrors_checked_not_counted=len(invocations))
  packages={};labels={};parsed=[];source_files={}
  for h,t in aliases.items():
   ty=s.types[t];loc=ty['span'];f=s.files[loc['file_id']];s.source(loc['file_id']);source_files[f['path']]=dict(bytes=f['bytes'],sha256=f['sha256'])
   name=ty.get('display_name') or ty.get('FQN') or entities.get(t,{}).get('name') or '<anonymous>'
   kind=ty.get('declaration_kind','TYPE')+'/'+ty.get('nesting_kind','UNKNOWN');module=f['path'].split('/src/')[0]
   labels[t]=f'{name} ({kind}; {module}; {f["path"]}:{loc.get("start_position",{}).get("line","?")})'
   package_records=[n for n in s.index['atoms'][t]['file_context'] if s.index['records'][n]['family']=='java.declarations' and record_cache[n].get('kind')=='PACKAGE']
   values=sorted({record_cache[n].get('name') for n in package_records if type(record_cache[n].get('name')) is str});require(len(values)<=1,'AMBIGUOUS_PACKAGE');packages[h]=values[0] if values else None
   parsed.append([h,name,kind,module,1])
  package_names=sorted({x for x in packages.values() if x is not None});package_ids={v:f'P{i+1:03d}' for i,v in enumerate(package_names)}
  defaults=[Counter(r[i] for r in parsed).most_common(1)[0][0] for i in (2,3,4)];inventory=[]
  for h,name,kind,module,mass in parsed:
   pkg=packages[h];short=name[len(pkg)+1:] if pkg is not None and name.startswith(pkg+'.') else {'literal':name}
   row=[h,package_ids.get(pkg),short,kind,module,mass]
   while len(row)>3 and row[-1]==defaults[len(row)-4]:row.pop()
   inventory.append(row)
  inv=dict(type_defaults=defaults,types=inventory,package_legend={v:k for k,v in package_ids.items()},legend='TYPE columns: handle,package_ID,name_suffix,kind,inherited_module_label,mass. Missing trailing columns use defaults [kind,module,mass]. Full name is package plus dot plus suffix; a literal object is the exact full name. Null package means unpublished, not inferred. All masses are 1.')
  totals=Counter();pairs=Counter()
  for u,v,c in graph['positive_pairs']:
   if u==v:continue
   pair=(package_ids.get(packages[reverse[u]]),package_ids.get(packages[reverse[v]]));totals[pair]+=c;pairs[pair]+=1
  overview=dict(columns=['caller_package','callee_package','admitted_sites','positive_pairs'],rows=[[a,b,totals[a,b],pairs[a,b]] for a,b in sorted(totals,key=lambda p:(str(p[0]),str(p[1])))])
  e=dict(components=aliases,input_id=d['preparation_id'],source_omissions={h:dict(original=dict(types=[s.types[t]])) for h,t in aliases.items()})
  view=dict(inventory=inv,provenance=dict(facts_identity=s.index['facts_identity']))
  for fid in s.files:s.source(fid)
  all_files={r['path']:dict(bytes=r['bytes'],sha256=r['sha256']) for r in s.files.values()}
 finally:s.close()
 view=declarations(descriptor,e,view);proof=view['catalog_behavior_provenance'];behavior={r[0]:r for r in view['catalog_behavior']['rows']};semantic=[];originals={}
 for i,t in enumerate(ids):
  h=reverse[t];row=behavior[h];pr=proof['types'][h];facts=[]
  def add(kind,text,ref):
   fid=f'{h}:{kind}:{len(facts)}';facts.append(dict(id=fid,text=text,kind=kind));originals[fid]=dict(type_id=t,handle=h,kind=kind,text=text,original_references=ref,source_path=pr['source_path'],source_sha256=pr['source_sha256'])
  add('declaration',labels[t],dict(type_span=pr['type_span']))
  for j,m in enumerate(row[2]):add('method',json.dumps(m,ensure_ascii=False),pr['methods']['references'][j])
  for j,f in enumerate(row[3]):add('field',json.dumps(f,ensure_ascii=False),pr['fields']['references'][j])
  for j,x in enumerate(row[4]):add('annotation',json.dumps(x,ensure_ascii=False),dict(record=pr['annotations']['references'][j]))
  semantic.append(dict(index=i,type_id=t,handle=h,label=labels[t],package=packages[h],facts=facts,omissions={k:{kk:v for kk,v in pr[k].items() if kk!='references'} for k in ('methods','fields','annotations')}))
 source=dict(schema='TASK54_SOURCE_FEATURES_V1',N=len(ids),type_ids=ids,graph=graph,D_sha256=digest(graph),semantic=semantic,source_binding=binding,descriptor_sha256=sha(descriptor.read_bytes()),input_id=d['preparation_id'],source_evidence=originals,selected_original_records=proof['selected_records'],source_witnesses=proof['source_witnesses'],behavioral_policy=POLICY)
 omission_totals={kind:{field:sum(r['omissions'][kind].get(field,0) for r in semantic) for field in ('available','selected','omitted')} for kind in ('methods','fields','annotations')}
 model=dict(inventory=inv,lossy_directed_package_overview=overview,catalog_behavior=view['catalog_behavior'],omissions=dict(totals=omission_totals,per_TYPE_columns=['TYPE','method_available','method_selected','field_available','field_selected','annotation_available','annotation_selected'],per_TYPE=[[r['handle']]+[r['omissions'][k][v] for k in ('methods','fields','annotations') for v in ('available','selected')] for r in semantic],limitations='Bounded original declarations only, not complete method bodies or runtime behavior. Package graph aggregates declared nonself calls; it is not a candidate partition. Unresolved/outside calls are omitted; no model retrieval. Exact declared source omissions remain recorded.',graph_dispositions=ga['dispositions']))
 paths=['veriarch-input.json','manifest.json',d['roles']['components'],d['roles']['model_evidence'],s.index['facts'],s.index['source_index']]+['source/'+n for n in all_files]
 receipt=dict(route='AUTHENTICATED_UNASSIGNED_PARSER_B_DESCRIPTOR',descriptor=str(descriptor),descriptor_sha256=source['descriptor_sha256'],manifest_sha256=sha((descriptor.parent/'manifest.json').read_bytes()),scientific_binding=binding,parser_executed=False,source_parser_cache_reused=True,fresh_feature_reconstruction=True,source_seconds=time.perf_counter()-tick,complete_TYPE_count=len(ids),source_file_count=len(all_files),graph_support={k:v for k,v in ga.items() if k!='observations'},direct_input_members=sorted(set(paths)),historical_results_read=False,native_consumer_invoked=False,source_features_sha256=digest(source),model_source_sha256=digest(model))
 return source,model,receipt
