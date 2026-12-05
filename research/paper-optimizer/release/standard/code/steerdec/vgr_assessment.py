"""Read-only complete assessment views over the existing own-path table store."""
from dataclasses import dataclass
from .negative_focus import evaluation_context, validate_complete_table, support
from .v3_turbomq import fingerprint
from .weighted_representation import require

STAGES = ('draft', 'refinement_1', 'refinement_2')


def complete(table, info, context):
    actual = evaluation_context(info['contract'], info['state'], info['edits'],
                                [s.state_id for s in info['states']])
    require(actual == context, 'VGR_INTEGRITY_context_changed')
    from .exact_owned_cache import validated_success
    return validated_success(table, actual, lambda: validate_complete_table(
        table, info['contract'], info['state'], info['edits'], context['seen_state_ids']),
        validator=validate_complete_table)


def available(project, tables, info, context, focus=None):
    """Both reuse and coverage read the same full validated scientific context."""
    result = []
    # Call-local reuse over controller-owned records. This synchronous read-only
    # path has no caller callbacks; complete() authenticates but never mutates
    # context. Keep the first hash lazy, after the original record-key access.
    context_id = None
    unset = object()
    actual = unset
    for a in project['assessments']:
        recorded_context_id = a['context_id']
        if context_id is None: context_id = fingerprint(context)
        if recorded_context_id != context_id: continue
        h = a.get('table_hash')
        if not h or h not in tables: continue
        t = tables[h]
        require(t['candidate_table_hash'] == h == fingerprint({k:v for k,v in t.items() if k != 'candidate_table_hash'}),
                'VGR_corrupt_assessment_table')
        if a['context_id'] != context_id: continue
        if focus is not None and a['focus'] != sorted(focus): continue
        require(sorted(t['focus']) == a['focus'], 'VGR_assessment_focus_binding')
        # This synchronous owned pass reads frozen contract/state and history.
        # Reconstruct only after the original row/table/focus checks succeed.
        # Every table still authenticates current source bytes at memo lookup.
        if actual is unset:
            actual = evaluation_context(info['contract'], info['state'], info['edits'],
                                        [s.state_id for s in info['states']])
            require(actual == context, 'VGR_INTEGRITY_context_changed')
        from .exact_owned_cache import validated_success
        if validated_success(t, actual, lambda: validate_complete_table(
                t, info['contract'], info['state'], info['edits'], context['seen_state_ids']),
                validator=validate_complete_table): result.append((a, t))
    return result


@dataclass(frozen=True)
class CompleteAssessmentUse:
    """A current decision use; original scientific evidence is never rewritten."""
    campaign: str
    project: str
    round_id: str
    stage: str
    context_id: str
    table_hash: str
    focus: tuple
    source: dict

    @property
    def record(self):
        value = dict(type='CompleteAssessmentUse', campaign=self.campaign, project=self.project,
            round_id=self.round_id, stage=self.stage, evaluation_context_id=self.context_id,
            full_table_hash=self.table_hash, focus=list(self.focus), source=self.source)
        return dict(value, use_id=fingerprint(value))


def exclusion_uses(campaign, name, r, next_stage, info, tables):
    uses = []
    for s in r['stages']:
        if not s.get('assessment'): continue
        require(s['status'] == 'COMPLETE' and STAGES.index(s['name']) < STAGES.index(next_stage),
                'VGR_future_or_incomplete_use')
        a = s['assessment']; t = tables[a['table_hash']]
        require(a['context_id'] == r['context_id'] and complete(t, info, r['context']), 'VGR_invalid_complete_use')
        use = CompleteAssessmentUse(campaign, name, r['id'], s['name'], r['context_id'],
                                    t['candidate_table_hash'], tuple(sorted(t['focus'])), s['assessment_source'])
        require(s['complete_assessment_use'] == use.record, 'VGR_use_binding')
        if use.focus not in [u.focus for u in uses]: uses.append(use)
    require(len(uses) <= 2, 'VGR_two_set_limit')
    return uses


def coverage(project, tables, info, context, table):
    known = available(project, tables, info, context)
    previous = {i for _, t in known for i in t['domain_operation_ids']}
    ids = set(table['domain_operation_ids']); new = ids - previous
    valid = {t['candidate_table_hash'] for _,t in known}
    # Separate local lifetime from available(): no reuse across public calls.
    partial = False
    context_id = None
    for a in project['assessments']:
        recorded_context_id = a['context_id']
        if context_id is None: context_id = fingerprint(context)
        if recorded_context_id == context_id and a.get('table_hash') not in valid:
            partial = True
            break
    rows = table['candidates']
    return dict(domain=len(ids), overlap=len(ids & previous), unique=len(new),
        new_operation_ids=sorted(new), available_table_hashes=sorted({t['candidate_table_hash'] for _,t in known}),
        coverage_status='PARTIAL_KNOWN_TABLES' if partial else 'COMPLETE_AVAILABLE_HISTORY',
        true_unseen_count=None if partial else len(new), new_count_is_upper_bound=partial,
        hard_valid_rows=sum(x['hard_valid'] is True for x in rows),
        new_hard_valid_rows=sum(x['operation_id'] in new and x['hard_valid'] is True for x in rows),
        admissible_positive_rows=sum(x['admissible'] is True for x in rows),
        new_admissible_positive_rows=sum(x['operation_id'] in new and x['admissible'] is True for x in rows))
