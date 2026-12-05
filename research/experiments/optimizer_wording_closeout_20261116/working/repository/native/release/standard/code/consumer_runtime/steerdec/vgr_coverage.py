"""Occurrence-bound coverage chronology. No scorer or candidate search."""
from copy import deepcopy
from .v3_turbomq import fingerprint
from .weighted_representation import require
from .vgr_assessment import coverage, complete, STAGES

REVISION = 'pre-registration-coverage-occurrence-v2'
BOUNDARY = 'BEFORE_THIS_OCCURRENCE_WAS_REGISTERED'


def record_increment(project, round_record, stage, table, counts):
    """Call before registering this assessment; repeats retain their own boundary."""
    prefix = project['assessments']
    body = dict(revision=REVISION, boundary=BOUNDARY, round_id=round_record['id'],
                stage=stage['name'], context_id=round_record['context_id'],
                table_hash=table['candidate_table_hash'], prefix_length=len(prefix),
                prefix_sha256=fingerprint(prefix), counts_sha256=fingerprint(counts))
    return dict(body, occurrence_id=fingerprint(body))


def latest_increment(project, round_record, tables, info):
    """Read the preceding COMPLETE occurrence, never subtract a hash from history."""
    stages = round_record['stages']
    require(bool(stages), 'coverage_missing_request_stage')
    current = stages[-1]
    names = [s['name'] for s in stages]
    require(all(n in STAGES for n in names) and len(set(names)) == len(names)
            and names == sorted(names, key=STAGES.index), 'coverage_stage_chronology')
    require(not current.get('assessment'), 'coverage_current_or_future_assessment')
    if current['name'] == 'draft':
        return dict(status='ABSENT', reason='Draft has no preceding current-round assessment.', counts=None)
    preceding = [s for s in stages[:-1] if s.get('assessment')]
    if not preceding:
        return dict(status='ABSENT', reason='No preceding complete current-round assessment.', counts=None)
    stage = preceding[-1]
    a = stage['assessment']; h = a['table_hash']; table = tables.get(h)
    require(stage['status'] == 'COMPLETE' and a['context_id'] == round_record['context_id']
            and a.get('source_round') == round_record['id'] and a.get('source_stage') == stage['name']
            and stage.get('table_hash', h) == h, 'coverage_stage_binding')
    binding = stage.get('coverage_occurrence'); counts = stage.get('operation_coverage')
    if binding is None or counts is None or table is None:
        return dict(status='UNAVAILABLE', round_id=round_record['id'], stage=stage['name'],
                    table_hash=h, context_id=round_record['context_id'], counts=None,
                    reason='Trustworthy occurrence boundary or full latest table unavailable; no invented zero.')
    require(complete(table,info,round_record['context']), 'coverage_latest_table_incomplete')
    require(binding.get('occurrence_id') == fingerprint({k:v for k,v in binding.items() if k != 'occurrence_id'}),
            'coverage_occurrence_identity')
    require(binding['revision'] == REVISION and binding['boundary'] == BOUNDARY
            and binding['round_id'] == round_record['id'] and binding['stage'] == stage['name']
            and binding['context_id'] == round_record['context_id'] and binding['table_hash'] == h
            and binding['counts_sha256'] == fingerprint(counts), 'coverage_occurrence_binding')
    length = binding['prefix_length']
    require(type(length) is int and 0 <= length <= len(project['assessments']), 'coverage_prefix_length')
    prefix = project['assessments'][:length]
    require(fingerprint(prefix) == binding['prefix_sha256'], 'coverage_prefix_identity')
    ids = set(table['domain_operation_ids'])
    new = set(counts['new_operation_ids'])
    require(table['candidate_table_hash'] == h and sorted(table['focus']) == a['focus']
            and counts['domain'] == len(ids) and new <= ids and counts['unique'] == len(new)
            and counts['overlap'] == len(ids) - len(new), 'coverage_recorded_counts')
    # Recheck the saved boundary when its original complete memberships remain present.
    # Missing membership is not repaired by replacing the recorded count with zero.
    missing = any(x['context_id'] == round_record['context_id'] and x.get('table_hash') not in tables for x in prefix)
    if not missing:
        expected = coverage(dict(assessments=prefix), tables, info, round_record['context'], table)
        require(expected == counts, 'coverage_preinsertion_mismatch')
    if a['source'] == 'same_context_reuse':
        require(h in counts['available_table_hashes'] and counts['unique'] == 0, 'coverage_reuse_increment')
    compact = {k:deepcopy(v) for k,v in counts.items() if k not in ('new_operation_ids', 'available_table_hashes', 'unique')}
    compact['new'] = counts['unique']
    return dict(status='RECORDED_OCCURRENCE', boundary=BOUNDARY, round_id=round_record['id'],
                stage=stage['name'], table_hash=h, context_id=round_record['context_id'],
                computation=a['source'], counts=compact,
                validation='BOUNDARY_RECHECKED' if not missing else 'BOUND_RECORD; ORIGINAL_MEMBERSHIP_UNAVAILABLE',
                source=dict(occurrence_id=binding['occurrence_id'], counts_sha256=binding['counts_sha256'],
                            prefix_sha256=binding['prefix_sha256'], prefix_length=length,
                            stage_pointer='rounds/'+str(round_record['number'])+'/stages/'+stage['name']+'/operation_coverage'))


def participation(public, valid_tables):
    """Distinct complete tables and operation IDs; shared rows do not inflate counts."""
    # Recorded family spelling is authoritative; do not infer it from a display name.
    from .vgr_feedback import FAMILIES
    families = tuple(FAMILIES)
    ids = public['canonical_ids']
    components = {ids[c]:dict(index=c, focus_tables=set(), operations={f:set() for f in families})
                  for c, _, _ in public['components']}
    operations = {}
    for table in {t['candidate_table_hash']:t for t in valid_tables}.values():
        h = table['candidate_table_hash']
        for c in table['focus']:
            require(c in components, 'coverage_component_universe')
            components[c]['focus_tables'].add(h)
        for row in table['candidates']:
            oid = row['operation_id']; value = (row['kind'], tuple(sorted(row['component_ids'])))
            require(value[0] in families and (oid not in operations or operations[oid] == value),
                    'coverage_operation_participation_conflict')
            operations[oid] = value
    for oid, (family, members) in operations.items():
        for c in members:
            require(c in components, 'coverage_operation_component')
            components[c]['operations'][family].add(oid)
    return dict(columns=['component_id_index', 'distinct_complete_focus_tables'] + list(families),
                rows=[[v['index'], len(v['focus_tables'])] + [len(v['operations'][f]) for f in families]
                      for _,v in sorted(components.items())],
                meaning='Observed participation only. Missing history prevents a claim of never explored; counts are not gain predictions.')
