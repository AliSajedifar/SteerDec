"""Authenticated direct declarations, source-only vocabulary and bounded capsules."""
from pathlib import Path
from collections import defaultdict,Counter
import math,time
from va.full_evidence import EvidenceStore
from global_k54.affinity import tokenize
from global_k54.source_graph import formal_parameters
from .common import *

CATEGORIES=('method_names','field_names','local_declaration_type_names')
CAPS=dict(zip(CATEGORIES,(32,16,16)))
def tokens(name,stop):return sorted(set(tokenize(name))-set(stop))
def inventory(descriptor,source,profile):
 tick=time.perf_counter();store=EvidenceStore(Path(descriptor).parent)
 try:
  store.bound_bytes(store.index['facts']);require(sha(store.bound_bytes(store.index['source_index']))==source['source_binding']['source_index_sha256'],'IDENTIFIER_SOURCE_BINDING')
  axis={t:source['semantic'][i]['handle'] for i,t in enumerate(source['type_ids'])};families=defaultdict(dict);details={};parameters=defaultdict(list)
  for n,loc in enumerate(store.index['records']):
   f=loc['family']
   if f not in ('entities','executables','fields','java.declarations','java.structural_relations'):continue
   r=store.record(n)['record'];key=r['entity_id'] if f in ('executables','fields') else r['id'];require(key not in families[f],'IDENTIFIER_DUPLICATE_RECORD');families[f][key]=(r,n)
   if f=='java.declarations':
    if r.get('kind') in ('EXECUTABLE_DETAIL','FIELD_DETAIL'):require(r['base_entity_id'] not in details,'DUPLICATE_DETAIL');details[r['base_entity_id']]=(r,n)
    elif r.get('kind')=='PARAMETER':parameters[r['owner_id']].append((r,n))
  entities=families['entities'];methods=families['executables'];fields=families['fields'];profile_rows={r[0]:r for r in profile['inventory']['types']};rows={};excluded=Counter();record_refs={}
  def retain(f,r,n):
   key=str(n);span=r.get('name_span') or r.get('declaration_span') or r.get('span');record_refs[key]=dict(record_id=r.get('id') or r.get('entity_id'),family=f,locator=store.index['records'][n],span=span)
   return key
  for t,h in axis.items():
   r,en=entities[t];short=profile_rows[h][2];name=short if isinstance(short,str) else r.get('name');require(type(name) is str and name,'EXACT_TYPE_NAME_REQUIRED')
   rows[h]=dict(TYPE=h,type_id=t,type_name=name,type_provenance=dict(entity_record=retain('entities',r,en),source_span=store.types[t]['span'],source_sha256=store.types[t]['source_sha256']),**{c:{} for c in CATEGORIES})
  def add(h,category,name,record_id,refs):
   require(type(name) is str and name,'EXACT_IDENTIFIER_REQUIRED');slot=rows[h][category].setdefault(name,dict(name=name,record_ids=[],record_refs=[]));slot['record_ids']=sorted(set(slot['record_ids']+[record_id]));slot['record_refs']=sorted(set(slot['record_refs']+refs),key=int)
  eligible_methods={};eligible_fields={};formal={};detail_to_method={}
  for category,family in [('method_names','executables'),('field_names','fields')]:
   for eid,(r,n) in families[family].items():
    er,en=entities[eid];owner=r.get('owner_type_id');detail,dn=details.get(eid,({},None))
    if owner not in axis:excluded['outside_population']+=1;continue
    require(er.get('owner_id')==owner,'DIRECT_MEMBER_OWNER_MISMATCH')
    if any(obj.get(flag) for obj in (r,er,detail) for flag in ('implicit','synthetic','is_synthetic')):excluded['implicit_or_synthetic']+=1;continue
    if family=='executables' and r.get('executable_kind')!='METHOD':excluded['constructor_or_nonmethod']+=1;continue
    name=detail.get('exact_name_slice') or er.get('name');require(type(name) is str and name,'SOURCE_MEMBER_NAME')
    if detail.get('name_span'):require(store.span(detail['name_span'])['text']==name,'EXACT_NAME_SOURCE_SLICE')
    refs=[retain(family,r,n),retain('entities',er,en)]
    if dn is not None:refs.append(retain('java.declarations',detail,dn))
    h=axis[owner];add(h,category,name,eid,refs)
    if family=='fields':eligible_fields[eid]=h
    else:
     eligible_methods[eid]=h
     if detail.get('id'):detail_to_method[detail['id']]=eid
     ps=[p for p,pn in parameters[eid]];bound_params,body,complete=formal_parameters(store,r,detail,ps);excluded['body_local_parameters']+=len(body)
     if complete:
      for p,pn in parameters[eid]:
       if p in bound_params:formal[p['id']]=dict(TYPE=h,method=eid,record_ref=retain('java.declarations',p,pn))
     elif ps:excluded['unbound_formal_parameter_names']+=len(ps)
  relation_counts=Counter()
  for rid,(r,n) in families['java.structural_relations'].items():
   kind=r.get('kind');sid=r.get('source_declaration_id');target=r.get('resolved_target');h=None
   if kind not in ('FIELD_TYPE','PARAMETER_TYPE','RETURN_TYPE'):continue
   relation_counts[kind+':seen']+=1
   if r.get('resolution_status')!='RESOLVED_LOCAL' or target not in axis:relation_counts[kind+':not_resolved_local_TYPE']+=1;continue
   if kind=='FIELD_TYPE':h=eligible_fields.get(sid)
   elif kind=='RETURN_TYPE':h=eligible_methods.get(sid) or eligible_methods.get(detail_to_method.get(sid))
   else:h=formal.get(sid,{}).get('TYPE')
   if h is None:relation_counts[kind+':unbound_or_ineligible_declaration']+=1;continue
   ref=r.get('exact_source_slice_reference');span=r.get('span');require(ref and span and ref['span']==span and store.span(span)['sha256']==ref['sha256'],'LOCAL_DECLARATION_SOURCE_BINDING')
   name=rows[axis[target]]['type_name'];refs=[retain('java.structural_relations',r,n)]
   if sid in formal:refs.append(formal[sid]['record_ref'])
   add(h,'local_declaration_type_names',name,rid,refs);relation_counts[kind+':admitted']+=1
  result=[]
  for h in axis.values():
   row=rows[h]
   for c in CATEGORIES:row[c]=[row[c][name] for name in sorted(row[c])]
   result.append(row)
  return dict(version='TASK57_IDENTIFIER_POOL_V1',N=source['N'],source_features_sha256=digest(source),source_binding=source['source_binding'],TYPE_order=[r['TYPE'] for r in result],rows=result,record_provenance=record_refs,exclusions=dict(excluded),local_relation_audit=dict(relation_counts)),dict(seconds=time.perf_counter()-tick,parser_cache_reused=True,fresh_parser_runs=0)
 finally:store.close()

