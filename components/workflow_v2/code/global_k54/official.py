"""Unchanged official formula wrapper; evaluator phase only."""
import time
from mono2micro_eval.publication_metrics import publication_structural
from mono2micro_eval.source_entity import size_metrics
from .affinity import validate

def measure(data,labels):
    sizes=validate(labels,data['N']);membership=dict(zip(data['type_ids'],labels));start=time.perf_counter()
    result=publication_structural(membership,data['graph'],set(data['type_ids']))
    result.update(size_metrics(sizes));assert all(x['status']=='VALUE' for x in result.values())
    icp=result['ICP'];ifn=result['IFN'];k=len(sizes);n=data['N'];ordered=sorted(sizes,reverse=True)
    row=dict(SM=result['SM']['value'],Static_ICP=icp['value'],IFN=ifn['value'],
        NED_5_20=result['NED_5_20']['value'],NED_R=result['NED_R']['value'],
        R=sum(ifn['support']['provider_counts'].values()),B=icp['support']['boundary_weight'],T=icp['support']['total_weight'],
        N=n,K=k,occupied_K=k,sizes=sorted(sizes),sizes_in_service_order=[labels.count(s) for s in range(k)],
        largest_share=ordered[0]/n,top_two_share=sum(ordered[:2])/n,
        official_support={key:value['support'] for key,value in result.items()},evaluation_seconds=time.perf_counter()-start,
        validation='PASS',runtime_stage='COLAB_CPU_OFFICIAL_EVALUATOR')
    null=1-sum(s*(s-1) for s in sizes)/(n*(n-1)) if n>1 and row['T']>0 else None
    row['diagnostic_null_ICP']=null;row['diagnostic_lift']=1-row['Static_ICP']/null if null else None
    return row


