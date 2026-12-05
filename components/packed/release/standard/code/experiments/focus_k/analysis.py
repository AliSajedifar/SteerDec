"""Saved last-retained endpoint comparisons; no search, metric evaluation or selection."""
from collections import defaultdict
from fractions import Fraction
import math

METRICS = dict(SM=1, ICP=-1, IFN=-1, NED=-1)
COSTS = ('starts','scans','rounds','commits','movements','input_tokens','output_tokens',
         'generated_rows','evaluated_rows','round_seconds','provider_seconds','http_seconds',
         'preparation_seconds','grammar_seconds','scan_seconds')
GROUP = ('project','block','algorithm','source_semantics','model_digest','model_profile_identity',
         'seed','replicate','project_identity','P0_state_id','metric_view_id','formula_profile')

def number(value):
    if isinstance(value,dict): value=value.get('value')
    if value is None or value=='': return None
    n=float(value)
    if not math.isfinite(n): raise ValueError('NONFINITE_SAVED_VALUE')
    return n

def difference(a,b,metric=None):
    x,y=number(a),number(b)
    if x is None or y is None: return dict(baseline=x,challenger=y,delta=None,status='UNAVAILABLE',relative_percent=None)
    d=y-x
    return dict(baseline=x,challenger=y,delta=d,status='AVAILABLE',
        percentage_points=100*d if metric in ('ICP','NED') else None,
        relative_percent=None if x==0 else 100*d/x,
        relative_status='ZERO_BASELINE' if x==0 else 'AVAILABLE',
        relation=None if metric is None else 'UNCHANGED' if abs(d)<1e-12 else 'IMPROVED' if d*METRICS[metric]>0 else 'WORSENED')

def analyze(rows, baseline_k=6, *, allow_cross_phase=False):
    groups=defaultdict(dict)
    for row in rows:
        key=tuple(row.get(k) for k in GROUP) + (() if allow_cross_phase else (row.get('phase'),row.get('runtime_profile_identity')))
        if row['focus_k'] in groups[key]: raise ValueError('DUPLICATE_MATCHED_ENDPOINT')
        groups[key][row['focus_k']]=row
    pairs=[]
    for group in groups.values():
        baseline=group.get(baseline_k)
        for k,row in group.items():
            if k==baseline_k: continue
            p=dict(arm_id=row['id'],baseline_k=baseline_k,focus_k=k,
                group={key:row.get(key) for key in GROUP},challenger_status=row['status'])
            if baseline is None:
                pairs.append({**p,'status':'MISSING_MATCHING_BASELINE','metrics':{},'costs':{}});continue
            a,b=baseline.get('last_confirmed_Q'),row.get('last_confirmed_Q')
            pairs.append({**p,'status':'SAVED_LAST_RETAINED_ENDPOINTS','baseline_id':baseline['id'],
                'baseline_status':baseline['status'],'same_runtime_phase':baseline.get('phase')==row.get('phase') and baseline.get('runtime_profile_identity')==row.get('runtime_profile_identity'),
                'baseline_phase':baseline.get('phase'),'challenger_phase':row.get('phase'),
                'Q_difference':str(Fraction(b)-Fraction(a)) if a is not None and b is not None else None,
                'Q_baseline':a,'Q_challenger':b,
                'metrics':{m:difference(baseline.get('diagnostics',{}).get(m),row.get('diagnostics',{}).get(m),m) for m in METRICS},
                'costs':{m:difference(baseline.get(m),row.get(m)) for m in COSTS}})
    return dict(schema='steerdec-fixed-focus-analysis-v2',arms=rows,pairs=pairs,
        baseline_k=baseline_k,cross_phase_explicitly_requested=allow_cross_phase,
        scope='Last retained states, including partial and technical stops. No best-of-K selection, composite utility, promotion or quality claim.',
        timing='Provider/HTTP and preparation/native grammar intervals are nested; do not add them. Starts/tokens are not money or wall time.')
