"""Two independent paged Qwen candidates, stable selection, and exact delivery."""
import collections
import json
import time
import traceback
import uuid
from pathlib import Path

from .binding import HERE, BASE, SUBJECTS, raw, read, sha, require, verify_code, authenticate_input
from . import adapter, guard, paged_io as io, paged_evidence as ev, paged_runner, quality, stability as s
from .completion import known_full_return

PROFILE = 'B6_Q25_PRACTICAL_TWO_CANDIDATE_V1'
SEEDS = {'A': 1730, 'B': 2718}
PRIMARY = ('SM', 'Static_ICP', 'IFN')


class SharedIntegrity(ValueError):
    """A model, authenticated input, or scorer fault stops affected work."""


def choose(a, b):
    """Choose a recorded complete map; never propose or combine memberships."""
    valid = {k: v for k, v in [('A', a), ('B', b)] if v is not None}
    result = dict(selected=None, reason='NO_VALID_COMPLETE_CANDIDATE', EPS=quality.EPS)
    if not valid:
        return result
    if len(valid) == 1:
        return dict(result, selected=next(iter(valid)), reason='ONLY_VALID_COMPLETE_CANDIDATE')
    if s.direct.partition_key(a['owners']) == s.direct.partition_key(b['owners']):
        return dict(result, selected='A', reason='CANONICALLY_IDENTICAL_STABLE_A', duplicate=True)
    x, y = a['score'], b['score']
    delta = {k: y[k] - x[k] for k in ('SM', 'Static_ICP', 'IFN', 'R', 'K')}
    eps = quality.EPS
    b_dom = delta['SM'] >= -eps and delta['Static_ICP'] <= eps and delta['IFN'] <= eps and (
        delta['SM'] > eps or delta['Static_ICP'] < -eps or delta['IFN'] < -eps)
    a_dom = delta['SM'] <= eps and delta['Static_ICP'] >= -eps and delta['IFN'] >= -eps and (
        delta['SM'] < -eps or delta['Static_ICP'] > eps or delta['IFN'] > eps)
    denominator_only = (b_dom and abs(delta['SM']) <= eps and abs(delta['Static_ICP']) <= eps
                        and delta['IFN'] < -eps and delta['K'] > 0 and delta['R'] >= 0)
    reason = ('IFN_DENOMINATOR_ONLY' if denominator_only else 'PARETO_DOMINATES_A' if b_dom
              else 'PARETO_DOMINATES_B' if a_dom else 'TRADEOFF_NO_UNIQUE_WINNER')
    return dict(result, selected='B' if b_dom and not denominator_only else 'A', reason=reason,
                B_minus_A=delta, equal_within_tolerance=all(abs(delta[k]) <= eps for k in PRIMARY))


def agreement(a, b):
    """Relabel-invariant pair agreement and adjusted Rand index."""
    if a is None or b is None:
        return None
    x, y = a['owners'], b['owners']
    require(set(x) == set(y), 'AGREEMENT_POPULATION')
    count = lambda n: n * (n - 1) // 2
    total = count(len(x))
    both = sum(count(n) for n in collections.Counter((x[h], y[h]) for h in x).values())
    left = sum(count(n) for n in collections.Counter(x.values()).values())
    right = sum(count(n) for n in collections.Counter(y.values()).values())
    expected = left * right / total
    denominator = (left + right) / 2 - expected
    return dict(pair_agreement=(total - left - right + 2 * both) / total,
                adjusted_rand_index=(both - expected) / denominator if denominator else 1.,
                canonically_identical=s.direct.partition_key(x) == s.direct.partition_key(y))


def checked_final(final, e):
    score, audit = quality.measured(quality.state_of(final), e)
    require(final['score'] == score and final['independent_arithmetic'] == audit, 'SAVED_SCORE_CHANGED')
    require(final['assignment'] == s.direct.membership(final['owners'], e), 'SAVED_ASSIGNMENT_CHANGED')
    require(final['partition_sha256'] == sha(raw(s.direct.partition_key(final['owners']))), 'SAVED_PARTITION_CHANGED')
    return final


