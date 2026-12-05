"""Frozen PARETO_SAFE_METRIC_B6_V1. Online metric optimization, not validation."""
import math
import time
from collections import Counter
from va.common import raw, sha, require
from va.external_eval import membership
from mono2micro_eval.metrics.structural import structural
from . import core

MODE = 'PARETO_SAFE_METRIC_B6_V1'
EPS = 1e-12
LIMITS = dict(moves=25, trials=250000, seconds=120)
IDS = dict(SM='SM_density_ordered_v1', Static_ICP='ICP_static_logplus1_zero_observed_v1', IFN='IFN_entity_provider_v1')


def cut(groups):
    groups = core.canonical(groups)
    return dict(K=len(groups), groups=[list(g) for g in groups], assignments=core.assignments(groups),
                sizes=[len(g) for g in groups], partition_identity=sha(raw(groups)))


def score(view, candidate):
    m = membership(candidate['assignments'], view['population'])
    require(len(set(m.values())) == candidate['K'] and candidate == cut(candidate['groups']), 'METRIC_CANDIDATE_IDENTITY')
    g = view['graph']
    require(g['available'] and g['valid'] and g['complete'] and g['count_mode'] == 'CALLSITE_TARGET_ENTITY', 'METRIC_GRAPH_SCOPE')
    result = structural(m, g['positive_pairs'], g['count_mode'])
    require(all(r['status'] == 'VALUE' and type(r['value']) in (int, float) and math.isfinite(r['value']) for r in result.values()), 'METRIC_NOT_FINITE_VALUE')
    return dict(SM=result['SM']['value'], Static_ICP=result['ICP']['value'], IFN=result['IFN']['value'],
                K=candidate['K'], R=sum(result['IFN']['support']['provider_counts'].values()),
                B=result['ICP']['support']['boundary_weight'], T=result['ICP']['support']['total_weight'],
                sizes=dict(Counter(m.values())), support=result, metric_ids=IDS)


def vector(s): return (s['SM'], -s['Static_ICP'], -s['IFN'])


def safe(s, a): return all(x >= y-EPS for x,y in zip(vector(s),vector(a)))


def strict(s, a): return any(x > y+EPS for x,y in zip(vector(s),vector(a)))


def gains(s, a, scales):
    return tuple(0.0 if abs(x-y) <= EPS else (x-y)/d for x,y,d in zip(vector(s),vector(a),scales))


def scales_for(rows):
    columns=list(zip(*(vector(r['metrics']) for r in rows)))
    return [max(c)-min(c) if max(c)-min(c)>EPS else 1.0 for c in columns]


def reassigned(a,b):
    """Exact maximum-overlap matching, including unmatched services, without a dependency."""
    aa=[set(g) for g in a['groups']];bb=[set(g) for g in b['groups']]
    if len(aa)>len(bb): aa,bb=bb,aa
    dp={0:0}
    for group in aa:
        nxt={}
        for mask,value in dp.items():
            for j,target in enumerate(bb):
                if not mask&(1<<j):
                    key=mask|(1<<j);nxt[key]=max(nxt.get(key,-1),value+len(group&target))
        dp=nxt
    return sum(map(len,aa))-max(dp.values())


def rank(row, anchor, scales, *, move=False):
    g=gains(row['metrics'],anchor['metrics'],scales)
    return (-min(g),-sum(g),row['cut']['partition_identity']!=anchor['cut']['partition_identity'],
            0 if move else reassigned(anchor['cut'],row['cut']),row['cut']['K'],row['cut']['partition_identity'])