def prepare_capsules(source,pool,stop):
 rows=pool['rows'];own={r['TYPE']:sorted({t for name in [r['type_name']]+[q['name'] for c in CATEGORIES for q in r[c]] for t in tokens(name,stop)}) for r in rows};df=Counter(t for ts in own.values() for t in ts);vocab=sorted(df);idf={t:1+math.log((len(rows)+1)/(df[t]+1)) for t in vocab};handles=pool['TYPE_order'];ix={t:i for i,t in enumerate(source['type_ids'])};pairs={(ix[u],ix[v]):c for u,v,c in source['graph']['positive_pairs'] if u!=v};caps=[];selections={}
 for i,r in enumerate(rows):
  h=r['TYPE'];shown={};omissions={};provenance={}
  for c in CATEGORIES:
   def rank(q):
    ts=tokens(q['name'],stop);score=math.fsum(idf[t] for t in ts)/len(ts) if ts else 0.0
    return (-score,q['name'],min(q['record_ids']))
   selected=sorted(sorted(r[c],key=rank)[:CAPS[c]],key=lambda q:q['name']);shown[c]=[q['name'] for q in selected];provenance[c]=[dict(name=q['name'],mean_source_IDF=-rank(q)[0],record_ids=q['record_ids'],record_refs=q['record_refs']) for q in selected];omissions[c]=dict(available=len(r[c]),selected=len(selected),omitted=len(r[c])-len(selected))
  allowed=sorted({t for name in [r['type_name']]+[name for c in CATEGORIES for name in shown[c]] for t in tokens(name,stop)});require(set(allowed)<=set(own[h]),'OWN_SOURCE_VOCABULARY_ONLY');neighbors=[]
  for j,q in enumerate(rows):
   if i==j:continue
   out=pairs.get((i,j),0);inc=pairs.get((j,i),0)
   if out or inc:
    w=(1+math.log(out) if out else 0)+(1+math.log(inc) if inc else 0);neighbors.append((-w,j,dict(type_name=q['type_name'],outgoing_sites=out,incoming_sites=inc)))
  neighbors.sort(key=lambda r:(r[0],r[1]));caps.append(dict(TYPE=h,type_name=r['type_name'],**shown,identifier_omissions=omissions,allowed_terms=allowed,declared_call_neighbors=[v[2] for v in neighbors[:4]],neighbor_counts=dict(total=len(neighbors),shown=min(4,len(neighbors)),omitted=max(0,len(neighbors)-4))))
  selections[h]=provenance
 return dict(version='TASK57_SOURCE_VOCABULARY_V1',N=len(rows),TYPE_order=handles,source_identifier_pool_sha256=digest(pool),stop_tokens=sorted(stop),vocabulary=vocab,df=dict(sorted(df.items())),idf=idf,source_terms=own),dict(TYPE_order=handles,blocks=caps,selection_provenance=selections,source_only=True)
