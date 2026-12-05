"""Read-only exact focused G1 evaluation, reference validation and gain reports."""
from fractions import Fraction
from itertools import combinations
from time import perf_counter

from .pilot_proposals import TransferOperation, ExchangeOperation
from .pilot_v2_protocol import GroupMove, materialize, operation_record
from .v3_engine import evaluate_candidates, select_best
from .v3_shadow import FocusRequest, moved_components
from .v3_turbomq import fingerprint, verify_endpoint
from .v3_focus_public import FOCUS_COUNT


def focused_operations(request, proposal):
    """Direct pure G1 iterator, in exactly the unchanged full-G1 subsequence order.

    Outside residents/edges are NOT removed. The subset is fixed before scoring.
    This avoids enumerating O(N^3) full domains for a six-component measurement.
    """
    proposal.validate(request)
    if proposal.abstain: return
    parts=proposal.focus_components
    services=tuple(sorted(request.config.service_ids))
    membership={a.entity_id:a.service_id for a in request.state.assignments}
    owners={c.component_id:membership[c.entity_ids[0]] for c in request.config.components}
    for c in parts:
        for dest in services:
            if owners[c]!=dest: yield 'move',TransferOperation(c,dest)
    for a,b in combinations(parts,2):
        if owners[a]!=owners[b]: yield 'exchange',ExchangeOperation(a,b)
    from .search_profile import group_sizes
    for n in group_sizes():
        for group in combinations(parts,n):
            for dest in services:
                if all(owners[c]!=dest for c in group): yield 'group_move_'+str(n),GroupMove(group,dest)


def validate_reference(contract, parent, reference, *, edits_used, seen_state_ids):
    """Checksum, full-domain provenance and exact stored-selector checks; NO rescan."""
    from .pilot_v2_opportunity import domain_counts
    from .v3_engine import PROTOCOL, SELECTOR
    expected_seen=sorted(set(seen_state_ids)|{parent.state_id})
    checks=(reference['scope']=='full_g1',reference['complete'] is True,
        reference['domain_exhausted'] is True,reference['reason']=='domain_exhausted',
        reference['contract_hash']==contract.contract_hash,reference['parent_state_id']==parent.state_id,
        reference['parent_q']==verify_endpoint(contract.context,parent),reference['edits_used']==edits_used,
        reference['seen_state_ids']==expected_seen,reference['protocol']==PROTOCOL,reference['selector']==SELECTOR,
        reference['domain_size']==sum(domain_counts(contract.context.config,parent).values()),
        len(reference['candidates'])==reference['domain_size'])
    if not all(checks): raise ValueError('Reference context, domain, or resource mismatch')
    if fingerprint({k:v for k,v in reference.items() if k!='candidate_table_hash'})!=reference['candidate_table_hash']:
        raise ValueError('Reference table checksum mismatch')
    rows=reference['candidates']
    if len({r['operation_id'] for r in rows})!=len(rows): raise ValueError('Duplicate reference operation')
    if reference['selected']!=select_best(rows): raise ValueError('Stored selector mismatch')
    for i,row in enumerate(rows):
        if row['position']!=i or row['parent_state_id']!=parent.state_id or row['evaluation_error']:
            raise ValueError('Reference row provenance/integrity failure')
        if row['q'] is not None and (type(row['q']) is not Fraction or row['gain']!=row['q']-reference['parent_q']):
            raise ValueError('Reference exact gain mismatch')
    return {'verified':True,'candidate_table_hash':reference['candidate_table_hash'],
            'complete_operations':len(rows),'method':'archived table checksum/provenance/selector; focused rows independently rescored',
            'full_domain_rescored':False}


def reference_index(reference): return {r['operation_id']:r for r in reference['candidates']}