def choose(pool, anchor, scales):
    unique={r['cut']['partition_identity']:r for r in pool}
    diagnostics={};admitted=[]
    for identity,row in sorted(unique.items()):
        s,a=row['metrics'],anchor['metrics'];same=identity==anchor['cut']['partition_identity']
        reason='ADMISSIBLE'
        if not safe(s,a): reason='REGRESSION_VS_ANCHOR'
        elif not same and not strict(s,a): reason='NO_STRICT_GAIN'
        elif (s['IFN']<a['IFN']-EPS and abs(s['SM']-a['SM'])<=EPS and abs(s['Static_ICP']-a['Static_ICP'])<=EPS
              and s['K']!=a['K'] and s['R']>=a['R']): reason='IFN_DENOMINATOR_ONLY'
        if reason=='ADMISSIBLE': admitted.append(row)
        diagnostics[identity]=dict(admission=reason,front=False,gains=gains(s,a,scales))
    front=[r for r in admitted if not any(safe(q['metrics'],r['metrics']) and strict(q['metrics'],r['metrics']) for q in admitted)]
    require(front,'METRIC_EMPTY_FRONT')
    for r in front: diagnostics[r['cut']['partition_identity']].update(front=True,rank=rank(r,anchor,scales))
    selected=min(front,key=lambda r:rank(r,anchor,scales))
    return selected,diagnostics


class DeltaState:
    """Trial scores update only incident pairs and affected provider counts."""
    def __init__(self,view,candidate):
        self.nodes=sorted(view['population']); self.owner={u:i for i,g in enumerate(candidate['groups']) for u in g}
        self.k=candidate['K'];self.sizes=candidate['sizes'][:];self.blocks=[[0]*self.k for _ in range(self.k)]
        self.incident={u:[] for u in self.nodes};self.cross=Counter();self.edges=[];ws=[];bs=[]
        # This validation also rejects duplicate, invalid and out-of-population edges.
        self.authority=score(view,candidate)
        for u,v,n in view['graph']['positive_pairs']:
            if u==v:continue
            w=1.0+math.log(n);e=len(self.edges);self.edges.append((u,v,w));ws.append(w)
            self.incident[u].append(e);self.incident[v].append(e)
            a,b=self.owner[u],self.owner[v];self.blocks[a][b]+=1
            if a!=b:self.cross[v]+=1;bs.append(w)
        self.total=math.fsum(ws);self.boundary=math.fsum(bs);self.R=len(self.cross)
        self.mutable=[u for u in self.nodes if self.incident[u]]

    def trial(self,changes):
        sizes=self.sizes[:];blocks=[r[:] for r in self.blocks];providers=Counter();dw=[]
        for u,b in changes.items(): sizes[self.owner[u]]-=1;sizes[b]+=1
        edges=sorted({e for u in changes for e in self.incident[u]})
        for e in edges:
            u,v,w=self.edges[e];a,b=self.owner[u],self.owner[v];c,d=changes.get(u,a),changes.get(v,b)
            blocks[a][b]-=1;blocks[c][d]+=1
            delta=int(c!=d)-int(a!=b)
            if delta: providers[v]+=delta;dw.append(delta*w)
        R=self.R+sum(int(self.cross[v]+d>0)-int(self.cross[v]>0) for v,d in providers.items())
        intra=math.fsum(blocks[i][i]/n**2 for i,n in enumerate(sizes))/self.k
        inter=math.fsum(blocks[i][j]/(sizes[i]*sizes[j]) for i in range(self.k) for j in range(self.k) if i!=j and blocks[i][j])/(self.k*(self.k-1))
        B=math.fsum([self.boundary,*dw])
        return dict(SM=intra-inter,Static_ICP=B/self.total,IFN=R/self.k,K=self.k,R=R,B=B,T=self.total)

    def materialize(self,changes):
        groups=[[] for _ in range(self.k)]
        for u in self.nodes: groups[changes.get(u,self.owner[u])].append(u)
        return cut(groups)

    def neighborhood(self,kind,cap):
        if kind=='TRANSFER':
            for u in self.mutable:
                a=self.owner[u]
                if self.sizes[a]>1:
                    for b in range(self.k):
                        if b!=a and self.sizes[b]<cap:yield {u:b}
        else:
            for i,u in enumerate(self.mutable):
                for v in self.mutable[i+1:]:
                    if self.owner[u]!=self.owner[v]:yield {u:self.owner[v],v:self.owner[u]}


def check_agreement(actual,trial):
    require(all(abs(actual[k]-trial[k])<=EPS for k in ('SM','Static_ICP','IFN')), 'METRIC_DELTA_KERNEL_DISAGREEMENT')
    require(actual['K']==trial['K'] and actual['R']==trial['R'], 'METRIC_OPERAND_DISAGREEMENT')


