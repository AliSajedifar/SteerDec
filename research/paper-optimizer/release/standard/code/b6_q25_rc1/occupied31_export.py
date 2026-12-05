"""One compact Task31 report; full request/transport audit remains separate."""
import collections
import csv
import io
import json
import statistics
import zipfile
from pathlib import Path, PurePosixPath

from .binding import HERE, SUBJECTS, read, raw, sha, require
from . import occupied31 as o, occupied31_runner as runner, practical30 as p

FIELDS = o.PRIMARY + ('N', 'K', 'R', 'B', 'T', 'sizes', 'NED_5_20_out_of_band_mass',
                       'NED_R_out_of_band_mass', 'singleton_count', 'cap_hits')


def relation(delta):
    if delta is None: return 'UNAVAILABLE'
    directed = [delta['SM']] + [-delta[k] for k in o.PRIMARY[1:]]
    if all(abs(x) <= 1e-12 for x in directed): return 'EQUAL'
    if all(x >= -1e-12 for x in directed): return 'FIVE_COLUMN_PARETO_GAIN'
    if all(x <= 1e-12 for x in directed): return 'FIVE_COLUMN_PARETO_LOSS'
    return 'TRADEOFF'


def verify_archive(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(n.casefold() for n in names)) and z.testzip() is None, 'EXPORT_CRC_OR_DUPLICATES')
        manifest = json.loads(z.read('MANIFEST.json'))['files']
        require(set(names) == set(manifest) | {'MANIFEST.json'}, 'EXPORT_MANIFEST_COVERAGE')
        for name in names:
            part = PurePosixPath(name)
            require(not part.is_absolute() and '..' not in part.parts and ':' not in name and '\\' not in name, 'EXPORT_UNSAFE_NAME')
            if name in manifest:
                value = z.read(name)
                require(dict(bytes=len(value), sha256=sha(value)) == manifest[name], 'EXPORT_MEMBER_IDENTITY')
    return dict(path=str(path), bytes=path.stat().st_size, sha256=sha(path.read_bytes()),
                verification='REOPENED_SAFE_UNIQUE_EXACT_MANIFEST_SIZES_SHA256_CRC_PASS',
                browser_download='NOT_ESTABLISHED_BY_EXPORT', chat_attachment=False)


