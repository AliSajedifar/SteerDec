"""Bounded Graph-Reference draft/verify/refine coordinator using existing journals.

Tables are immutable artifacts. Checkpoints contain references, not copies of
candidate pools. An acknowledged reservation is never issued again on recovery.
"""
from copy import deepcopy
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from .search_profile import movements
from time import perf_counter
from .v3_journal import JournalWriter, writer_lock, _decode, _envelope, ZERO_HASH
from .weighted_episode import durable_file, classify
from .weighted_episode_protocol import endpoint, domain
from .weighted_assessment_p3 import evaluate
from .weighted_representation import require, verify_weighted_endpoint
from .weighted_pair_export import sha
from .exact_owned_cache import exact_raw_json as raw_json
from .pilot_journal import state_from_dict
from .pilot_proposals import state_dict
from .v3_shadow import FocusProposal
from .v3_engine import select_best
from .v3_turbomq import fingerprint, canonical_json
from .negative_focus import evaluation_context, reject_forbidden, CapabilityError
from .vgr_assessment import complete, available, coverage, exclusion_uses, CompleteAssessmentUse
from .graph_reference import render
from .weighted_episode_public import public_current, parse_context
from .medium_capacity import MODEL_DIGEST, POLICY, CapacityError
from .vgr_import import restore, project_state
from .vgr_feedback import fit, evidence, summary, effects
from .context_negative_memory import historical_negatives, combined_references, POLICY as MEMORY_POLICY
from .vgr_evidence_policy import schedule
from .vgr_evidence_first import fit as fit_evidence
from .focus_output_contract import diagnose as diagnose_output
from .vgr_coverage import record_increment
from .vgr_observation import span, elapsed

CAMPAIGN = 'steerdec-history-row-view-v1-daytrader-post-context-memory-seed1730'
VERSION = 'context-memory-history-row-view-v1+B4-PIPELINE-FIX-1'
STAGES = ('draft', 'refinement_1', 'refinement_2')


def read_journal(path):
    events=[]; previous=ZERO_HASH;boundary=0;tail=b'';state=None
    # Stream prior checkpoint bodies instead of retaining hundreds of detached
    # full snapshots in memory. JournalWriter needs only chain/sequence metadata.
    with Path(path).open('rb') as stream:
        for line in stream:
            if not line.endswith(b'\n'): tail=line;break
            event=_decode(line)
            expected=_envelope(event['event'],event['payload'],len(events),previous)
            require(line==(canonical_json(expected)+'\n').encode(), 'VGR_journal_chain')
            require(event['event']=='checkpoint', 'VGR_checkpoint_event')
            state=event['payload'];boundary+=len(line)
            events.append({**{k:event[k] for k in ('event','seq','event_hash','previous_hash')},'checkpoint_sha256':fingerprint(state)})
            previous=event['event_hash']
    require(bool(events), 'VGR_missing_durable_genesis')
    if state.pop('project_reference_encoding',False):
        state['projects']={name:get(Path(path).parent,ref) for name,ref in state['projects'].items()}
    return dict(events=events, valid_bytes=boundary, torn_tail=tail), state


def put(root, name, value):
    return _put_encoded(root, name, raw_json(value))


def _put_encoded(root, name, raw):
    """Private canonical bytes; retain exact reads and exclusive durable writes."""
    path=Path(root)/name
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists(): require(path.read_bytes()==raw,'VGR_immutable_artifact_changed:'+name)
    else: durable_file(path,raw)
    return dict(member=name,sha256=sha(raw))


def put_preparation(root,name,value,r,stage,request=None):
    import sys
    from .pre_reservation import persist
    return persist(sys.modules[__name__],root,name,value,context=r['context'],
                   round_id=r['id'],stage=stage,request=request)


def get(root, reference):
    path=(Path(root)/reference['member']).resolve()
    require(path.is_relative_to(Path(root).resolve()),'VGR_artifact_path')
    raw=path.read_bytes(); require(sha(raw)==reference['sha256'],'VGR_artifact_corrupt')
    return _decode(raw)


def load_tables(root, state, inherited):
    tables=dict(inherited)
    for h, ref in state['tables'].items():
        table=get(root,ref)
        require(table['candidate_table_hash']==h,'VGR_table_reference')
        tables[h]=table
    return tables


def fresh_state(bundle):
    projects={}
    for name in bundle['settings']['project_order']:
        if name not in bundle['snapshots']:
            row = next(r for r in bundle['roster']['projects'] if r['project']==name)
            projects[name] = dict(status='MOVEMENT_BUDGET_EXHAUSTED' if row['inherited_movements']==movements() else 'REPORT_ONLY_NOT_SCHEDULED',
                retained_state_id=row['state_id'], retained_Q=row['Q'], inherited_movements=row['inherited_movements'],
                remaining_movements=row['remaining_movements'], prior_status=row['previous_status'],
                rounds=[], new_starts=0, fresh_scans=0, commits=0)
            continue
        try: projects[name]=project_state(bundle['snapshots'][name],bundle['tables'])
        except (ValueError,KeyError,TypeError) as exc:
            projects[name]=dict(status='START_BLOCKED',failure=type(exc).__name__+': '+str(exc),rounds=[],
                                new_starts=0,fresh_scans=0,commits=0)
    return dict(campaign=schedule(bundle).campaign,binding=bundle['binding'],status='READY',projects=projects,
                tables={},new_starts=0,fresh_scans=0,commits=0,stop=None,origins=[])