def search(view, bank, cap, host_check, *, clock=time.monotonic, limits=None):
    limits=dict(LIMITS if limits is None else limits);require(limits.keys()==LIMITS.keys() and all(0<=limits[k]<=LIMITS[k] for k in limits),'SEARCH_LIMIT_EXPANSION')
    start=clock();original=[];kernel_calls=0
    for c in bank['cuts']:
        c=cut(c['groups']);original.append(dict(cut=c,metrics=score(view,c),origin='ORIGINAL'));kernel_calls+=1
    require([r['cut']['K'] for r in original]==list(core.KS),'SEARCH_COMPLETE_ORIGINAL_BANK')
    scales=scales_for(original);ak=core.select(bank['cuts'])['K'];anchor=next(r for r in original if r['cut']['K']==ak)
    refined=[];paths=[];total_trials=0;timed=False
    for seed in original:
        current=seed;trace=[];trials=0;stop=None;neighborhoods=[]
        while len(trace)<limits['moves']:
            if clock()-start>=limits['seconds']:stop='OPTIMIZATION_TIME_LIMIT';timed=True;break
            state=DeltaState(view,current['cut']);kernel_calls+=1
            winner=None
            for kind in ('TRANSFER','EXCHANGE'):
                size=sum(1 for _ in state.neighborhood(kind,cap))
                if size>limits['trials']-trials:stop='TRIAL_SCORE_LIMIT';break
                done=0;best=None;complete=True
                for changes in state.neighborhood(kind,cap):
                    if clock()-start>=limits['seconds']:stop='OPTIMIZATION_TIME_LIMIT';timed=True;complete=False;break
                    values=state.trial(changes);trials+=1;total_trials+=1;done+=1
                    if not (safe(values,current['metrics']) and strict(values,current['metrics']) and safe(values,seed['metrics'])):continue
                    candidate=dict(cut=state.materialize(changes),metrics=values)
                    if best is None or rank(candidate,current,scales,move=True)<rank(best,current,scales,move=True):best=candidate
                neighborhoods.append(dict(kind=kind,size=size,scored=done,complete=complete))
                if not complete:break
                if best is not None:winner=best;break
            if stop:break
            if winner is None:stop='LOCAL_PARETO_STATIONARY_IN_TESTED_DOMAIN';break
            checked=score(view,winner['cut']);kernel_calls+=1;check_agreement(checked,winner['metrics']);host_check(winner['cut'])
            require(safe(checked,current['metrics']) and strict(checked,current['metrics']) and safe(checked,seed['metrics']),'COMMITTED_PARETO_VIOLATION')
            trace.append(dict(kind=kind,before=current['cut']['partition_identity'],after=winner['cut'],metrics=checked))
            current=dict(cut=winner['cut'],metrics=checked,origin='REFINED')
        if stop is None:stop='ACCEPTED_MOVE_LIMIT'
        checked=score(view,current['cut']);kernel_calls+=1;check_agreement(checked,current['metrics']);host_check(current['cut'])
        refined.append(dict(cut=current['cut'],metrics=checked,origin='REFINED'))
        paths.append(dict(K=seed['cut']['K'],seed=seed['cut']['partition_identity'],endpoint=current['cut']['partition_identity'],
                          trials=trials,accepted_moves=len(trace),stop=stop,neighborhoods=neighborhoods,trace=trace))
    selected,diagnostics=choose(original+refined,anchor,scales);selection_only,sdiagnostics=choose(original,anchor,scales)
    fixed=next(r for r in refined if r['cut']['K']==ak)
    return dict(mode=MODE,metric_ids=IDS,scales=scales,original=original,refined=refined,paths=paths,diagnostics=diagnostics,
                selection_only_diagnostics=sdiagnostics,views=dict(A=anchor,S=selection_only,F=fixed,M=selected),
                reason='UNCHANGED_NO_PARETO_GAIN' if selected['cut']==anchor['cut'] else 'PARETO_GAIN',
                stop='OPTIMIZATION_TIME_LIMIT' if timed else 'COMPLETE',
                activity=dict(trial_candidate_scores=total_trials,structural_kernel_calls=kernel_calls,accepted_moves=sum(p['accepted_moves'] for p in paths),refinement_paths=10),
                wall_seconds=clock()-start)
