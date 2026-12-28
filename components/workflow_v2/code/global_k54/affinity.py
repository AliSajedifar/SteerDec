"""Pure C0 and unchanged repair; no evaluator, bank or history imports."""
from collections import Counter
import math,re,time
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from .common import digest
EPS=1e-12

def canonical(labels):
    groups=sorted(tuple(i for i,x in enumerate(labels) if x==s) for s in set(labels))
    out=[None]*len(labels)
    for s,g in enumerate(groups):
        for i in g:out[i]=s
    return out


def validate(labels,n,max_K=30):
    assert len(labels)==n and all(type(x) is int for x in labels),'FULL_EXACTLY_ONCE_ASSIGNMENT'
    counts=Counter(labels); assert 3<=len(counts)<=min(max_K,n),'OCCUPIED_K_DOMAIN'
    assert set(counts)==set(range(len(counts))),'CANONICAL_NONEMPTY_LABELS'
    assert max(counts.values())<=n//2,'GLOBAL_MASS_CAP'
    return list(counts.values())


def tokenize(text):
    text=re.sub(r'([A-Z]+)([A-Z][a-z])',r'\1 \2',text)
    text=re.sub(r'([a-z0-9])([A-Z])',r'\1 \2',text)
    return [x.lower() for x in re.findall(r'[A-Za-z]{2,}',text)]


def normalize(a):
    a=a.copy();np.fill_diagonal(a,0)
    positive=a[a>0]
    scale=float(np.percentile(positive,95,method='linear')) if positive.size else None
    return (np.clip(a/scale,0,1) if scale else np.zeros_like(a)),dict(positive_entries=int(positive.size),p95=scale,zero_channel=not bool(positive.size))


def representations(data):
    start=time.perf_counter(); n=data['N']; index={x:i for i,x in enumerate(data['type_ids'])}
    d=np.zeros((n,n),dtype=np.float64)
    for u,v,c in data['graph']['positive_pairs']:
        if u!=v:d[index[u],index[v]]=1+math.log(c)
    w=d+d.T;degrees=w.sum(axis=1);den=np.sqrt(np.outer(degrees,degrees))
    structural=np.divide(w,den,out=np.zeros_like(w),where=den>0)
    structural,smeta=normalize(structural)
    docs=[]
    for record in data['semantic']:
        text=' '.join([record['label'],record['package'] or '']+[r['text'] for r in record['facts']])
        docs.append(text)
    vec=TfidfVectorizer(tokenizer=tokenize,token_pattern=None,lowercase=False,norm='l2',smooth_idf=True,dtype=np.float64)
    try:
        matrix=vec.fit_transform(docs);semantic=(matrix@matrix.T).toarray();vocabulary=vec.get_feature_names_out().tolist()
    except ValueError as exc:
        if 'empty vocabulary' not in str(exc):raise
        semantic=np.zeros((n,n));vocabulary=[]
    semantic,lmeta=normalize(semantic)
    meta=dict(arm='C0',documents_sha256=digest(docs),
        vocabulary_sha256=digest(vocabulary),vocabulary_count=len(vocabulary),D_sha256=data['D_sha256'],
        structural=smeta,semantic=lmeta,seconds=time.perf_counter()-start)
    meta['representation_sha256']=digest({k:v for k,v in meta.items() if k!='seconds'})
    return structural,semantic,meta


def surrogate(labels,a):
    return math.fsum(float(a[np.ix_(idx,idx)].sum())/len(idx)
        for s in sorted(set(labels)) for idx in [[i for i,x in enumerate(labels) if x==s]])


def repair(labels,a):
    start=time.perf_counter();z=np.array(labels,dtype=int);n=len(z);k=len(set(labels));cap=n//2
    group=[set(np.flatnonzero(z==s).tolist()) for s in range(k)]
    size=np.array([len(g) for g in group],dtype=int)
    sums=np.column_stack([a[:,sorted(g)].sum(axis=1) for g in group])
    internal=np.array([sums[sorted(g),s].sum() for s,g in enumerate(group)])
    before=surrogate(labels,a);moves=[]
    for sweep in range(2):
        count=0
        for i in range(n):
            src=int(z[i]);na=int(size[src])
            if na<=1:continue
            loss=(internal[src]-2*sums[i,src])/(na-1)-internal[src]/na
            best=None;gain=EPS
            for dst in sorted((s for s in range(k) if s!=src and size[s]<cap),key=lambda s:tuple(sorted(group[s]))):
                nb=int(size[dst]);delta=float(loss+(internal[dst]+2*sums[i,dst])/(nb+1)-internal[dst]/nb)
                if delta>gain+EPS or (best is None and delta>EPS):best=dst;gain=delta
            if best is None:continue
            dst=best;internal[src]-=2*sums[i,src];internal[dst]+=2*sums[i,dst]
            sums[:,src]-=a[:,i];sums[:,dst]+=a[:,i]
            size[src]-=1;size[dst]+=1;group[src].remove(i);group[dst].add(i);z[i]=dst
            moves.append(dict(sweep=sweep+1,type_index=i,source=src,destination=dst,surrogate_gain=gain));count+=1
        if not count:break
    output=canonical(z.tolist());validate(output,n);after=surrogate(output,a)
    assert after>=before-EPS and (not moves or after>before+EPS),'SURROGATE_REPAIR_INVARIANT'
    return output,dict(before=before,after=after,moves=moves,seconds=time.perf_counter()-start)


