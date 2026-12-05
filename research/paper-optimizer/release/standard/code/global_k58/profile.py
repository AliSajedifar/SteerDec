"""One full-graph/eigenvalue profile of the already prepared, unchanged A."""
from collections import Counter
import math,time,copy
import numpy as np
from global_k54.protocol import bounds
from global_k57.identifiers import CATEGORIES
from .common import *

STATUS={s:i for i,s in enumerate(('VALID_NONEMPTY','VALID_EMPTY','NO_SOURCE_TERMS','INVALID_OR_MISSING','PARTIAL_FILTERED','TRUNCATED_VALID_SET'))}
QUANTILES=[0,.25,.5,.75,1]
DISPLAY=dict(significant_digits=8,eigenvalue_only_zero_abs_max=1e-12,gaps_computed_before_display=True,constructor_inputs_rounded=False)

def structural_w(source):
 n=source['N'];ix={t:i for i,t in enumerate(source['type_ids'])};d=np.zeros((n,n),dtype=np.float64)
 for u,v,c in source['graph']['positive_pairs']:
  if u!=v:d[ix[u],ix[v]]=1+math.log(c)
 w=d+d.T;np.fill_diagonal(w,0);return w

def graph_summary(a):
 n=len(a);positive=a>0;strength=a.sum(axis=1);mass=float(strength.sum());norm=strength/mass if mass else np.zeros(n,dtype=np.float64)
 seen=set();sizes=[]
 for i in range(n):
  if i in seen:continue
  seen.add(i);todo=[i];size=0
  while todo:
   u=todo.pop();size+=1
   for v in np.flatnonzero(positive[u]).tolist():
    if v not in seen:seen.add(v);todo.append(v)
  sizes.append(size)
 pairs=int(np.count_nonzero(np.triu(positive,1)));top=sorted([i for i in range(n) if strength[i]>0],key=lambda i:(-strength[i],i))[:8]
 return dict(undirected_positive_pairs=pairs,density=pairs/(n*(n-1)/2) if n>1 else 0,zero_strength_TYPE_indices=np.flatnonzero(strength==0).tolist(),positive_edge_component_count=len(sizes),component_sizes_descending=sorted(sizes,reverse=True),quantile_probabilities=QUANTILES,positive_neighbor_count_quantiles=np.quantile(positive.sum(axis=1),QUANTILES,method='linear').tolist(),normalized_strength_quantiles=np.quantile(norm,QUANTILES,method='linear').tolist(),top_positive_strength_TYPEs=[[i,float(norm[i])] for i in top])

def spectrum(a,domain):
 tick=time.perf_counter();cpu=time.process_time();q=a.sum(axis=1);ix=np.flatnonzero(q>0);m=len(ix);prefix=np.zeros(0,dtype=np.float64);lap_hash=None
 if m:
  ai=a[np.ix_(ix,ix)];inv=np.diag(q[ix]**(-.5));lap=np.eye(m,dtype=np.float64)-inv@ai@inv;lap=(lap+lap.T)/2
  values=np.linalg.eigvalsh(lap);prefix=values[:min(domain['hi']+1,m)];lap_hash=sha(lap.tobytes())
 rows=[]
 for j in range(1,domain['hi']+1):
  left=float(prefix[j-1]) if j<=m else None;right=float(prefix[j]) if j<m else None
  rows.append(dict(j=j,lambda_j=left,lambda_next=right,gap=float(prefix[j]-prefix[j-1]) if j<m else None,allowed_count=domain['lo']<=j<=domain['hi'],undefined_reason=None if j<m else 'INSUFFICIENT_ACTIVE_DIMENSION'))
 view=dict(status='EIGENVALUES_ONLY' if m else 'NO_ACTIVE_A_VERTICES',active_dimension=m,raw_eigenvalue_prefix=prefix.tolist(),gap_rows=rows)
 receipt=dict(A_sha256=sha(a.tobytes()),A_shape=list(a.shape),A_dtype=str(a.dtype),active_indices=ix.tolist(),Lsym_sha256=lap_hash,raw_prefix_sha256=sha(prefix.tobytes()),raw_prefix_dtype=str(prefix.dtype),spectra_computed=1 if m else 0,eigenvectors_computed=False,A_modified=False,seconds=time.perf_counter()-tick,cpu_seconds=time.process_time()-cpu)
 return view,receipt

