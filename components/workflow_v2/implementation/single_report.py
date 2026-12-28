"""Detached postseal evaluation and single-run formatting; no endpoint selection."""
from pathlib import Path
import json, hashlib, zipfile, csv, io
from global_k54.common import read,exact,save,digest,now,require

def usage(out, auth, result, archive):
    from workflow_usage import METRICS, invocation, native_observations, reduce_usage
    out = Path(out)
    review = result['review']
    record = dict(native_archive=dict(sha256=review['sha256']),
                  evidence_root_identity=review.get('evidence_root_identity'))
    native, timing, provenance = native_observations(result, archive, out/'optimizer/r2', record)
    plan = read(out/'RUN_PLAN.json')
    require(read(out/'optimizer/PROVIDER_IDENTITY.json')['calibration'] == plan['native_calibration'] and
            read(auth['base'].parent/'MODEL_IDENTITY.json')['calibration'] == plan['maker_calibration'],
            'OPERATION_PROVIDER_DATA_CHANGED')
    stages = {}
    pages = auth['evidence']['accepted_pages']
    for name in ('Maker_concern', 'Maker_K'):
        rows = []
        for relative, expected in sorted(pages.items()):
            if (relative == 'K') != (name == 'Maker_K'):
                continue
            folder = auth['base']/relative
            acceptance = read(folder/'ACCEPTED.json')
            intent = read(folder/'INTENT.json')
            returned = read(folder/'RESPONSE.json')
            require(digest(acceptance) == expected and digest(returned) == acceptance['response_sha256'] and
                    digest(intent) == acceptance['intent_sha256'], 'MAKER_USAGE_OWNER')
            response = returned['response']
            counters = {field: response.get(field) for field in METRICS}
            # Omitted or invalid cache observations must stay unavailable.
            counters = {k: v if type(v) is int and v >= 0 else None for k, v in counters.items()}
            rows.append(dict(stage=name, dispatch=relative, acceptance_sha256=expected,
                physical_starts=1, response_received=True, provider_done=True, provider_usage=counters,
                generation_transport_seconds=returned['wall_seconds'], started_UTC=intent['started_UTC'],
                ended_UTC=returned['completed_UTC'], context_input_tokens=intent['capacity']['input_tokens'],
                options=read(folder/'REQUEST.json').get('options')))
        stages[name] = reduce_usage(rows, len(rows), counts_known=True, all_responded=True, scope=name)
    stages['Optimizer'] = native
    work = invocation('FRESH', native, maker=len(pages))
    return dict(schema='steerdec-composite-usage-v2', stages=stages, invocation=work,
                total_scientific_calls=work['physical_starts'], native_provenance=provenance, native_timings=timing,
                Maker_model_identity=read(auth['base'].parent/'MODEL_IDENTITY.json'),
                optimizer_provider=read(out/'optimizer/PROVIDER_IDENTITY.json'),
                stage_commands={k:read(out/n) for k,n in [('parser','PREPARE_COMMAND.json'),('Maker','MAKER_COMMAND.json')]},
                timing_note='Model spans are nested within stage clocks. Cache counts are included in prompt counts.',
                monetary_cost=None, compute_units=None)


def displayed(value, *, signed=False):
    if value is None:
        return '—'
    return format(value, '+.12g' if signed else '.12g')


