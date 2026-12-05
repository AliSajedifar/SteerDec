"""Optional, bounded current-round contrasts. No reporter or search dependency.

The caller supplies validated own-path tables. Historical observations can count
recurrence; only explicitly adopted current-round uses can supply alternatives.
"""
from copy import deepcopy
from fractions import Fraction

from .v3_engine import select_best
from .v3_turbomq import fingerprint
from .weighted_representation import require
from .vgr_evidence_view import operation_view

PROFILE = 'steerdec-r2-support-contrast-experimental-v1'
STAGES = ('draft', 'refinement_1', 'refinement_2', 'after_round')


def support(row):
    return row['kind'], tuple(sorted(row['component_ids']))


def comparison(row, incumbent):
    margin = Fraction(row['q']) - Fraction(incumbent['q'])
    movement = row['moved_components'] - incumbent['moved_components']
    relation = ('HIGHER_Q' if margin > 0 else 'LOWER_Q' if margin < 0 else
                'EQUAL_Q_FEWER_MOVEMENTS' if movement < 0 else
                'EQUAL_Q_MORE_MOVEMENTS' if movement > 0 else
                'CANONICAL_ONLY_BETTER' if row['operation_id'] < incumbent['operation_id'] else
                'CANONICAL_ONLY_LOWER' if row['operation_id'] > incumbent['operation_id'] else 'SAME_OPERATION')
    return dict(Q_margin_to_incumbent=str(margin), moved_components_difference=movement,
                comparator=relation)


def _prefix(occurrences, cutoff, context_id, *, current=False):
    """Reject foreign/future records; stale contexts are history labels only."""
    result = []; missing = 0; seen = set()
    for occurrence in occurrences:
        a = occurrence['assessment']; origin = occurrence['round_id']
        prefix = cutoff['campaign'] + ':' + cutoff['project'] + ':'
        require(origin.startswith(prefix) and origin[len(prefix):].isdigit(), 'contrast_foreign_path')
        number = int(origin[len(prefix):]); stage = occurrence['stage']
        require(stage in STAGES[:3] and (number, STAGES.index(stage)) <
                (cutoff['round'], STAGES.index(cutoff['stage'])), 'contrast_future_observation')
        if current:
            require(number == cutoff['round'] and occurrence.get('adopted') is True,
                    'contrast_current_use_required')
        if a['context_id'] != context_id:
            require(not current, 'contrast_current_context_mismatch')
            continue
        key = (origin, stage, a.get('table_hash'))
        if key in seen:
            require(next(x for x in result if x['key'] == key)['assessment'] == a,
                    'contrast_occurrence_conflict')
            continue
        table = occurrence.get('table')
        if table is None:
            require(not current, 'contrast_missing_current_table')
            missing += 1
            continue
        require(table['candidate_table_hash'] == a['table_hash'] ==
                fingerprint({k:v for k,v in table.items() if k != 'candidate_table_hash'}),
                'contrast_table_binding')
        require(sorted(table['focus']) == sorted(a['focus']), 'contrast_focus_binding')
        healthy = (table['complete'] is True and table['domain_exhausted'] is True and
                   not any(r.get('evaluation_error') for r in table['candidates']))
        if not healthy:
            require(not current, 'contrast_unhealthy_current_table')
            missing += 1
            continue
        require(table['selected'] == select_best(table['candidates']), 'contrast_selected_binding')
        seen.add(key)
        result.append(dict(key=key, assessment=deepcopy(a), table=table,
                           reference=dict(round_id=origin, stage=stage, table_hash=a['table_hash'])))
    return result, missing


def _operations(uses):
    operations = {}; sources = {}
    for use in sorted(uses,key=lambda x:x['key']):
        table = use['table']
        for row in table['candidates']:
            oid = row['operation_id']
            scientific = {k:v for k,v in row.items() if k not in ('position', 'provenance')}
            if oid in operations:
                require(operations[oid][2] == scientific, 'contrast_conflicting_operation:'+oid)
            else:
                operations[oid] = (table, row, scientific)
            sources.setdefault(oid, []).append(dict(**use['reference'], row_id=row['position']))
    return operations, sources


