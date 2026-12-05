"""Pure consumer validation of the unchanged external evaluator's flat contract.

Expected occurrence fields come from authenticated request/evidence/membership,
never from the returned object. This module executes no scientific computation.
"""
import math
from va.common import raw,sha,require

REVISION='VA-B6-METRIC-CONTRACT-06B-1'
PRIMARY=('SM','Static_ICP','IFN')
METRIC_IDS=dict(zip(('SM','Static_ICP','IFN','NED_5_20','NED_R','CHD','CHM_E'),
    ('SM_density_ordered_v1','ICP_static_logplus1_zero_observed_v1','IFN_entity_provider_v1',
     'NED_entity_5_20_v1','NED_relative_entity_mass_eps0p5_v1','CHD_service_v1','CHM_evidence_nonmatching_unknown_v1')))
STATIC_BINDING=dict(producer='SteerDec_saved_hard_TYPE_v1',
    bridge='steerdec-parser-b-source-type-external-v2-formal-parameter-scope',
    composition='mono2micro_source_entity_dual_condition_v1',base_profile='mono2micro_static_candidate_v1.3',
    publication_profile='mono2micro_publication_operation_core_v1',documentation_edition='42.0 (documentation only)',
    unit='CLASS_TYPE',scope='FULL')
OCCURRENCE=('state_id','parent','condition','evidence_id','descriptor_sha256','raw_membership_sha256','code_closure')


def expected(binding, K, population):
    """Build a required expectation from independently supplied source context."""
    require(isinstance(binding,dict) and all(k in binding for k in OCCURRENCE),'METRIC_EXPECTED_BINDING')
    require(all(isinstance(binding[k],str) and binding[k] for k in OCCURRENCE if k!='code_closure'),'METRIC_EXPECTED_IDENTITY')
    require(isinstance(binding['code_closure'],dict) and binding['code_closure'] and
            all(isinstance(k,str) and isinstance(v,str) and len(v)==64 for k,v in binding['code_closure'].items()),'METRIC_EXPECTED_CODE')
    require(type(K) is int and type(population) is int and 1<=K<=population,'METRIC_EXPECTED_K_POPULATION')
    require(all(k not in binding or binding[k]==v for k,v in STATIC_BINDING.items()),'METRIC_EXPECTED_PRODUCER')
    return dict(binding=dict(STATIC_BINDING,**{k:binding[k] for k in OCCURRENCE}),K=K,population=population)


def from_membership(ev,assignments,*,state_id,parent,condition,code_closure,K):
    require(type(assignments) is list and type(ev.get('population')) is list,'METRIC_BOUND_POPULATION')
    ids=[r['entity_id'] for r in assignments];groups={r['service_id'] for r in assignments}
    require(len(ids)==len(set(ids)) and len(ev['population'])==len(set(ev['population'])) and set(ids)==set(ev['population']),'METRIC_BOUND_EXACT_COVER')
    require(len(groups)==K,'METRIC_BOUND_MEMBERSHIP_K')
    return expected(dict(state_id=state_id,parent=parent,condition=condition,evidence_id=ev['evidence_id'],
        descriptor_sha256=ev['descriptor_sha256'],raw_membership_sha256=sha(raw(assignments)),code_closure=code_closure),K,len(ids))


def validate(payload,context):
    """Validate complete return identity; preserve supplementary missing outcomes."""
    context=expected(context['binding'],context['K'],context['population'])
    require(isinstance(payload,dict),'METRIC_RETURN_OBJECT')
    require(payload.get('binding')==context['binding'],'METRIC_RETURN_BINDING')
    metrics=payload.get('metrics');require(isinstance(metrics,dict) and set(metrics)==set(METRIC_IDS),'METRIC_RETURN_SCHEMA')
    for name,metric_id in METRIC_IDS.items():
        cell=metrics[name];require(isinstance(cell,dict) and cell.get('metric_id')==metric_id,'METRIC_ID:'+name)
        require(cell.get('scope')=='FULL' and cell.get('execution_status')=='EXECUTED','METRIC_EXECUTION_SCOPE:'+name)
        # Result IDs are producer-owned: their preimage precedes support/display
        # additions. Do not confuse them with the whole-return evaluation ID.
        require(isinstance(cell.get('primary_result_id'),str) and len(cell['primary_result_id'])==64 and
                cell.get('display_result_id')==cell['primary_result_id'],'METRIC_RESULT_IDS:'+name)
        status=cell.get('status');value=cell.get('value')
        if name in PRIMARY or status=='VALUE':
            require(status=='VALUE' and type(value) in (int,float) and math.isfinite(value),'METRIC_VALUE:'+name)
        else:
            require(status in ('UNAVAILABLE','UNDEFINED','INVALID','NOT_APPLICABLE') and value is None and
                    isinstance(cell.get('reason_code'),str) and bool(cell['reason_code']),'METRIC_MISSING_REASON:'+name)
        require(isinstance(cell.get('support'),dict),'METRIC_SUPPORT:'+name)
        if 'K' in cell['support']:require(type(cell['support']['K']) is int and cell['support']['K']==context['K'],'METRIC_SUPPORT_K:'+name)
    # The unchanged producer flattens binding fields before adding metrics.
    require(payload.get('evaluation_id')==sha(raw(dict(payload['binding'],metrics=metrics))),'METRIC_RETURN_DIGEST')
    require(type(payload.get('K')) is int and payload['K']==context['K'],'METRIC_RETURN_K')
    coverage=payload.get('coverage');require(isinstance(coverage,dict),'METRIC_COVERAGE')
    for key in ('U_source','U_base','U_assigned','U_scored','native_axis'):
        require(type(coverage.get(key)) is int and coverage[key]==context['population'],'METRIC_COVERAGE:'+key)
    require(type(coverage.get('ratio')) in (int,float) and math.isfinite(coverage['ratio']) and coverage['ratio']==1.0,'METRIC_COVERAGE_RATIO')
    return dict(contract=REVISION,evaluation_id=payload['evaluation_id'],K=payload['K'],population=context['population'],
        expected_context_sha256=sha(raw(context)),payload_sha256=sha(raw(payload)))