def report_fixed(out,auth,binding,result,seal,cost):
    from workflow_presentation import METRICS, metric
    out=Path(out);report=out/'report';report.mkdir()
    require(seal['endpoint'] is not None,'SEALED_ENDPOINT_REQUIRED')
    baseline=auth['b'];h=auth['h'];endpoint=seal['endpoint'];owners={r['entity_id']:r['service_id'] for r in endpoint['state']['assignments']}
    services = h['configuration']['service_ids']
    axis = baseline['type_order']
    require(len(endpoint['state']['assignments']) == len(owners) == len(axis) and set(owners) == set(axis)
            and len(services) == len(set(services)) and set(owners.values()) == set(services), 'ENDPOINT_TYPE_OR_SERVICE_COVERAGE')
    final = [services.index(owners[t]) for t in axis]
    from global_k54.official import measure
    exact(report/'OFFICIAL_INTENT.json',dict(started_UTC=now(),baseline_seal_sha256=digest(auth['seal']),endpoint_seal_sha256=digest(seal),selection_dependency=False))
    profile = auth['d']['future_profile']
    limits = dict(service_count=len(services), minimum=profile['minimum_service_mass'],
                  maximum=len(axis)//profile['maximum_mass_denominator'])
    initial = measure(auth['f'], baseline['canonical_assignment'], **limits)
    last = measure(auth['f'], final, **limits)
    delta = {k: metric(k, initial[k], last[k]) for k in METRICS}
    from fractions import Fraction
    native=result['arms'][0];q0=Fraction(binding['initial_Q']);q1=Fraction(endpoint['Q']['exact'])
    data=dict(schema='steerdec-ordinary-fixed-results-v2', status='COMPLETE', scientific_endpoint_complete=True,
      scientifically_closed=True, delivery_complete=False, mode='FRESH_RAW_COMPOSITE',subject=auth['d']['subject_id'],source_binding=auth['d']['scientific_binding'],
      N=baseline['N'],K=baseline['chosen_K'],occupied_K=baseline['occupied_K'],candidate_row_capacity=binding['candidate_rows'],
      descriptor_sha256=hashlib.sha256(auth['descriptor'].read_bytes()).hexdigest(),
      baseline_seal=auth['seal'],endpoint_seal=seal,baseline_ownership=h['assignment'],endpoint_ownership=endpoint['state']['assignments'],
      type_order=baseline['type_order'],service_ids=services,initial_official=initial,endpoint_official=last,signed_endpoint_minus_baseline=delta,
      Q=dict(initial=dict(exact=str(q0),decimal=float(q0)),endpoint=dict(exact=str(q1),decimal=float(q1)),delta=dict(exact=str(q1-q0),decimal=float(q1-q0))),
      native=native,initial_binding=binding,source_fallback_v2='OFF',experimental_repair='OFF',historical_endpoint_replacement=False,
      evaluation=dict(evaluator='global_k54.official.measure',evaluated_UTC=now(),baseline_and_endpoint_sealed_before_evaluation=True,legacy_observations='UNAVAILABLE_NOT_REQUESTED; no pre-optimizer official evaluation'))
    # Retain corrected large-field reader for compact native trajectory only.
    with zipfile.ZipFile(result['review']['path']) as z:
        audit=json.loads(z.read('AUDIT.json'));data['native_phase_clocks']=audit['timings'];data['postclosure_reporting']=audit['postclosure_reporting']
        csv.field_size_limit(128*1024*1024)
        keep={'round','status','terminal_reason','retained_state_id','Q','confirmed_round','cumulative_movements','commit_reference','selected_stage_origin','timing'}
        data['native_trajectory']=[{k:v for k,v in r.items() if k in keep} for r in csv.DictReader(io.StringIO(z.read('TRAJECTORY.csv').decode()))]
    exact(report/'RUN_RESULTS.json', data)
    exact(report/'USAGE.json', cost)
    lines = []
    for name, row in delta.items():
        before = displayed(row['before']) if row['before'] is not None else initial['metric_status'][name]['status']
        after = displayed(row['after']) if row['after'] is not None else last['metric_status'][name]['status']
        relative = row['relative_percent_reason'] or displayed(row['relative_percent'], signed=True)
        lines.append(f"| {name} | {before} | {after} | {displayed(row['signed'], signed=True)} | {relative} |")
    rows = '\n'.join(lines)
    plan = read(out/'RUN_PLAN.json')
    text = f"""# Fixed endpoint report

The admitted checkout for {json.dumps(plan['repository_key'])}, subject {json.dumps(auth['d']['subject_id'])},
commit {json.dumps(auth['d']['scientific_binding']['commit'])}, produced {baseline['N']} TYPEs in {baseline['chosen_K']} occupied services.
Native status was {native['status']} after {native['starts']} logical reservations, {native['scan_entries']} scans,
{native['rounds']} rounds, {native['commits']} commits and {native['movements']} movements.

| Metric | Baseline | Endpoint | Signed change | Relative % or reason |
|---|---:|---:|---:|---:|
{rows}

Native Q changed from {q0} to {q1} for an exact change of {q1-q0}.
Both fixed assignments were measured after sealing. RUN_RESULTS.json records ownership, metric status and support.
USAGE.json records the generation starts, responses, available token counts and coverage.
Nested times cannot be added. Billing and external delivery are unverified.
"""
    (report/'REPORT.md').write_text(text, encoding='utf-8')
    return cost['invocation']


def package(compact,target):
    compact,target=Path(compact),Path(target)
    def identity(p):
        b=p.read_bytes();return dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
    manifest={p.relative_to(compact).as_posix():identity(p) for p in sorted(compact.rglob('*')) if p.is_file() and p.name!='MANIFEST.json'}
    save(compact/'MANIFEST.json',dict(schema='compact-payload-sha256-v1',files=manifest))
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(compact.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(compact).as_posix())
    with zipfile.ZipFile(target) as z:
        require(z.testzip() is None,'ZIP_CRC')
        for n,i in manifest.items():require(len(z.read(n))==i['bytes'] and hashlib.sha256(z.read(n)).hexdigest()==i['sha256'],'PAYLOAD:'+n)
    return identity(target)