def evaluate_focus(contract,parent,proposal,*,edits_used,seen_state_ids,reference,index=None):
    request=FocusRequest.from_context(contract.context,parent,focus_count=FOCUS_COUNT)
    proposal.validate(request)
    start=perf_counter(); ops=tuple(focused_operations(request,proposal)); expansion=perf_counter()-start
    start=perf_counter()
    scan=evaluate_candidates(contract,parent,candidate_operations=ops,edits_used=edits_used,seen_state_ids=seen_state_ids)
    elapsed=perf_counter()-start
    if not scan['complete']: raise ValueError('Focused evaluation incomplete; no absence claim')
    # Complete assignment cross-check, independent of the main sufficient-count accumulator.
    start=perf_counter(); endpoints={}
    for (_,op),row in zip(ops,scan['candidates']):
        child=materialize(op,parent,request.config).candidate
        if child is not None:
            endpoints.setdefault(child.state_id,[]).append(row['operation_id'])
        if row['hard_valid'] and verify_endpoint(contract.context,child)!=row['q']:
            raise ValueError('Independent focused endpoint mismatch')
    independent_seconds=perf_counter()-start
    start=perf_counter(); index=reference_index(reference) if index is None else index
    expected=[r for r in reference['candidates'] if set(r['component_ids'])<=set(proposal.focus_components)]
    if [r['operation_id'] for r in expected]!=[r['operation_id'] for r in scan['candidates']]:
        raise ValueError('Focused G1 domain differs from complete reference subsequence')
    for row in scan['candidates']:
        archived=index[row['operation_id']]
        if {k:v for k,v in row.items() if k!='position'}!={k:v for k,v in archived.items() if k!='position'}:
            raise ValueError('Exact focused evaluation/reference row mismatch')
    lookup_seconds=perf_counter()-start
    best=scan['selected']; ref_best=reference['selected']
    gain=best['gain'] if best else Fraction(0)
    full_gain=ref_best['gain'] if ref_best else Fraction(0)
    maxima={r['child_state_id'] for r in reference['candidates'] if r['admissible'] and r['gain']==full_gain}
    captured=maxima.intersection(endpoints)
    best_endpoints={r['child_state_id'] for r in scan['candidates'] if r['admissible'] and r['gain']==gain}
    outcome={'source':'focus_diagnostic','decision_authority':False,'architecture_commits':0,
        'focus':list(proposal.focus_components),'abstain':proposal.abstain,
        'status':'ABSTENTION' if proposal.abstain else 'POSITIVE_GAIN_IN_FOCUS' if best else 'NO_IMPROVEMENT_IN_THIS_FOCUS',
        'generated_operations':len(ops),'assessed_operations':len(scan['candidates']),
        'unique_endpoints':len(endpoints),'unmaterializable_operations':sum(r['child_state_id'] is None for r in scan['candidates']),
        'fully_assessed':True,'reference_parity':True,'gain':gain,'reference_gain':full_gain,
        'captured_gain':gain/full_gain if full_gain>0 else None,'regret':full_gain-gain,
        'max_gain_endpoint_set':sorted(maxima),'covered_max_gain_endpoints':sorted(captured),
        'max_gain_endpoint_set_coverage':Fraction(len(captured),len(maxima)) if maxima else None,
        'any_max_gain_endpoint_covered':bool(captured),'all_max_gain_endpoints_covered':bool(maxima) and captured==maxima,
        'best_focus_endpoint_set':sorted(best_endpoints),'endpoint_derivations':endpoints,
        'selected_operation':None if best is None else best['operation'],
        'candidate_table_hash':scan['candidate_table_hash'],
        'seconds':{'direct_expansion':expansion,'direct_evaluation':elapsed,
                   'independent_endpoint_check':independent_seconds,'reference_lookup':lookup_seconds},
        'runtime_claim':'No runtime-savings inference from archived table lookup'}
    return outcome,scan


def random_summary(outcomes):
    gains=sorted(o['gain'] for o in outcomes); n=len(gains)
    if n!=100: raise ValueError('Exactly 100 registered random draws required')
    captures=[o['captured_gain'] for o in outcomes]
    return {'draws':n,'mean_gain':sum(gains,Fraction(0))/n,
        'mean_captured_gain':sum(captures,Fraction(0))/n if all(c is not None for c in captures) else None,
        'zero_gain_draws':sum(g==0 for g in gains),'positive_gain_draws':sum(g>0 for g in gains),
        'min':gains[0],'q25':gains[24],'median':(gains[49]+gains[50])/2,'q75':gains[74],'max':gains[-1],
        'quantile_rule':'nearest rank quartiles, middle-pair median',
        'gain_distribution':gains,'maximum_is_not_single_draw_baseline':True}
