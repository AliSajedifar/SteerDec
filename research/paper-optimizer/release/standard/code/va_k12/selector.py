"""Frozen equal-priority selection on a subject's newly generated candidates."""
import math
from va.common import raw,sha,require
from va_b6.evaluate import PRIMARY,DIRECTIONS,partition_key
RULE='PARETO_MINIMAX_RELATIVE_REGRET_V1'
EPS=1e-12

def identity(assignments):return sha(raw(partition_key(assignments)))

def select(rows):
    eligible=[];excluded=[]
    for r in rows:
        if not r.get('candidate') or not r.get('accepted'):
            excluded.append(dict(label=r['label'],reason='NOT_NEW_ACCEPTED_CANDIDATE'));continue
        m=r['metrics']
        if any(m[n].get('status')!='VALUE' or type(m[n].get('value')) not in (int,float) or not math.isfinite(m[n]['value']) for n in PRIMARY):
            excluded.append(dict(label=r['label'],reason='MISSING_OR_NONFINITE_PRIMARY'));continue
        require(type(r['K']) is int and 3<=r['K']<=12 and r.get('partition_identity'),'SELECTOR_IDENTITY')
        eligible.append(dict(label=r['label'],K=r['K'],partition_identity=r['partition_identity'],raw={n:m[n]['value'] for n in PRIMARY},benefits=[m[n]['value']*d for n,d in zip(PRIMARY,DIRECTIONS)]))
    require(len({x['label'] for x in eligible})==len(eligible),'SELECTOR_DUPLICATE_CANDIDATE')
    def dominates(a,b):return all(x>=y-EPS for x,y in zip(a['benefits'],b['benefits'])) and any(x>y+EPS for x,y in zip(a['benefits'],b['benefits']))
    front=[];dominated=[]
    for x in eligible:
        by=[a['label'] for a in eligible if dominates(a,x)]
        if by:dominated.append(dict(label=x['label'],dominated_by=by))
        else:front.append(dict(x))
    result=dict(rule=RULE,tolerance=EPS,primary=list(PRIMARY),eligible=eligible,excluded=excluded,dominated=dominated,front=front,selected=None,
        coverage_status='INSUFFICIENT_K_COVERAGE' if len({r['K'] for r in eligible})<3 else 'OBSERVED_K_COVERAGE',distinct_scored_K=len({r['K'] for r in eligible}),
        interpretation='Selected among the actually generated candidates by the registered rule. In-sample metric-guided development; not independent metric validation, optimal K, architectural accuracy or robustness.')
    if not front:return dict(result,status='NO_SCORED_CANDIDATE',ranges=[],tie_trace=[])
    hi=[max(r['benefits'][i] for r in front) for i in range(3)];lo=[min(r['benefits'][i] for r in front) for i in range(3)]
    ranges=[dict(metric=n,benefit_high=h,benefit_low=l,raw_spread=h-l,flat_axis=h-l<=EPS) for n,h,l in zip(PRIMARY,hi,lo)]
    for r in front:
        losses=[0.0 if h-l<=EPS else (h-x)/(h-l) for x,h,l in zip(r['benefits'],hi,lo)]
        r.update(relative_losses=dict(zip(PRIMARY,losses)),maximum_loss=max(losses),mean_loss=sum(losses)/3)
    pool=front;trace=[]
    for field in ('maximum_loss','mean_loss'):
        best=min(r[field] for r in pool);pool=[r for r in pool if r[field]<=best+EPS];trace.append(dict(criterion=field,minimum=best,remaining=[r['label'] for r in pool]))
    bestk=min(r['K'] for r in pool);pool=[r for r in pool if r['K']==bestk];trace.append(dict(criterion='smaller_K',minimum=bestk,remaining=[r['label'] for r in pool]))
    winner=min(pool,key=lambda r:(r['partition_identity'],r['label']))
    trace.append(dict(criterion='canonical_partition_identity',selected=winner['label'],identity=winner['partition_identity'],identical_partition_label_tie='Canonical label only if partition identity and K are identical'))
    return dict(result,status='SELECTED',selected=winner['label'],ranges=ranges,tie_trace=trace)