def reduce(public, incumbent, current_uses, recurrence_prefix, *, context_id, cutoff,
           history_complete=False):
    """At most three positive support representatives plus one nonpositive.

    No incumbent means R2 RESCUE is left alone. This function never recommends
    an operation or narrows the focus grammar. All margins are exact rationals.
    """
    if incumbent is None:
        return None
    current, _ = _prefix(current_uses, cutoff, context_id, current=True)
    historical, missing = _prefix(recurrence_prefix, cutoff, context_id)
    ops, sources = _operations(current)
    # Also detect same-context scientific conflicts across the available prefix.
    _operations(historical + current)
    table, protected = incumbent
    oid = protected['operation_id']
    require(oid in ops and ops[oid][2] == {k:v for k,v in protected.items()
            if k not in ('position', 'provenance')}, 'contrast_incumbent_not_adopted')
    best = select_best([r for _,r,_ in ops.values()])
    require(best is not None and comparison(best, protected)['comparator'] == 'SAME_OPERATION',
            'contrast_current_pool_outranks_incumbent')
    groups = {}
    for t,r,_ in ops.values():
        if r['admissible'] is True and Fraction(r['gain']) > 0 and r['operation_id'] != oid:
            groups.setdefault(support(r), []).append(r)
    representatives = [select_best(rows) for rows in groups.values()]
    ranked = []
    while representatives and len(ranked) < 3:
        row = select_best(representatives); ranked.append(row)
        representatives.remove(row)
    nonpositive = [r for _,r,_ in ops.values() if
        all(r.get(g) is True for g in ('hard_valid','guard','within_budget','no_cycle')) and
        not r.get('evaluation_error') and r.get('gain') is not None and Fraction(r['gain']) <= 0]
    if nonpositive:
        ranked.append(min(nonpositive, key=lambda r:(-Fraction(r['gain']), r['moved_components'], r['operation_id'])))
    # Merge occurrence identities, so a fresh assessment and its adopted use are
    # one occurrence. A cached use in another stage remains another occurrence.
    prefix = {x['key']:x for x in historical + current}
    lower_bound = bool(missing or not history_complete)
    def recurrence(row):
        matching = [x for x in prefix.values() if any(support(r) == support(row) for r in x['table']['candidates'])]
        operation_ids = {r['operation_id'] for x in matching for r in x['table']['candidates'] if support(r) == support(row)}
        winners = {x['table']['candidate_table_hash'] for x in matching if x['table']['selected'] is not None and
                   x['table']['selected']['operation_id'] == row['operation_id']}
        return dict(distinct_complete_focus_sets=len({tuple(sorted(x['table']['focus'])) for x in matching}),
                    distinct_observed_operation_ids=len(operation_ids), pools_selecting_this_exact_operation=len(winners),
                    assessment_occurrences=len(matching), counts_are_lower_bounds=lower_bound)
    def display(row):
        t = ops[row['operation_id']][0]
        result = operation_view(public,t,row,'OBSERVED_POSITIVE_ALTERNATIVE' if row['admissible'] else 'BEST_OBSERVED_LEGAL_NONPOSITIVE')
        result.update(comparison(row,protected), recurrence=recurrence(row), occurrences=sources[row['operation_id']])
        return result
    return dict(profile=PROFILE, binding=dict(evaluation_context_id=context_id,parent_state_id=public['parent_state_id'],
                    incumbent_operation_id=oid,incumbent_Q=str(protected['q'])),
                current_decision_scope=dict(round_id=cutoff['campaign']+':'+cutoff['project']+':'+str(cutoff['round']),
                    adopted_table_hashes=sorted({x['table']['candidate_table_hash'] for x in current})),
                recurrence_scope=dict(cutoff=deepcopy(cutoff), available_table_hashes=sorted({x['table']['candidate_table_hash'] for x in prefix.values()}),
                    missing_or_unhealthy_occurrences=missing, counts_are_lower_bounds=lower_bound,
                    interpretation='Available same-context own-path prefix only; never global exhaustion.'),
                incumbent_recurrence=recurrence(protected), examples=[display(r) for r in ranked],
                observed_positive_operations=sum(r['admissible'] and Fraction(r['gain']) > 0 for _,r,_ in ops.values()),
                nonincumbent_support_groups=len(groups),
                instruction='These are tentative alternatives on atomic moved support, not member credits or focus bans. '
                    'Any legal strictly positive gain remains useful. Overlapping supports and every eligible component remain allowed. '
                    'Recurrence does not establish exhaustion, a gradient, business value or proven efficacy.')


def collect(project_state, round_record, tables, info):
    """Production adapter: validate with the existing R2 assessment boundary."""
    from .vgr_assessment import available, CompleteAssessmentUse
    r = round_record
    campaign, project, _ = r['id'].rsplit(':',2)
    cutoff = dict(campaign=campaign, project=project, round=r['number'], stage=r['stages'][-1]['name'])
    # Validate stored membership without re-scoring or evaluating a new pool.
    known = available(project_state, tables, info, r['context'])
    valid = {t['candidate_table_hash']:t for _,t in known}
    history = [dict(round_id=a['source_round'], stage=a['source_stage'], assessment=a,
                    table=valid.get(a.get('table_hash'))) for a in project_state['assessments']]
    for previous in project_state.get('rounds',()):
        if previous['id'] == r['id']: continue
        for s in previous.get('stages',()):
            a=s.get('assessment');proof=s.get('complete_assessment_use')
            if not a or s['status'] != 'COMPLETE' or proof is None: continue
            use=CompleteAssessmentUse(campaign,project,previous['id'],s['name'],a['context_id'],
                a['table_hash'],tuple(sorted(a['focus'])),s['assessment_source'])
            require(proof == use.record, 'contrast_historical_use_binding')
            history.append(dict(round_id=previous['id'],stage=s['name'],assessment=a,
                                table=valid.get(a.get('table_hash'))))
    current = []
    for s in r['stages']:
        if not s.get('assessment'): continue
        a = s['assessment']; t = tables.get(a.get('table_hash'))
        require(s['status'] == 'COMPLETE' and t is not None, 'contrast_incomplete_use')
        use = CompleteAssessmentUse(campaign,project,r['id'],s['name'],r['context_id'],
                                    t['candidate_table_hash'],tuple(sorted(t['focus'])),s['assessment_source'])
        require(s['complete_assessment_use'] == use.record, 'contrast_use_binding')
        # Cached complete use may be absent as a new entry in assessments.
        if a.get('table_hash') not in valid:
            from .vgr_assessment import complete
            require(complete(t,info,r['context']), 'contrast_invalid_cached_use')
        current.append(dict(round_id=r['id'],stage=s['name'],assessment=a,table=t,adopted=True))
    incumbent = None if not r.get('incumbent_table') else (tables[r['incumbent_table']], tables[r['incumbent_table']]['selected'])
    return incumbent, current, history, cutoff
