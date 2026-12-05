"""Read only actual Graph-Reference own-path records; never reconstruct a scan."""
from fractions import Fraction
from .weighted_episode_protocol import load_input
from .weighted_representation import require, verify_weighted_endpoint, measure_weighted
from .pilot_journal import state_from_dict
from .pilot_proposals import state_dict
from .pilot_v2_protocol import materialize, operation_from_dict, operation_record
from .negative_focus import evaluation_context, validate_table, validate_complete_table, GATES
from .v3_turbomq import fingerprint


def _restore_graph(snapshot, tables):
    from va.receiver import migrate_cold_snapshot
    snapshot = migrate_cold_snapshot(snapshot)
    c, p0 = load_input(snapshot['input'])
    spec = snapshot['start']
    binding = dict(P0_state_id=p0.state_id, contract_hash=c.contract_hash,
                   input_hash=fingerprint(snapshot['input']), preparation_id=p0.preparation_id,
                   weighted_context_id=c.graph.context_id)
    require(binding == spec['original_arm_binding'], 'VGR_import_source_binding')
    states, attempts, assessments = [p0], [], []
    edits = 0
    for number, row in enumerate(snapshot['own_records'], 1):
        parent = states[-1]
        require(row['round'] == number and row['parent_state_id'] == parent.state_id,
                'VGR_chronological_own_prefix')
        ctx = evaluation_context(c, parent, edits, [s.state_id for s in states])
        focus = sorted(row['final_LLM_focus'])
        ev = row['evaluation']
        repeated = row['outcome'] == 'repeated_focus_same_parent'
        if repeated:
            earlier = [a for a in assessments if a['context_id'] == fingerprint(ctx) and a['focus'] == focus]
            require(bool(earlier), 'VGR_repeat_source_missing')
            ev = earlier[-1]['summary']
        require(ev['complete'] is True and ev['assessed'] == ev['generated'] == ev['domain_size'],
                'VGR_inherited_summary_completeness')
        table = tables.get(ev['full_table_hash'])
        if table is not None:
            validate_table(table, c, parent, edits, ctx['seen_state_ids'])
            require(table['complete'] is True and table['selected'] == ev['selected']
                    and sorted(table['focus']) == focus, 'VGR_own_table_identity')
        assessment = dict(context_id=fingerprint(ctx), context=ctx, focus=focus,
                          table_hash=ev['full_table_hash'] if table is not None else None,
                          original_table_hash=ev['full_table_hash'], summary=ev,
                          source='historical_full_table' if table else 'historical_recorded_summary',
                          source_round=number, limitation=None if table else
                          'Full table unavailable; recorded outcome is history, not a reusable certificate.')
        assessments.append(assessment)
        retained = state_from_dict(snapshot['assignments'][row['retained_state_id']], c.graph.config, p0.preparation_id)
        q0, q1 = verify_weighted_endpoint(c.graph, parent), verify_weighted_endpoint(c.graph, retained)
        require(q1 == Fraction(row['exact_Q_w']) and q1-q0 == Fraction(row['exact_delta_Q_w']),
                'VGR_inherited_exact_Q')
        selected = ev['selected']
        if selected:
            op = operation_from_dict(selected['operation'], c.graph.config, parent, 'G1')
            child = materialize(op, parent, c.graph.config).candidate
            record = operation_record(op, parent, c.graph.config)
            require(all(selected[k] == v for k, v in record.items()) and child == retained
                    and all(selected[g] is True for g in GATES) and selected['admissible'] is True
                    and c.hard_valid(child) and c.guard(child) and child.state_id not in ctx['seen_state_ids']
                    and q1 > q0 and selected['q'] == q1 and selected['gain'] == q1-q0
                    and selected['q_operands'] == measure_weighted(c.graph, child), 'VGR_inherited_selected_endpoint')
            edits += selected['moved_components']
            receipt = row['commit_receipt']['verification']
            require(receipt['revision'] == len(states) and receipt['edit_count'] == edits
                    and receipt['operation_id'] == selected['operation_id']
                    and receipt['candidate_table_hash'] == ev['full_table_hash']
                    and receipt['contract_hash'] == c.contract_hash
                    and receipt['parent_state_id'] == parent.state_id and receipt['child_state_id'] == child.state_id,
                    'VGR_inherited_commit_receipt')
            states.append(child)
        else:
            require(retained == parent and ev['admissible'] == 0 and row['outcome'] in
                    ('no_positive_in_focus', 'repeated_focus_same_parent'), 'VGR_recorded_negative')
        require(edits == row['cumulative_movements'] <= c.edit_budget, 'VGR_inherited_movements')
        attempt = dict(reservation=dict(project_attempt=number, slot=number, parent_state_id=parent.state_id),
                       outcome=row['outcome'], focus=focus, endpoint=row['commit_receipt'])
        if table is not None: attempt['table'] = table
        if repeated: attempt['cache_of_slot'] = earlier[-1]['source_round']
        attempts.append(attempt)
    require(len(attempts) == spec['inherited_recorded_attempts'] and
            {s.state_id for s in states} == set(spec['inherited_confirmed_state_ids']) and
            states[-1].state_id == spec['parent_state_id'] and edits == spec['inherited_movements'] and
            c.edit_budget-edits == spec['remaining_movement_allowance'] and
            verify_weighted_endpoint(c.graph, states[-1]) == Fraction(spec['parent_Q']), 'VGR_final_imported_endpoint')
    return dict(contract=c, p0=p0, state=states[-1], states=states, edits=edits,
                attempts=attempts, assessments=assessments)


