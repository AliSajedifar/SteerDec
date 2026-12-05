"""Exact work-v2 trial backend; no change to the candidate domain or objective."""
import math
from . import deterministic_search as reference, metric_search as base

BACKEND='EXACT_STAGED_REUSE_V1'


class DeltaState(reference.DeltaState):
    """Cache integer move effects within one immutable incumbent only.

    An exchange is the sum of its two transfer effects, corrected for the
    directed edges shared by the moved nodes. Counts are integers. Boundary
    terms retain their original edge order and are reduced by the unchanged
    fsum([boundary, *signed_weights]); no floating deltas are accumulated.
    """
    def __init__(self,view,candidate):
        super().__init__(view,candidate)
        self.index={u:i for i,u in enumerate(self.nodes)}
        self.owners=[self.owner[u] for u in self.nodes]
        self.cross_counts=[self.cross[u] for u in self.nodes]
        self.indexed_edges=[(self.index[u],self.index[v],w) for u,v,w in self.edges]
        self.incidents=[self.incident[u] for u in self.nodes]
        self.shared={}
        for e,(u,v,w) in enumerate(self.indexed_edges):
            self.shared.setdefault((min(u,v),max(u,v)),[]).append(e)
        self.effects={}
        self.counters=dict(logical_trials_examined=0,fully_scored_trials=0,exact_early_rejections=0,IFN_rejections=0,ICP_rejections=0)

    def effect(self,u,dest):
        key=(u,dest)
        if key not in self.effects:
            cells={};providers={};weights=[];k=self.k;owners=self.owners
            for e in self.incidents[u]:
                x,y,w=self.indexed_edges[e];a,b=owners[x],owners[y]
                c=dest if x==u else a;d=dest if y==u else b
                old=a*k+b;new=c*k+d
                if old!=new:cells[old]=cells.get(old,0)-1;cells[new]=cells.get(new,0)+1
                delta=int(c!=d)-int(a!=b)
                if delta:providers[y]=providers.get(y,0)+delta;weights.append((e,delta*w))
            self.effects[key]=(cells,providers,weights)
        return self.effects[key]

    def trial(self,changes,current=None,seed=None):
        self.counters['logical_trials_examined']+=1
        k=self.k;owners=self.owners;cross=self.cross_counts;shared=()
        if len(changes)==1:
            name,dest=next(iter(changes.items()));u=self.index[name];key=(owners[u],dest)
            cells,providers,weights=self.effect(u,dest);other_cells=None
        else:
            names=list(changes);u,v=(self.index[n] for n in names);a,b=owners[u],owners[v];key=None
            cells,first,weights=self.effect(u,b);other_cells,second,other_weights=self.effect(v,a)
            providers=first.copy()
            for target,delta in second.items():providers[target]=providers.get(target,0)+delta
            shared=self.shared.get((min(u,v),max(u,v)),())
            # Each shared edge became internal in BOTH separate transfers;
            # the exchange keeps it crossing, so restore two provider counts.
            for e in shared:
                target=self.indexed_edges[e][1];providers[target]=providers.get(target,0)+2
        R=self.R+sum((cross[v]+d>0)-(cross[v]>0) for v,d in providers.items())
        IFN=R/k
        if current is not None and (-IFN < -current['IFN']-base.EPS or -IFN < -seed['IFN']-base.EPS):
            self.counters['exact_early_rejections']+=1;self.counters['IFN_rejections']+=1;return None
        if other_cells is not None:
            weights=weights+other_weights
            if shared:weights=[row for row in weights if row[0] not in shared]
            weights.sort()
        B=math.fsum([self.boundary,*[w for e,w in weights]]);ICP=B/self.total
        # The exact reference calculation is used even at an EPS boundary.
        # Negated operands reproduce safe()'s comparison, without reassociation.
        if current is not None and (-ICP < -current['Static_ICP']-base.EPS or -ICP < -seed['Static_ICP']-base.EPS):
            self.counters['exact_early_rejections']+=1;self.counters['ICP_rejections']+=1;return None
        if other_cells is not None:
            cells=cells.copy()
            for cell,delta in other_cells.items():cells[cell]=cells.get(cell,0)+delta
            for e in shared:
                x,y,w=self.indexed_edges[e];a,b=owners[x],owners[y]
                for cell,delta in ((a*k+b,1),(b*k+a,1),(a*k+a,-1),(b*k+b,-1)):
                    cells[cell]=cells.get(cell,0)+delta
        if key not in self.templates:
            sizes=self.sizes[:]
            if key is not None:sizes[key[0]]-=1;sizes[key[1]]+=1
            denominators=[a*b for a in sizes for b in sizes]
            intra=[self.blocks[i][i]/n**2 for i,n in enumerate(sizes)]
            inter=[n/denominators[j] if j//k!=j%k else 0.0 for j,n in enumerate(self.flat)]
            self.templates[key]=(denominators,intra,inter)
        denominators,intra,inter=self.templates[key];intra=intra[:];inter=inter[:]
        for cell,delta in cells.items():
            if delta:
                value=(self.flat[cell]+delta)/denominators[cell]
                if cell//k==cell%k:intra[cell//k]=value
                else:inter[cell]=value
        self.counters['fully_scored_trials']+=1
        return dict(SM=math.fsum(intra)/k-math.fsum(inter)/(k*(k-1)),Static_ICP=ICP,IFN=IFN,K=k,R=R,B=B,T=self.total)


def validate_diagnostics(result):
    from va.common import require
    d=result['backend_diagnostics'];a=result['activity']
    require(result['trial_backend']==BACKEND and set(d)=={'logical_trials_examined','fully_scored_trials','exact_early_rejections','IFN_rejections','ICP_rejections','authoritative_kernel_checks'},'EXACT_BACKEND_COUNTER_SCHEMA')
    require(all(type(v) is int and v>=0 for v in d.values()),'EXACT_BACKEND_COUNTER_TYPE')
    require(d['logical_trials_examined']==a['trial_candidate_scores']==d['fully_scored_trials']+d['exact_early_rejections'],'EXACT_LOGICAL_ACCOUNTING')
    require(d['exact_early_rejections']==d['IFN_rejections']+d['ICP_rejections'] and d['authoritative_kernel_checks']==a['structural_kernel_calls'],'EXACT_PHYSICAL_ACCOUNTING')
