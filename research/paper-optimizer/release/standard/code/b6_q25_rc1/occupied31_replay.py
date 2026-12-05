"""Authenticate historical bytes and compile a strictly contiguous reuse plan."""
import base64
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath

from .binding import raw, sha, require, SUBJECTS
from . import guard, paged_io as old, paged_evidence as ev, practical30, occupied31 as new
from .completion import known_full_return
from steerdec.pilot_runtime import canonical_json, fingerprint
from va.initializer import template

ARCHIVE_SHA = 'cd7de8a12d1469b75da28cf198b494993fff81634628480094766df43e75dff1'
ARCHIVE_BYTES = 125486805
EDITION_SHA = '577031e8001a3b011b633420860ad90599a06ad7aed088f5eed8837565642260'


class Source:
    def __init__(self, path):
        self.path = Path(path)
        require(self.path.stat().st_size == ARCHIVE_BYTES and sha(self.path.read_bytes()) == ARCHIVE_SHA, 'TASK30_ARCHIVE_IDENTITY')
        self.z = zipfile.ZipFile(self.path)
        names = self.z.namelist()
        require(len(names) == len(set(n.casefold() for n in names)) and self.z.testzip() is None, 'TASK30_ARCHIVE_CRC_OR_NAMES')
        self.manifest = self.get('MANIFEST.json')['files']
        require(set(names) == set(self.manifest) | {'MANIFEST.json'}, 'TASK30_MANIFEST_COVERAGE')
        for item in self.z.infolist():
            p, n = PurePosixPath(item.filename), item.filename
            require(not p.is_absolute() and '..' not in p.parts and '\\' not in n and ':' not in n
                    and not item.is_dir() and not stat.S_ISLNK(item.external_attr >> 16), 'TASK30_UNSAFE_MEMBER')
            if n in self.manifest:
                self.bytes(n)
        require(sha(raw(self.get('EDITION.json'))) == EDITION_SHA, 'TASK30_EDITION_IDENTITY')

    def bytes(self, name):
        value = self.z.read(name)
        if hasattr(self, 'manifest'):
            item = self.manifest[name]
            require(len(value) == item['bytes'] and sha(value) == item['sha256'], 'TASK30_MEMBER_CHANGED:' + name)
        return value

    def get(self, name):
        return old.parse(self.bytes(name).decode())

    def receipt(self, name):
        return dict(path=name, **self.manifest[name])


def authenticate_call(source, prefix, req, p, e, cell, native, identity):
    names = source.manifest
    require(prefix + '/RECEIVED.json' in names and prefix + '/RESERVED.json' in names, 'UNKNOWN_DISPATCH_NO_REUSE')
    received = source.get(prefix + '/RECEIVED.json')
    reservation = source.get(prefix + '/RESERVED.json')
    label = '/'.join(prefix.split('/')[-2:])
    expected = dict(source_id=cell['cell_id'] + ':' + label + ':' + req.kind, kind=req.kind,
                    parent_sha256=sha(raw(p)), input_sha256=sha(raw(e)), request_sha256=req.binding,
                    model_identity=identity)
    require(all(received.get(k) == reservation.get(k) == v for k, v in expected.items()), 'SAVED_RESPONSE_BINDING')
    require(source.bytes(prefix + '/REQUEST.json') == raw(req.payload), 'SAVED_REQUEST_BYTES')
    require(known_full_return(received) and received['usable'] and not received['terminal_failure'], 'UNKNOWN_OR_INCOMPLETE_NO_REUSE')
    require(source.bytes(prefix + '/RAW_RESPONSE.txt') == received['content'].encode(), 'SAVED_LITERAL_RAW_BYTES')
    require(source.bytes(prefix + '/compiled.gbnf') == req.grammar, 'SAVED_GRAMMAR_BYTES')
    capacity = source.get(prefix + '/CAPACITY.json')
    for key in ('tokenizer_identity', 'input_tokens', 'input_bytes', 'request_sha256', 'output_reserve'):
        require(capacity[key] == req.receipt[key], 'SAVED_CAPACITY_IDENTITY:' + key)
    require({k: v for k, v in capacity['native'].items() if k != 'converter_seconds'} ==
            {k: v for k, v in req.receipt['native'].items() if k != 'converter_seconds'}, 'SAVED_NATIVE_CONVERTER_IDENTITY')
    events = [source.get(n) for n in sorted(names) if n.startswith(prefix + '/events/')]
    starts = [x['data'] for x in events if x['kind'] == 'transport_start']
    results = [x['data'] for x in events if x['kind'] == 'transport_result']
    require(len(starts) == len(results) == 1, 'SAVED_ONE_PHYSICAL_START')
    for event in starts + results:
        require(event['payload'] == req.payload and event['payload_sha256'] == fingerprint(req.payload)
                and event['logical_request_id'] == received['source_id'] and event['physical_index'] == 0,
                'SAVED_TRANSPORT_REQUEST_BYTES')
    transport = results[0]
    require(transport['status'] == 200 and not transport.get('ambiguous_generation'), 'SAVED_TRANSPORT_UNKNOWN')
    provider = old.parse(base64.b64decode(transport['raw_body_base64']).decode())
    require(provider == received['details']['provider_object'] and provider['response'] == received['content'], 'SAVED_HTTP_RETURN_BINDING')
    require(received['details']['physical_requests'] == results and not received['details'].get('identity_failure'), 'SAVED_TRANSPORT_RECEIPTS')
    req.reconcile(provider)
    require(native.accepts(req.grammar, received['content']), 'SAVED_NATIVE_REJECTION')
    rendered = source.get(prefix + '/RENDER_ONLY.json')
    require(rendered.get('_debug_info', {}).get('rendered_template') == template(req.payload), 'SAVED_ACTUAL_TEMPLATE')
    require(source.get(prefix + '/AFTER_MODEL.json')['identity'] == identity, 'SAVED_AFTER_MODEL')
    receipt = dict(source_archive_sha256=ARCHIVE_SHA, source_id=received['source_id'], source_prefix=prefix,
                   request_sha256=req.binding, wire_request_sha256=sha(canonical_json(req.payload).encode()),
                   parent_sha256=sha(raw(p)), input_sha256=sha(raw(e)), received_sha256=sha(raw(received)),
                   raw_response_sha256=sha(received['content'].encode()), grammar_sha256=sha(req.grammar),
                   tokenizer_identity_sha256=sha(raw(req.receipt['tokenizer_identity'])), model_identity=identity,
                   source_records={n.rsplit('/', 1)[-1]: source.receipt(n) for n in [prefix + '/' + v for v in
                                   ('REQUEST.json', 'RESERVED.json', 'RECEIVED.json', 'RAW_RESPONSE.txt', 'CAPACITY.json', 'compiled.gbnf')]},
                   historical_physical_starts=1, new_physical_starts=0, decision='AUTHENTICATED_IDENTICAL_CONTIGUOUS_PREFIX')
    return received, receipt


