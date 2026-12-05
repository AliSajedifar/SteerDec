"""Bounded conditional Task31 experiment and explicit replay-free normal mode."""
import time
import traceback
import uuid
from pathlib import Path

from .binding import HERE, SUBJECTS, read, raw, sha, require, verify_code, authenticate_input
from . import occupied31 as o, occupied31_replay as replay, practical30 as p
from . import adapter, paged_io, paged_evidence, provisioning, stability as s


def reused_delivery(source, store, cell, final, e):
    """Reuse only a fully identical selected membership and original occurrence binding."""
    old_prefix = 'cells/' + cell['subject'] + '__selected'
    selected = source.get(old_prefix + '/SELECTED.json')
    if selected['assignment'] != final['assignment'] or selected['catalog'] != final['catalog']:
        return False
    p.checked_final(selected, e)
    from va import external_eval
    from va_struct_core import metric_contract
    request = source.get(old_prefix + '/evaluation/REQUEST.json')
    payload = source.get(old_prefix + '/evaluation/RAW.json')
    seal = source.get(old_prefix + '/SEAL.json')
    p0 = source.get(old_prefix + '/P0.json')
    require(p0['assignments'] == final['assignment'] and p0['partition_sha256'] == final['partition_sha256'], 'REUSED_DELIVERY_OWNERS')
    require(request['assignments'] == final['assignment'] and request['context']['binding']['parent'] == sha(raw(seal)), 'REUSED_DELIVERY_PARENT')
    require(request['context']['binding']['code_closure'] == external_eval.code_closure(), 'REUSED_EVALUATOR_CODE')
    context = metric_contract.from_membership(external_eval.evidence(__import__(
        'b6_q25_rc1.binding', fromlist=['descriptor']).descriptor(cell['subject'])), final['assignment'],
        state_id=request['context']['binding']['state_id'], parent=sha(raw(seal)),
        condition=request['context']['binding']['condition'], code_closure=external_eval.code_closure(), K=final['score']['K'])
    require(context == request['context'], 'REUSED_EVALUATOR_INPUT')
    accepted = metric_contract.validate(payload, context)
    require(accepted == source.get(old_prefix + '/evaluation/ACCEPTED.json'), 'REUSED_ACCEPTANCE')
    support = o.metric_support(payload, final['score'], final['independent_arithmetic'], len(e['components']))
    names = ['P0.json', 'SEAL.json', 'evaluation/REQUEST.json', 'evaluation/RAW.json',
             'evaluation/ACCEPTED.json', 'consumer/RAW_RETURN.json']
    prefix = 'cells/' + cell['cell_id']
    for n in names:
        store.bytes(prefix + '/reused/' + n, source.bytes(old_prefix + '/' + n), True)
    store.put(prefix + '/REUSED_DELIVERY.json', dict(source_archive_sha256=replay.ARCHIVE_SHA,
              source_prefix=old_prefix, original_binding_preserved=True, new_bind=False, new_evaluation=False,
              support=support, source_records=[source.receipt(old_prefix + '/' + n) for n in names]), True)
    return True