def current_info(bundle, name, project, tables):
    inherited=restore(bundle['snapshots'][name],tables)
    c=inherited['contract']
    states=[state_from_dict(s,c.graph.config,c.graph.preparation_id) for s in project['states']]
    attempts=list(inherited['attempts'])
    for r in project['rounds']:
        if r['status']!='FINALIZED': continue
        winner=tables.get(r.get('incumbent_table'))
        stages=r['stages']; latest=next((s for s in reversed(stages) if s.get('assessment')),None)
        a=dict(reservation=dict(project_attempt='vgr:'+str(r['number']),slot='vgr:'+str(r['number']),
                               parent_state_id=r['context']['parent_state_id']),
               outcome='committed' if r.get('commit') else 'no_positive_in_focus',
               focus=winner['focus'] if r.get('commit') else latest['assessment']['focus'] if latest else None,
               endpoint=r.get('commit',{}).get('receipt'))
        if winner: a['table']=winner
        elif latest: a['table']=tables[latest['assessment']['table_hash']]
        attempts.append(a)
    return dict(contract=c,p0=inherited['p0'],state=states[-1],states=states,edits=project['edits'],attempts=attempts,
                inherited_state_count=len(inherited['states']))


def memory_projection(project, context_id, round_id=None):
    # Own assessment facts only. Historic summaries stay explicit even without a table.
    rows=[]
    for a in project['assessments']:
        if a.get('source_round') == round_id: continue
        s=a['summary']
        rows.append(dict(context_id=a['context_id'],relation='same_context' if a['context_id']==context_id else 'old_context_history_only',
                         focus=a['focus'],source=a['source'],table_hash=a.get('table_hash'),
                         complete=s['complete'],positive_admissible=s.get('positive_admissible',s.get('admissible')),
                         limitation=a.get('limitation')))
    return dict(campaign=CAMPAIGN,continuation_round_ceiling=2,starts_per_project_ceiling=6,
                inherited_contract_metadata='Preserved. Historical three-attempt cap belongs to the closed campaign; this declared continuation has separate new counters.',
                assessments=rows,selection_time_no_repeat_mask_enabled=False)


def increment(before, after, assessed):
    if not assessed: return dict(status='UNAVAILABLE',incremental_Q=None,movement_change=None)
    b=before['gain'] if before else Fraction(0); a=after['gain'] if after else Fraction(0)
    if before is None and after: status='ZERO_TO_POSITIVE_RESCUE'
    elif after and a>b: status='HIGHER_Q'
    elif before and after and after['moved_components']<before['moved_components']: status='EQUAL_Q_FEWER_MOVEMENTS'
    elif before and after and after['operation_id']!=before['operation_id']: status='CANONICAL_ID_TIE_ONLY'
    else: status='NO_INCREMENTAL_GAIN'
    return dict(status=status,incremental_Q=str(a-b),movement_change=(after['moved_components'] if after else 0)-(before['moved_components'] if before else 0),
                incumbent_before=None if before is None else before['operation_id'],
                incumbent_after=None if after is None else after['operation_id'])


def assert_context(info, r):
    actual=evaluation_context(info['contract'],info['state'],info['edits'],[s.state_id for s in info['states']])
    require(actual==r['context'] and fingerprint(actual)==r['context_id'],'VGR_INTEGRITY_context_changed')


def checked_pool(table, info, r):
    assert_context(info,r)
    healthy=complete(table,info,r['context'])
    if any(row.get('evaluation_error') for row in table['candidates']):
        # A scorer mismatch is never demoted to harmless optional-stage failure.
        errors=[row['evaluation_error'] for row in table['candidates'] if row.get('evaluation_error')]
        require(all(e.startswith(('TimeoutError:', 'ScanUnavailable:')) for e in errors), 'VGR_INTEGRITY_scorer_error')
    return healthy


def retain_best(info, project, r, tables):
    pools=[tables[s['assessment']['table_hash']] for s in r['stages'] if s.get('assessment')]
    for t in pools: require(checked_pool(t,info,r),'VGR_INTEGRITY_incomplete_selection_pool')
    winner=select_best([t['selected'] for t in pools if t['selected'] is not None])
    if winner is None:
        r['incumbent_table']=None; r['pending']=None; return
    table=next(t for t in pools if t['selected']==winner)
    lock=domain(info['contract'],info['state'],FocusProposal(tuple(table['focus']),False))
    child,receipt=endpoint(info['contract'],info['state'],table,lock,project['commits']+1,info['edits'])
    r['incumbent_table']=table['candidate_table_hash']
    r['pending']=dict(child=state_dict(child),receipt=receipt,context_id=r['context_id'],
                      revision_id=r['id']+':commit',table_hash=table['candidate_table_hash'])
    r['confirmation_checks']=r.get('confirmation_checks',0)+1


