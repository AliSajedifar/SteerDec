"""Task66 detached reporting; no construction, model calls or endpoint selection."""
from pathlib import Path
from fractions import Fraction
from collections import Counter
import json,math
from global_k54.common import read,raw,sha,digest,save,exact,require,now,EPS,METRICS
from global_k56.analysis import changes as inherited_changes,full_row,compare_vectors
from global_k54.affinity import canonical

def ref(path):
 p=Path(path);b=p.read_bytes();return dict(path=str(p),bytes=len(b),sha256=sha(b))

def maybe(path):return read(path) if Path(path).exists() else None

def fraction(v):
 if v is None:return None
 if isinstance(v,dict):
  v=Fraction(v['numerator'],v['denominator']) if 'numerator' in v else Fraction(v['exact'])
 else:v=Fraction(v)
 return dict(numerator=v.numerator,denominator=v.denominator,exact=str(v),decimal=float(v))

def effects(a,b):
 c=inherited_changes(a,b)
 for m,x in c['fields'].items():
  start=x['A'];end=x['B']
  if abs(start)<1e-9 or start*end<0 or (m=='SM' and start<=0):
   x.update(relative_change_percent=None,relative_percentage_note='Not meaningful: near-zero/nonpositive SM reference or sign crossing')
  if m in METRICS:x['direction_aware_gain']=x['signed_delta']*(1 if m=='SM' else -1)
 c['classification']='strict_gain' if c['B_officially_dominates_A'] else 'dominated' if c['A_officially_dominates_B'] else 'identical' if all(abs(c['fields'][m]['signed_delta'])<=EPS for m in METRICS) else 'tradeoff'
 return c

def bands(r):
 n=r['N'];k=r['K'];ss=r['sizes'];f=[s for s in ss if not 5<=s<=20];v=[s for s in ss if not n<=2*k*s<=3*n]
 require(abs(sum(f)/n-r['NED_5_20'])<=EPS and abs(sum(v)/n-r['NED_R'])<=EPS,'NED_OPERANDS')
 return dict(fixed=dict(inclusive_band=[5,20],excluded_TYPEs=sum(f),excluded_sizes=f),relative=dict(exact_bounds=[[n,2*k],[3*n,2*k]],inclusive_integer_band=[math.ceil(n/(2*k)),math.floor(3*n/(2*k))],excluded_TYPEs=sum(v),excluded_sizes=v))

def summary(rows):
 return dict(count=len(rows),classifications=dict(Counter(r['classification'] for r in rows)),per_metric={m:dict(Counter(r['fields'][m]['outcome'] for r in rows)) for m in METRICS})

def compact(value):
 if isinstance(value,Fraction):return fraction(value)
 if isinstance(value,dict):return {k:compact(v) for k,v in value.items() if k not in ('token_ids','prompt_token_ids','context_token_ids','raw_body_base64') and not (k=='context' and isinstance(v,list) and all(type(x)is int for x in v))}
 if isinstance(value,(list,tuple)):return [compact(v) for v in value]
 return value
