"""Versioned, saved-only external endpoints. No evaluator or search invocation."""
from collections import Counter
from fractions import Fraction
from pathlib import Path
import csv
import io
from va.common import ROOT, raw, sha, require
from va_struct_core import metric_contract

VERSION = 'R2_SAVED_EXTERNAL_ENDPOINTS_V1'
COLUMNS = ('SM', 'Static_ICP', 'IFN', 'NED_5_20', 'NED_R')
ENDPOINT_RULE = 'LAST_CONFIRMED_NO_METRIC_SELECTION'
LEGACY = dict(namespace='R2_LEGACY_POSTRUN_OBSERVATIONS_V1', columns=['SM', 'ICP', 'IFN', 'NED'],
              interpretation='Original contracts retained; not aliases for external evaluator metrics')


def evaluator_closure(source=ROOT):
    """Hash the evaluator closure without importing or executing the evaluator."""
    source = Path(source)
    return {**{p.relative_to(source).as_posix(): sha(p.read_bytes())
               for p in (source/'mono2micro_eval').rglob('*.py')},
            'va/external_eval.py': sha((source/'va/external_eval.py').read_bytes())}


def endpoint(*, subject, role, state, request, payload, accepted, evidence,
             closure, p0_origin, terminal_status=None, stop_reason=None, q_exact=None,
             evaluation_status='REUSED_EXACT_SAVED_EVALUATION', sources=None):
    """The caller supplies authenticated saved records and independent input identity.

    Original parent/condition remain those of the evaluation request, including
    unchanged endpoint reuse. This function never rebinds a cached result.
    """
    assignments = state['assignments']
    require(request['assignments'] == assignments, 'EXTERNAL_ENDPOINT_MEMBERSHIP')
    context = request['context']
    binding = context['binding']
    require(binding['code_closure'] == closure, 'EXTERNAL_EVALUATOR_CLOSURE')
    expected = metric_contract.from_membership(evidence, assignments,
        state_id=state['state_id'], parent=binding['parent'], condition=binding['condition'],
        code_closure=closure, K=context['K'])
    require(expected == context, 'EXTERNAL_ENDPOINT_CONTEXT')
    require(metric_contract.validate(payload, expected) == accepted, 'EXTERNAL_ACCEPTED_RECEIPT')
    counts = Counter(r['service_id'] for r in assignments)
    sizes = [counts[k] for k in sorted(counts)]
    n, k = len(assignments), len(counts)
    fixed = sum(s for s in sizes if s < 5 or s > 20)
    relative = sum(s for s in sizes if not n <= 2*k*s <= 3*n)
    diagnostics = dict(kind='DERIVED_SAVED_SIZE_ONLY_NO_EVALUATOR_EXECUTION',
                       NED_5_20_exact=str(Fraction(fixed, n)), NED_R_exact=str(Fraction(relative, n)))
    contradictions = []
    for metric, mass in (('NED_5_20', fixed), ('NED_R', relative)):
        cell = payload['metrics'][metric]
        support = cell['support']
        if 'sizes' in support and support['sizes'] != sizes:
            contradictions.append(metric + ':SAVED_SIZE_VECTOR_CONFLICT')
        if cell['status'] == 'VALUE' and abs(cell['value']-mass/n) > 1e-12:
            contradictions.append(metric + ':SAVED_VALUE_SIZE_CONFLICT')
    row = dict(version=VERSION, subject=subject, endpoint=role, P0_origin=p0_origin,
        endpoint_rule=ENDPOINT_RULE, terminal_status=terminal_status, stop_reason=stop_reason,
        evaluation_status=evaluation_status, state_id=state['state_id'],
        preparation_id=state['preparation_id'], state_sha256=sha(raw(state)),
        evaluation_id=payload['evaluation_id'], evaluator_closure_sha256=sha(raw(closure)),
        descriptor_sha256=binding['descriptor_sha256'], evidence_id=binding['evidence_id'],
        raw_membership_sha256=binding['raw_membership_sha256'], original_parent=binding['parent'],
        original_condition=binding['condition'], source_profile=binding['producer'],
        metric_profile=binding['base_profile'], publication_profile=binding['publication_profile'],
        N=n, K=k, service_ids=sorted(counts), service_sizes=sizes,
        R=payload['metrics']['IFN']['support'].get('provider_incidence_count'),
        B=payload['metrics']['Static_ICP']['support'].get('boundary_weight'),
        T=payload['metrics']['Static_ICP']['support'].get('total_weight'),
        Q_exact=q_exact, Q_namespace='R2_EXACT_OBJECTIVE_SEPARATE_FROM_EXTERNAL_METRICS',
        size_diagnostic=diagnostics, contradictions=contradictions, sources=sources or {})
    for name in COLUMNS:
        cell = payload['metrics'][name]
        row.update({name: cell['value'], name+'_status': cell['status'],
                    name+'_reason': cell.get('reason_code'), name+'_metric_id': cell['metric_id'],
                    name+'_result_id': cell['primary_result_id']})
    return row


def relation(initial, final):
    require(initial['subject'] == final['subject'] and initial['descriptor_sha256'] == final['descriptor_sha256']
            and initial['evidence_id'] == final['evidence_id'] and initial['N'] == final['N']
            and initial['evaluator_closure_sha256'] == final['evaluator_closure_sha256'], 'EXTERNAL_PAIR_IDENTITY')
    if initial['contradictions'] or final['contradictions']:
        return dict(relation='CONTRADICTORY_SAVED_EVIDENCE', worse_columns=[])
    if any(r[n+'_status'] != 'VALUE' for r in (initial, final) for n in COLUMNS):
        return dict(relation='UNAVAILABLE', worse_columns=[])
    delta = {n: (final[n]-initial[n])*(1 if n == 'SM' else -1) for n in COLUMNS}
    worse = [n for n in COLUMNS if delta[n] < -1e-12]
    better = [n for n in COLUMNS if delta[n] > 1e-12]
    label = 'TRADEOFF' if worse and better else 'DOMINATES' if better else 'DOMINATED' if worse else 'EQUAL'
    return dict(relation=label, worse_columns=worse, descriptive_only=True)


def table(rows):
    stream = io.StringIO(newline='')
    fields = list(dict.fromkeys(k for row in rows for k in row))
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({k: raw(v).decode().strip() if isinstance(v, (dict, list)) else v for k,v in row.items()})
    return stream.getvalue().encode('utf8')