class FinalizationPending(RuntimeError):
    """A verified receipt exists; recover it without any further scientific work."""


def _finalization_point(name):
    """No-op fault seam for focused offline interruption checks."""


def validate_commit_accounting(state, name):
    project = state['projects'][name]
    confirmed = [r for r in project['rounds'] if r['status'] == 'FINALIZED' and r.get('commit')]
    expected_edits = (confirmed[-1]['commit']['receipt']['verification']['edit_count']
                      if confirmed else project['inherited_movements'])
    require(project['commits'] == len(confirmed) and project['edits'] == expected_edits,
            'VGR_confirmed_counter_prefix')
    require(state['commits'] == sum(p['commits'] for p in state['projects'].values()), 'VGR_global_commit_count')


def validate_finalized(state, name):
    project = state['projects'][name]; r = project['rounds'][-1]
    validate_commit_accounting(state,name)
    require(r['status'] == 'FINALIZED' and all(k in r for k in
            ('retained_Q', 'committed_gain', 'round_seconds', 'finalization')), 'VGR_finalization_metadata')
    require(state['commits'] == sum(p['commits'] for p in state['projects'].values()), 'VGR_global_commit_count')
    require(Fraction(r['retained_Q']) - Fraction(project['imported_Q']) ==
            sum((Fraction(x.get('committed_gain', '0')) for x in project['rounds']), Fraction(0)),
            'VGR_gain_telescope')
    if r.get('commit'):
        commit = r['commit']; verification = commit['receipt']['verification']
        require(project['states'][-1] == commit['child'] and
                sum(s['state_id'] == commit['child']['state_id'] for s in project['states']) == 1 and
                project['edits'] == verification['edit_count'] and project['commits'] == verification['revision'] and
                Fraction(r['retained_Q']) == verification['Q_w'] and
                Fraction(r['committed_gain']) == verification['gain_Q_w'] and
                r['finalization']['context_id'] == commit['context_id'] == r['context_id'],
                'VGR_finalized_commit_binding')


def _project_checkpoint(root, project):
    # fingerprint hashes canonical UTF-8 without LF; references hash stored LF.
    # Always re-encode: generic mutable projects do not prove sibling ownership.
    raw = raw_json(project)
    return _put_encoded(root, 'checkpoints/'+sha(raw[:-1])+'.json', raw)


def checkpoint(root, state, writer):
    """Existing immutable project artifacts and existing journal, unchanged format."""
    with span(state, 'checkpoint_persistence', nested_in='provider_seconds for event sinks; otherwise caller stage; final checkpoint excluded from round_seconds'):
        projects = {n:_project_checkpoint(root, p) for n,p in state['projects'].items()}
        writer.append('checkpoint', {**state, 'projects':projects, 'project_reference_encoding':True})
    # This timing becomes durable in a subsequent checkpoint; it is never a commit gate.


def cancel_round(state, name, save, quiesce=None):
    """Acquire current published objects, never stale pre-publication aliases."""
    project = state['projects'][name]; r = project['rounds'][-1]
    state['stop'] = 'CANCELLED'
    if r['status'] != 'FINALIZED':
        if r['stages'] and r['stages'][-1]['status'] not in ('COMPLETE', 'CAPACITY_SKIPPED'):
            r['stages'][-1].update(status='CANCELLED_UNKNOWN', metrics=increment(None,None,False))
        for stage in r['stages']:
            clock = stage.pop('_clock', None)
            stage.setdefault('stage_seconds', elapsed(clock))
        r['terminal_reason'] = 'CANCELLED'; project['status'] = 'CANCELLED_PENDING_FINALIZATION'
    else:
        validate_finalized(state, name)
    save()
    if quiesce: quiesce()
    return state