def make_profile(source,pool,capsules,terms,a,features):
 tick=time.perf_counter();cpu=time.process_time();before=sha(a.tobytes());n=source['N'];domain={k:v for k,v in bounds(n).items() if k!='fallback_k'};w=structural_w(source)
 require(pool['TYPE_order']==capsules['TYPE_order'] and len(pool['rows'])==n,'CANONICAL_COMPLETE_TYPE_TABLE')
 rows=[];mapping=[]
 for i,r in enumerate(pool['rows']):
  h=r['TYPE'];require(r['type_id']==source['type_ids'][i],'CANONICAL_SOURCE_MAPPING');t=terms[h];neighbors=np.flatnonzero(w[i]>0).tolist();neighbors.sort(key=lambda j:(-w[i,j],j))
  require(t['terms']==sorted(t['terms']),'VALIDATED_SORTED_TERMS')
  rows.append([i,r['type_name'],t['terms'],STATUS[t['status']],len(neighbors),neighbors[:2]])
  mapping.append(dict(index=i,source_id=r['type_id'],TYPE=h,exact_name=r['type_name']))
 counts={c:dict(available=sum(b['identifier_omissions'][c]['available'] for b in capsules['blocks']),shown=sum(b['identifier_omissions'][c]['selected'] for b in capsules['blocks']),omitted=sum(b['identifier_omissions'][c]['omitted'] for b in capsules['blocks'])) for c in CATEGORIES}
 sv,sr=spectrum(a,domain)
 header=dict(domain=domain,TYPE_row_columns=['index','exact_simple_or_nested_name','retained_terms','term_status_code','structural_neighbor_count','top_structural_neighbor_indices'],term_status_codes={str(v):k for k,v in STATUS.items()},W=graph_summary(w),A=graph_summary(a),concern_status_counts={s:sum(t['status']==s for t in terms.values()) for s in STATUS},selected_term_count_total=sum(len(t['terms']) for t in terms.values()),identifier_distinct_name_counts=counts,feature_mass={k:features[k] for k in ('realized_structural_mass','realized_semantic_mass','realized_semantic_share','nominal_alpha','nominal_beta')},spectrum=sv,limitations='Declared static calls do not cover all runtime interactions. Bounded source identifiers do not encode full method bodies. Top-two neighbor display omissions do not imply absent dependencies.')
 profile=dict(header=header,TYPE_rows=rows);require(before==sha(a.tobytes()),'PROFILE_MUST_NOT_MUTATE_A')
 receipt=dict(created_UTC=now(),source_features_sha256=digest(source),term_decisions_sha256=digest(terms),A_sha256=before,canonical_source_order_sha256=digest(source['type_ids']),profile_sha256=digest(profile),TYPE_coverage=dict(N=n,rows=len(rows),indices_complete=[r[0] for r in rows]==list(range(n))),display_policy=DISPLAY,spectrum=sr,profile_seconds=time.perf_counter()-tick,profile_cpu_seconds=time.process_time()-cpu,report_only_mapping=mapping)
 return profile,receipt

def display(value):
 if isinstance(value,float):return float(format(value,'.8g'))
 if isinstance(value,list):return [display(v) for v in value]
 if isinstance(value,dict):return {k:display(v) for k,v in value.items()}
 return value

def render(profile):
 header=copy.deepcopy(profile['header']);sp=header['spectrum']
 sp['raw_eigenvalue_prefix']=[0.0 if abs(v)<=1e-12 else v for v in sp['raw_eigenvalue_prefix']]
 for r in sp['gap_rows']:
  for k in ('lambda_j','lambda_next'):
   if r[k] is not None and abs(r[k])<=1e-12:r[k]=0.0
 compact=lambda v:json.dumps(display(v),sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
 return compact(header)+'\nTYPE_ROWS\n'+'\n'.join(compact(r) for r in profile['TYPE_rows'])+'\n'
