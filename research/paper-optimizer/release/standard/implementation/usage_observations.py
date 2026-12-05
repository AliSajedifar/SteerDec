"""Coverage-aware single-input measurements; planned capacity is not consumption."""
from pathlib import Path
import math
from global_k54.common import read, digest, require, sha

VERSION = 'steerdec-single-input-usage-v2'
FIELDS = dict(input_tokens=('prompt_eval_count', 'provider_reported_tokens'),
              output_tokens=('eval_count', 'provider_reported_tokens'),
              cached_input_tokens=('prompt_eval_cached_count', 'provider_reported_tokens'),
              logical_framed_input_tokens=('logical_framed_input_tokens', 'logical_framed_tokens'),
              model_wall_seconds=('model_wall_seconds', 'seconds'),
              generation_transport_seconds=('generation_transport_seconds', 'seconds'))


def optional(path):
    return read(path) if Path(path).is_file() else None


def identity(path):
    body = Path(path).read_bytes()
    return dict(path=str(Path(path).resolve()), bytes=len(body), sha256=sha(body))


def valid(value, integer=False):
    return (type(value) is int if integer else type(value) in (int, float)) and math.isfinite(value) and value >= 0


def reduce_stage(rows, expected, *, coverage_basis, provenance=None):
    """Rows must already have authenticated occurrence ownership; not an authenticator."""
    require(expected is None or type(expected) is int and expected >= 0, 'USAGE_EXPECTED_COUNT')
    require(len({r['occurrence_id'] for r in rows}) == len(rows), 'USAGE_DUPLICATE_OCCURRENCE')
    physical = [r for r in rows if r.get('physical_start') is True]
    require(expected is None or len(physical) <= expected, 'USAGE_START_COUNT_CONFLICT')
    metrics = {}
    for field, (source, unit) in FIELDS.items():
        observations = []
        invalid = 0
        for row in physical:
            value = row.get(source)
            if valid(value, field.endswith('tokens')):
                observations.append(value)
            elif value is not None:
                invalid += 1
        complete = None if expected is None else len(observations) == expected and len(physical) == expected
        subtotal = sum(observations) if observations or expected == 0 else None
        metrics[field] = dict(known_subtotal=subtotal, valid_observations=len(observations),
                              invalid_observations=invalid, authenticated_expected_count=expected,
                              complete=complete, total=subtotal if complete else None, unit=unit,
                              status='COMPLETE' if complete else 'PARTIAL' if observations else 'UNAVAILABLE')
    peaks = [r.get('logical_framed_input_tokens') for r in physical if valid(r.get('logical_framed_input_tokens'), True)]
    expected_known = expected is not None
    return dict(calls=expected, observed_physical_starts=len(physical),
                observed_rows=len(rows), response_receipts=sum(r.get('response_received') is True for r in physical),
                authenticated_expected_count=expected, expected_count_known=expected_known,
                coverage_basis=coverage_basis, provenance=provenance, fields=metrics,
                input_tokens=metrics['input_tokens']['total'], output_tokens=metrics['output_tokens']['total'],
                cached_input_tokens_included_in_input=metrics['cached_input_tokens']['total'],
                model_wall_seconds=metrics['model_wall_seconds']['total'],
                peak_context_input_tokens=max(peaks) if peaks else None,
                peak_context_complete=expected_known and len(peaks) == expected,
                occurrences=rows)