def authenticated_return(store, label, req, p, e, cell):
    """Read a durable completed response without touching the provider."""
    require(store.exists(label + '/RECEIVED.json'), 'UNKNOWN_DISPATCH_NO_REPLAY')
    r = store.get(label + '/RECEIVED.json')
    reservation = store.get(label + '/RESERVED.json')
    guard.identity(r['model_identity'], 'TASK30_SAVED_RESPONSE')
    expected = dict(source_id=cell['cell_id'] + ':' + label + ':' + req.kind, kind=req.kind,
                    request_sha256=req.binding, parent_sha256=sha(raw(p)), input_sha256=sha(raw(e)),
                    model_identity=r['model_identity'])
    require(all(r.get(k) == v == reservation.get(k) for k, v in expected.items()), 'SAVED_RESPONSE_BINDING')
    require(store.get(label + '/REQUEST.json') == req.payload, 'SAVED_REQUEST_CHANGED')
    if r['content'] is not None:
        body = r['content'].encode()
        if store.exists(label + '/RAW_RESPONSE.txt'):
            require((store.root / label / 'RAW_RESPONSE.txt').read_bytes() == body, 'SAVED_RAW_CHANGED')
        else:
            store.bytes(label + '/RAW_RESPONSE.txt', body, True)
    return r


