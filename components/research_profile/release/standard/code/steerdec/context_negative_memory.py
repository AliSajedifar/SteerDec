"""Bounded own-path negative proposal eligibility, separate from scientific identity."""
from copy import deepcopy
from .search_profile import horizon,from_record
from dataclasses import dataclass
from .v3_turbomq import fingerprint
from .weighted_representation import require
from .negative_focus import CapabilityError, support
from .vgr_assessment import available
from .focus_output_contract import empty_focus

POLICY = 'steerdec-context-negative-proposal-memory-v1'
MAX_SETS = 10
CLARIFICATION = ('Complete negative assessments from the same current evaluation context remain '
    'excluded across rounds. Choose a different allowed six-component focus or '
    'abstain. The exclusions apply to whole sets, not individual components. Existing '
    'verified candidates remain protected; no uncommitted operation has changed the '
    'parent or consumed movements. You choose the focus; the controller chooses the '
    'operation.')


def rectangles(universe, blocks):
    """Subtract forbidden cubes with disjoint first-outside-position cases."""
    rects = [(frozenset(universe),) * 6]
    for block in blocks:
        forbidden = frozenset(block); out = []
        for rect in rects:
            inside = tuple(slot & forbidden for slot in rect)
            if any(not slot for slot in inside):
                out.append(rect); continue
            for position in range(6):
                outside = rect[position] - forbidden
                if outside: out.append(inside[:position] + (outside,) + rect[position+1:])
        rects = list(dict.fromkeys(out))
    return rects


def extended_schema(universe, blocks):
    """Only three through ten exclusions; the original builder handles <=2."""
    if not 3 <= len(blocks) <= MAX_SETS:
        raise CapabilityError('context_memory_exclusion_horizon_exceeded')
    definitions, names, branches = {}, {}, []
    for rect in rectangles(universe, blocks):
        items = []
        for slot in rect:
            key = tuple(sorted(slot))
            if key not in names:
                name = 'c'+str(len(names)); names[key] = name
                definitions[name] = dict(type='string', enum=list(key))
            items.append({'$ref':'#/definitions/'+names[key]})
        branches.append(dict(type='array', items=items, minItems=6, maxItems=6, additionalItems=False))
    options = [dict(type='object', additionalProperties=False,
        properties=dict(abstain={'const':True}, focus=empty_focus()), required=['abstain','focus'])]
    if branches:
        options.append(dict(type='object', additionalProperties=False,
            properties=dict(abstain={'const':False}, focus=dict(anyOf=branches)), required=['abstain','focus']))
    return {'$schema':'http://json-schema.org/draft-07/schema#', 'definitions':definitions, 'anyOf':options}


@dataclass(frozen=True)
class HistoricalNegativeReference:
    value: dict

    @property
    def record(self): return deepcopy(self.value)


