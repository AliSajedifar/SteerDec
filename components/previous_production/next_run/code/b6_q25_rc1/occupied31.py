"""Opt-in occupied-K feasibility and five-column conservative selection.

The historical prompt renderer, transport, scorer, and consumer are unchanged.
Only empty catalog rows may be removed; model-authored co-membership is immutable.
"""
import copy
import math
import sys
from types import SimpleNamespace

from .binding import raw, sha, require
from . import paged_io as legacy, paged_evidence as evidence, practical30, quality, stability as s

PROFILE = 'B6_Q25_OCCUPIED_K_V1'
PRIMARY = ('SM', 'Static_ICP', 'IFN', 'NED_5_20', 'NED_R')
NED_IDS = {'NED_5_20': 'NED_entity_5_20_v1', 'NED_R': 'NED_relative_entity_mass_eps0p5_v1'}


def __getattr__(name):
    return getattr(legacy, name)


def validate(p, e):
    s.supported(e)
    require(type(p) is dict and set(p) == {'catalog', 'owners', 'unresolved', 'version'}, 'PARTIAL_FIELDS')
    require(legacy.catalog(dict(services=[{k: r[k] for k in ('name', 'responsibility')}
                                         for r in p['catalog']])) == p['catalog'], 'CATALOG_ORDINAL_IDS')
    require(type(p['owners']) is dict and type(p['unresolved']) is list, 'PARTIAL_TYPES')
    require(type(p['version']) is int and p['version'] >= 0, 'PARTIAL_VERSION')
    require(p['unresolved'] == sorted(set(e['components']) - set(p['owners']))
            and set(p['owners']) <= set(e['components']), 'EXACT_PARTIAL_COVERAGE')
    loads = s.loads(p)
    cap, U = e['constraints']['max_mass'], len(p['unresolved'])
    F = max(0, 3 - sum(n > 0 for n in loads.values()))
    require(set(p['owners'].values()) <= set(loads) and all(0 <= n <= cap for n in loads.values()), 'PARTIAL_CAPACITY_DOMAIN')
    require(U >= F and sum(cap - n for n in loads.values()) >= U, 'PARTIAL_EXTENDABILITY')
    return loads


def initial(cat, e):
    p = dict(catalog=cat, owners={}, unresolved=sorted(e['components']), version=0)
    validate(p, e)
    return p


def question(p, e, maximum=8):
    loads = validate(p, e)
    U, cap = len(p['unresolved']), e['constraints']['max_mass']
    F = max(0, 3 - sum(n > 0 for n in loads.values()))
    require(type(maximum) is int and 1 <= maximum <= 8, 'BATCH_BOUND')
    if U == 0:
        return None
    floor = U == F and F > 0
    destinations = [sid for sid, n in loads.items() if n == 0] if floor else [sid for sid, n in loads.items() if n < cap]
    require(bool(destinations), 'NO_CAPACITY')
    b = 1 if floor else min(8, maximum, U - F, min(cap - loads[sid] for sid in destinations))
    require(b >= 1, 'NO_PROGRESS')
    return dict(handles=p['unresolved'][:b], destinations=destinations, U=U, F=F,
                E=sum(n == 0 for n in loads.values()), loads=loads, batch_size=b,
                classification='UNIQUE_LEGAL_DESTINATION' if len(destinations) == 1 else
                'MODEL_CHOICE_FLOOR_EMPTY' if floor else 'MODEL_CHOICE_ORDINARY', floor_mode=floor)


def apply(p, e, q, action, parent):
    require(sha(raw(p)) == parent, 'STALE_PARENT')
    require(q == question(p, e, q['batch_size']), 'QUESTION_BINDING')
    require(type(action) is dict and set(action) == set(q['handles']), 'EXACT_OWNER_KEYS')
    require(all(type(v) is str and v in q['destinations'] for v in action.values()), 'OWNER_DESTINATION')
    child = copy.deepcopy(p)
    child['owners'].update(action)
    child['unresolved'] = sorted(set(p['unresolved']) - set(action))
    child['version'] += 1
    validate(child, e)
    require(len(child['unresolved']) < len(p['unresolved']), 'NO_OWNER_PROGRESS')
    require(all(child['owners'][h] == v for h, v in p['owners'].items()), 'PRIOR_OWNER_CHANGED')
    return child


def fitted(view, p, e, accounting, native, seed=1730, *, request_policy=None):
    renderer = evidence if request_policy is None else request_policy
    reductions = []
    for maximum in range(question(p, e)['batch_size'], 0, -1):
        q = question(p, e, maximum)
        payload, exposure = renderer.owner_request(view, p, q, seed)
        row = legacy.measure(payload, accounting)
        reductions.append(dict(batch_size=q['batch_size'], **row))
        if row['fits']:
            renderer.check_page(view, p, q, payload, exposure, seed)
            return legacy.Request(payload, 'owners', accounting, native, seed), q, exposure, reductions
    raise legacy.CapacityBlocked('PAGE_CAPACITY_BLOCKED:' + raw(reductions).decode())