def finalize(root, state, name, info, tables, save):
    """Receipt is the positive commit boundary; publish only a complete detached state.

    A valid receipt without a final checkpoint is reverified against the still-retained
    original parent. The immutable receipt path enforces the same child and debit.
    Torn/conflicting receipts and old half-applied prefixes stop, never guess counters.
    """
    policy = schedule(dict(settings={}, binding=state['binding']))
    original = state['projects'][name]; old_round = original['rounds'][-1]
    if old_round['status'] == 'FINALIZED':
        validate_finalized(state, name)
        return
    require(old_round['status'] == 'OPEN', 'VGR_finalization_requires_open_round')
    require(not old_round.get('integrity_error'), 'VGR_finalization_integrity_block')
    require(original['states'][-1] == state_dict(info['state']) and original['edits'] == info['edits'] and
            state['commits'] == sum(p['commits'] for p in state['projects'].values()), 'VGR_finalization_prefix')
    validate_commit_accounting(state,name)
    require(len(original['states']) == info['inherited_state_count'] + original['commits'], 'VGR_confirmed_state_count')
    assert_context(info, old_round)
    trial = deepcopy(state); project = trial['projects'][name]; r = project['rounds'][-1]
    retain_best(info, project, r, tables)
    pending = r['pending']
    member = 'commits/'+name+'/'+str(r['number'])+'.json'
    if pending:
        pending_raw = raw_json(pending)
        ref = dict(member=member, sha256=sha(pending_raw))
        r['commit'] = dict(reference=ref, **pending)
        project['states'].append(pending['child']); _finalization_point('child_constructed')
        project['edits'] = pending['receipt']['verification']['edit_count']; _finalization_point('movements_constructed')
        project['commits'] += 1; _finalization_point('project_commits_constructed')
        trial['commits'] += 1; _finalization_point('global_commits_constructed')
        _finalization_point('before_effects')
        try:
            r['effects'] = effects(info['contract'], info['state'], tables[r['incumbent_table']]['selected'])
            r['effects_status'] = dict(status='AVAILABLE', parent_state_id=info['state'].state_id,
                                       child_state_id=pending['child']['state_id'])
        except Exception as exc:
            # Endpoint/context/receipt validation happened above, outside this display boundary.
            r['effects'] = None
            r['effects_status'] = dict(status='UNAVAILABLE_RECOMPUTABLE', error=type(exc).__name__+': '+str(exc),
                                       parent_state_id=info['state'].state_id, child_state_id=pending['child']['state_id'],
                                       table_hash=pending['table_hash'])
        _finalization_point('after_effects')
    else:
        require(not (Path(root)/member).exists(), 'VGR_receipt_without_positive_winner')
    for stage in r['stages']:
        stage.setdefault('stage_seconds', elapsed(stage.pop('_clock', None)))
    r['retained_Q'] = str(pending['receipt']['verification']['Q_w'] if pending else info['contract'].progress_order(info['state']))
    r['committed_gain'] = str(pending['receipt']['verification']['gain_Q_w'] if pending else 0)
    r['seconds_to_commit'] = None
    r['round_seconds'] = elapsed(r.pop('_clock', None))
    r['finalization'] = dict(revision='coherent-receipt-finalization-v2', context_id=r['context_id'],
                            parent_state_id=info['state'].state_id,
                            status='RECEIPT_ACKNOWLEDGED' if pending else 'NO_COMMIT',
                            boundary='immutable verified receipt; checkpoint publishes the complete transition')
    _finalization_point('metadata_constructed')
    if r.get('terminal_reason'): project['status'] = r['terminal_reason']
    elif project['edits'] >= movements(): project['status'] = 'MOVEMENT_BUDGET_EXHAUSTED'
    elif len(project['rounds']) >= policy.rounds: project['status'] = 'ROUND_LIMIT'
    elif not pending and not any(s.get('new_information') for s in r['stages']): project['status'] = 'STALLED_NO_NEW_EVIDENCE'
    else: project['status'] = 'READY'
    r['status'] = 'FINALIZED'; _finalization_point('status_constructed')
    require(project['edits'] <= movements() and project['commits'] <= policy.commits and trial['commits'] <= policy.total_commits,
            'VGR_commit_budget')
    validate_finalized(trial, name)
    if pending:
        already = (Path(root)/member).exists()
        _finalization_point('before_receipt')
        with span(r, 'receipt_persistence', nested_in='round_seconds/finalization; checkpoint timing separate'):
            actual = _put_encoded(root, member, pending_raw)
        require(actual == ref, 'VGR_receipt_reference')
    try:
        if pending:
            _finalization_point('after_receipt')
            try:
                stamp = None if already else datetime.now(timezone.utc).isoformat()
            except Exception:
                stamp = None
            r['commit_persisted_at_utc'] = stamp
            r['seconds_to_commit'] = None if already else elapsed(old_round.get('_clock'))
        r['round_seconds'] = elapsed(old_round.get('_clock'))
        _finalization_point('before_publication')
        # Single built-in update of plain dictionaries: no callbacks between scientific fields.
        state.update(trial)
        _finalization_point('after_publication')
        save()
        _finalization_point('after_checkpoint')
    except Exception as exc:
        if pending:
            raise FinalizationPending('Verified receipt requires checkpoint reconciliation: '+str(exc)) from exc
        raise



def run(bundle, root, client=None, accounting=None, *, quiesce=None, progress=None, native=None):
    from .exact_owned_cache import operation_scope
    with operation_scope():
        return _run(bundle, root, client, accounting, quiesce=quiesce, progress=progress, native=native)