def restore(snapshot, tables):
    if snapshot['start'].get('fresh_campaign')=='veriarch-six-uniform-fqn-p0-seed1730-r2-final-v1':
        from .final_reference import CAMPAIGN
        from .frozen_six import fresh_contract
        return fresh_contract(_restore_graph(snapshot,tables),campaign=CAMPAIGN)
    if snapshot['start'].get('fresh_campaign')=='steerdec-six-uniform-fqn-p0-seed1730-r2':
        from .uniform_six import CAMPAIGN
        from .frozen_six import fresh_contract
        return fresh_contract(_restore_graph(snapshot,tables),campaign=CAMPAIGN)
    if snapshot['start'].get('fresh_campaign')=='steerdec-frozen-six-project-from-p0-seed1730-r1':
        from .frozen_six import fresh_contract
        return fresh_contract(_restore_graph(snapshot,tables))
    if 'followthrough_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'followthrough_history'}
        history = snapshot['followthrough_history']
        prior['start'] = history['prior_start']
        info = restore(prior,tables)
        require(history['campaign']=='steerdec-evidence-first-acmeair-followthrough-seed1730', 'VGR_prior_acmeair_followthrough_campaign')
        return _restore_segment(snapshot,tables,info,history)

    if 'wirefix_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'wirefix_history'}
        history = snapshot['wirefix_history']
        prior['start'] = history['prior_start']
        info = restore(prior,tables)
        require(history['campaign']=='steerdec-vgr-evidence-first-wirefix-two-parent-seed1730', 'VGR_prior_wirefix_campaign')
        return _restore_segment(snapshot,tables,info,history)

    if 'evidence_first_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'evidence_first_history'}
        history = snapshot['evidence_first_history']
        prior['start'] = history['prior_start']
        info = restore(prior,tables)
        require(history['campaign']=='steerdec-vgr-evidence-first-two-parent-seed1730', 'VGR_prior_evidence_first_campaign')
        # The actual predecessor ended after one malformed draft per project.
        # These starts are charged events, never scans or negative certificates.
        require(history['charged_start_reservations']==1 and len(history['rounds'])==1 and
                all(not r.get('commit_record') and len(r['stages'])==1 and
                    r['stages'][0]['status']=='MALFORMED' and not r['stages'][0].get('assessment')
                    for r in history['rounds']), 'VGR_predecessor_malformed_only')
        return _restore_segment(snapshot,tables,info,history)

    if 'history_row_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'history_row_history'}
        history = snapshot['history_row_history']
        prior['start'] = history['prior_start']
        info = restore(prior, tables)
        require(history['campaign']=='steerdec-history-row-view-v1-daytrader-post-context-memory-seed1730', 'VGR_prior_history_row_campaign')
        return _restore_segment(snapshot, tables, info, history)
    if 'context_memory_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'context_memory_history'}
        history = snapshot['context_memory_history']
        prior['start'] = history['prior_start']
        info = restore(prior, tables)
        require(history['campaign']=='steerdec-context-negative-memory-v1-daytrader-post-decision-view-seed1730', 'VGR_prior_context_memory_campaign')
        return _restore_segment(snapshot, tables, info, history)
    if 'decision_view_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'decision_view_history'}
        history = snapshot['decision_view_history']
        prior['start'] = history['prior_start']
        info = restore(prior, tables)
        require(history['campaign']=='steerdec-vgr-decision-view-v1-daytrader-post-vgr12-seed1730', 'VGR_prior_decision_view_campaign')
        return _restore_segment(snapshot, tables, info, history)
    if 'vgr12_history' in snapshot:
        prior = {k:v for k,v in snapshot.items() if k != 'vgr12_history'}
        history = snapshot['vgr12_history']
        prior['start'] = history['prior_start']
        info = restore(prior, tables)
        require(history['campaign']=='steerdec-vgr-v1-2-post-vgr11-continuations-seed1730', 'VGR_prior_v12_campaign')
        return _restore_segment(snapshot, tables, info, history)
    if 'vgr_history' not in snapshot: return _restore_graph(snapshot, tables)
    from copy import deepcopy
    old = {**snapshot, 'start':snapshot['graph_start']}
    info = _restore_graph(old, tables)
    c = info['contract']; history = snapshot['vgr_history']
    require(history['campaign']=='steerdec-vgr-v1-1-six-endpoint-continuations-seed1730', 'VGR_prior_campaign')
    return _restore_segment(snapshot, tables, info, history)