def maker_occurrences(base, descriptor=None, run_id='current_monolith'):
    """The frozen dispatch plan plus authenticated sealed closure owns the population.

    A sealed run completes every planned page and K once before build/seal. A
    missing retained response does not erase an expected attempt. Without that
    closure, an intent is only a reservation and physical coverage stays unknown.
    """
    base = Path(base)
    groups = {'Maker_concern': [], 'Maker_K': []}
    expected = dict.fromkeys(groups)
    plan = optional(base/'PAGE_PLAN.json')
    freeze = optional(base.parent/'DISPATCH_FREEZE.json')
    provenance = dict(authenticated=False, reason='NO_AUTHENTICATED_MAKER_CLOSURE', references={})
    closed = False
    if descriptor is not None:
        from single_adapter import authenticate
        auth = authenticate(descriptor, base, run_id)
        terminal = read(base/'TERMINAL_STATUS.json')
        require(auth['barrier']['terminals'][run_id] == terminal and terminal['status'] == 'SEALED' and
                terminal['seal_sha256'] == digest(auth['seal']), 'USAGE_MAKER_TERMINAL_OWNER')
        require(plan is not None and freeze['page_plan_hashes'][run_id] == digest(plan), 'USAGE_MAKER_PLAN_BINDING')
        require(auth['dispatch'] == freeze, 'USAGE_MAKER_DISPATCH_BINDING')
        closed = True
        expected.update(Maker_concern=len(plan['pages']), Maker_K=1)
        provenance.update(authenticated=True, reason=None,
                          closure_contract='Frozen baseline_maker_v1.execute_one: every planned concern dispatch and K return precede the authenticated final seal; no semantic redispatch.',
                          references={str(p): identity(p) for p in (base/'PAGE_PLAN.json', base/'FINAL_SEAL.json',
                              base/'TERMINAL_STATUS.json', base.parent/'DISPATCH_FREEZE.json', base.parent/'ALL_OUTPUTS_SEALED.json')})
    if plan is not None:
        require(freeze is not None and freeze['page_plan_hashes'][run_id] == digest(plan), 'USAGE_MAKER_PLAN_BINDING')
        planned = [('Maker_concern', base/'concern'/f'page_{i+1:03d}', page) for i, page in enumerate(plan['pages'])]
        planned += [('Maker_K', base/'K', None)]
        allowed = {p.resolve() for _, p, _ in planned}
        require(all(p.parent.resolve() in allowed for p in base.glob('**/RESPONSE.json')), 'USAGE_UNPLANNED_RESPONSE')
    else:
        planned = [('Maker_concern', p, None) for p in sorted((base/'concern').glob('page_*')) if p.is_dir()]
        if (base/'K').exists():
            planned.append(('Maker_K', base/'K', None))
    for stage, folder, page in planned:
        request, intent, response, capacity = (optional(folder/n) for n in ('REQUEST.json', 'INTENT.json', 'RESPONSE.json', 'CAPACITY.json'))
        row = dict(occurrence_id=str(folder.resolve()), stage=stage, physical_start=None, response_received=False,
                   reserved=intent is not None, planned=page is not None or stage == 'Maker_K' and plan is not None,
                   planned_capacity_input_tokens=None, logical_framed_input_tokens=None,
                   model_wall_seconds=None, authentication='UNAVAILABLE',
                   references={n: identity(folder/n) for n in ('REQUEST.json', 'INTENT.json', 'RESPONSE.json', 'CAPACITY.json') if (folder/n).is_file()})
        if request is not None and page is not None:
            require(digest(request) == page['request_sha256'] == digest(page['request']), 'USAGE_MAKER_PAGE_OWNER')
            require(capacity == page['capacity'], 'USAGE_MAKER_PAGE_CAPACITY')
        if intent is not None:
            require(request is not None and intent['request_sha256'] == digest(request) and intent['capacity'] == capacity, 'USAGE_MAKER_INTENT_OWNER')
            require(intent['source_features_sha256'] == digest(read(base/'SOURCE_FEATURES.json')), 'USAGE_MAKER_SOURCE_OWNER')
            row['planned_capacity_input_tokens'] = capacity.get('input_tokens')
        if response is not None:
            require(intent is not None and response['request_sha256'] == digest(request) and
                    response['dispatch_namespace'] == intent['dispatch_namespace'], 'USAGE_MAKER_RESPONSE_OWNER')
            # Relocation is allowed, but the original occurrence suffix is fixed.
            namespace = Path(intent['dispatch_namespace'])
            suffix = Path(run_id)/folder.relative_to(base)
            require(namespace.as_posix().endswith('/' + suffix.as_posix()), 'USAGE_MAKER_NAMESPACE_OWNER')
            payload = response.get('response')
            require(type(payload) is dict and response.get('fresh_generation') is True, 'USAGE_MAKER_PHYSICAL_RESPONSE')
            if stage == 'Maker_concern':
                validation = read(folder/'VALIDATION.json')
                require(validation['request_sha256'] == digest(request) and validation['response_sha256'] == digest(payload), 'USAGE_MAKER_VALIDATION_OWNER')
                if page is not None:
                    require(validation['targets'] == page['targets'], 'USAGE_MAKER_TARGET_OWNER')
            else:
                decision = read(base/'K_DECISION.json')
                require(decision['request_sha256'] == digest(request) and decision['raw_response_sha256'] == digest(payload), 'USAGE_MAKER_K_OWNER')
            row.update(physical_start=True, response_received=True,
                       logical_framed_input_tokens=capacity.get('input_tokens'), model_wall_seconds=response.get('wall_seconds'),
                       authentication='SEALED_MAKER_OCCURRENCE' if closed else 'LINKED_RECEIPTS_COVERAGE_UNKNOWN')
            for key in ('prompt_eval_count', 'eval_count', 'prompt_eval_cached_count'):
                row[key] = payload.get(key)
        groups[stage].append(row)
    return {name: reduce_stage(rows, expected[name], coverage_basis='AUTHENTICATED_SEALED_PLANNED_POPULATION' if closed else 'UNKNOWN_PHYSICAL_POPULATION', provenance=provenance)
            for name, rows in groups.items()}