def export(work, destination=None):
    work = Path(work); destination = Path(destination) if destination else work
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / 'report for chatgpt.zip'
    require(not path.exists(), 'REPORT_ALREADY_EXISTS_REUSE_VERIFIED_FILE')
    state = read(work / 'CAMPAIGN.json'); activity = runner.inspect(work)
    controls = read(work / 'CONTROLS.json') if (work / 'CONTROLS.json').exists() else {}
    plan = read(work / 'REPLAY_PLAN.json') if (work / 'REPLAY_PLAN.json').exists() else None
    files, rows, ledger, decisions, finals = {}, [], [], {}, {}
    def put(name, value): files[name] = raw(value)
    def copy(source, target=None):
        if source.is_file(): files[target or source.relative_to(work).as_posix()] = source.read_bytes()
    def score_summary(score): return {k: score.get(k) for k in FIELDS}
    subjects = [state['subject']] if state['fresh_only'] else list(SUBJECTS)
    for subject in subjects:
        for candidate in (['fresh'] if state['fresh_only'] else ['A', 'B'] + (['fresh'] if subject == 'jpetstore' else [])):
            cid = subject + '__' + candidate; root = work / 'candidates' / cid
            init = read(root / 'INIT.json') if (root / 'INIT.json').exists() else {}
            final = init.get('final') if init.get('final_valid') else None
            if final:
                o.checked_final(final, read(work / 'inputs' / subject / 'EVIDENCE.json'))
                finals[cid] = final
                # One complete ownership map; repeated wrapper/snapshot copies are omitted.
                put('candidates/' + cid + '/MAP.json', dict(catalog=final['catalog'], owners=final['owners'],
                    score=score_summary(final['score']), independent_arithmetic=final['independent_arithmetic'],
                    partition_sha256=final['partition_sha256'], original_checkpoint_sha256=final['checkpoint_sha256'],
                    K_catalog=final['K_catalog'], K_occupied=final['K_occupied'],
                    original_final_file_sha256=sha((root / 'FINAL.json').read_bytes())))
            else:
                copy(root / 'CHECKPOINT.json')
            for name in ('COMPACTION.json', 'CATALOG.json', 'FINAL_VALIDATION.json', 'EXPOSURE_UNION.json', 'HISTORICAL_REPLAY_STOPPED.json'):
                copy(root / name)
            if init:
                put('candidates/' + cid + '/STATUS.json', {k: v for k, v in init.items() if k not in ('final', 'calls', 'batch_validity')})
            calls = []
            for call in sorted(root.glob('calls/*')):
                row = dict(subject=subject, candidate=candidate, call=call.name)
                if (call / 'REUSE.json').exists():
                    receipt = read(call / 'REUSE.json')
                    row.update(kind='REUSED_HISTORICAL', source_id=receipt['source_id'], reuse=receipt, new_model_starts=0)
                else:
                    events = [read(f) for f in sorted((call / 'events').glob('*.json'))]
                    received = read(call / 'RECEIVED.json') if (call / 'RECEIVED.json').exists() else None
                    request = read(call / 'REQUEST.json') if (call / 'REQUEST.json').exists() else None
                    starts = sum(e['kind'] == 'transport_start' for e in events)
                    row.update(kind='NEW_LIVE', new_model_starts=starts,
                               request_sha256=sha(raw(request)) if request else None,
                               parameters=request['options'] if request else None,
                               status=received['status'] if received else 'UNKNOWN_OR_UNSTARTED',
                               literal_model_return=received['content'] if received else None,
                               raw_sha256=sha(received['content'].encode()) if received and received['content'] is not None else None,
                               usage=received['details'].get('usage') if received else None,
                               request_wall_seconds=sum(e['data']['duration_seconds'] for e in events if e['kind'] == 'transport_result')
                                   if any(e['kind'] == 'transport_result' for e in events) else None,
                               original_files={f.name: dict(bytes=f.stat().st_size, sha256=sha(f.read_bytes())) for f in call.iterdir() if f.is_file()})
                    if (call / 'QUESTION.json').exists():
                        question = read(call / 'QUESTION.json')
                        row.update(classification=question['classification'], floor_mode=question.get('floor_mode', False),
                                   handles=question['handles'], legal_destinations=question['destinations'])
                    if (call / 'RESERVED.json').exists(): row['reservation'] = read(call / 'RESERVED.json')
                    if (call / 'CAPACITY.json').exists():
                        cap = read(call / 'CAPACITY.json'); row['input_tokens'] = cap['input_tokens']; row['input_bytes'] = cap['input_bytes']
                    if row.get('floor_mode') or not received or candidate == 'fresh' and call.name in ('000', '001'):
                        copy(call / 'REQUEST.json', 'representative-requests/' + cid + '-' + call.name + '.json')
                if (call / 'COMMIT.json').exists(): row['commit'] = read(call / 'COMMIT.json')
                ledger.append(row); calls.append(row)
            score = final['score'] if final else {}
            old = controls.get(cid)
            delta = {k: score[k] - old['score'][k] for k in o.PRIMARY + ('K', 'R', 'B', 'T')} if final and old else None
            live = [x for x in calls if x['kind'] == 'NEW_LIVE']
            total = lambda key: sum((x.get('usage') or {})[key] for x in live) if live and all((x.get('usage') or {}).get(key) is not None for x in live) else (0 if not live else None)
            row = dict(subject=subject, candidate=candidate, seed=1730 if candidate != 'B' else 2718,
                       status=init.get('status', 'UNSTARTED'), measurement='HOST_SCORED' if final else 'UNAVAILABLE',
                       scope='REPLAY_FREE_OBSERVATION_OUTSIDE_AB_POOL' if candidate == 'fresh' else 'CONDITIONAL_PREFIX_PLUS_LIVE_SUFFIX',
                       K_catalog=final['K_catalog'] if final else init.get('K'), K_occupied=score.get('K'),
                       **score_summary(score), new_starts=sum(x['new_model_starts'] for x in calls),
                       reused_calls=sum(x['kind'] == 'REUSED_HISTORICAL' for x in calls), input_tokens=total('prompt_eval_count'),
                       output_tokens=total('eval_count'), request_wall_seconds=sum(x['request_wall_seconds'] for x in live)
                           if live and all(x['request_wall_seconds'] is not None for x in live) else (0 if not live else None),
                       construction_wall_seconds=init.get('construction_wall_seconds'),
                       floor_calls=sum(x.get('floor_mode', False) for x in live),
                       unique_destination_calls=sum(x.get('classification') == 'UNIQUE_LEGAL_DESTINATION' for x in live),
                       paired_delta=delta, paired_relation=relation(delta), agreement=p.agreement(final, old),
                       failure=init.get('failure'))
            rows.append(row)
            if old:
                put('controls/' + cid + '.json', dict(score=score_summary(old['score']), partition_sha256=old['partition_sha256'],
                                                    source_archive_sha256=plan['source_archive_sha256']))
        if not state['fresh_only']:
            selection = state['selections'].get(subject, {})
            decisions[subject] = dict(before_three_metric=p.choose(controls.get(subject + '__A'), controls.get(subject + '__B')),
                                     before_five_column=o.choose(controls.get(subject + '__A'), controls.get(subject + '__B')),
                                     after_three_metric=selection.get('historical_three_metric_shadow'), after_five_column=selection)
        copy(work / 'inputs' / subject / 'AUTHENTICATED.json')
    for cid, cell in state['cells'].items():
        root = work / 'cells' / cid
        reused = (root / 'REUSED_DELIVERY.json').exists()
        if reused: copy(root / 'REUSED_DELIVERY.json')
        src = root / 'reused' if reused else root
        for name in ('P0.json', 'SEAL.json', 'evaluation/RAW.json', 'evaluation/ACCEPTED.json',
                     'evaluation/SUPPORT.json', 'evaluation/CAPTURE.json'):
            copy(src / name, 'selected/' + cid + '/' + ('reused/' if reused else '') + name)
        if (src / 'consumer/RAW_RETURN.json').exists():
            returned = read(src / 'consumer/RAW_RETURN.json')
            put('selected/' + cid + '/CONSUMER_RECEIPT.json', dict(receipt=returned['receipt'], reused=reused,
                original_sha256=sha((src / 'consumer/RAW_RETURN.json').read_bytes()), source='ORIGINAL_CAPTURED_RECEIPT'))
        put('selected/' + cid + '/STATUS.json', cell)
    # Include the measured first divergences once and one maximum sized live request.
    for source in (work / 'first-divergence').glob('*/REQUEST.json'): copy(source)
    new_calls = [x for x in ledger if x['kind'] == 'NEW_LIVE' and x.get('input_tokens') is not None]
    if new_calls:
        largest = max(new_calls, key=lambda x: x['input_tokens'])
        copy(work / 'candidates' / (largest['subject'] + '__' + largest['candidate']) / 'calls' / largest['call'] / 'REQUEST.json', 'representative-requests/MAXIMUM_SIZE.json')
    for name in ('METHOD.json', 'EDITION.json', 'TOKENIZER.json', 'FRESH_REPRODUCIBILITY.json', 'REUSE_NEGATIVE_CHECK.json'):
        copy(work / name)
    if plan:
        put('REPLAY_PLAN.json', dict(plan, cells=[{k: v for k, v in r.items() if k != 'prefix'} for r in plan['cells']]))
        identity = read(work / 'PREFIX_IDENTITY.json')
        put('PREFIX_IDENTITY.json', dict(identity, calls=[{k: v for k, v in r.items() if k not in ('source_records', 'model_identity')} for r in identity['calls']]))
    else:
        put('REPLAY_PLAN.json', dict(status='NOT_COMPILED', reason=state.get('failure'), live_allowance=None))
        put('PREFIX_IDENTITY.json', dict(status='NOT_AUTHENTICATED', reason=state.get('failure')))
    files['CALLS.jsonl'] = b''.join(raw(row) for row in ledger)
    put('DECISION.json', decisions); put('ACTIVITY.json', activity)
    put('MODEL_LOCK.json', read(HERE / 'PAGED_MODEL_LOCK.json'))
    put('CAMPAIGN_STATUS.json', {k: v for k, v in state.items() if k not in ('candidates', 'selections')})
    for source in (work / 'runtime-starts').glob('*.json'): copy(source)
    # A compact index locates immutable per-invocation logs in the full saved audit.
    from . import provisioning
    put('PROVISIONING_INVOCATIONS.json', provisioning.saved(work))
    for source in work.glob('infrastructure/invocations/*/INVOCATION.json'): copy(source)
    for name in read(HERE / 'OCCUPIED31_METHOD.json')['changed_modules']:
        copy(HERE / name, 'changed_source/b6_q25_rc1/' + name)
    copy(HERE.parent.parent / 'b6_q25_rc1.py', 'changed_source/b6_q25_rc1.py')
    for name in ('OCCUPIED31_SOURCE.patch', 'OCCUPIED31_QUALIFICATION.json', 'OCCUPIED31_PREIMAGES.json'):
        copy(HERE / name, 'checks/' + name)
    table = io.StringIO(newline=''); writer = csv.DictWriter(table, fieldnames=list(rows[0]) if rows else ['status'])
    writer.writeheader()
    for row in rows: writer.writerow({k: json.dumps(v, separators=(',', ':')) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    files['RESULTS.csv'] = table.getvalue().encode()
    paired = [r for r in rows if r['candidate'] in ('A', 'B')]
    counts = dict(collections.Counter(r['paired_relation'] for r in paired))
    macros = {k: statistics.mean(r['paired_delta'][k] for r in paired if r['paired_delta'] is not None)
              for k in o.PRIMARY if any(r['paired_delta'] is not None for r in paired)}
    put('SUMMARY.json', dict(paired_relations=counts, macro_paired_deltas=macros, all_rows=rows,
                           selected_delivery_count=activity['delivered'], fresh_inference_observations=1 if 'jpetstore__fresh' in finals else 0))
    lines = ['# Task31 occupied-K result', '',
        f"Status: {activity['status']}. Complete maps including the separate fresh observation: {activity['complete_candidates']}. Delivered: {activity['delivered']}.",
        f"Actual new model starts: {activity['actual_new_model_starts']}; historical calls reused: {activity['historical_calls_reused']}; genuine new binds/evaluations: {activity['binds']}/{activity['evaluations']}.", '',
        'The twenty A/B cells are conditional constructions using authenticated contiguous Task30 prefixes, followed by live suffixes. Only the separate JPetStore seed-1730 observation is fully fresh. The unchanged control is identified by zero new starts.', '',
        'Pinned Qwen2.5-14B Q4_K_M only. Catalog roles are available choices. At least three occupied services and the original mass cap remain required. Finalization removes only empty rows and preserves canonical co-membership.', '',
        'SM is higher-better; Static ICP=B/T, IFN=R/K, NED-5-20 and NED-R are lower-better. NED-5-20 sums entity mass in sizes below 5 or above 20. NED-R sums entity mass outside N <= 2*K*n <= 3*N. Both are divided by N; boundaries use exact integers.', '',
        '| Subject/candidate | Status | K catalog→occupied | SM | Static ICP | IFN | NED-5-20 | NED-R | Paired result | Reused/new |',
        '|---|---|---|---|---|---|---|---|---|---|']
    fmt = lambda value: 'unavailable' if value is None else f'{value:.9g}'
    for row in rows:
        lines.append('| ' + ' | '.join([row['subject'] + '/' + row['candidate'], row['status'],
            str(row['K_catalog']) + '→' + str(row['K_occupied'])] + [fmt(row[k]) for k in o.PRIMARY] +
            [row['paired_relation'], str(row['reused_calls']) + '/' + str(row['new_starts'])]) + ' |')
    lines += ['', 'Paired five-column relations: ' + json.dumps(counts) + '.',
              'Macro paired deltas (do not override individual regressions): ' + json.dumps(macros) + '.', '',
              '| Subject | Old three-metric | New three-metric shadow | New five-column | New reason |', '|---|---|---|---|---|']
    for subject, d in decisions.items():
        after = d['after_five_column']; shadow = d['after_three_metric'] or {}
        lines.append(f"| {subject} | {d['before_three_metric']['selected']} | {shadow.get('selected')} | {after.get('selected')} | {after.get('reason', 'unavailable')} |")
    lines += ['', 'Integrity and readiness: completed consumer/evaluator receipts establish only the delivered populations listed here. Quality gains, losses and tradeoffs are distinguished candidate by candidate. Lower K alone is not success. No default promotion, optimal-K claim, weight improvement, architecture-accuracy claim or new scientific campaign follows this result.',
              'Only one replay-free observation supports fresh-run integration; it is not a fresh ten-project reliability study. Legacy prompt metric prose was retained byte-for-byte; this is not evidence of new NED-aware model reasoning.',
              'Delivery: the producing runtime verified this archive. Browser download, landed-copy verification and attachment status require separate transfer evidence; ZIP creation alone is not an attachment.']
    if state.get('failure'): lines += ['', 'Literal failure: ' + state['failure'], state.get('traceback', '')]
    files['REPORT.md'] = ('\n'.join(lines) + '\n').encode()
    files['OMISSIONS_AND_PROVENANCE.md'] = (
        '# Provenance and omissions\n\nDerived MAP and summary tables omit repeated assignments and score diagnostic lists; complete original checkpoints, original final objects, all prompts, HTTP envelopes and tokenizer contexts remain in the separate private audit archive. '
        'Every new literal return and owner delta is in CALLS.jsonl. Historical reuse rows retain source IDs and authenticated hashes, not fabricated new reservations. Original selected P0/SEAL and metric objects retain their occurrence identities; reused deliveries are explicitly labeled. '
        'Shared scientific inputs are referenced by authenticated hashes and retained in the immutable Task30 input bundle. No weights, full environments or prior ZIPs are embedded.\n').encode()
    files['MANIFEST.json'] = raw(dict(files={n: dict(bytes=len(b), sha256=sha(b)) for n, b in files.items()}))
    with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, value in sorted(files.items()): z.writestr(name, value)
    return verify_archive(path)