def commit(store, label, p, e, q, received, identity, request_sha, native, grammar):
    from . import guard
    from .completion import known_full_return
    guard.identity(identity, 'TASK31_COMMIT')
    require(known_full_return(received) and received['usable'] and not received['terminal_failure'], 'COMPLETE_RETURN_REQUIRED')
    if store.exists(label + '/REUSE.json'):
        reuse = store.get(label + '/REUSE.json')
        require(reuse['received_sha256'] == sha(raw(received)) and reuse['request_sha256'] == request_sha
                and reuse['parent_sha256'] == sha(raw(p)) and reuse['input_sha256'] == sha(raw(e)), 'REUSE_COMMIT_BINDING')
    else:
        reservation = store.get(label + '/RESERVED.json')
        request = store.get(label + '/REQUEST.json')
        require(all(received[k] == reservation[k] for k in ('model_identity', 'source_id', 'kind',
                    'request_sha256', 'parent_sha256', 'input_sha256')), 'RECEIPT_BINDING')
        require(request_sha == sha(raw(request)) == received['request_sha256'], 'RECEIPT_REQUEST_IDENTITY')
        require((store.root / label / 'RAW_RESPONSE.txt').read_bytes() == received['content'].encode(), 'RAW_CAPTURE_REQUIRED')
    require(received['model_identity'] == identity and received['parent_sha256'] == sha(raw(p))
            and received['input_sha256'] == sha(raw(e)) and received['kind'] == 'owners', 'RECEIPT_PARENT_INPUT_KIND')
    require(native.accepts(grammar, received['content']), 'NATIVE_RESPONSE_REJECTION')
    action = legacy.parse(received['content'])
    child = apply(p, e, q, action, received['parent_sha256'])
    store.put(label + '/COMMIT.json', dict(parent_sha256=sha(raw(p)), child_sha256=sha(raw(child)),
              request_sha256=request_sha, received_sha256=sha(raw(received)), action=action,
              classification=q['classification'], host_owner_choices=0), True)
    store.put('CHECKPOINT.json', child)
    return child


