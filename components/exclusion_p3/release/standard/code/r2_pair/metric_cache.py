"""Validate detached observations without granting them scientific authority."""
import math
from steerdec.postrun_evaluation import VERSION,CLAIM,METRICS,DIRECTIONS,MISSING_CALLS,NO_RESOLVED_CALLS
from steerdec.v3_turbomq import canonical_json

def validate_cached(value,identity,view,state):
    def check(ok,msg):
        if not ok:raise ValueError('METRIC_CACHE_REJECTED:'+msg)
    check(type(value) is dict and canonical_json(value.get('binding'))==canonical_json(identity),'binding')
    o=value.get('observation');check(type(o) is dict,'observation')
    for k,v in dict(version=VERSION,claim=CLAIM,authority='display_only',membership_profile='disjoint',
                    state_id=identity['state_id'],view_id=identity['view_id']).items():check(o.get(k)==v,k)
    check(o.get('validity') in ('valid','invalid'),'validity')
    if o['validity']=='valid':
        config=view.config;services=config.service_ids;entities=config.entity_ids
        assignments=state['assignments']
        check(type(assignments) is list,'assignments')
        check(all(type(a) is dict and a.get('entity_id') in entities and
                  a.get('service_id') in services for a in assignments),'assignment_owner')
        check(len(assignments)==len(entities) and
              {a['entity_id'] for a in assignments}==set(entities),'assignment_universe')
        derived=[sum(a['service_id']==s for a in assignments) for s in services]
        sizes=o.get('service_sizes')
        check(type(sizes) is list and all(type(n) is int and n>=0 for n in sizes)
              and sizes==derived and all(derived),'service_sizes')
    else:check(type(o.get('detail')) is str,'invalid_detail')
    for name in METRICS:
        m=o.get(name);check(type(m) is dict and set(m)=={'value','status','direction'},name+':schema')
        status=m['status'];check(m['direction']==DIRECTIONS[name],name+':direction')
        check(type(status) is str and (status in ('available','disabled','unavailable_invalid_state',
            'failed_nonfinite_or_malformed_metric',MISSING_CALLS,NO_RESOLVED_CALLS) or
            status.startswith('failed_metric_exception:') and len(status)>24),name+':status')
        check((type(m['value']) in (int,float) and math.isfinite(m['value'])) if status=='available' else m['value'] is None,name+':availability')
        check(o['validity']=='valid' or status=='unavailable_invalid_state',name+':invalid_state')
        if status=='available':
            # Absolute 1e-12 tolerance only for floating rounding, never clipping.
            v=m['value'];tol=1e-12
            if name in ('ICP','NED'):check(-tol<=v<=1+tol,name+':range')
            if name=='NED':
                expected=1-sum(n for n in derived if 5<=n<=20)/sum(derived)
                check(abs(v-expected)<=tol,'NED:state_sizes')
            if name=='IFN':
                k=len(services);count=v*k
                check(-tol<=v<=len(entities)/k+tol and
                      abs(count-round(count))<=tol,'IFN:interface_count')
    return value
