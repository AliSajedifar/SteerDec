"""Float64 source-frozen scales; selected semantic mass never sets its denominator."""
import math
import numpy as np
from .common import *

def vectors(vocabulary,sets):
 vocab=vocabulary['vocabulary'];index={t:i for i,t in enumerate(vocab)};rows=np.zeros((vocabulary['N'],len(vocab)),dtype=np.float64)
 for i,h in enumerate(vocabulary['TYPE_order']):
  require(set(sets[h])<=set(vocabulary['source_terms'][h]),'GROUNDED_SOURCE_SUBSET')
  for t in sets[h]:rows[i,index[t]]=vocabulary['idf'][t]
 norms=np.sqrt(np.sum(rows*rows,axis=1));np.divide(rows,norms[:,None],out=rows,where=norms[:,None]>0)
 return rows
def cosine(rows):
 a=rows@rows.T;np.fill_diagonal(a,0);return a
def info(a):
 n=len(a);positive=int(np.count_nonzero(a>0));return dict(sha256=sha(a.tobytes()),shape=list(a.shape),dtype=str(a.dtype),offdiagonal_mass=float(a.sum()),positive_directed_positions=positive,positive_pair_density=positive/(n*(n-1)) if n>1 else 0)
def calibrate(source,vocabulary):
 n=source['N'];ix={t:i for i,t in enumerate(source['type_ids'])};d=np.zeros((n,n),dtype=np.float64)
 for u,v,c in source['graph']['positive_pairs']:
  if u!=v:d[ix[u],ix[v]]=1+math.log(c)
 w=d+d.T;degree=w.sum(axis=1);den=np.sqrt(np.outer(degree,degree));s=np.divide(w,den,out=np.zeros_like(w),where=den>0);np.fill_diagonal(s,0)
 r=vectors(vocabulary,vocabulary['source_terms']);l0=cosine(r);ms=float(s.sum());m0=float(l0.sum());alpha,beta=(.75,.25) if ms>0 and m0>0 else (1.,0.) if ms>0 else (0.,1.) if m0>0 else (0.,0.)
 meta=dict(source_features_sha256=digest(source),vocabulary_sha256=digest(vocabulary),M_S=ms,M_0=m0,alpha=alpha,beta=beta,S=info(s),L_source=info(l0),source_vectors_sha256=sha(r.tobytes()),source_vector_row_hashes=[sha(row.tobytes()) for row in r],zero_degree_TYPEs=[vocabulary['TYPE_order'][i] for i,v in enumerate(degree) if v==0],zero_source_vector_TYPEs=[vocabulary['TYPE_order'][i] for i,row in enumerate(r) if not np.any(row)],status='NO_PAIRWISE_SOURCE_SIGNAL' if ms==m0==0 else 'SOURCE_SCALES_FROZEN',p95_or_clipping=False,selected_mass_denominator=False)
 return s,l0,meta
def combine(source,vocabulary,selected,calibration):
 s,l0,check=calibrate(source,vocabulary);require(check==calibration,'SOURCE_CALIBRATION_IMMUTABLE');x=vectors(vocabulary,selected);l=cosine(x);mass=float(l.sum());ms=check['M_S'];m0=check['M_0'];require(m0>0 or mass==0,'ZERO_SOURCE_MASS_IMPLIES_ZERO_SELECTED_MASS')
 sa=check['alpha']*s/ms if ms>0 else np.zeros_like(s);la=check['beta']*l/m0 if m0>0 else np.zeros_like(l);a=sa+la;require(np.isfinite(a).all() and np.all(a>=0) and np.all(np.diag(a)==0),'VALID_HYBRID')
 return a,x,dict(calibration_sha256=digest(calibration),selected_terms_sha256=digest(selected),selected_vectors_sha256=sha(x.tobytes()),selected_vector_row_hashes=[sha(row.tobytes()) for row in x],L=info(l),A=info(a),zero_selected_vector_TYPEs=[vocabulary['TYPE_order'][i] for i,row in enumerate(x) if not np.any(row)],selected_to_source_mass_ratio=mass/m0 if m0>0 else None,realized_structural_mass=float(sa.sum()),realized_semantic_mass=float(la.sum()),realized_semantic_share=float(la.sum()/a.sum()) if a.sum()>0 else None,nominal_alpha=check['alpha'],nominal_beta=check['beta'],IDF_refit=False,denominator_refit=False,clipping=False)
