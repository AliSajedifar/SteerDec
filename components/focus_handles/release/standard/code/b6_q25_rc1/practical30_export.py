"""Saved-only compact Task30 evidence export; full transport stays private."""
import csv
import io
import json
import zipfile
from pathlib import Path, PurePosixPath
from .binding import HERE, BASE, raw, read, sha, require
from .practical30 import PROFILE, inspect


def export(work, destination=None):
    work = Path(work)
    destination = Path(destination) if destination else work
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / 'report for chatgpt.zip'
    require(not path.exists(), 'REPORT_ALREADY_EXISTS_REUSE_VERIFIED_FILE')
    result = inspect(work)
    state = read(work / 'CAMPAIGN.json')
    files = {}
    def put(name, value):
        files[name] = raw(value)
    def copy(source, target=None):
        if source.exists():
            files[target or source.relative_to(work).as_posix()] = source.read_bytes()
    fields = sorted(set().union(*(r.keys() for r in result['rows'])))
    table = io.StringIO(newline='')
    writer = csv.DictWriter(table, fieldnames=fields)
    writer.writeheader()
    for row in result['rows']:
        writer.writerow({k: json.dumps(v, separators=(',', ':')) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    files['RESULTS.csv'] = table.getvalue().encode()
    put('SELECTIONS.json', result['selections'])
    put('ACTIVITY.json', {k: v for k, v in result.items() if k not in ('rows', 'selections')})
    for name in ('METHOD.json', 'EDITION.json', 'TOKENIZER.json'):
        copy(work / name, 'references/' + name)
    put('references/RESERVATIONS.json', state['reservations'])
    put('references/MODEL_LOCK.json', read(HERE / 'MODEL_LOCK.json'))
    ledger = []
    for subject in state['subjects']:
        inp = work / 'inputs' / subject
        copy(inp / 'AUTHENTICATED.json')
        if (inp / 'VIEW.json').exists():
            view = read(inp / 'VIEW.json')
            put('exposure/' + subject + '/CATALOG_VIEW.json', {k: view[k] for k in ('inventory', 'overview', 'constraints', 'metrics', 'source_policy', 'limitations')})
            # Each local fact and graph edge is retained once, independent of call wrappers.
            put('exposure/' + subject + '/OWNER_FACTS.json', dict(local=view['local'], edges=view['edges'], provenance_sha256=sha(raw(view['provenance']))))
        for candidate in ('A', 'B'):
            root = work / 'candidates' / (subject + '__' + candidate)
            for name in ('CATALOG.json', 'FINAL.json', 'FINAL_VALIDATION.json', 'CHECKPOINT.json', 'COMPLETE_OWNERSHIP.json', 'EXPOSURE_UNION.json', 'EXPOSURE_PARTIAL.json'):
                copy(root / name)
            if (root / 'INIT.json').exists():
                init = read(root / 'INIT.json')
                put((root / 'INIT.json').relative_to(work).as_posix(), {k: v for k, v in init.items() if k != 'final'})
            for call in sorted(root.glob('calls/*')):
                rel = call.relative_to(work).as_posix()
                hashes = {p.name: dict(bytes=p.stat().st_size, sha256=sha(p.read_bytes())) for p in call.iterdir() if p.is_file()}
                row = dict(subject=subject, candidate=candidate, label=call.name, original_files=hashes)
                for name in ('RESERVED.json', 'CAPACITY.json', 'QUESTION.json', 'EXPOSURE.json', 'BATCH_SIZING.json', 'COMMIT.json', 'AFTER_MODEL.json'):
                    copy(call / name)
                if (call / 'RECEIVED.json').exists():
                    r = read(call / 'RECEIVED.json')
                    details = r['details']
                    compact = {k: v for k, v in r.items() if k not in ('details', 'content')}
                    compact['details'] = {k: v for k, v in details.items() if k not in ('payload', 'provider_object', 'raw_body_base64', 'physical_requests')}
                    compact['response_file'] = 'RAW_RESPONSE.txt'
                    put(rel + '/RETURN.json', compact)
                    copy(call / 'RAW_RESPONSE.txt')
                    row.update(status=r['status'], usage=details.get('usage'), response_sha256=None if r['content'] is None else sha(r['content'].encode()))
                events = []
                for event in sorted((call / 'events').glob('*.json')):
                    e = read(event)
                    # Exact transport bytes stay in the full private export; response text is above.
                    events.append(dict(kind=e['kind'], data={k: v for k, v in e['data'].items() if k not in ('payload', 'raw_body_base64')},
                                       original_sha256=sha(event.read_bytes())))
                put(rel + '/EVENTS.json', events)
                row['physical_starts'] = sum(e['kind'] == 'transport_start' for e in events)
                ledger.append(row)
                if subject in (state['subjects'][0], 'apache-roller') and candidate == 'A' and call.name in ('000', '001'):
                    copy(call / 'REQUEST.json', 'representative-requests/' + subject + '-' + call.name + '.json')
        selected = work / 'cells' / (subject + '__selected')
        if (selected / 'P0.json').exists():
            p0 = read(selected / 'P0.json')
            put('selected/' + subject + '/P0.json', {k: v for k, v in p0.items() if k != 'validated_state'})
        for name in ('SEAL.json', 'evaluation/RAW.json', 'evaluation/ACCEPTED.json', 'evaluation/SUPPORT.json', 'evaluation/CAPTURE.json'):
            copy(selected / name, 'selected/' + subject + '/' + name)
        if (selected / 'consumer/RAW_RETURN.json').exists():
            r = read(selected / 'consumer/RAW_RETURN.json')
            put('selected/' + subject + '/CONSUMER_RECEIPT.json', dict(receipt=r['receipt'], raw_return_sha256=sha(raw(r)), ownership_equality=(selected / 'SEAL.json').exists()))
    put('CALL_LEDGER.json', ledger)
    comparisons = []
    control_path = BASE / 'reporting/HISTORICAL_CONTROLS.json'
    if control_path.exists():
        controls = read(control_path)
        put('references/HISTORICAL_CONTROLS.json', controls)
        for control in controls['rows']:
            selection = result['selections'].get(control['subject'], {})
            chosen = selection.get('selected')
            if chosen is None:
                continue
            score = selection['candidates'][chosen]['score']
            old = control['metrics']
            deltas = {k: score[k] - old[k] for k in ('SM', 'Static_ICP', 'IFN', 'R', 'K')}
            good = deltas['SM'] >= -1e-12 and deltas['Static_ICP'] <= 1e-12 and deltas['IFN'] <= 1e-12
            bad = deltas['SM'] <= 1e-12 and deltas['Static_ICP'] >= -1e-12 and deltas['IFN'] >= -1e-12
            equal = all(abs(deltas[k]) <= 1e-12 for k in ('SM', 'Static_ICP', 'IFN'))
            comparisons.append(dict(subject=control['subject'], historical_role=control['role'], selected_candidate=chosen,
                                    selected_minus_historical=deltas, relation='EQUAL' if equal else 'DOMINATES' if good else 'DOMINATED' if bad else 'TRADEOFF',
                                    provenance=control['provenance'], historical_T=old['T'], current_T=score['T']))
    put('HISTORICAL_COMPARISONS.json', comparisons)
    for p in (work / 'runtime-starts').glob('*.json'):
        copy(p)
    for name in ('PRACTICAL30_QUALIFICATION.json', 'PRACTICAL30_METHOD.json'):
        copy(HERE / name, 'checks/' + name)
    for name in read(HERE / 'PRACTICAL30_METHOD.json').get('changed_modules', []):
        copy(HERE / name, 'changed_source/' + name)
    copy(HERE.parent.parent / 'b6_q25_rc1.py', 'changed_source/b6_q25_rc1.py')
    copy(HERE.parent.parent / 'PRACTICAL30.md', 'changed_source/PRACTICAL30.md')
    if (HERE / 'PRACTICAL30_PREIMAGES.json').exists():
        for name, text in read(HERE / 'PRACTICAL30_PREIMAGES.json').items():
            files['preimages/' + name] = text.encode()
    copy(HERE / 'PRACTICAL30_SOURCE.patch', 'changed_source/PRACTICAL30_SOURCE.patch')
    commands = f'''# Practical B6 commands\n\nUse the frozen workflow and authenticated data in the Task30 runtime bundle.\n\n```sh\npython workflow/b6_q25_rc1.py run --profile {PROFILE} --data data\npython workflow/b6_q25_rc1.py run --profile {PROFILE} --data data --subject jpetstore\npython workflow/b6_q25_rc1.py inspect --profile {PROFILE} --data data --work RESULT\npython workflow/b6_q25_rc1.py resume --profile {PROFILE} --data data --work RESULT\npython workflow/b6_q25_rc1.py export --profile {PROFILE} --data data --work RESULT\n```\n\nRun creates a fresh directory by default. Resume preserves the original scope and source edition;\nuse --subject again for a single-project result, and --durable for an existing mirror.\nUnknown reservations are never resent. Inspect and export perform no scientific dispatch.\n'''
    files['RUN_COMMANDS.md'] = commands.encode()
    lines = ['# Task30 practical B6 result', '',
             f"Status: {result['status']}. Complete candidates: {result['candidate_complete']}/20. Delivered projects: {result['delivered']}/10.",
             f"Actual model starts: {result['model_starts']}; consumer binds: {result['binds']}; full evaluations: {result['evaluations']}.", '',
             'Pinned Qwen2.5-14B Q4_K_M only. Fresh A seed 1730 and B seed 2718; no CPU ownership optimizer, R2, model substitution, historical fallback, or default promotion.', '',
             '| Project | A | B | Selected | Reason | Delivery |', '|---|---|---|---|---|---|']
    for subject in state['subjects']:
        a, b, selected = [r for r in result['rows'] if r['subject'] == subject]
        desc = lambda r: r['status'] + (f" (K={r['K']})" if r.get('K') is not None else '')
        lines.append(f"| {subject} | {desc(a)} | {desc(b)} | {selected.get('selected') or 'None'} | {selected.get('selection_reason') or 'Unavailable'} | {selected['status']} |")
    lines.extend(['', 'Raw quality and K uncertainty', '',
                  'RESULTS.csv records each candidate metric vector and operands R/K and B/T without postprocessing. Nonselected maps are HOST_SCORED only. Selected acceptance evidence comes from the original consumer and full evaluator. Missing measurements remain missing.',
                  'SELECTIONS.json records both vectors, K differences and relabel-invariant agreement. Stable A on a tradeoff or equality is a declared priority, not proof of best K. A larger K can lower IFN without reducing R.',
                  'This is one two-candidate delivery attempt per input, not two independent repetitions of that route. All ten inputs were development-exposed; none is held out. Construction success does not prove architectural accuracy or ten-project reliability.', '',
                  'Readiness: observed delivery supports only the listed inputs and statuses. Quality remains experimental; no general quality benefit or optimal K is established by this campaign. Historical comparisons, when available, must use authenticated matching input and metric editions.', '',
                  'Delivery: this archive is generated and verified locally on its producing runtime. Browser download and landed-copy status are recorded separately by the executing chat; creation is not evidence of a chat attachment.'])
    if comparisons:
        lines.extend(['', 'Historical comparisons: ' + json.dumps(dict(__import__('collections').Counter(r['relation'] for r in comparisons)), sort_keys=True) +
                      '. These are authenticated saved CPU/hybrid controls, never new executions or fallback candidates; see HISTORICAL_COMPARISONS.json.'])
    if result.get('failure'):
        lines.extend(['', 'Literal campaign failure: `' + result['failure'] + '`'])
    files['REPORT.md'] = ('\n'.join(lines) + '\n').encode()
    files['OMISSIONS_AND_PROVENANCE.md'] = ("# Evidence scope\n\nFull private transport evidence retains repeated prompts, HTTP envelopes and token contexts. "
        "This compact report contains every available literal model response, original file hashes, per-call variable data, and shared source templates. "
        "Owner facts and graph edges occur once per project. Selected P0 omits the repeated consumer snapshot; its exact return hash and equality receipt remain. "
        "Weights, environments, full input bundles and old reports are excluded. Failed and partial candidate state remains explicit. "
        "Model, input and code references identify the frozen edition; all ten inputs are development-exposed.\n").encode()
    put('MANIFEST.json', dict(files={n: dict(bytes=len(b), sha256=sha(b)) for n, b in sorted(files.items())}))
    with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, body in sorted(files.items()):
            archive.writestr(name, body)
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(n.casefold() for n in names)), 'REPORT_DUPLICATE_NAMES')
        for name in names:
            p = PurePosixPath(name)
            require(not p.is_absolute() and '..' not in p.parts and ':' not in name and '\\' not in name, 'REPORT_UNSAFE_NAME')
        manifest = json.loads(archive.read('MANIFEST.json'))['files']
        require(set(names) == set(manifest) | {'MANIFEST.json'} and archive.testzip() is None, 'REPORT_COVERAGE_CRC')
        for name, meta in manifest.items():
            body = archive.read(name)
            require(meta == dict(bytes=len(body), sha256=sha(body)), 'REPORT_MEMBER_HASH')
    return dict(path=str(path), bytes=path.stat().st_size, sha256=sha(path.read_bytes()), verification='SAFE_UNIQUE_MANIFEST_SIZES_SHA256_CRC_PASS')