def construct(store, e, view, cell, resources, model_guard, accounting, client, native, reserve_one,
              policy=None, reuse=None, catalog_input=None, catalog_only=False, continue_catalog=None):
    """Replay saved pages first, then dispatch only a genuinely unstarted page."""
    # Explicit opt-in seams; the historical path keeps its original components.
    io = policy.io if policy else globals()['io']
    ev = policy.ev if policy else globals()['ev']
    check_final = policy.checked_final if policy else checked_final
    finalize = policy.finalize if policy else paged_runner.finalize_ownership
    old = store.get('INIT.json') if store.exists('INIT.json') else None
    if old and policy and hasattr(policy, 'authenticate_catalog'):
        policy.authenticate_catalog(store, e, view, cell, accounting, native, required=old.get('catalog_valid', False))
    require(not (catalog_only and continue_catalog is not None), 'CATALOG_STAGE_CONFLICT')
    if catalog_only or continue_catalog is not None:
        require(policy is not None and hasattr(policy, 'authenticate_catalog') and reuse is None
                and catalog_input is None, 'AUTHENTICATED_CATALOG_STAGE_REQUIRED')
    if continue_catalog is not None:
        require(old is not None and old.get('catalog_valid') and
                sha(raw(store.get('CATALOG.json'))) == continue_catalog, 'SAVED_CONTINUATION_CATALOG_CHANGED')
        capture = dict(catalog_sha256=continue_catalog, support_sha256=sha(raw(store.get('CATALOG_SUPPORT.json'))),
                       cell=cell, provenance='GENERATED_THIS_TASK_CATALOG_CONTINUED')
        if not store.exists('CATALOG_CONTINUATION.json'):
            require(old['status'] == 'CATALOG_ONLY' and not old.get('final_valid') and
                    all(row['kind'] == 'catalog' for row in old['calls']) and
                    not store.get('CHECKPOINT.json')['owners'], 'EMPTY_OWNER_CONTINUATION_REQUIRED')
            store.put('CATALOG_CONTINUATION.json', capture, True)
        else:
            require(store.get('CATALOG_CONTINUATION.json') == capture, 'SAVED_CONTINUATION_CHANGED')
    if old and old['status'] not in ('RUNNING', 'INTERRUPTED') and not (
            old['status'] == 'CATALOG_ONLY' and continue_catalog is not None):
        if old.get('final_valid'):
            check_final(old['final'], e)
        return old
    out = old or dict(cell=cell, status='RUNNING', started=time.time(), calls=[], catalog_valid=False,
                      final_valid=False, assigned=0, unresolved=len(e['components']), batch_validity=[])
    out['status'] = 'RUNNING'
    p = None
    manifests = []
    cursor = 0
    seed = cell['seed']
    def save():
        store.put('INIT.json', out)
    def call(req, kind, question=None, exposure=None, reductions=None):
        nonlocal cursor
        label = f'calls/{cursor:03d}'
        cursor += 1
        sid = cell['cell_id'] + ':' + label + ':' + kind
        if reuse is not None:
            r = reuse(store, label, req, p, e, cell)
            if r is not None:
                row = dict(source_id=r['source_id'], kind=kind, label=label, physical_starts=0,
                           returned=True, status=r['status'], historical_reuse=True,
                           classification='CATALOG_CHOICE' if question is None else question['classification'])
                if row not in out['calls']:
                    out['calls'].append(row)
                save()
                return label, r
        if store.exists(label + '/RESERVED.json'):
            r = authenticated_return(store, label, req, p, e, cell)
            row = next((r for r in out['calls'] if r['source_id'] == sid), None)
            if row is None:
                row = dict(source_id=sid, kind=kind, label=label)
                out['calls'].append(row)
            starts = [x for x in (store.root / label / 'events').glob('*.json') if read(x)['kind'] == 'transport_start']
            row.update(physical_starts=len(starts), returned=True, status=r['status'], saved_replay=True)
            save()
            return label, r
        require(len(out['calls']) == cursor - 1, 'CALL_SEQUENCE_CHANGED')
        before = model_guard.live()
        paged_runner.serving(resources, req.payload, store, label)
        store.put(label + '/REQUEST.json', req.payload, True)
        store.put(label + '/CAPACITY.json', req.receipt, True)
        store.bytes(label + '/compiled.gbnf', req.grammar, True)
        if kind == 'owners':
            ev.check_page(view, p, question, req.payload, exposure, seed)
            for name, value in [('PARENT', p), ('QUESTION', question), ('EXPOSURE', exposure), ('BATCH_SIZING', reductions)]:
                store.put(label + '/' + name + '.json', value, True)
        binding = dict(source_id=sid, kind=kind, request_sha256=req.binding, parent_sha256=sha(raw(p)),
                       input_sha256=sha(raw(e)), model_identity=before['identity'])
        reserve_one(cell, kind, sid, len(e['components']), 0 if p is None else len(p['unresolved']))
        store.put(label + '/RESERVED.json', dict(binding, time=time.time()), True)
        row = dict(source_id=sid, kind=kind, label=label, physical_starts=0, returned=False,
                   status='RESERVED', started=time.time(), events=0,
                   classification='CATALOG_CHOICE' if question is None else question['classification'])
        out['calls'].append(row)
        save()
        def event(event_kind, **data):
            if event_kind == 'transport_start':
                require(row['physical_starts'] == 0 and data['payload'] == req.payload, 'ONE_EXACT_DISPATCH')
                row['physical_starts'] = 1
            row['events'] += 1
            store.put(label + f"/events/{row['events']:03d}.json", dict(kind=event_kind, data=data), True)
            save()
        result = client.complete(req, sid, event, expected_digest=guard.lock()['model_manifest_digest'])
        r = dict(binding, content=result.content, details=result.details, usable=result.usable,
                 status=result.status, terminal_failure=result.terminal_failure)
        store.put(label + '/RECEIVED.json', r, True)
        if result.content is not None:
            store.bytes(label + '/RAW_RESPONSE.txt', result.content.encode(), True)
        row.update(returned=True, status=result.status, ended=time.time(), wall_seconds=time.time() - row['started'])
        save()
        after = model_guard.live()
        store.put(label + '/AFTER_MODEL.json', after, True)
        require(before['identity'] == after['identity'], 'MODEL_CHANGED_DURING_CALL')
        return label, r
    def usable(r, req):
        if r['details'].get('identity_failure') or r['status'] in ('reported_model_mismatch', 'input_integrity_failure'):
            raise SharedIntegrity('PROVIDER_INPUT_MODEL_INTEGRITY:' + r['status'])
        if not known_full_return(r) or not r['usable'] or r['terminal_failure']:
            out.update(status=req.kind.upper() + '_' + r['status'].upper(), failure=r['status'])
            return False
        require(native.accepts(req.grammar, r['content']), 'UNSAFE_NATIVE_RESPONSE')
        return True
    save()
    try:
        if catalog_input is None:
            req = io.Request(ev.catalog_request(view, seed), 'catalog', accounting, native, seed)
            label, r = call(req, 'catalog')
            if not usable(r, req):
                return out
            if policy and hasattr(policy, 'decode_catalog'):
                cat, support = policy.decode_catalog(io.parse(r['content']), e, req, r, cell)
                record_prefix = getattr(policy, 'catalog_record_prefix', '')
                store.put(record_prefix + 'CATALOG_SUPPORT.json', support, True)
                if hasattr(policy, 'catalog_records'):
                    for name, record in policy.catalog_records(support).items():
                        store.put(record_prefix + name, record, True)
            else:
                cat = io.catalog(io.parse(r['content']))
            catalog_record = dict(catalog=cat, source_id=r['source_id'], raw_sha256=sha(r['content'].encode()))
        else:
            require(reuse is None and policy is not None, 'CATALOG_CONDITIONING_NO_OWNER_REUSE')
            cat = io.catalog(dict(services=[{k: row[k] for k in ('name', 'responsibility')}
                                           for row in catalog_input['catalog']]))
            require(cat == catalog_input['catalog'], 'CONDITIONED_CATALOG_ORDINALS')
            catalog_record = catalog_input
        if policy and hasattr(policy, 'catalog_check'):
            catalog_record, review = policy.catalog_check(store, e, view, cell, catalog_record,
                call, usable, accounting, native, saved_draft=catalog_input is not None)
            cat = catalog_record['catalog']
            out['catalog_check'] = review
            if catalog_input is not None and not review['effective_changed']:
                out.update(status=review['status'], catalog_valid=True, K=len(cat),
                           parent_result_reused=True, fresh_owner_construction=False)
                store.put('CATALOG.json', catalog_record, True)
                return out
            out.update(status='RUNNING', fresh_owner_construction=True)
        p = io.initial(cat, e)
        out.update(catalog_valid=True, K=len(cat), K_provenance=catalog_record['source_id'])
        store.put('CATALOG.json', catalog_record, True)
        if not store.exists('CHECKPOINT.json'):
            store.put('CHECKPOINT.json', p)
        if catalog_only:
            out.update(status='CATALOG_ONLY', catalog_capture_sha256=sha(raw(catalog_record)),
                       measurement='PLAN_OBSERVATION_ONLY', fresh_owner_construction=False)
            return out
        if continue_catalog is not None:
            out.update(catalog_provenance='GENERATED_THIS_TASK_CATALOG_CONTINUED', fresh_owner_construction=True)
        # During replay do not overwrite a later durable checkpoint with an earlier state.
        while p['unresolved']:
            extra_catalog = int(bool(policy and hasattr(policy, 'catalog_check') and catalog_input is None))
            require(cursor <= len(e['components']) + extra_catalog, 'PROGRESS_DERIVED_ENVELOPE')
            req, q, exposure, reductions = ev.fitted(view, p, e, accounting, native, seed)
            label, r = call(req, 'owners', q, exposure, reductions)
            if not usable(r, req):
                return out
            previous = len(p['unresolved'])
            p = io.commit(store, label, p, e, q, r, r['model_identity'], req.binding, native, req.grammar)
            require(len(p['unresolved']) < previous, 'NO_OWNER_PROGRESS')
            manifests.append(exposure)
            batch = dict(label=label, valid=True, handles=q['handles'], classification=q['classification'])
            if batch not in out['batch_validity']:
                out['batch_validity'].append(batch)
            out.update(assigned=len(p['owners']), unresolved=len(p['unresolved']))
            save()
            print('PAGE', cell['subject'], cell['candidate'], cursor, len(p['owners']), len(p['unresolved']), flush=True)
        final, proof = finalize(store, e, view, p, manifests, sha(r['content'].encode()), out['K_provenance'])
        out.update(status=('COMPLETE_FRESH_OWNERS_REUSED_CATALOG' if catalog_input is not None else
                           'COMPLETE_CONDITIONAL_MAP' if reuse is not None else 'COMPLETE_FRESH_MAP'),
                   final_valid=True, final=final, exposure=proof, measurement='HOST_SCORED')
    except (guard.ModelBlocked, SharedIntegrity) as exc:
        out.update(status='SHARED_INTEGRITY_FAILURE', failure=repr(exc), traceback=traceback.format_exc())
        raise
    except KeyboardInterrupt:
        out.update(status='INTERRUPTED', failure='Interrupted; saved returns may be reprocessed without dispatch')
        raise
    except Exception as exc:
        text = str(exc)
        shared = any(marker in text for marker in ('INDEPENDENT_METRIC_CONTRACT', 'SAVED_', 'RECEIPT_', 'MODEL_CHANGED', 'ORIGINAL_FINAL_VALIDATOR', 'INCOMPLETE_EXPOSURE', 'PAGE_EXPOSURE', 'NO_OWNER_PROGRESS'))
        out.update(status='SHARED_INTEGRITY_FAILURE' if shared else 'UNKNOWN_DISPATCH_NO_REPLAY' if 'UNKNOWN_DISPATCH' in text else
                   'PAGE_CAPACITY_BLOCKED' if isinstance(exc, io.CapacityBlocked) else 'CANDIDATE_FAILED',
                   failure=repr(exc), traceback=traceback.format_exc())
        if shared:
            raise SharedIntegrity(text) from exc
    finally:
        out['ended'] = time.time()
        out['construction_wall_seconds'] = out['ended'] - out['started']
        save()
        store.put('EXPOSURE_PARTIAL.json', ev.union(view, manifests, False))
    return out