def ned(sizes):
    ns = list(sizes.values()) if isinstance(sizes, dict) else list(sizes)
    require(3 <= len(ns) <= 12 and all(type(n) is int and n > 0 for n in ns), 'NED_COMPLETE_OCCUPIED_SIZES')
    N, K = sum(ns), len(ns)
    fixed = sum(n for n in ns if n < 5 or n > 20)
    relative = sum(n for n in ns if not N <= 2 * K * n <= 3 * N)
    return dict(N=N, NED_5_20=fixed / N, NED_R=relative / N,
                NED_5_20_out_of_band_mass=fixed, NED_R_out_of_band_mass=relative,
                singleton_count=sum(n == 1 for n in ns), cap_hits=sum(n == N // 2 for n in ns))


def measured(state, e):
    score, audit = quality.measured(state, e)
    return dict(score, **ned(score['sizes'])), audit


def compact(p, e):
    loads = validate(p, e)
    require(not p['unresolved'], 'FINALIZATION_REQUIRES_COMPLETE_OWNERS')
    active = [r for r in p['catalog'] if loads[r['id']] > 0]
    mapping = {r['id']: f'S{i:02d}' for i, r in enumerate(active, 1)}
    result = dict(catalog=[dict(r, id=mapping[r['id']]) for r in active],
                  owners={h: mapping[sid] for h, sid in p['owners'].items()})
    require(s.direct.partition_key(result['owners']) == s.direct.partition_key(p['owners']), 'PARTITION_CHANGED_BY_RELABEL')
    validity, owners = s.direct.validate(s.full_value(result), e)
    require(validity['valid'] and owners == result['owners'], 'ORIGINAL_FINAL_VALIDATOR')
    return result, dict(original_catalog=p['catalog'], removed_empty_rows=[r for r in p['catalog'] if not loads[r['id']]],
                        old_to_new=mapping, K_catalog=len(p['catalog']), K_occupied=len(active),
                        canonical_partition_unchanged=True, host_owner_choices=0), validity


def finalize(store, e, view, p, manifests, response_sha, catalog_source):
    store.put('COMPLETE_OWNERSHIP.json', dict(checkpoint=p, checkpoint_sha256=sha(raw(p)),
              input_sha256=sha(raw(e)), raw_response_sha256=response_sha, catalog_source=catalog_source), True)
    active, receipt, validity = compact(p, e)
    score, audit = measured(active, e)
    proof = evidence.union(view, manifests)
    final = dict(active, assignment=s.direct.membership(active['owners'], e), score=score,
                 partition_sha256=sha(raw(s.direct.partition_key(active['owners']))),
                 origin='QWEN_OCCUPIED_K_LITERAL_OWNERS', raw_response_sha256=response_sha,
                 catalog_source=catalog_source, checkpoint_sha256=sha(raw(p)), independent_arithmetic=audit,
                 K_catalog=receipt['K_catalog'], K_occupied=receipt['K_occupied'])
    for name, value in [('COMPACTION', receipt), ('ACTIVE_STATE', active), ('FINAL_VALIDATION', validity),
                        ('EXPOSURE_UNION', proof), ('FINAL', final)]:
        store.put(name + '.json', value, True)
    return final, proof


def checked_final(final, e):
    score, audit = measured(quality.state_of(final), e)
    require(final['score'] == score and final['independent_arithmetic'] == audit, 'SAVED_SCORE_CHANGED')
    require(final['assignment'] == s.direct.membership(final['owners'], e), 'SAVED_ASSIGNMENT_CHANGED')
    require(final['partition_sha256'] == sha(raw(s.direct.partition_key(final['owners']))), 'SAVED_PARTITION_CHANGED')
    require(3 <= final['K_occupied'] == score['K'] <= final['K_catalog'] <= 12, 'SAVED_K_CHANGED')
    return final


def choose(a, b):
    usable, invalid = {}, {}
    for key, candidate in [('A', a), ('B', b)]:
        if candidate is None:
            continue
        score = candidate.get('score', {})
        missing = [m for m in PRIMARY + ('K', 'R') if type(score.get(m)) not in (int, float)
                   or not math.isfinite(score[m])]
        if missing:
            invalid[key] = dict(reason='MISSING_OR_INVALID_MEASUREMENT', metrics=missing)
        else:
            usable[key] = candidate
    result = dict(selected=None, reason='NO_COMPLETE_MEASURABLE_CANDIDATE', EPS=quality.EPS, invalid_measurements=invalid)
    if not usable:
        return result
    if len(usable) == 1:
        return dict(result, selected=next(iter(usable)), reason='ONLY_COMPLETE_MEASURABLE_CANDIDATE')
    if s.direct.partition_key(a['owners']) == s.direct.partition_key(b['owners']):
        return dict(result, selected='A', reason='CANONICALLY_IDENTICAL_STABLE_A', duplicate=True)
    delta = {k: b['score'][k] - a['score'][k] for k in PRIMARY + ('R', 'K')}
    eps = quality.EPS
    directed = [delta['SM']] + [-delta[k] for k in PRIMARY[1:]]
    b_dom = all(x >= -eps for x in directed) and any(x > eps for x in directed)
    a_dom = all(x <= eps for x in directed) and any(x < -eps for x in directed)
    equal = all(abs(x) <= eps for x in directed)
    dilution = (b_dom and all(abs(delta[k]) <= eps for k in ('SM', 'Static_ICP', 'NED_5_20', 'NED_R'))
                and delta['IFN'] < -eps and delta['K'] > 0 and delta['R'] >= 0)
    reason = ('IFN_DENOMINATOR_ONLY' if dilution else 'FIVE_COLUMN_PARETO_DOMINATES_A' if b_dom else
              'FIVE_COLUMN_PARETO_DOMINATES_B' if a_dom else 'EQUAL_MEASURES_STABLE_A' if equal else 'TRADEOFF_STABLE_A')
    return dict(result, selected='B' if b_dom and not dilution else 'A', reason=reason,
                B_minus_A=delta, equal_within_tolerance=equal)


def metric_support(payload, score, audit, population):
    tests = quality.metric_support(payload, score, audit, population)
    for name, metric_id in NED_IDS.items():
        metric = payload['metrics'][name]
        support = metric['support']
        tests[name] = (metric['status'] == 'VALUE' and abs(metric['value'] - score[name]) <= quality.EPS
                       and metric['metric_id'] == metric_id and support['K'] == score['K']
                       and support['unit_population_count'] == population
                       and support['out_of_band_mass'] == score[name + '_out_of_band_mass']
                       and sorted(support['sizes']) == sorted(score['sizes'].values()))
    require(all(tests.values()), 'METRIC_SUPPORT_NED:' + repr(tests))
    return tests


policy = SimpleNamespace(io=sys.modules[__name__], ev=SimpleNamespace(
    catalog_request=evidence.catalog_request, check_page=evidence.check_page, fitted=fitted, union=evidence.union),
    checked_final=checked_final, finalize=finalize)
