"""Measure a fixed admitted partition. This is not a Maker K proposal."""
from collections import Counter
import math
import time

from mono2micro_eval.publication_metrics import publication_structural
from mono2micro_eval.source_entity import size_metrics
from global_k54.common import require


def measure(data, labels, *, service_count=None, minimum=1, maximum=None):
    n, axis = data['N'], data['type_ids']
    require(type(n) is int and n > 0 and len(axis) == len(set(axis)) == len(labels) == n,
            'FULL_EXACTLY_ONCE_ASSIGNMENT')
    require(all(type(label) is int for label in labels), 'INTEGER_SERVICE_LABELS')
    counts = Counter(labels)
    k = len(counts) if service_count is None else service_count
    require(type(k) is int and 1 <= k <= n and set(counts) == set(range(k)), 'OCCUPIED_SERVICE_AXIS')
    maximum = n // 2 if maximum is None else maximum
    require(type(minimum) is int and type(maximum) is int and
            all(minimum <= size <= maximum for size in counts.values()), 'NATIVE_SERVICE_CAPACITY')
    sizes = list(counts.values())
    start = time.perf_counter()
    result = publication_structural(dict(zip(axis, labels, strict=True)), data.get('graph'), set(axis))
    result.update(size_metrics(sizes))
    for name, row in result.items():
        status, value = row['status'], row['value']
        if status == 'VALUE':
            require(type(value) in (float, int) and math.isfinite(value), 'INVALID_METRIC_VALUE:' + name)
        else:
            require(status in ('UNDEFINED', 'UNAVAILABLE') and value is None and row['reason_code'],
                    'INVALID_METRIC:' + name + ':' + str(row.get('reason_code')))

    icp, ifn = result['ICP'], result['IFN']
    providers = ifn['support'].get('provider_counts')
    ordered = sorted(sizes, reverse=True)
    row = dict(SM=result['SM']['value'], Static_ICP=icp['value'], IFN=ifn['value'],
               NED_5_20=result['NED_5_20']['value'], NED_R=result['NED_R']['value'],
               R=None if providers is None else sum(providers.values()),
               B=icp['support'].get('boundary_weight'), T=icp['support'].get('total_weight'),
               N=n, K=k, occupied_K=k, sizes=sorted(sizes), sizes_in_service_order=[counts[i] for i in range(k)],
               largest_share=ordered[0]/n, top_two_share=sum(ordered[:2])/n,
               official_support={key: item['support'] for key,item in result.items()},
               metric_status={('Static_ICP' if key == 'ICP' else key):
                              dict(status=item['status'], reason_code=item['reason_code'],
                                   evidence_flags=item.get('evidence_flags', [])) for key,item in result.items()},
               evaluation_seconds=time.perf_counter()-start, validation='PASS',
               runtime_stage='FIXED_ENDPOINT_EVALUATOR_V2')
    null = 1-sum(s*(s-1) for s in sizes)/(n*(n-1)) if n > 1 and row['T'] and row['T'] > 0 else None
    row['diagnostic_null_ICP'] = null
    row['diagnostic_lift'] = 1-row['Static_ICP']/null if null and row['Static_ICP'] is not None else None
    return row