def native_occurrences(out):
    """Authenticate native occurrences; MODEL_CALLS alone is never coverage proof."""
    out = Path(out)
    result = optional(out/'optimizer/R2_RESULT.json')
    if not result or not result.get('review'):
        value = reduce_stage([], None, coverage_basis='NO_AUTHENTICATED_NATIVE_ARCHIVE')
        ledger = out/'optimizer/MODEL_CALLS.jsonl'
        value['legacy_ledger'] = dict(reference=identity(ledger) if ledger.is_file() else None,
                                     status='NOT_CONSUMPTION_AUTHORITY', reason='No native occurrence ownership/coverage established')
        return value
    from usage_native import native_observations
    from steerdec import verifier_refinement as engine
    root = out/'optimizer/r2'
    review = result['review']
    archive = root/Path(review['path']).name
    record = dict(native_archive={'sha256': review['sha256']}, evidence_root_identity=review.get('evidence_root_identity'))
    usage, _, provenance = native_observations(result, archive, root, record)
    folder = root/'arms'/provenance['arm_id']
    chain, journal = engine.read_journal(folder/'campaign.jsonl')
    require(not chain['torn_tail'], 'USAGE_TORN_JOURNAL')
    stages = {(p, r['number'], s['name']): s for p, project in journal['projects'].items() for r in project['rounds'] for s in r['stages']}
    clients = {}
    ledger = out/'optimizer/MODEL_CALLS.jsonl'
    if ledger.is_file():
        import json
        for line in ledger.read_bytes().splitlines():
            if not line.strip():
                continue
            client = json.loads(line)
            logical_id = client['logical_id']
            require(logical_id not in clients or clients[logical_id] == client, 'USAGE_CONFLICTING_CLIENT_OBSERVATION')
            clients[logical_id] = client
    rows = []
    for occurrence in usage['occurrences']:
        key = (occurrence['project'], occurrence['round'], occurrence['stage'])
        stage = stages[key]
        started = occurrence['physical_starts']
        if started == 0:
            continue
        # The frozen one-attempt protocol does not permit silently multiplying counters.
        require(started in (1, None), 'USAGE_UNSUPPORTED_MULTIPLE_PHYSICAL_ATTEMPTS')
        payload = occurrence['provider_usage'] or {}
        sizing = stage.get('sizing') or stage.get('capacity') or {}
        final = [m for m in sizing.get('measurements', []) if m.get('profile') == 'FINAL_SELECTED_REQUEST']
        require(len(final) <= 1, 'USAGE_AMBIGUOUS_FINAL_INPUT_COUNT')
        logical = final[0].get('input_tokens') if final else sizing.get('input_tokens')
        client = clients.get(occurrence['logical_id'])
        client_seconds = None
        if client is not None and stage.get('request'):
            request = engine.get(folder, stage['request'])
            require(client['request_sha256'] == digest(request) and client.get('options') == request.get('options'), 'USAGE_CLIENT_REQUEST_OWNER')
            client_seconds = client.get('model_wall_seconds')
        row = dict(occurrence_id='|'.join(map(str, (provenance['archive_sha256'], *key))),
                   stage='Optimizer', physical_start=started == 1, response_received=occurrence['response_received'],
                   logical_framed_input_tokens=logical if started == 1 else None,
                   model_wall_seconds=client_seconds,
                   generation_transport_seconds=occurrence['generation_transport_seconds'],
                   authentication='AUTHENTICATED_NATIVE_OCCURRENCE', request_reference=occurrence['request_reference'],
                   completion_reference=occurrence['completion_reference'])
        for name in ('prompt_eval_count', 'eval_count', 'prompt_eval_cached_count'):
            row[name] = payload.get(name) if occurrence['response_received'] else None
        rows.append(row)
    expected = usage['observed_physical_starts']
    provenance['client_ledger'] = identity(ledger) if ledger.is_file() else None
    provenance['client_ledger_role'] = 'Request-matched optional client spans; never expected-count authority. Unmatched rows do not become scientific calls.'
    return reduce_stage(rows, expected, coverage_basis='AUTHENTICATED_NATIVE_OCCURRENCES', provenance=provenance)


def usage(out, *, descriptor=None, baseline_run_id='current_monolith'):
    out = Path(out)
    stages = maker_occurrences(out/'baselines'/baseline_run_id, descriptor, baseline_run_id)
    stages['Optimizer'] = native_occurrences(out)
    expected = [s['authenticated_expected_count'] for s in stages.values()]
    return dict(schema=VERSION, stages=stages,
                calls=[r for stage in stages.values() for r in stage['occurrences']],
                total_scientific_calls=sum(expected) if all(v is not None for v in expected) else None,
                observed_physical_starts=sum(s['observed_physical_starts'] for s in stages.values()),
                Maker_model_identity=optional(out/'baselines/MODEL_IDENTITY.json'),
                optimizer_provider=optional(out/'optimizer/PROVIDER_IDENTITY.json'),
                provider_lifecycles=None, provider_lifecycle_note='Not inferred from expected architecture or empty file discovery.',
                stage_commands={k: optional(out/n) for k, n in [('parser', 'PREPARE_COMMAND.json'), ('Maker', 'MAKER_COMMAND.json')]},
                timing_note='Transport/generation time is nested in stage wall time; scopes are not additive.',
                cached_input_note='Provider cached input is included in provider input; do not add it again. Missing is unknown.',
                logical_input_note='Exact framed capacity is recorded as logical input only with proven physical dispatch; it is distinct from provider input.',
                monetary_cost=None, compute_units=None)
