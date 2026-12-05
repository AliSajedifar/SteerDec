"""Explicit read-only aggregation of the CLOSED registration; not a generic dependency."""
from copy import deepcopy
from steerdec.weighted_representation import require
from steerdec.transport_phase import ALLOWED
from steerdec.frozen_six import ORDER

def completed_registration(endpoints):
    rows=deepcopy(endpoints['arms'])
    expected={n+'.k'+str(k)+'.seed1730' for n in ORDER for k in (4,6,8)}
    require(len(rows)==18 and {r['id'] for r in rows}==expected,'CLOSED_REGISTRATION_ROSTER')
    old=[r for r in rows if r['phase']=='PRE_REPAIR_ORIGINAL']
    new=[r for r in rows if r['phase']!='PRE_REPAIR_ORIGINAL']
    require(len(old)==5 and len(new)==13 and {r['id'] for r in new}==set(ALLOWED),'CLOSED_REGISTRATION_PHASES')
    totals=lambda values:{k:sum(r[k] for r in values) for k in ('starts','scans','commits','movements')}
    require(totals(old)==dict(starts=165,scans=164,commits=41,movements=67) and
            totals(new)==dict(starts=402,scans=402,commits=102,movements=178),'CLOSED_REGISTRATION_CHARGES')
    failure=next(r for r in rows if r['id']=='FlowChat.k8.seed1730')
    require(failure['starts']==24 and failure['scans']==23 and failure['status']=='PROVIDER_FAILURE','PRESERVED_FLOWCHAT_FAILURE')
    return dict(arms=rows,phase_counts=dict(original=totals(old),repair=totals(new),cumulative=totals(rows)),
        execution='CLOSED; READ/EXPORT ONLY; NO REMAINING ALLOWANCE',aggregation='Explicit linked phases; not an all-same-runtime comparator')