def compile_plan(source, evidences, views, accounting, native, identity, store):
    require(source.get('TOKENIZER.json')['identity'] == accounting.identity, 'TASK30_TOKENIZER_IDENTITY')
    rows, all_proofs, controls = [], [], {}
    for subject in SUBJECTS:
        e, view = evidences[subject], views[subject]
        require(source.get('inputs/' + subject + '/EVIDENCE.json') == e and
                source.get('inputs/' + subject + '/VIEW.json') == view, 'SAVED_INPUT_VIEW_IDENTITY')
        for candidate, seed in practical30.SEEDS.items():
            cid = subject + '__' + candidate
            cell = dict(subject=subject, candidate=candidate, seed=seed, cell_id=cid)
            root = 'candidates/' + cid
            historical = source.get(root + '/INIT.json')
            require(historical['final_valid'], 'TASK30_CHAIN_INCOMPLETE')
            p, current, difference, reused = None, None, None, []
            for index, row in enumerate(historical['calls']):
                label = f'calls/{index:03d}'
                require(row['label'] == label, 'SAVED_CALL_SEQUENCE')
                if index == 0:
                    req = old.Request(ev.catalog_request(view, seed), 'catalog', accounting, native, seed)
                    old_q = old_exposure = None
                else:
                    req, old_q, old_exposure, _ = ev.fitted(view, p, e, accounting, native, seed)
                received, proof = authenticate_call(source, root + '/' + label, req, p, e, cell, native, identity)
                if subject == SUBJECTS[0] and candidate == 'A' and index == 0:
                    try:
                        authenticate_call(source, root + '/' + label, req, {'changed_parent': True}, e, cell, native, identity)
                    except ValueError as exc:
                        require(str(exc) == 'SAVED_RESPONSE_BINDING', 'NEGATIVE_REUSE_WRONG_FAILURE')
                        store.put('REUSE_NEGATIVE_CHECK.json', dict(status='PASS', changed_parent_rejected=str(exc), new_starts=0), True)
                    else:
                        raise ValueError('NEGATIVE_REUSE_ACCEPTED_CHANGED_PARENT')
                if difference is None:
                    if index == 0:
                        new_req, q = req, None
                    else:
                        new_req, q, exposure, reductions = new.fitted(view, current, e, accounting, native, seed)
                    equal = (raw(new_req.payload) == source.bytes(root + '/' + label + '/REQUEST.json')
                             and sha(raw(current)) == received['parent_sha256'] and new_req.grammar == req.grammar)
                    if equal:
                        reused.append(proof)
                        current = new.initial(old.catalog(old.parse(received['content'])), e) if index == 0 else new.apply(
                            current, e, q, old.parse(received['content']), received['parent_sha256'])
                    else:
                        difference = dict(index=index, historical_request_sha256=req.binding, new_request_sha256=new_req.binding,
                                          parent_sha256=sha(raw(current)), unresolved=len(current['unresolved']),
                                          historical_handles=old_q['handles'], new_handles=q['handles'],
                                          historical_destinations=old_q['destinations'], new_destinations=q['destinations'],
                                          reason='FIRST_ACTUAL_FITTED_REQUEST_DIFFERENCE')
                        store.put('first-divergence/' + cid + '/REQUEST.json', new_req.payload, True)
                        store.put('first-divergence/' + cid + '/PARENT.json', current, True)
                        store.put('first-divergence/' + cid + '/CAPACITY.json', new_req.receipt, True)
                if index == 0:
                    p = old.initial(old.catalog(old.parse(received['content'])), e)
                else:
                    require(source.get(root + '/' + label + '/PARENT.json') == p, 'SAVED_PARENT_BYTES')
                    require(source.get(root + '/' + label + '/QUESTION.json') == old_q, 'SAVED_QUESTION')
                    require(source.get(root + '/' + label + '/EXPOSURE.json') == old_exposure, 'SAVED_EXPOSURE')
                    child = old.apply(p, e, old_q, old.parse(received['content']), sha(raw(p)))
                    commit = source.get(root + '/' + label + '/COMMIT.json')
                    require(commit['parent_sha256'] == sha(raw(p)) and commit['child_sha256'] == sha(raw(child))
                            and commit['received_sha256'] == sha(raw(received)) and commit['action'] == old.parse(received['content']), 'SAVED_COMMIT')
                    p = child
                all_proofs.append(dict(cell_id=cid, index=index, authenticated=True, reused=index < len(reused), **proof))
            require(p == source.get(root + '/CHECKPOINT.json') and not p['unresolved'], 'SAVED_COMPLETE_CHAIN')
            final = practical30.checked_final(historical['final'], e)
            require(final['owners'] == p['owners'], 'SAVED_FINAL_OWNERS')
            controls[cid] = dict(final, score=dict(final['score'], **new.ned(final['score']['sizes'])))
            result = dict(cell_id=cid, subject=subject, candidate=candidate, seed=seed, N=len(e['components']),
                          authenticated_historical_calls=len(historical['calls']), reusable_calls=len(reused),
                          reused_catalogs=1, reused_owner_calls=len(reused) - 1, first_difference=difference,
                          unresolved_at_divergence=len(current['unresolved']), live_start_allowance=len(current['unresolved']),
                          fully_reused_control=difference is None, prefix=reused)
            rows.append(result)
            store.put('replay-cells/' + cid + '.json', result, True)
            print('PROVEN_PREFIX', cid, len(reused), 'remaining', len(current['unresolved']), flush=True)
    plan = dict(schema='TASK31_COMPILED_REPLAY_PLAN_V1', profile=new.PROFILE, source_archive_sha256=ARCHIVE_SHA,
                source_edition_sha256=EDITION_SHA, tokenizer_identity=accounting.identity, model_identity=identity,
                cells=rows, reusable_calls=sum(r['reusable_calls'] for r in rows),
                paired_live_start_allowance=sum(r['live_start_allowance'] for r in rows), fresh_observation_allowance=27,
                binds_max=11, evaluations_max=11, actual_new_starts_when_planned=0)
    require(sum(r['authenticated_historical_calls'] for r in rows) == 605, 'TASK30_CALL_COHORT')
    plan['total_live_start_allowance'] = plan['paired_live_start_allowance'] + 27
    store.put('PREFIX_IDENTITY.json', dict(status='PASS', calls=all_proofs, authenticated_calls=605), True)
    store.put('CONTROLS.json', controls, True)
    store.put('REPLAY_PLAN.json', plan, True)
    return plan


class PrefixReuse:
    def __init__(self, source, plan, native, identity):
        self.source, self.plan, self.native, self.identity = source, plan, native, identity
        self.stopped = False

    def __call__(self, store, label, req, p, e, cell):
        index = int(label.split('/')[-1])
        if index >= self.plan['reusable_calls']:
            self.stopped = True
            store.put('HISTORICAL_REPLAY_STOPPED.json', dict(first_difference=self.plan['first_difference'],
                      permanent=True, historical_prefix_calls=self.plan['reusable_calls']), True)
            return None
        require(not self.stopped and cell['subject'] == self.plan['subject'] and cell['seed'] == self.plan['seed'], 'NO_POST_DIVERGENCE_OR_CROSS_CELL_REUSE')
        old_cell = dict(cell, cell_id=self.plan['cell_id'])
        try:
            received, proof = authenticate_call(self.source, 'candidates/' + self.plan['cell_id'] + '/' + label,
                                                req, p, e, old_cell, self.native, self.identity)
            require(proof == self.plan['prefix'][index], 'COMPILED_PREFIX_CHANGED')
        except ValueError as exc:
            raise practical30.SharedIntegrity(str(exc)) from exc
        store.put(label + '/REUSE.json', proof, True)
        return received
