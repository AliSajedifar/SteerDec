"""Deterministic, table-sourced online feedback and fixed optional size profiles."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import json
from time import perf_counter
from .negative_focus import GATES, apply_format, require_native, CapabilityError
from .v3_engine import select_best
from .v3_turbomq import canonical_json, fingerprint
from .weighted_representation import measure_weighted, require
from .pilot_v2_protocol import materialize, operation_from_dict
from .medium_capacity import CapacityError, MediumPayload, input_budget, POLICY
from .weighted_episode_public import envelope
from .vgr_decision_view import project, NOTE, POLICY as VIEW_POLICY
from .history_row_view import project as project_history, NOTE as HISTORY_NOTE
from .context_negative_memory import combined_references, display_history, CLARIFICATION as MEMORY_NOTE

from .search_profile import families
# Retained public legacy constant; active internal consumers use families().
FAMILIES = ('move', 'exchange', 'group_move_2', 'group_move_3')
DROP_ORDER = ('hard_invalid_examples', 'edge_examples', 'blocked_nonpositive_family_rows', 'admissible_family_rows')
INSTRUCTION = Path(__file__).with_name('vgr_instruction.txt').read_text(encoding='utf-8')


def counts(rows):
    reasons = Counter(reason for row in rows for reason in row['rejection_reasons'])
    return dict(assessed=len(rows), positive_admissible=sum(r['admissible'] is True for r in rows),
                errors=sum(bool(r.get('evaluation_error')) for r in rows),
                gates={g:dict(true=sum(r.get(g) is True for r in rows), false=sum(r.get(g) is False for r in rows),
                              not_evaluated=sum(r.get(g) is None for r in rows)) for g in GATES},
                reasons_nonexclusive=dict(sorted(reasons.items())))


def summary(table):
    return dict(table_hash=table['candidate_table_hash'], focus=sorted(table['focus']),
                complete=table['complete'], domain_exhausted=table['domain_exhausted'], reason=table['reason'],
                domain_rows=table['domain_size'], **counts(table['candidates']),
                families={f:dict(domain_rows=table['domain_counts'].get(f, 0),
                    status='COMPLETE' if table['complete'] else 'INCOMPLETE',
                    **counts([r for r in table['candidates'] if r['kind'] == f])) for f in families()})


def row_view(table, row, label):
    return dict(table_hash=table['candidate_table_hash'], row_id=row['position'], operation_id=row['operation_id'],
                label=label, family=row['kind'], operation=row['operation'], child_state_id=row['child_state_id'],
                Q=row['q'], gain=row['gain'], moved_components=row['moved_components'],
                gates={g:row[g] for g in GATES}, failed_gates=[g for g in GATES if row[g] is False],
                unknown_gates=[g for g in GATES if row[g] is None], diagnostics=row['diagnostics'])


def effects(contract, parent, row):
    """No scan: exact selected endpoint terms and complete adverse edge evidence."""
    if row is None: return None
    child = materialize(operation_from_dict(row['operation'], contract.graph.config, parent, 'G1'), parent, contract.graph.config).candidate
    before, after = measure_weighted(contract.graph, parent), row['q_operands']
    owners = {a.entity_id:a.service_id for a in parent.assignments}
    next_owners = {a.entity_id:a.service_id for a in child.assignments}
    changed = [dict(edge=[a,b,w], before=[owners[a],owners[b]], after=[next_owners[a],next_owners[b]],
                    externalized=owners[a] == owners[b] and next_owners[a] != next_owners[b])
               for a,b,w in contract.graph.weighted_edges
               if [owners[a],owners[b]] != [next_owners[a],next_owners[b]]]
    changed.sort(key=lambda e:(not e['externalized'], e['edge']))
    services = {s:dict(before=before['services'][s], after=after['services'][s])
                for s in before['services'] if before['services'][s] != after['services'][s]}
    return dict(affected_service_terms=services, crossing_weight_change=after['crossing_weight']-before['crossing_weight'],
                services_with_lower_CF=[s for s,v in services.items() if v['after']['CF'] < v['before']['CF']],
                changed_edges=changed, note='Whole-operation nonlinear objective; no allocation of group gain to members. Edge examples are not an additive gain decomposition.')


def evidence(contract, parent, round_record, tables, stage):
    complete = [s for s in round_record['stages'] if s.get('assessment')]
    latest = tables[complete[-1]['assessment']['table_hash']]
    incumbent_hash = round_record.get('incumbent_table')
    incumbent_table = tables.get(incumbent_hash)
    row = incumbent_table['selected'] if incumbent_table else None
    detail = effects(contract, parent, row)
    mandatory = dict(round_id=round_record['id'], stage=stage, context_id=round_record['context_id'],
        context_status='UNCHANGED_FULL_EFFECTIVE_CONTEXT', candidates='TENTATIVE; no commit or movement charged',
        remaining_movements=round_record['context']['remaining_movements'],
        assessed_pools=[dict(stage=s['name'], source=s['assessment']['source'], **summary(tables[s['assessment']['table_hash']])) for s in complete],
        incumbent=row_view(incumbent_table,row,'BEST_AVAILABLE_ADMISSIBLE_POSITIVE') if row else None,
        best_gain=row['gain'] if row else 0,
        no_positive_scope=None if row else [s['assessment']['focus'] for s in complete],
        affected_service_terms=detail['affected_service_terms'] if detail else None,
        target='Expose a focus beating the incumbent: maximum exact Q, then fewer moved components, then canonical operation ID. Any legal strictly positive gain is useful when incumbent is the parent.',
        output='Unchanged six-component focus/abstain object; never choose an operation.',
        limitations='Counts of rejection reasons overlap. Null gates are not evaluated. No global exhaustion, business importance, runtime benefit or per-member group gain is inferred.')
    optional = dict(admissible_family_rows=[], blocked_nonpositive_family_rows=[],
                    edge_examples=detail['changed_edges'][:6] if detail else [], hard_invalid_examples=[])
    for family in families():
        rows = [r for r in latest['candidates'] if r['kind'] == family]
        winner = select_best(rows)
        if winner:
            optional['admissible_family_rows'].append(
                dict(incumbent_reference=True,table_hash=latest['candidate_table_hash'],row_id=winner['position'],incumbent_table_hash=incumbent_hash)
                if row and winner['operation_id']==row['operation_id']
                else row_view(latest,winner,'ADMISSIBLE_POSITIVE'))
        blocked = [r for r in rows if r['hard_valid'] is True and r['q'] is not None and not r['admissible']]
        if blocked:
            best = min(blocked,key=lambda r:(-r['q'],r['moved_components'],r['operation_id']))
            optional['blocked_nonpositive_family_rows'].append(row_view(latest,best,'BLOCKED_OR_NONPOSITIVE'))
    optional['hard_invalid_examples'] = [row_view(latest,r,'HARD_INVALID') for r in
        sorted((r for r in latest['candidates'] if r['hard_valid'] is False),key=lambda r:r['operation_id'])[:2]]
    return dict(mandatory=mandatory, optional=optional)


@dataclass(frozen=True)
class Request:
    base: object
    extension: str
    accounting: object
    sizing: dict
    selection: dict | None = None
    projection_audit: dict | None = None
    memory_audit: dict | None = None
    history_audit: dict | None = None

    @property
    def payload(self):
        p = self.base.payload
        result = {**p, 'prompt':p['prompt']+self.extension}
        if self.selection: result['format'] = self.selection['format']
        return result

    def verify(self, model):
        result = self.base.verify(model)
        if self.projection_audit:
            require(self.projection_audit['request_sha256'] == fingerprint(self.payload), 'decision_view_request_binding')
        if self.history_audit:
            require(self.history_audit['request_sha256'] == fingerprint(self.payload), 'history_view_request_binding')
        if self.memory_audit:
            require(self.memory_audit['request_sha256'] == fingerprint(self.payload), 'context_memory_request_binding')
        facts,_ = self.accounting.measure(self.payload)
        input_budget(facts['input_tokens'])
        result.update(payload_sha256=fingerprint(self.payload), matched_token_accounting=facts,
                      input_envelope=envelope(self.payload,POLICY),
                      feedback_profile=self.sizing, selection_time_no_repeat_mask_enabled=bool(self.selection))
        if self.selection:
            require_native(self.selection['native'], self.payload['format'])
            result['selection_format'] = self.selection
        return result

    @property
    def identity(self): return self.accounting.identity
    def reconcile(self, provider): return MediumPayload.reconcile(self,provider)


CLARIFICATION = ('The best verified candidate is already retained. Choose another six-component focus that may improve on that incumbent; '
    'you do not need to preserve its focus members to keep its result. The complete sets listed as assessed in this round cannot be '
    're-proposed, but overlapping sets remain allowed. If you cannot identify a promising allowed focus, return the existing abstain '
    'response. You choose a focus; the controller chooses the operation.')


def fit(base, accounting, prior, current=None, *, uses=(), universe=(), native=None, historical=()):
    """Measure independent byte/token guards on every final fixed-profile input."""
    require(accounting.verified, 'VGR_native_accounting_required')
    block = deepcopy(current); prior = deepcopy(prior)
    combined, attribution = combined_references(historical, uses)
    prior['selection_time_no_repeat_mask_enabled'] = bool(combined)
    prior, memory_template = display_history(prior, current, historical)
    displayed_prior, history_template = project_history(prior)
    omitted, measurements = [], []
    selection = None
    grammar_started = perf_counter()
    if combined:
        applied, audit = apply_format(base.payload, universe, combined)
        if native is None: raise CapabilityError('VGR_native_gate_required')
        try:
            if historical: native.qualify_memory()
            receipt = native.check(applied['format'], list(universe), [u.record['focus'] for u in combined])
        except CapabilityError: raise
        except Exception as exc: raise CapabilityError('VGR_native_unavailable:'+str(exc)) from exc
        selection = dict(format=applied['format'], audit=audit, native=receipt)
        if historical: selection['memory_capability_identity'] = fingerprint(native.qualify_memory())
    grammar_seconds = perf_counter()-grammar_started if combined else 0.
    for index in range(5 if current else 1):
        extension = '\nCONTINUATION_OWN_ASSESSMENTS\n'+canonical_json(displayed_prior)
        history_audit = deepcopy(history_template)
        if history_audit: extension += '\n'+HISTORY_NOTE
        memory_audit = deepcopy(memory_template)
        if historical: extension += '\n'+MEMORY_NOTE
        projection_audit = None
        if current:
            mandatory = block['mandatory']
            decision = {k:mandatory[k] for k in ('incumbent','best_gain','remaining_movements','target')}
            decision.update(incumbent_retained=True, selection_time_no_repeat_mask_enabled=bool(combined),
                            excluded_current_round_sets=[u.record for u in uses], omitted_groups=list(omitted))
            decision, display, projection_audit = project(decision, block)
            extension += ('\n'+INSTRUCTION+'\n'+CLARIFICATION+'\n'+NOTE+'\nCURRENT_DECISION\n'+canonical_json(decision)+
                          '\nCURRENT_ROUND_EVIDENCE\n'+canonical_json(display))
        p = {**base.payload, 'prompt':base.payload['prompt']+extension}
        if selection: p['format'] = selection['format']
        if projection_audit is not None:
            projection_audit.update(request_sha256=fingerprint(p), full_feedback_sha256=fingerprint(current),
                base_request_sha256=fingerprint(base.payload), extension_sha256=fingerprint(extension))
        if memory_audit:
            memory_audit.update(request_sha256=fingerprint(p), format_sha256=fingerprint(p['format']),
                current_feedback_sha256=fingerprint(current), current_round_uses=[u.record for u in uses], combined_attribution=attribution)
        if history_audit:
            history_audit.update(request_sha256=fingerprint(p), format_sha256=fingerprint(p['format']),
                extension_sha256=fingerprint(extension), expanded_memory_audit_sha256=fingerprint(memory_audit))
        size = len((p['system']+p['prompt']).encode('utf-8'))
        measurement = dict(utf8_bytes=size, input_tokens=None, native_count_status='UNAVAILABLE', native_count_error=None,
            omitted_groups=list(omitted), byte_fit=size <= 131072, token_fit=None,
            wire_schema_bytes=len(canonical_json(p['format']).encode()), reason_codes=[])
        try:
            facts,_ = accounting.measure(p, enforce_envelope=False)
            count = facts['input_tokens']
            require(type(count) is int and count > 0, 'VGR_missing_native_count')
            measurement.update(input_tokens=count, native_count_status='MEASURED', token_fit=count <= 30720)
        except Exception as exc:
            measurement.update(native_count_error=type(exc).__name__+': '+str(exc), reason_codes=['NATIVE_COUNT_UNAVAILABLE'])
            if not measurement['byte_fit']: measurement['reason_codes'].append('BYTE_CAPACITY_EXCEEDED')
            measurements.append(measurement)
            raise CapacityError('NATIVE_COUNT_UNAVAILABLE', measurements=measurements, omitted=omitted, projection_audit=projection_audit, memory_audit=memory_audit, history_audit=history_audit) from exc
        if not measurement['byte_fit']: measurement['reason_codes'].append('BYTE_CAPACITY_EXCEEDED')
        if not measurement['token_fit']: measurement['reason_codes'].append('TOKEN_CAPACITY_EXCEEDED')
        measurement['fits'] = measurement['byte_fit'] and measurement['token_fit']
        measurements.append(measurement)
        if measurement['fits']:
            return Request(base,extension,accounting,dict(policy=VIEW_POLICY if current else 'vgr-v1.2-fixed-profiles', omitted=list(omitted),
                measurements=measurements, selected_profile=index, grammar_seconds=grammar_seconds),selection,projection_audit,memory_audit,history_audit)
        if not current or index == 4:
            raise CapacityError('CAPACITY_SKIPPED', omitted=omitted, measurements=measurements, projection_audit=projection_audit, memory_audit=memory_audit, history_audit=history_audit,
                reason='Measured mandatory request non-fit; no source/history/graph truncation.')
        key = DROP_ORDER[index]; del block['optional'][key]; omitted.append(key)
    raise AssertionError('Unreachable fixed profile')