def run(work, durable=None, saved_task30=None, mode='run', resume=False, subject=None, fresh=False,
        seed=1730, profile=o.PROFILE, saved_task37=None, catalog_only=False, continue_catalog=None):
    from . import grounded34, kfirst35, role_aligned36
    checked_profile='B6_Q25_K_FIRST_CATALOG_CHECK_V1'
    behavior_profile='B6_Q25_K_BEHAVIOR_EVIDENCE_V1'
    evidence_first_profile='B6_Q25_K_EVIDENCE_FIRST_V1'
    behavior = None
    if profile == behavior_profile:
        from . import behavior39 as behavior
    elif profile == evidence_first_profile:
        from . import evidence_k41 as behavior
    check = None
    if profile == checked_profile:
        from . import catalog_check38 as check
    pilot = saved_task37 is not None
    require(not pilot or (check is not None and not fresh), 'CHECK_SAVED_PILOT_SCOPE')
    single = fresh or pilot
    require(profile in (o.PROFILE, grounded34.PROFILE, kfirst35.PROFILE, role_aligned36.PROFILE, checked_profile, behavior_profile, evidence_first_profile) and seed in (1730, 2718), 'FRESH_PROFILE_SEED')
    require(profile not in (kfirst35.PROFILE, role_aligned36.PROFILE, checked_profile, behavior_profile, evidence_first_profile) or seed == 1730, 'K_FIRST_FIXED_SEED')
    staged_catalog = catalog_only or continue_catalog is not None
    require(not staged_catalog or (fresh and behavior is not None and not pilot), 'CATALOG_STAGE_SCOPE')
    require(continue_catalog is None or (resume and not catalog_only and profile == evidence_first_profile), 'CATALOG_CONTINUATION_SCOPE')
    require(single or (profile == o.PROFILE and seed == 1730), 'ALTERNATE_PROFILE_SEED_REQUIRES_FRESH')
    policy = {grounded34.PROFILE: grounded34.policy, kfirst35.PROFILE: kfirst35.policy,
              role_aligned36.PROFILE: role_aligned36.policy}.get(profile, o.policy)
    if check is not None:policy=check.policy
    if behavior is not None:policy=behavior.policy
    code = verify_code()
    work = Path(work); durable = None if durable is None else Path(durable)
    require(durable is None or work.resolve() != durable.resolve(), 'DISTINCT_OUTPUT_ROOTS')
    require((single and subject in SUBJECTS and saved_task30 is None) or
            (not single and saved_task30 is not None and subject is None), 'TASK31_EXPLICIT_SCOPE')
    require(mode in ('plan', 'run') and not (fresh and mode == 'plan'), 'TASK31_MODE')
    store = s.Store(work, durable)
    if resume:
        state = store.get('CAMPAIGN.json')
        require(state['source'] == code and state['fresh_only'] == fresh and state['subject'] == subject
                and state['profile'] == profile and state.get('seed', 1730) == seed
                and state.get('conditional_saved_catalog',False)==pilot
                and state.get('staged_catalog',False)==staged_catalog, 'RESUME_EDITION_OR_SCOPE')
        if state['status'] == 'COMPLETE': return inspect(work)
    else:
        require(not work.exists() and (durable is None or not (durable / 'CAMPAIGN.json').exists()), 'FRESH_OUTPUT_REQUIRED')
        state = dict(profile=profile, seed=seed, source=code, fresh_only=fresh, subject=subject, status='PREPARING',
                     candidates={}, cells={}, selections={}, reservations=[], binds=[], evaluations=[],
                     endpoint_limit=1 if single else 11, started=time.time(), CPU_ownership_optimizer=0,
                     R2_starts=0, resources_released=False)
        if check is not None:state['conditional_saved_catalog']=pilot
        if staged_catalog:state['staged_catalog']=True
    save = lambda: store.put('CAMPAIGN.json', state)
    store.put('METHOD.json', read(HERE / 'OCCUPIED31_METHOD.json'), True)
    store.bytes('EDITION.json', (HERE / 'EDITION.json').read_bytes(), True)
    save()
    resources = None
    try:
        source = None if single else replay.Source(saved_task30)
        evidence, views = {}, {}
        for name in ([subject] if single else SUBJECTS):
            e, item = authenticate_input(name); s.supported(e)
            evidence[name], views[name] = e, paged_evidence.prepare(e)
            if behavior is not None:
                views[name]=behavior.prepare(e,views[name])
                store.put('inputs/'+name+'/CATALOG_BEHAVIOR_EXPOSURE.json',views[name]['catalog_behavior_provenance'],True)
            store.put('inputs/' + name + '/AUTHENTICATED.json', item, True)
            store.put('inputs/' + name + '/EVIDENCE.json', e, True)
            store.put('inputs/' + name + '/VIEW.json', views[name], True)
        parent = check.parent(saved_task37,subject,evidence[subject],views[subject]) if pilot else None
        if parent is not None:
            store.put('PARENT_REFERENCE.json',parent['reference'],True)
            store.put('PARENT_FINAL.json',parent['final'],True)
            store.put('PARENT_RESULT.json',parent['row'],True)
        infrastructure, invocation = provisioning.allocate(store, state)
        state.setdefault('provisioning_invocations', []).append(dict(
            invocation_id=invocation['invocation_id'], receipt_sha256=sha(raw(invocation)),
            directory=invocation['directory'], diagnostics=invocation['diagnostics']))
        save()
        resources, model_guard, accounting, client, oldnative, identity = adapter.provider(
            work.parent / (work.name + '-runtime-cache'), infrastructure)
        state['resources_released'] = False
        require(client.settings.max_retries == 0, 'NO_HIDDEN_RETRY')
        native = paged_io.Native(accounting, oldnative.converter)
        store.put('runtime-starts/' + uuid.uuid4().hex + '.json', identity, True)
        store.put('TOKENIZER.json', dict(identity=accounting.identity, calibrations=accounting.calibrations), True)
        plan = None
        if not single:
            if not store.exists('REPLAY_PLAN.json'):
                state['status'] = 'AUTHENTICATING_PREFIXES'; save()
                plan = replay.compile_plan(source, evidence, views, accounting, native, identity['identity'], store)
            else:
                plan = store.get('REPLAY_PLAN.json')
                require(plan['source_archive_sha256'] == replay.ARCHIVE_SHA and plan['tokenizer_identity'] == accounting.identity
                        and plan['model_identity'] == identity['identity'], 'COMPILED_PLAN_IDENTITY')
            state['generation_envelope'] = plan['total_live_start_allowance']
            state['replay_plan_sha256'] = sha(raw(plan))
            state['status'] = 'PLAN_READY'; save()
            if mode == 'plan': return inspect(work)
        else:
            state['generation_envelope'] = len(evidence[subject]['components']) + (2 if check is not None and not pilot else 1)
        state['status'] = 'RUNNING'; save()
        plans = {} if single else {r['cell_id']: r for r in plan['cells']}
        def reserve(cell, kind, rid, population, unresolved):
            verify_code()
            require(not catalog_only or kind == 'catalog', 'CATALOG_ONLY_NO_OWNERS')
            require(continue_catalog is None or kind == 'owners', 'CONTINUATION_NO_CATALOG_REGENERATION')
            require(rid not in {r['request_id'] for r in state['reservations']}, 'UNKNOWN_RESERVATION_NO_REPLAY')
            rows = [r for r in state['reservations'] if r['cell_id'] == cell['cell_id']]
            paired = cell['candidate'] in ('A', 'B')
            limit = plans[cell['subject'] + '__' + cell['candidate']]['live_start_allowance'] if paired else population + (2 if check is not None and not pilot else 1)
            require(len(rows) < limit and len(state['reservations']) < state['generation_envelope'], 'TASK31_PROGRESS_ALLOWANCE')
            if check is not None:
                catalog_limit=1 if pilot else 2
                require((kind=='catalog' and len(rows)<catalog_limit and all(r['kind']=='catalog' for r in rows)) or
                        (kind=='owners' and rows and unresolved>0 and sum(r['kind']=='owners' for r in rows)<population), 'CHECK_ONE_REVIEW_NO_RETRY')
            else:
                require(kind == 'owners' and unresolved > 0 if paired else
                        (kind == 'catalog' and not rows) or (kind == 'owners' and rows and unresolved > 0), 'TASK31_NO_PAIRED_CATALOG_OR_RETRY')
            state['reservations'].append(dict(cell_id=cell['cell_id'], subject=cell['subject'], candidate=cell['candidate'],
                         request_id=rid, kind=kind, unresolved=unresolved, cell_limit=limit, reserved_at=time.time(),
                         seed=cell['seed'], profile=profile, source_edition=code['edition']))
            save(); store.put(f"reservations/{len(state['reservations']):04d}.json", state['reservations'][-1], True)
        def construct(name, candidate, seed, reuse=None):
            cid = name + '__' + candidate
            cell = dict(cell_id='task31__' + cid, subject=name, candidate=candidate, seed=seed)
            if single:
                cell.update(profile=profile, source_edition=code['edition'])
            if check is not None:cell['cell_id']='task38__'+cid
            if profile == evidence_first_profile:cell['cell_id']='task41__'+cid
            child = s.Store(work / 'candidates' / cid, None if durable is None else durable / 'candidates' / cid)
            state['phase'] = cid; save()
            if parent is not None:child.put('SAVED_DRAFT.json',parent['draft'],True)
            result = p.construct(child, evidence[name], views[name], cell, resources, model_guard, accounting,
                                 client, native, reserve, policy=policy, reuse=reuse,
                                 catalog_input=parent['draft']['catalog_record'] if parent is not None else None,
                                 catalog_only=catalog_only, continue_catalog=continue_catalog)
            state['candidates'][cid] = {k: v for k, v in result.items() if k not in ('final', 'calls', 'batch_validity')}
            save(); print('CANDIDATE', cid, result['status'], flush=True)
            return o.checked_final(result['final'], evidence[name]) if result.get('final_valid') else None
        def deliver(name, cid, candidate, final, allow_reuse):
            if final is None: return
            require(not catalog_only, 'CATALOG_ONLY_NO_DELIVERY')
            cell = dict(subject=name, cell_id=cid, candidate=candidate, seed=seed if fresh else p.SEEDS.get(candidate, 1730))
            if single:
                cell.update(profile=profile, source_edition=code['edition'])
            if state['cells'].get(cid, {}).get('delivered'): return
            state['cells'].setdefault(cid, dict(cell=cell, status='SELECTED', delivered=False))
            store.put('cells/' + cid + '/SELECTED.json', final, True); save()
            try:
                if allow_reuse and reused_delivery(source, store, cell, final, evidence[name]):
                    state['cells'][cid].update(status='DELIVERED_REUSED_EVIDENCE', delivered=True, new_bind=False, new_evaluation=False)
                else:
                    adapter.evaluate_once(store, cell, final, state)
                    support = o.metric_support(store.get('cells/' + cid + '/evaluation/RAW.json'), final['score'],
                                               final['independent_arithmetic'], len(evidence[name]['components']))
                    store.put('cells/' + cid + '/evaluation/SUPPORT.json', support, True)
                    state['cells'][cid].update(status='DELIVERED', delivered=True, new_bind=True, new_evaluation=True)
            except Exception as exc:
                state['cells'][cid].update(status='DELIVERY_INCOMPLETE', failure=repr(exc), traceback=traceback.format_exc())
                if any(k in str(exc) for k in ('CONSUMER_EXACT_OWNERSHIP', 'RAW_FULL_METRIC_EQUALITY', 'METRIC_SUPPORT', 'REUSED_')):
                    raise p.SharedIntegrity(str(exc)) from exc
            save(); adapter.sync_extra(store)
            print('DELIVERY', cid, state['cells'][cid]['status'], flush=True)
        # One fresh observation is kept outside the twenty conditional candidates.
        fresh_name = subject if single else 'jpetstore'
        candidate_name='checked' if pilot else 'fresh'
        fresh_final = construct(fresh_name, candidate_name, seed)
        result_id=fresh_name+'__'+candidate_name
        if pilot and state['candidates'][result_id].get('parent_result_reused'):
            state['cells'][result_id]=dict(status=state['candidates'][result_id]['status'],delivered=False,
                reused_parent=True,parent_result_available=True,new_bind=False,new_evaluation=False,reference=parent['reference'])
            save()
        else:deliver(fresh_name,result_id,candidate_name,fresh_final,False)
        if not single:
            for name in SUBJECTS:
                finals = {}
                for candidate, seed in p.SEEDS.items():
                    reuse = replay.PrefixReuse(source, plans[name + '__' + candidate], native, identity['identity'])
                    finals[candidate] = construct(name, candidate, seed, reuse)
                selection = o.choose(finals['A'], finals['B'])
                selection.update(subject=name, historical_three_metric_shadow=p.choose(finals['A'], finals['B']),
                                 agreement=p.agreement(finals['A'], finals['B']))
                state['selections'][name] = selection
                store.put('selections/' + name + '.json', selection, True); save()
                selected = selection['selected']
                if selected is not None: deliver(name, name + '__selected', selected, finals[selected], True)
            if fresh_final is not None and (work / 'candidates/jpetstore__A/FINAL.json').exists():
                store.put('FRESH_REPRODUCIBILITY.json', dict(interpretation='One replay-free observation; equality is not required',
                          agreement=p.agreement(fresh_final, read(work / 'candidates/jpetstore__A/FINAL.json'))), True)
        state['status'] = 'CATALOG_ONLY_COMPLETE' if catalog_only else 'COMPLETE'
    except KeyboardInterrupt:
        state.update(status='INTERRUPTED', failure='Resume authenticates captured returns; unknown calls are never resent')
    except Exception as exc:
        state.update(status='SHARED_OR_SETUP_FAILURE', failure=repr(exc), traceback=traceback.format_exc())
    finally:
        state['ended'] = time.time(); save(); adapter.sync_extra(store)
        if resources is not None:
            resources.close(); state['resources_released'] = True
        save()
        adapter.sync_extra(store)
    return inspect(work)


def inspect(work):
    root = Path(work); state = read(root / 'CAMPAIGN.json')
    starts = sum(read(f)['kind'] == 'transport_start' for f in root.glob('candidates/*/calls/*/events/*.json'))
    return dict(status=state['status'], phase=state.get('phase'), failure=state.get('failure'),
                complete_candidates=sum(v.get('final_valid', False) for v in state['candidates'].values()),
                delivered=sum(v.get('delivered', False) for v in state['cells'].values()), actual_new_model_starts=starts,
                historical_calls_reused=len(list(root.glob('candidates/*/calls/*/REUSE.json'))),
                binds=len(state['binds']), evaluations=len(state['evaluations']),
                generation_envelope=state.get('generation_envelope'), resources_released=state.get('resources_released'),
                provisioning_invocations=provisioning.saved(root))
