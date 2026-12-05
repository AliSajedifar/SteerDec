"""Versioned deterministic work schedule; unchanged Task13 objective and authority."""
import math
import time
from collections import Counter
from va.common import require
from . import metric_search as base, core

MODE='PARETO_SAFE_METRIC_B6_WORK_V2'
LIMITS=base.LIMITS.copy()
SCHEDULE='ANCHOR_FIRST_CANONICAL_ROUND_ROBIN_ONE_ITERATION_V1'
SAFETY='SEARCH_SAFETY_INTERRUPTED'


class DeltaState(base.DeltaState):
    """Exact old trial arithmetic with cached denominators and sparse cell updates.

    Every trial still scores every incident pair and affected provider. Division
    operands and final fsum inputs equal the parent scorer (zero terms allowed).
    No floating delta is accumulated across candidates or committed moves.
    """
    def __init__(self,view,candidate):
        super().__init__(view,candidate)
        self.flat=[n for row in self.blocks for n in row]
        self.templates={}
        self.mutable_counts=Counter(self.owner[u] for u in self.mutable)

    def count(self,kind,cap):
        if kind=='TRANSFER':
            eligible=sum(n<cap for n in self.sizes)
            return sum(m*(eligible-int(self.sizes[a]<cap)) for a,m in self.mutable_counts.items() if self.sizes[a]>1)
        m=len(self.mutable)
        return (m*m-sum(n*n for n in self.mutable_counts.values()))//2

    def trial(self,changes):
        k=self.k;owner=self.owner
        key=None
        if len(changes)==1:
            u,b=next(iter(changes.items()));key=(owner[u],b)
            edges=self.incident[u]
        else:
            u,v=changes
            # Only pairs between the two moved TYPEs can occur in both lists.
            edges=self.incident[u]+[e for e in self.incident[v] if u not in self.edges[e][:2]]
            edges.sort()
        if key not in self.templates:
            sizes=self.sizes[:]
            if key is not None:sizes[key[0]]-=1;sizes[key[1]]+=1
            denominators=[a*b for a in sizes for b in sizes]
            intra=[self.blocks[i][i]/n**2 for i,n in enumerate(sizes)]
            inter=[n/denominators[j] if j//k!=j%k else 0.0 for j,n in enumerate(self.flat)]
            self.templates[key]=(denominators,intra,inter)
        denominators,intra,inter=self.templates[key];intra=intra[:];inter=inter[:]
        delta_cells={};providers={};dw=[]
        for e in edges:
            u,v,w=self.edges[e];a,b=owner[u],owner[v];c,d=changes.get(u,a),changes.get(v,b)
            old=a*k+b;new=c*k+d
            if old!=new:
                delta_cells[old]=delta_cells.get(old,0)-1;delta_cells[new]=delta_cells.get(new,0)+1
            delta=int(c!=d)-int(a!=b)
            if delta:providers[v]=providers.get(v,0)+delta;dw.append(delta*w)
        for cell,delta in delta_cells.items():
            if delta:
                value=(self.flat[cell]+delta)/denominators[cell]
                if cell//k==cell%k:intra[cell//k]=value
                else:inter[cell]=value
        R=self.R+sum(int(self.cross[v]+d>0)-int(self.cross[v]>0) for v,d in providers.items())
        B=math.fsum([self.boundary,*dw])
        return dict(SM=math.fsum(intra)/k-math.fsum(inter)/(k*(k-1)),Static_ICP=B/self.total,IFN=R/k,K=k,R=R,B=B,T=self.total)


def search(view,bank,cap,host_check,*,clock=time.monotonic,limits=None,trial_backend='reference',runtime=None):
    require(trial_backend in ('reference','exact-v1'),'UNKNOWN_TRIAL_BACKEND')
    state_type=DeltaState;diagnostics=None
    if trial_backend=='exact-v1':
        from . import exact_trials
        state_type=exact_trials.DeltaState
        diagnostics=dict(logical_trials_examined=0,fully_scored_trials=0,exact_early_rejections=0,IFN_rejections=0,ICP_rejections=0)
    allowed=LIMITS.copy()
    if runtime is not None:
        from . import search_runtime
        runtime=search_runtime.validate(runtime)
        allowed['seconds']=runtime['search_seconds']
        require(limits is None,'PRACTICAL_LOGICAL_LIMIT_OVERRIDE_FORBIDDEN')
    limits=dict(allowed if limits is None else limits)
    require(limits.keys()==allowed.keys() and all(0<=limits[k]<=allowed[k] for k in limits),'SEARCH_LIMIT_EXPANSION')
    start=clock();original=[];kernel_calls=0
    for c in bank['cuts']:
        c=base.cut(c['groups']);original.append(dict(cut=c,metrics=base.score(view,c),origin='ORIGINAL'));kernel_calls+=1
    require([r['cut']['K'] for r in original]==list(core.KS),'SEARCH_COMPLETE_ORIGINAL_BANK')
    scales=base.scales_for(original);ak=core.select(bank['cuts'])['K'];anchor=next(r for r in original if r['cut']['K']==ak)
    order=[ak]+[k for k in core.KS if k!=ak]
    states={r['cut']['K']:dict(seed=r,current=r,trace=[],trials=0,stop=None,neighborhoods=[]) for r in original}
    visits=[];total_trials=0;timed=False
    while any(p['stop'] is None for p in states.values()):
        for k in order:
            p=states[k]
            if p['stop'] is not None:continue
            if len(p['trace'])>=limits['moves']:p['stop']='ACCEPTED_MOVE_LIMIT';continue
            if clock()-start>=limits['seconds']:timed=True;break
            seed,current=p['seed'],p['current'];state=state_type(view,current['cut']);kernel_calls+=1
            visit=dict(K=k,iteration=len(p['trace'])+1,trials_before=p['trials'],neighborhoods_before=len(p['neighborhoods']))
            winner=None
            for kind in ('TRANSFER','EXCHANGE'):
                size=state.count(kind,cap)
                if size>limits['trials']-p['trials']:p['stop']='TRIAL_SCORE_LIMIT';break
                done=0;best=None;best_prefix=None;complete=True
                for changes in state.neighborhood(kind,cap):
                    if clock()-start>=limits['seconds']:timed=True;complete=False;break
                    values=state.trial(changes) if diagnostics is None else state.trial(changes,current['metrics'],seed['metrics'])
                    p['trials']+=1;total_trials+=1;done+=1
                    if values is None:continue
                    if not (base.safe(values,current['metrics']) and base.strict(values,current['metrics']) and base.safe(values,seed['metrics'])):continue
                    gain=base.gains(values,current['metrics'],scales);prefix=(-min(gain),-sum(gain))
                    # All legal moves differ from the current partition, have the
                    # same K and move-distance tie value. Hash only contenders.
                    if best_prefix is not None and prefix>best_prefix:continue
                    candidate=dict(cut=state.materialize(changes),metrics=values)
                    if best is None or prefix<best_prefix or candidate['cut']['partition_identity']<best['cut']['partition_identity']:
                        best=candidate;best_prefix=prefix
                p['neighborhoods'].append(dict(kind=kind,size=size,scored=done,complete=complete))
                if not complete:break
                if best is not None:winner=best;break
            if diagnostics is not None:
                for name,n in state.counters.items():diagnostics[name]+=n
            if timed:p['stop']=SAFETY
            elif p['stop'] is None:
                if winner is None:p['stop']='LOCAL_PARETO_STATIONARY_IN_TESTED_DOMAIN'
                else:
                    checked=base.score(view,winner['cut']);kernel_calls+=1;base.check_agreement(checked,winner['metrics']);host_check(winner['cut'])
                    require(base.safe(checked,current['metrics']) and base.strict(checked,current['metrics']) and base.safe(checked,seed['metrics']),'COMMITTED_PARETO_VIOLATION')
                    p['trace'].append(dict(kind=kind,before=current['cut']['partition_identity'],after=winner['cut'],metrics=checked))
                    p['current']=dict(cut=winner['cut'],metrics=checked,origin='REFINED')
                    if len(p['trace'])>=limits['moves']:p['stop']='ACCEPTED_MOVE_LIMIT'
            visit.update(trials_after=p['trials'],neighborhoods_after=len(p['neighborhoods']),accepted_moves=len(p['trace']),stop=p['stop']);visits.append(visit)
            if timed:break
        if timed:break
    refined=[];paths=[]
    for k in core.KS:
        p=states[k];current=p['current']
        if p['stop'] is None:p['stop']=SAFETY
        checked=base.score(view,current['cut']);kernel_calls+=1;base.check_agreement(checked,current['metrics']);host_check(current['cut'])
        refined.append(dict(cut=current['cut'],metrics=checked,origin='REFINED'))
        paths.append(dict(K=k,seed=p['seed']['cut']['partition_identity'],endpoint=current['cut']['partition_identity'],trials=p['trials'],
                          accepted_moves=len(p['trace']),stop=p['stop'],neighborhoods=p['neighborhoods'],trace=p['trace']))
    backend_diagnostics=diagnostics
    selected,diagnostics=base.choose(original+refined,anchor,scales);selection_only,sdiag=base.choose(original,anchor,scales)
    result=dict(mode=MODE,metric_ids=base.IDS,scales=scales,original=original,refined=refined,paths=paths,diagnostics=diagnostics,
                selection_only_diagnostics=sdiag,views=dict(A=anchor,S=selection_only,F=next(r for r in refined if r['cut']['K']==ak),M=selected),
                reason='SAFETY_INTERRUPTED_INCUMBENT_SELECTION' if timed else ('UNCHANGED_NO_PARETO_GAIN' if selected['cut']==anchor['cut'] else 'PARETO_GAIN'),
                stop=SAFETY if timed else 'COMPLETE',work_status='INCOMPLETE_SAFETY' if timed else 'NORMAL_WORK_COMPLETE',
                schedule=dict(version=SCHEDULE,order=order,visits=visits),limits=limits,
                watchdog=dict(seconds=allowed['seconds'],triggered=timed,enforcement='Checked before visits and every attempted trial; incomplete neighborhoods discarded'),
                activity=dict(trial_candidate_scores=total_trials,structural_kernel_calls=kernel_calls,accepted_moves=sum(p['accepted_moves'] for p in paths),refinement_paths=10),
                wall_seconds=clock()-start)
    if runtime is not None:result['runtime_profile']=runtime
    if backend_diagnostics is not None:
        result.update(trial_backend=exact_trials.BACKEND,backend_diagnostics=dict(backend_diagnostics,authoritative_kernel_checks=kernel_calls))
        exact_trials.validate_diagnostics(result)
    return result


def validate_work(result,view,cap,*,expected_runtime=None):
    """Saved-only exact accounting and schedule validation, without rerunning search."""
    expected=LIMITS.copy()
    if expected_runtime is not None:
        from . import search_runtime
        expected_runtime=search_runtime.validate(expected_runtime)
        expected['seconds']=expected_runtime['search_seconds']
        require(result.get('runtime_profile')==expected_runtime,'WORK_RUNTIME_BINDING')
    else:require('runtime_profile' not in result,'WORK_LEGACY_RUNTIME')
    require(result['limits']==expected and result['activity']['trial_candidate_scores']==sum(p['trials'] for p in result['paths'])<=2500000,'WORK_TOTAL_BUDGET')
    require(result['activity']['accepted_moves']==sum(p['accepted_moves'] for p in result['paths']),'WORK_MOVE_TOTAL')
    order=[result['views']['A']['cut']['K']]+[k for k in core.KS if k!=result['views']['A']['cut']['K']]
    require(result['schedule']['version']==SCHEDULE and result['schedule']['order']==order,'WORK_SCHEDULE')
    paths={p['K']:p for p in result['paths']};seeds={r['cut']['K']:r['cut'] for r in result['original']}
    cursors={k:dict(trials=0,neighborhoods=0,moves=0,done=False) for k in order};position=0
    for visit in result['schedule']['visits']:
        require(any(not c['done'] for c in cursors.values()),'WORK_VISIT_AFTER_COMPLETION')
        while cursors[order[position%10]]['done']:position+=1
        k=order[position%10];position+=1;c=cursors[k];p=paths[k]
        require(visit['K']==k and visit['iteration']==c['moves']+1 and visit['trials_before']==c['trials'] and visit['neighborhoods_before']==c['neighborhoods'],'WORK_VISIT_ORDER')
        current=seeds[k] if not c['moves'] else p['trace'][c['moves']-1]['after'];state=DeltaState(view,current)
        ns=p['neighborhoods'][c['neighborhoods']:visit['neighborhoods_after']]
        require(len(ns)<=2 and [n['kind'] for n in ns]==['TRANSFER','EXCHANGE'][:len(ns)],'WORK_NEIGHBORHOOD_ORDER')
        trials=c['trials']
        for n in ns:
            require(n['size']==state.count(n['kind'],cap) and n['size']<=LIMITS['trials']-trials,'WORK_EXACT_NEIGHBORHOOD_SIZE')
            trials+=n['scored']
        require(trials==visit['trials_after'],'WORK_VISIT_TRIALS')
        moved=visit['accepted_moves']-c['moves'];stop=visit['stop']
        require(moved in (0,1) and (not moved or ns and all(n['complete'] for n in ns)),'WORK_NO_PARTIAL_COMMIT')
        if moved:require(p['trace'][c['moves']]['kind']==ns[-1]['kind'],'WORK_COMMIT_KIND')
        elif stop=='TRIAL_SCORE_LIMIT':
            next_kind='TRANSFER' if not ns else 'EXCHANGE'
            require(len(ns)<2 and all(n['complete'] for n in ns) and state.count(next_kind,cap)>LIMITS['trials']-trials,'WORK_CAP_REASON')
        elif stop=='LOCAL_PARETO_STATIONARY_IN_TESTED_DOMAIN':require(len(ns)==2 and all(n['complete'] for n in ns),'WORK_STATIONARY_REASON')
        else:require(stop==SAFETY,'WORK_NONMOVING_REASON')
        if stop=='ACCEPTED_MOVE_LIMIT':require(visit['accepted_moves']==25,'WORK_MOVE_CAP_REASON')
        require(stop in (None,'TRIAL_SCORE_LIMIT','ACCEPTED_MOVE_LIMIT','LOCAL_PARETO_STATIONARY_IN_TESTED_DOMAIN',SAFETY),'WORK_STOP_REASON')
        c.update(trials=trials,neighborhoods=visit['neighborhoods_after'],moves=visit['accepted_moves'],done=stop is not None)
        if stop is not None:require(p['stop']==stop,'WORK_PATH_STOP')
    timed=result['stop']==SAFETY
    require(result['stop'] in ('COMPLETE',SAFETY) and result['work_status']==('INCOMPLETE_SAFETY' if timed else 'NORMAL_WORK_COMPLETE') and result['watchdog']['seconds']==expected['seconds'] and result['watchdog']['triggered']==timed,'WORK_WATCHDOG_STATUS')
    require((result['reason']=='SAFETY_INTERRUPTED_INCUMBENT_SELECTION')==timed,'WORK_SAFETY_REASON')
    for k,c in cursors.items():
        p=paths[k]
        require((c['done'] or timed and p['stop']==SAFETY) and c['trials']==p['trials'] and c['moves']==p['accepted_moves'] and c['neighborhoods']==len(p['neighborhoods']),'WORK_PATH_COMPLETENESS')