def run(work=None, durable=None, subject=None, resume=False):
    code = verify_code()
    method = read(HERE / 'PRACTICAL30_METHOD.json')
    require(method['profile'] == PROFILE and method['seeds'] == SEEDS, 'TASK30_METHOD')
    subjects = [subject] if subject else list(SUBJECTS)
    require(all(n in SUBJECTS for n in subjects), 'UNREGISTERED_SUBJECT')
    work = Path(work) if work else Path.cwd() / ('b6-practical-' + uuid.uuid4().hex[:12])
    durable = Path(durable) if durable else None
    if durable is not None:
        require(work.resolve() != durable.resolve(), 'DISTINCT_LOCAL_DURABLE_ROOTS')
    store = s.Store(work, durable)
    if resume:
        require(store.exists('CAMPAIGN.json'), 'RESUME_REQUIRES_EXISTING_CAMPAIGN')
        state = store.get('CAMPAIGN.json')
        require(state['source'] == code and state['subjects'] == subjects and state['profile'] == PROFILE, 'RESUME_EDITION_OR_SCOPE_CHANGED')
        if state['status'] == 'COMPLETE':
            return inspect(work)
    else:
        require(not work.exists() and (durable is None or not (durable / 'CAMPAIGN.json').exists()), 'FRESH_OUTPUT_REQUIRED_USE_RESUME')
        state = dict(profile=PROFILE, status='PREPARING', source=code, subjects=subjects, cells={}, candidates={}, selections={},
                     reservations=[], binds=[], evaluations=[], endpoint_limit=len(subjects), started=time.time(),
                     CPU_ownership_optimizer=0, R2_starts=0, resources_released=False)
    def save():
        store.put('CAMPAIGN.json', state)
    store.put('METHOD.json', method, True)
    store.bytes('EDITION.json', (HERE / 'EDITION.json').read_bytes(), True)
    save()
    resources = None
    try:
        evidence, views = {}, {}
        for name in subjects:
            e, item = authenticate_input(name)
            s.supported(e)
            require(len(e['components']) == method['populations'][name], 'INPUT_POPULATION_CHANGED')
            evidence[name], views[name] = e, ev.prepare(e)
            store.put('inputs/' + name + '/AUTHENTICATED.json', item, True)
            store.put('inputs/' + name + '/EVIDENCE.json', e, True)
            store.put('inputs/' + name + '/VIEW.json', views[name], True)
        state['generation_envelope'] = sum(2 * (len(evidence[n]['components']) + 1) for n in subjects)
        resources, model_guard, accounting, client, oldnative, identity = adapter.provider(work.parent / (work.name + '-runtime-cache'), work / 'infrastructure')
        require(client.settings.max_retries == 0, 'NO_HIDDEN_RETRY')
        native = io.Native(accounting, oldnative.converter)
        store.put('runtime-starts/' + uuid.uuid4().hex + '.json', identity, True)
        # Reuse the unchanged grammar qualification; actual requests compile and reconcile at use.
        require(read(HERE / 'PAGED_FOCUSED_QUALIFICATION.json')['status'] == 'PASS', 'PAGED_QUALIFICATION_REQUIRED')
        store.put('TOKENIZER.json', dict(identity=accounting.identity, calibrations=accounting.calibrations), True)
        state['status'] = 'RUNNING'
        save()
        def reserve_one(cell, kind, rid, population, unresolved):
            require(rid not in {r['request_id'] for r in state['reservations']}, 'UNKNOWN_RESERVATION_NO_REPLAY')
            rows = [r for r in state['reservations'] if r['cell_id'] == cell['cell_id']]
            require(len(rows) < population + 1 and len(state['reservations']) < state['generation_envelope'], 'PROGRESS_DERIVED_ENVELOPE')
            require((kind == 'catalog' and not rows) or (kind == 'owners' and rows and unresolved > 0), 'REQUEST_PROGRESS_ORDER')
            row = dict(cell_id=cell['cell_id'], subject=cell['subject'], candidate=cell['candidate'], kind=kind,
                       request_id=rid, reserved_at=time.time(), unresolved=unresolved,
                       remaining_construction_allowance=unresolved if kind == 'owners' else population + 1)
            state['reservations'].append(row)
            save()
            store.put(f"reservations/{len(state['reservations']):04d}.json", row, True)
        for name in subjects:
            e, view = evidence[name], views[name]
            selected_cid = name + '__selected'
            if state['cells'].get(selected_cid, {}).get('status') == 'DELIVERED':
                continue
            finals = {}
            for candidate, seed in SEEDS.items():
                cell = dict(subject=name, candidate=candidate, seed=seed, cell_id=name + '__' + candidate)
                state['phase'] = 'CANDIDATE_' + candidate
                save()
                child = s.Store(work / 'candidates' / cell['cell_id'], None if durable is None else durable / 'candidates' / cell['cell_id'])
                outcome = construct(child, e, view, cell, resources, model_guard, accounting, client, native, reserve_one)
                state['candidates'][cell['cell_id']] = {k: v for k, v in outcome.items() if k not in ('final', 'calls', 'batch_validity')}
                finals[candidate] = checked_final(outcome['final'], e) if outcome.get('final_valid') else None
                save()
                print('CANDIDATE', name, candidate, outcome['status'], flush=True)
            selection = choose(finals['A'], finals['B'])
            selection.update(subject=name, agreement=agreement(finals['A'], finals['B']),
                             candidates={k: None if f is None else dict(K=f['score']['K'], partition_sha256=f['partition_sha256'], score=f['score'], measurement='HOST_SCORED') for k, f in finals.items()})
            state['selections'][name] = selection
            store.put('selections/' + name + '.json', selection, True)
            if selection['selected'] is None:
                state['cells'][selected_cid] = dict(status='GENERATION_FAILED', delivered=False)
                save()
                continue
            final = finals[selection['selected']]
            cell = dict(subject=name, cell_id=selected_cid, candidate=selection['selected'], seed=SEEDS[selection['selected']])
            state['cells'].setdefault(selected_cid, dict(cell=cell, status='SELECTED', delivered=False, final_valid=True))
            state['phase'] = 'SELECTED'
            store.put('cells/' + selected_cid + '/SELECTED.json', final, True)
            save()
            try:
                adapter.evaluate_once(store, cell, final, state)
                payload = store.get('cells/' + selected_cid + '/evaluation/RAW.json')
                support = quality.metric_support(payload, final['score'], final['independent_arithmetic'], len(e['components']))
                store.put('cells/' + selected_cid + '/evaluation/SUPPORT.json', support, True)
                state['cells'][selected_cid].update(status='DELIVERED', delivered=True)
            except Exception as exc:
                state['cells'][selected_cid].update(status='DELIVERY_INCOMPLETE', failure=repr(exc), traceback=traceback.format_exc())
                if any(k in str(exc) for k in ('CONSUMER_EXACT_OWNERSHIP', 'RAW_FULL_METRIC_EQUALITY', 'METRIC_SUPPORT')):
                    raise SharedIntegrity(str(exc)) from exc
            save()
            adapter.sync_extra(store)
            print('DELIVERY', name, selection['selected'], selection['reason'], state['cells'][selected_cid]['status'], flush=True)
        state['status'] = 'COMPLETE'
    except KeyboardInterrupt:
        state.update(status='INTERRUPTED', failure='Interrupted; resume authenticates saved work and never repeats an ambiguous dispatch')
    except Exception as exc:
        state.update(status='SHARED_OR_SETUP_FAILURE', failure=repr(exc), traceback=traceback.format_exc())
    finally:
        state['ended'] = time.time()
        save()
        adapter.sync_extra(store)
        # Close only this owned provider after all existing outputs have durable readback.
        if resources is not None:
            resources.close()
            state['resources_released'] = True
        save()
    return inspect(work)