def _restore_segment(snapshot, tables, info, history):
    from copy import deepcopy
    c = info['contract']
    for number, r in enumerate(history['rounds'], 1):
        parent = info['states'][-1]
        ctx = evaluation_context(c, parent, info['edits'], [s.state_id for s in info['states']])
        require(r['number']==number and r['context']==ctx and fingerprint(ctx)==r['context_id'], 'VGR_import_round_context')
        for s in r['stages']:
            if not s.get('assessment'): continue
            a = deepcopy(s['assessment']); h = a['table_hash']; t = tables.get(h)
            require(s['status']=='COMPLETE' and a['context_id']==fingerprint(ctx) and
                    a['summary']['complete'] is True and a['summary']['domain_exhausted'] is True and
                    a['summary']['errors']==0, 'VGR_import_complete_stage')
            if t is not None:
                require(validate_complete_table(t,c,parent,info['edits'],ctx['seen_state_ids']) and
                        sorted(t['focus'])==a['focus'], 'VGR_import_full_stage_table')
            a.update(context=ctx, original_table_hash=h, table_hash=h if t else None,
                     source='historical_full_table' if t else 'historical_recorded_summary',
                     source_round=r['id'], source_stage=s['name'],
                     limitation=None if t else 'Full own table unavailable; membership and true novelty are unknown.')
            info['assessments'].append(a)
            info['attempts'].append(dict(reservation=dict(project_attempt=r['id']+':'+s['name'],
                slot=r['id']+':'+s['name'],parent_state_id=parent.state_id),outcome='assessed_uncommitted',
                focus=a['focus'],endpoint=None, **({'table':t} if t else {})))
        commit = r.get('commit_record')
        if commit:
            v = commit['receipt']['verification']
            require(commit['context_id']==fingerprint(ctx) and commit['table_hash']==v['candidate_table_hash'] and
                    any(s.get('table_hash')==commit['table_hash'] for s in r['stages']), 'VGR_import_commit_source')
            op = operation_from_dict(v['operation'],c.graph.config,parent,'G1')
            child = materialize(op,parent,c.graph.config).candidate
            record = operation_record(op,parent,c.graph.config)
            q0, q1 = verify_weighted_endpoint(c.graph,parent), verify_weighted_endpoint(c.graph,child)
            require(state_dict(child)==commit['child'] and c.hard_valid(child) and c.guard(child) and
                    child.state_id not in ctx['seen_state_ids'] and q1>q0 and
                    v['contract_hash']==c.contract_hash and v['parent_state_id']==parent.state_id and
                    v['child_state_id']==child.state_id and v['operation_id']==record['operation_id'] and
                    v['Q_w']==q1 and v['gain_Q_w']==q1-q0 and
                    v['edit_count']==info['edits']+record['moved_components']<=info['contract'].edit_budget, 'VGR_import_exact_commit')
            info['edits']=v['edit_count']; info['states'].append(child)
            info['attempts'].append(dict(reservation=dict(project_attempt=r['id']+':commit',slot=r['id']+':commit',
                parent_state_id=parent.state_id),outcome='committed',endpoint=commit['receipt'],
                focus=next(s['assessment']['focus'] for s in r['stages'] if s.get('table_hash')==commit['table_hash'])))
        require(str(verify_weighted_endpoint(c.graph,info['states'][-1]))==r['retained_Q'], 'VGR_import_round_Q')
    info['inherited_start_reservations']=info.get('inherited_start_reservations', snapshot['graph_start']['inherited_recorded_attempts'])+history['charged_start_reservations']
    info['state']=info['states'][-1]
    spec=snapshot['start']
    require(info['state'].state_id==spec['state_id'] and info['edits']==spec['inherited_total_movements'] and
            info['contract'].edit_budget-info['edits']==spec['remaining_movements'] and
            verify_weighted_endpoint(c.graph,info['state'])==Fraction(spec['Q']) and
            [s.state_id for s in info['states']]==history['state_ids'], 'VGR_import_final_endpoint')
    return info


def project_state(snapshot, tables):
    info = restore(snapshot, tables)
    return dict(status='MOVEMENT_BUDGET_EXHAUSTED' if info['edits']>=info['contract'].edit_budget else 'READY', states=[state_dict(s) for s in info['states']], edits=info['edits'],
                rounds=[], assessments=info['assessments'], inherited_movements=info['edits'],
                inherited_attempts=info.get('inherited_start_reservations',len(info['attempts'])),
                inherited_history_events=len(info['attempts']), inherited_revisions=len(info['states'])-1,
                imported_Q=str(verify_weighted_endpoint(info['contract'].graph,info['state'])), initial_Q=str(verify_weighted_endpoint(info['contract'].graph, info['p0'])),
                new_starts=0, fresh_scans=0, commits=0)