def historical_negatives(project, tables, info, context):
    """Use complete validated tables, never a public negative flag alone."""
    cid = fingerprint(context); eligible = []; boundaries = []
    # Check stored provenance even for stale records, before availability lookup.
    for index, a in enumerate(project['assessments']):
        if 'context' in a:
            require(fingerprint(a['context']) == a['context_id'], 'VGR_INTEGRITY_memory_context_binding')
        h = a.get('table_hash')
        if not h or h not in tables:
            boundaries.append(dict(assessment=index, table_hash=h or a.get('original_table_hash'), reason='FULL_TABLE_UNAVAILABLE'))
            continue
        t = tables[h]
        require(t['candidate_table_hash'] == h == fingerprint({k:v for k,v in t.items() if k!='candidate_table_hash'}) and
                sorted(t['focus']) == a['focus'], 'VGR_INTEGRITY_memory_table_binding')
        if 'context' in a:
            ctx = a['context']
            require(t['parent_state_id'] == ctx['parent_state_id'] and t['weighted_context_id'] == ctx['weighted_context_id'] and
                    t['seen_state_ids'] == ctx['seen_state_ids'] and (from_record(ctx['search_profile']).rounds if 'search_profile' in ctx else 15)-t['edits_used'] == ctx['remaining_movements'],
                    'VGR_INTEGRITY_memory_source_context')
        if a['context_id'] != cid:
            boundaries.append(dict(assessment=index, table_hash=h, reason='STALE_CONTEXT')); continue
        eligible.append(a)
    valid = available(dict(assessments=eligible), tables, info, context)
    healthy_ids = {id(a) for a,t in valid}
    for a in eligible:
        if id(a) not in healthy_ids:
            boundaries.append(dict(table_hash=a['table_hash'], reason='INCOMPLETE_OR_UNHEALTHY'))
    grouped = {}
    for a,t in valid:
        if t['selected'] is not None:
            boundaries.append(dict(table_hash=a['table_hash'], reason='COMPLETE_POSITIVE_NOT_HISTORICALLY_EXCLUDED')); continue
        focus = tuple(sorted(t['focus']))
        group = grouped.setdefault(focus, dict(type='HistoricalNegativeReference', policy=POLICY,
            evaluation_context_id=cid, focus=list(focus), exclusion_reason='COMPLETE_SAME_CONTEXT_CONTROLLER_NEGATIVE', sources=[]))
        source = dict(full_table_hash=t['candidate_table_hash'], original_table_hash=a.get('original_table_hash',a['table_hash']),
            source_round=a.get('source_round'), source_stage=a.get('source_stage'), source=a['source'],
            assessment_sha256=fingerprint(a))
        if source not in group['sources']: group['sources'].append(source)
    records = []
    for value in grouped.values():
        value['reference_id'] = fingerprint(value); records.append(HistoricalNegativeReference(value))
    if len(records)>horizon(): raise CapabilityError('context_memory_exclusion_horizon_exceeded')
    return records, boundaries


def combined_references(historical, current):
    """Deduplicate restrictions, while retaining H and R attribution in their audits."""
    combined = {}; provenance = {}
    for kind, values in (('H',historical),('R',current)):
        for ref in values:
            key = tuple(sorted(ref.record['focus']))
            combined.setdefault(key,ref); provenance.setdefault(key,[]).append(kind)
    if len(combined)>horizon(): raise CapabilityError('context_memory_exclusion_horizon_exceeded')
    return list(combined.values()), [dict(focus=list(k), origins=sorted(set(v))) for k,v in provenance.items()]


def display_history(prior, current, historical):
    """Resolve H labels in visible history/current pools; never masquerade as R uses."""
    if not historical: return deepcopy(prior), None
    result = deepcopy(prior); references = []
    for index, ref in enumerate(historical,1):
        record = ref.record
        require(record['reference_id'] == fingerprint({k:v for k,v in record.items() if k!='reference_id'}), 'VGR_INTEGRITY_memory_reference')
        hashes = {s['full_table_hash'] for s in record['sources']}
        own = [i for i,row in enumerate(prior['assessments']) if row['context_id']==record['evaluation_context_id'] and
            row['table_hash'] in hashes and row['focus']==record['focus'] and row['complete'] is True and row['positive_admissible']==0]
        pools = [i for i,row in enumerate(current['mandatory']['assessed_pools']) if row['table_hash'] in hashes and
            row['focus']==record['focus'] and row['complete'] is True and row['positive_admissible']==0] if current else []
        require(own or pools, 'VGR_INTEGRITY_memory_visible_reference_missing')
        references.append(dict(assessment_ref='H'+str(index), row_index_base=0,
            own_assessment_rows=own, current_round_pool_rows=pools))
    require('excluded_same_context_negatives' not in result, 'VGR_INTEGRITY_memory_display_collision')
    result['excluded_same_context_negatives'] = references
    audit = dict(policy=POLICY, original_prior_sha256=fingerprint(prior), displayed_prior_sha256=fingerprint(result),
        displayed_references=references, historical_negative_references=[r.record for r in historical])
    require(restore_history(result,audit)==prior, 'VGR_INTEGRITY_memory_projection_inverse')
    return result, audit


def restore_history(display, audit):
    require(audit['policy']==POLICY and fingerprint(display)==audit['displayed_prior_sha256'], 'VGR_INTEGRITY_memory_display_binding')
    result=deepcopy(display)
    require(result.pop('excluded_same_context_negatives')==audit['displayed_references'], 'VGR_INTEGRITY_memory_display_mapping')
    require(fingerprint(result)==audit['original_prior_sha256'], 'VGR_INTEGRITY_memory_prior_binding')
    return result