def inspect(work):
    """Saved-only inspection; never calls provider, consumer, or evaluator."""
    work = Path(work)
    state = read(work / 'CAMPAIGN.json')
    rows = []
    for subject in state['subjects']:
        for candidate, seed in SEEDS.items():
            root = work / 'candidates' / (subject + '__' + candidate)
            init = read(root / 'INIT.json') if (root / 'INIT.json').exists() else {}
            if init.get('final_valid'):
                checked_final(init['final'], read(work / 'inputs' / subject / 'EVIDENCE.json'))
            events = [read(p) for p in root.glob('calls/*/events/*.json')]
            calls = [read(p) for p in root.glob('calls/*/RECEIVED.json')]
            usages = [r['details'].get('usage') or {} for r in calls]
            total = lambda key: sum(u[key] for u in usages) if usages and all(u.get(key) is not None for u in usages) else None
            score = init.get('final', {}).get('score', {})
            rows.append(dict(subject=subject, row='CANDIDATE_' + candidate, seed=seed, status=init.get('status', 'UNSTARTED'),
                             catalog_status=calls[0]['status'] if calls else None, catalog_valid=init.get('catalog_valid', False),
                             N=read(HERE / 'PRACTICAL30_METHOD.json')['populations'][subject], K=init.get('K'),
                             **{k: score.get(k) for k in ('SM', 'Static_ICP', 'IFN', 'R', 'B', 'T', 'sizes')},
                             model_starts=sum(e['kind'] == 'transport_start' for e in events), returned_calls=len(calls),
                             input_tokens=total('prompt_eval_count'), output_tokens=total('eval_count'),
                             construction_wall_seconds=init.get('construction_wall_seconds'),
                             request_wall_seconds=sum(e['data']['duration_seconds'] for e in events if e['kind'] == 'transport_result'),
                             assigned=init.get('assigned'), unresolved=init.get('unresolved'),
                             partition_sha256=init.get('final', {}).get('partition_sha256'), failure=init.get('failure'),
                             measurement='HOST_SCORED' if init.get('final_valid') else None))
        selected = state.get('selections', {}).get(subject, {})
        cell = state.get('cells', {}).get(subject + '__selected', {})
        score = (selected.get('candidates', {}).get(selected.get('selected')) or {}).get('score', {})
        rows.append(dict(subject=subject, row='SELECTION', status=cell.get('status', 'UNSTARTED'),
                         selected=selected.get('selected'), selection_reason=selected.get('reason'), delivered=cell.get('delivered', False),
                         N=read(HERE / 'PRACTICAL30_METHOD.json')['populations'][subject],
                         **{k: score.get(k) for k in ('K', 'SM', 'Static_ICP', 'IFN', 'R', 'B', 'T', 'sizes')},
                         measurement='FULL_EVALUATED' if cell.get('delivered') else 'HOST_SCORED' if score else None,
                         failure=cell.get('failure'), agreement=selected.get('agreement')))
    return dict(profile=PROFILE, status=state['status'], work=str(work), rows=rows,
                candidate_complete=sum(r['status'] == 'COMPLETE_FRESH_MAP' for r in rows),
                delivered=sum(r.get('delivered', False) for r in rows), model_starts=sum(r.get('model_starts', 0) for r in rows),
                binds=len(state['binds']), evaluations=len(state['evaluations']), failure=state.get('failure'),
                resources_released=state.get('resources_released'), selections=state.get('selections', {}))