def _run(bundle, root, client=None, accounting=None, *, quiesce=None, progress=None, native=None):
    """Enabled fixed continuation; fake transport/scanner injection is test-only."""
    from va.request_contract import require_bundle
    require_bundle(bundle)
    policy=schedule(bundle)
    root=Path(root); root.mkdir(parents=True,exist_ok=True); path=root/'campaign.jsonl'
    with writer_lock(path):
        recovered,state=read_journal(path) if path.exists() else (None,fresh_state(bundle))
        require(state['binding']==bundle['binding'],'VGR_fixed_campaign_binding_changed')
        tables=load_tables(root,state,bundle['tables'])
        if state['status']=='COMPLETE': return state
        with JournalWriter(path,recovered=recovered) as writer:
            def save():
                # Reuse immutable durable_file artifacts for project checkpoints.
                # The small hash-chained journal references unchanged projects;
                # recovery reads only the last acknowledged project snapshots.
                checkpoint(root, state, writer)
            if not recovered: save()
            elif not state['new_starts'] and not getattr(policy, 'fresh_p0', False):
                # No reservation has ever existed. A pre-dispatch construction
                # interruption may reuse this same first logical round.
                for p in state['projects'].values():
                    if p['rounds'] and p['rounds'][-1]['status']=='OPEN': p['rounds'].pop()
            if recovered and getattr(policy, 'fresh_p0', False):
                from .frozen_six import recover_unissued
                recover_unissued(bundle,root,state,tables,save)
                if state.get('stop'):
                    state['status']='COMPLETE';save();return state
            if recovered and state['new_starts'] and not getattr(policy, 'fresh_p0', False):
                # Recovery is local finalization only; it never sets up a model
                # or resumes ambiguous scientific stages or future rounds.
                for name,p in state['projects'].items():
                    if p['rounds'] and p['rounds'][-1]['status']=='OPEN':
                        r=p['rounds'][-1]
                        r.pop('_clock',None) # monotonic clocks cannot span processes
                        r['terminal_reason']='CANCELLED' if state.get('stop')=='CANCELLED' else 'RECOVERED_NO_REDISPATCH'
                        for s in r['stages']:
                            if s['status'] in ('RESERVED','SCANNING'): s['status']='AMBIGUOUS_NOT_REISSUED'
                        try: finalize(root,state,name,current_info(bundle,name,p,tables),tables,save)
                        except (ValueError,KeyError,TypeError) as exc:
                            r['integrity_error']=str(exc); r['status']='BLOCKED_INTEGRITY';p['status']='INTEGRITY_ERROR';save()
                state['status']='COMPLETE';state['stop']=state.get('stop') or 'RECOVERED_NO_REDISPATCH';save();return state
            require(client is not None and accounting is not None and accounting.verified,'VGR_ready_provider_required')
            require(client.model=='qwen2.5:14b' and client.settings.max_retries==0 and client.transport_timeout==900,
                    'VGR_unchanged_provider_settings')
            state['status']='RUNNING';save()
            for name in policy.order(bundle['settings']['project_order']):
                p=state['projects'][name]
                if state.get('stop'): break
                while state['projects'][name]['status']=='READY':
                    p=state['projects'][name]
                    info=current_info(bundle,name,p,tables);c=info['contract']
                    if p['edits']>=movements(): p['status']='MOVEMENT_BUDGET_EXHAUSTED';save();break
                    ctx=evaluation_context(c,info['state'],info['edits'],[s.state_id for s in info['states']])
                    continuing=bool(p['rounds'] and p['rounds'][-1].get('unissued_continuation')
                                    and p['rounds'][-1]['status']=='OPEN')
                    number=p['rounds'][-1]['number'] if continuing else len(p['rounds'])+1
                    require(number<=policy.rounds,'VGR_round_budget')
                    if continuing:
                        r=p['rounds'][-1]
                        require(r['context']==ctx and r['context_id']==fingerprint(ctx),'CONTINUATION_CONTEXT_CHANGED')
                        r['_clock']=perf_counter()
                    else:
                        r=dict(id=policy.campaign+':'+name+':'+str(number),number=number,context=ctx,context_id=fingerprint(ctx),
                               stages=[],status='OPEN',incumbent_table=None,pending=None,_clock=perf_counter())
                        p['rounds'].append(r)
                    save()
                    try:
                        public=public_current(c,info['state'],p['edits'],bundle['snapshots'][name]['input']['original']['source_cards'])
                        # One immutable base request and one UNSCORED reference per round.
                        base=render(public,info,policy='vgr-sizing-only-131072-v1')
                        r['base_request']=put(root,'requests/'+name+'/'+str(number)+'/base.json',base.payload)
                        r['reference_trace']=put(root,'requests/'+name+'/'+str(number)+'/reference.json',_decode(base.trace_json))
                        r['reference_seconds']=base.construction_seconds
                        for stage_name in policy.stages(name):
                            if continuing and any(s['name']==stage_name for s in r['stages']):
                                prior=next(s for s in r['stages'] if s['name']==stage_name)
                                require(prior['status']=='COMPLETE' and prior.get('assessment'), 'CONTINUATION_NO_RESERVED_REPLAY')
                                continue
                            if stage_name=='refinement_2' and not r['stages'][-1].get('new_information'): break
                            if p['new_starts']>=policy.starts(name) or state['new_starts']>=policy.total_starts:
                                r['terminal_reason']='START_BUDGET_EXHAUSTED';break
                            if progress: progress.update(name+' round '+str(number)+' '+stage_name,total=policy.total_starts,unissued=policy.total_starts-state['new_starts'])
                            assert_context(info,r)
                            stage_started=perf_counter()
                            uses=exclusion_uses(policy.campaign,name,r,stage_name,info,tables) if stage_name!='draft' else []
                            try:
                                historical, memory_boundaries=historical_negatives(p,tables,info,r['context'])
                                combined, attribution=combined_references(historical,uses)
                            except CapabilityError as exc:

                                if not getattr(policy,'fresh_p0',False) or str(exc)!='context_memory_exclusion_horizon_exceeded': raise
                                from .frozen_six import scope_limit_stage
                                scope_limit_stage(p,tables,info,r,stage_name,uses)
                                r['stages'][-1]['stage_seconds']=perf_counter()-stage_started
                                save();break
                            full=evidence(c,info['state'],r,tables,stage_name) if stage_name!='draft' and not policy.evidence_first else None
                            s=dict(_clock=stage_started,name=stage_name,status='SIZING',assessment=None,new_information=False,
                                   excluded_sets=[u.record for u in uses], excluded_set_count=len(combined), current_round_excluded_set_count=len(uses),
                                   historical_negative_count=len(historical), memory_boundaries=memory_boundaries,
                                   combined_exclusion_attribution=attribution,
                                   forbidden_set_violation=None, cache_origin=None, ordinary_schema_status='UNAVAILABLE',
                                   physical_starts=0, reservation_status='NOT_RESERVED')
                            r['stages'].append(s)
                            if historical or uses:
                                s['memory_plan']=put(root,'memory-plan/'+name+'/'+str(number)+'/'+stage_name+'.json',
                                    dict(policy=MEMORY_POLICY,context_id=r['context_id'],historical=[h.record for h in historical],
                                         current_round=[u.record for u in uses],attribution=attribution,boundaries=memory_boundaries))
                            before=tables[r['incumbent_table']]['selected'] if r['incumbent_table'] else None
                            if full: s['full_feedback']=put(root,'feedback/'+name+'/'+str(number)+'/'+stage_name+'.json',full)
                            try:
                                options=dict(uses=uses, universe=list(parse_context(public).component_ids), native=native, historical=historical)
                                request=(fit_evidence(base,accounting,p,r,tables,info,policy.limits(name),**options) if policy.evidence_first else
                                    fit(base,accounting,memory_projection(p,r['context_id'],r['id']),full,**options))
                            except CapacityError as exc:

                                history_audit = exc.facts.pop('history_audit', None)
                                if history_audit: s['history_audit']=put_preparation(root,'history-view/'+name+'/'+str(number)+'/'+stage_name+'.json',history_audit,r,stage_name)
                                memory_audit = exc.facts.pop('memory_audit', None)
                                if memory_audit: s['memory_audit']=put_preparation(root,'memory/'+name+'/'+str(number)+'/'+stage_name+'.json',memory_audit,r,stage_name)
                                audit = exc.facts.pop('projection_audit', None)
                                if audit:
                                    s['feedback_observation']=deepcopy(audit.get('feedback_observation'))
                                    s['projection_audit']=put_preparation(root,'projection/'+name+'/'+str(number)+'/'+stage_name+'.json',audit,r,stage_name)
                                s.update(status='CAPACITY_SKIPPED',capacity=exc.facts,metrics=increment(before,before,False))
                                if exc.facts['status']!='CAPACITY_SKIPPED':
                                    s['status']='NATIVE_ACCOUNTING_FAILURE';raise
                                r['capacity_branch']='RETAIN_COMMIT_THEN_NEW_PARENT' if stage_name!='draft' and before else 'PROJECT_STOP'
                                if r['capacity_branch']=='PROJECT_STOP': r['terminal_reason']='CAPACITY_SKIPPED'
                                s['stage_seconds']=perf_counter()-stage_started
                                save();break
                            if getattr(request,'selection',None):
                                s['native_receipt']=put_preparation(root,'native-receipt/'+name+'/'+str(number)+'/'+stage_name+'.json',request.selection['native'],r,stage_name,request.payload)
                            if request.history_audit:
                                s['history_audit']=put_preparation(root,'history-view/'+name+'/'+str(number)+'/'+stage_name+'.json',request.history_audit,r,stage_name,request.payload)
                            if request.memory_audit:
                                s['memory_audit']=put_preparation(root,'memory/'+name+'/'+str(number)+'/'+stage_name+'.json',request.memory_audit,r,stage_name,request.payload)
                            if request.projection_audit:
                                s['projection_audit']=put_preparation(root,'projection/'+name+'/'+str(number)+'/'+stage_name+'.json',request.projection_audit,r,stage_name,request.payload)
                            s['preparation_seconds']=perf_counter()-stage_started
                            s['grammar_seconds']=request.sizing['grammar_seconds']
                            s['sizing']=request.sizing
                            s['feedback_observation']=deepcopy(request.projection_audit.get('feedback_observation'))
                            with span(s, 'request_verification_and_serialization', nested_in='stage_seconds; includes request artifact I/O'):
                                s['request']=put(root,'requests/'+name+'/'+str(number)+'/'+stage_name+'.json',request.payload)
                                s['verification']=request.verify('qwen2.5:14b')
                            s.update(status='RESERVED',reservation_status='RESERVED',physical_starts=0)
                            p['new_starts']+=1;state['new_starts']+=1
                            s['logical_id']=r['id']+':'+stage_name
                            save() # incumbent AND physical allowance durable before dispatch
                            events=[]; started=perf_counter()
                            def record(kind,**data):
                                if kind=='transport_start':
                                    require(s['physical_starts']==0 and data['payload']==request.payload,'VGR_one_exact_dispatch')
                                    s['physical_starts']=1
                                ref=put(root,'provider/'+name+'/'+str(number)+'/'+stage_name+'/'+str(len(events))+'.json',dict(kind=kind,data=data))
                                events.append(ref);s['provider_events']=list(events);save()
                            completion=client.complete(request,s['logical_id'],record,expected_digest=MODEL_DIGEST)
                            s['provider_seconds']=perf_counter()-started
                            s['completion']=put(root,'provider/'+name+'/'+str(number)+'/'+stage_name+'/completion.json',completion.details)
                            state['origins'].append(completion.details.get('proposal_origin'))
                            s['usage']=completion.details.get('usage');s['provider_status']=completion.status
                            status,proposal=classify(completion,public)
                            s['ordinary_schema_status']=status
                            s['response_status']=completion.status
                            if policy.evidence_first and completion.usable:
                                s['output_contract']=diagnose_output(completion.content,parse_context(public),request.payload['format'])
                            if proposal is not None:
                                try: s['host_excluded_focus']=reject_forbidden(proposal,combined)
                                except CapabilityError:
                                    s['forbidden_set_violation']=True;raise
                                s['forbidden_set_violation']=False
                            if s.get('output_contract',{}).get('wire_schema_valid') is False:
                                raise CapabilityError('NATIVE_ENFORCEMENT_DEFECT:wire_schema_violation:'+s['output_contract']['wire_error'])
                            if status!='valid':
                                s['status']='ABSTAINED' if status=='abstention' else status.upper();s['metrics']=increment(before,before,False)
                                r['terminal_reason']=s['status']
                                if status=='provider_failure':
                                    state['stop']='INFRASTRUCTURE_FAILURE'
                                    if quiesce: quiesce()
                                save();break
                            focus=sorted(proposal.focus_components);s['focus']=focus
                            known=[a for a in p['assessments'] if a['context_id']==r['context_id'] and a['focus']==focus]
                            validation_started=perf_counter()
                            validated=available(p,tables,info,r['context'],focus)
                            s['validation_seconds']=perf_counter()-validation_started
                            cached=validated[-1][0] if validated else None
                            if s.get('host_excluded_focus') and cached is None:
                                s['status']='HOST_EXCLUDED_FOCUS_REJECTED';r['terminal_reason']=s['status']
                                s['metrics']=increment(before,before,False);save();break
                            if cached:
                                table=tables[cached['table_hash']];source='same_context_reuse';s['scan_seconds']=0.
                                s['cache_origin']='current_round' if any(x.get('assessment',{}).get('table_hash')==cached['table_hash'] for x in r['stages'] if x.get('assessment')) else 'earlier_own_context'
                            else:
                                if p['fresh_scans']>=policy.starts(name) or state['fresh_scans']>=policy.total_starts:
                                    s['status']='SCAN_BUDGET_EXHAUSTED';r['terminal_reason']=s['status'];save();break
                                s['status']='SCANNING';p['fresh_scans']+=1;state['fresh_scans']+=1;save()
                                t=perf_counter()
                                _,table=evaluate(c,info['state'],FocusProposal(tuple(focus),False),ctx['seen_state_ids'],p['edits'])
                                s['scan_seconds']=perf_counter()-t
                                source='historical_reconstruction' if known else 'fresh_assessment'
                                h=table['candidate_table_hash']
                                state['tables'][h]=put(root,'tables/'+h+'.json',table);tables[h]=table
                            s['table_hash']=table['candidate_table_hash']
                            s['actual_fresh_assessment']=source=='fresh_assessment'
                            s['actual_reconstruction']=source=='historical_reconstruction'
                            validation_started=perf_counter()
                            healthy=checked_pool(table,info,r)
                            s['validation_seconds']+=perf_counter()-validation_started
                            if not healthy:
                                s['status']='INCOMPLETE_SCAN';r['terminal_reason']='INCOMPLETE_SCAN';s['metrics']=increment(before,before,False);save();break
                            validation_started=perf_counter()
                            s['operation_coverage']=coverage(p,tables,info,r['context'],table)
                            s['coverage_occurrence']=record_increment(p,r,s,table,s['operation_coverage'])
                            s['validation_seconds']+=perf_counter()-validation_started
                            assessment=dict(context_id=r['context_id'],focus=focus,table_hash=table['candidate_table_hash'],
                                            source=source,summary=summary(table),source_round=r['id'],source_stage=stage_name,limitation=None)
                            s.update(status='COMPLETE',assessment=assessment,new_information=source=='fresh_assessment',
                                     duplicate_focus=bool(cached),reconstruction=source=='historical_reconstruction')
                            source_record=cached or assessment
                            s['assessment_source']=dict(table_hash=table['candidate_table_hash'],
                                original_round=source_record.get('source_round'), original_stage=source_record.get('source_stage'), origin=source_record['source'],
                                table_reference=state['tables'].get(table['candidate_table_hash']) or
                                    dict(member='historical_tables/'+table['candidate_table_hash']+'.json'))
                            s['complete_assessment_use']=CompleteAssessmentUse(policy.campaign,name,r['id'],stage_name,r['context_id'],
                                table['candidate_table_hash'],tuple(focus),s['assessment_source']).record
                            if not cached: p['assessments'].append(assessment)
                            validation_started=perf_counter()
                            retain_best(info,p,r,tables)
                            s['validation_seconds']+=perf_counter()-validation_started
                            after=tables[r['incumbent_table']]['selected'] if r['incumbent_table'] else None
                            s['metrics']=increment(before,after,True)
                            if stage_name=='draft': s['metrics']['status']='POSITIVE_DRAFT' if after else 'COMPLETE_NEGATIVE_DRAFT'
                            s['pool_gain']=str(table['selected']['gain']) if table['selected'] else '0'
                            s['same_operation_other_focus']=bool(before and table['selected'] and before['operation_id']==table['selected']['operation_id'] and not cached)
                            if after and 'seconds_to_first_positive' not in r: r['seconds_to_first_positive']=perf_counter()-r['_clock']
                            s['stage_seconds']=perf_counter()-stage_started
                            save()
                        finalize(root,state,name,info,tables,save)
                    except KeyboardInterrupt:
                        return cancel_round(state,name,save,quiesce)
                    except FinalizationPending as exc:
                        state['stop']='FINALIZATION_PENDING';state['publication_error']=str(exc)
                        save();return state
                    except CapabilityError as exc:
                        p=state['projects'][name];r=p['rounds'][-1]
                        state['stop']='NATIVE_ENFORCEMENT_FAILURE';r['terminal_reason']=state['stop'];r['failure']=str(exc)
                        if r['stages']: r['stages'][-1].update(status=state['stop'],metrics=increment(None,None,False))
                        if quiesce: quiesce()
                        finalize(root,state,name,info,tables,save)
                    except CapacityError as exc:
                        p=state['projects'][name];r=p['rounds'][-1]
                        r['capacity']=exc.facts
                        if exc.facts['status']=='CAPACITY_SKIPPED': r['terminal_reason']='CAPACITY_SKIPPED'
                        else:
                            state['stop']='NATIVE_ACCOUNTING_FAILURE';r['terminal_reason']=state['stop']
                            if quiesce: quiesce()
                        finalize(root,state,name,info,tables,save)
                    except (TimeoutError,ConnectionError) as exc:
                        p=state['projects'][name];r=p['rounds'][-1]
                        if r['stages']: r['stages'][-1].update(status='INFRASTRUCTURE_FAILURE',metrics=increment(None,None,False))
                        state['stop']='INFRASTRUCTURE_FAILURE';r['terminal_reason']='INFRASTRUCTURE_FAILURE';r['failure']=str(exc)
                        completion=getattr(exc,'completion',None)
                        if completion is not None:
                            s=r['stages'][-1]
                            s['completion']=put(root,'provider/'+name+'/'+str(r['number'])+'/'+s['name']+'/completion.json',completion.details)
                            s['usage']=completion.details.get('usage');s['provider_status']=completion.status
                            state['origins'].append(completion.details.get('proposal_origin'))
                        if quiesce:
                            try:quiesce()
                            except Exception as secondary:state['quiescence_error']=type(secondary).__name__+': '+str(secondary)
                        try:finalize(root,state,name,info,tables,save)
                        except (ValueError,KeyError,TypeError) as integrity:
                            # Availability never overrides independent proof validation.
                            p=state['projects'][name];r=p['rounds'][-1]
                            state['stop']='INTEGRITY_ERROR';p['status']='INTEGRITY_ERROR'
                            r['integrity_error']=type(integrity).__name__+': '+str(integrity)
                            r['status']='BLOCKED_INTEGRITY';save()
                    except Exception as exc:
                        p=state['projects'][name];r=p['rounds'][-1]
                        state['stop']='INTEGRITY_ERROR'
                        if r['status'] != 'FINALIZED':
                            if r['stages']: r['stages'][-1].update(status='INTEGRITY_ERROR',metrics=increment(None,None,False))
                            r['integrity_error']=type(exc).__name__+': '+str(exc)
                            import traceback
                            r['integrity_traceback']=traceback.format_exc()
                            r['status']='BLOCKED_INTEGRITY';p['status']='INTEGRITY_ERROR'
                        else:
                            state['publication_error']=type(exc).__name__+': '+str(exc)
                        save();break
                    if state.get('stop'): break
            state['status']='COMPLETE';save();return state
