"""Opt-in complete-bank, selected-consumer delivery. Original science is unchanged."""
import argparse
import contextlib
import math
import os
import stat
import subprocess
import sys
import time
import traceback
import zipfile
from pathlib import Path
from va.common import decode, raw, read, require, sha
from consumer_runtime.steerdec.pilot_contracts import PilotConfig, PilotState
from . import CONDITION, baseline, baseline_only, core, cached_core, decision_card, runner, storage

SCHEMA = 'VA-B6-SELECTED-DELIVERY-1'
ENGINE_SCHEMA = 'VA-B6-SELECTED-DELIVERY-ENGINE-1'
BUDGET = dict(primary_hierarchies=1, primary_host_cuts=10, selected_consumer_binds=1,
              per_build_wall_seconds=120, consumer_timeout_seconds=600, run_wall_seconds=3600,
              enforcement='Between-merge core and between-stage request checks are cooperative; consumer timeout is enforced by subprocess.run')
BASE_FILES = ('METHOD.json', 'EVENTS.jsonl', 'RAW_BANK.json', 'WITNESSES.json',
              'descriptor.json', 'input-manifest.json', 'components.json', 'context.json',
              'profile.json', 'runtime-binding.json', 'consumer.py',
              'selected/P0.jsonl', 'selected/SEAL.json', 'selected/PROCESS.json',
              'selected/consumer/bind.json', 'selected/consumer/bind-receipt.json',
              'selected/consumer/configuration.json', 'selected/consumer/assignment.json')
DERIVED = ('DECISION_CARD.json', 'DECISION_CARD.md', 'PLACEMENT_PROVENANCE.json')
HOST_CHECKS = 0


def backend_identity(engine):
    require(engine in ('reference', cached_core.ENGINE), 'DELIVERY_UNKNOWN_ENGINE')
    module = core if engine == 'reference' else cached_core
    return dict(contract='VA-B6-DELIVERY-BACKEND-1', engine=engine,
                source_member='source/va_struct_core/' + Path(module.__file__).name,
                source_sha256=sha(Path(module.__file__).read_bytes()),
                semantics='REFERENCE_CORE' if engine == 'reference' else cached_core.CONTRACT)


def logical_files(method):
    require(method['schema'] in (SCHEMA, ENGINE_SCHEMA), 'DELIVERY_METHOD_SCHEMA')
    extra = ('BACKEND.json',) if method['schema'] == ENGINE_SCHEMA else ()
    if method.get('expected_bank_sha256') is not None:
        extra += ('EQUIVALENCE.json',)
    return BASE_FILES + extra


def validate_bank(bank, binding, components, on_cut=None):
    """Use every original host check, plus saved-score and canonical-bank checks."""
    global HOST_CHECKS
    n = binding['N']; cap = binding['cap']; constraints = binding['constraints']
    require(n >= 12 and cap == n // 2 and constraints['min_mass'] == 1 and
            constraints['max_mass'] == cap and constraints['additional'] == [] and
            constraints['k_min'] == 3 and constraints['k_max'] == 12, 'DELIVERY_PROFILE')
    require(len(components) == n and len({c['component_id'] for c in components}) == n and
            all(c['entity_mass'] == 1 and len(c['entity_ids']) == 1 for c in components), 'DELIVERY_COMPONENTS')
    axis = sorted(c['entity_ids'][0] for c in components)
    require(len(set(axis)) == n and sha(raw(axis)) == binding['population_sha256'], 'DELIVERY_POPULATION')
    e = dict(constraints=constraints, consumption_profile=binding['consumption_profile'],
             components={c['component_id']: c['component_id'] for c in components},
             component_entities={c['component_id']: c['entity_ids'] for c in components},
             masses={c['component_id']: 1 for c in components})
    data = dict(e=e, nodes=axis)
    require([c['K'] for c in bank['cuts']] == list(core.KS), 'DELIVERY_COMPLETE_BANK')
    for cut in bank['cuts']:
        require(type(cut['K']) is int and type(cut['modularity']) in (int, float) and
                math.isfinite(cut['modularity']), 'DELIVERY_FINITE_SCORE')
        groups = core.canonical(cut['groups'])
        require(len(groups) == cut['K'] and sorted(u for g in groups for u in g) == axis and
                all(1 <= len(g) <= cap for g in groups), 'DELIVERY_CUT_UNIVERSE_CAP')
        require(cut['groups'] == [list(g) for g in groups] and sha(raw(groups)) == cut['partition_identity'] and
                cut['assignments'] == core.assignments(groups) and cut['sizes'] == [len(g) for g in groups],
                'DELIVERY_CANONICAL_CUT')
        if on_cut:
            on_cut()
        HOST_CHECKS += 1
        storage.host_validate(data, cut)
    return core.select(bank['cuts'])


def validate_pair(files, binding, cut, method_sha256, subject, *, condition=CONDITION):
    """Authentic original-consumer schema, also usable with historical fixtures."""
    pbody = files['selected/P0.jsonl']; p = decode(pbody); s = decode(files['selected/SEAL.json'])
    state = p['validated_state']; cfg = p['validated_configuration']; lineage = p['lineage']
    require(p['record_hash'] == sha(raw({k: v for k, v in p.items() if k != 'record_hash'})) == s['record_hash'] and
            s['P0_sha256'] == sha(pbody), 'DELIVERY_PAIR_HASH')
    require(p['project'] == subject and p['origin'] == p['arm'] == s['origin'] == 'CPU_STRUCTURAL' and
            p['k'] == cut['K'], 'DELIVERY_PAIR_SUBJECT')
    require(lineage['method_sha256'] == method_sha256 and lineage['descriptor_sha256'] == binding['descriptor_sha256'] and
            lineage['condition'] == condition and lineage['consumption_profile'] == binding['consumption_profile'], 'DELIVERY_LINEAGE')
    require(state['assignments'] == cut['assignments'] and
            lineage['assignment_sha256'] == s['assignment_sha256'] == sha(raw(cut['assignments'])), 'DELIVERY_OWNERS')
    require(state['preparation_id'] == binding['input_id'] and cfg['entity_ids'] == sorted(r['entity_id'] for r in cut['assignments']) and
            cfg['num_services'] == cut['K'] and cfg['service_ids'] == [f'S{i:02d}' for i in range(1, cut['K'] + 1)] and
            cfg['constraints'] == binding['constraints']['additional'] and p['catalog'] == [dict(id=x) for x in cfg['service_ids']],
            'DELIVERY_CONFIGURATION')
    verified = PilotState.from_candidate(binding['input_id'], state['assignments'], PilotConfig.from_dict(cfg))
    require(verified.state_id == state['state_id'] == s['state_id'], 'DELIVERY_STATE_ID')
    require(lineage['model_starts'] == lineage['R2_starts'] == 0 and s['downstream_R2_qualified'] is False, 'DELIVERY_SCOPE')
    receipt = decode(files['selected/consumer/bind-receipt.json']); bound = decode(files['selected/consumer/bind.json'])
    require(receipt == s['consumer_receipt'] and receipt['returncode'] == 0 and receipt['data_only'] is True and
            receipt['descriptor_sha256'] == binding['descriptor_sha256'] and
            receipt['output_sha256'] == sha(files['selected/consumer/bind.json']), 'DELIVERY_BIND_RECEIPT')
    require(bound['project'] == subject and bound['origin'] == 'EXPLICIT_CALLER_ASSIGNMENT' and
            bound['snapshot']['input']['original']['parent'] == state and bound['metric_view']['configuration'] == cfg,
            'DELIVERY_BIND_STATE')
    require(decode(files['selected/consumer/assignment.json']) == cut['assignments'] and
            decode(files['selected/consumer/configuration.json']) == cfg, 'DELIVERY_BIND_REQUEST')
    return dict(P0=baseline.identity(pbody), SEAL=baseline.identity(files['selected/SEAL.json']),
                state_id=state['state_id'], partition_identity=cut['partition_identity'], K=cut['K'])


def authenticate(files):
    return authenticate_profile(files)


def authenticate_profile(files, profile=None):
    """Shared chain checks; a new profile supplies explicit schema and selection checks."""
    m = decode(files['METHOD.json']); subject = baseline.safe_subject(m['subject']); binding = m['input']
    expected_condition = CONDITION if profile is None else profile.CONDITION
    require(m['schema'] in ((SCHEMA, ENGINE_SCHEMA) if profile is None else (profile.SCHEMA,)) and m['condition'] == expected_condition and m['origin'] == 'CPU_STRUCTURAL', 'DELIVERY_METHOD')
    if m['schema'] == ENGINE_SCHEMA or profile is not None:
        backend = m['execution_backend']; require(backend == backend_identity(backend['engine']), 'DELIVERY_BACKEND_IDENTITY')
        require(m['source_closure'][backend['source_member']] == backend['source_sha256'], 'DELIVERY_BACKEND_SOURCE_CLOSURE')
        execution = decode(files['BACKEND.json'])
        require(execution['execution_backend'] == backend and execution['status'] == 'COMPLETE' and
                execution['timeout_seconds'] == 120, 'DELIVERY_BACKEND_RECEIPT')
    else:
        require('execution_backend' not in m and 'expected_bank_sha256' not in m, 'DELIVERY_LEGACY_ENGINE_CONFLICT')
    require(m['algorithm'] == (dict(K=list(core.KS), epsilon=core.EPS, selector='MOD_PEAK_PRIMARY') if profile is None else profile.ALGORITHM), 'DELIVERY_ALGORITHM')
    require(m['source_closure']['source/va_struct_core/core.py'] == sha(Path(core.__file__).read_bytes()), 'DELIVERY_SCIENTIFIC_SOURCE')
    require(m['budget'] == BUDGET, 'DELIVERY_BUDGET')
    for name, ident in m['input_files'].items():
        require(baseline.identity(files[name]) == ident, 'DELIVERY_INPUT_IDENTITY:' + name)
    require(set(m['input_files']) == {'descriptor.json', 'input-manifest.json', 'components.json', 'context.json',
                                    'profile.json', 'runtime-binding.json', 'consumer.py'}, 'DELIVERY_INPUT_SET')
    require(sha(files['descriptor.json']) == binding['descriptor_sha256'] and
            sha(files['input-manifest.json']) == binding['manifest_sha256'] and
            sha(files['components.json']) == binding['components_sha256'], 'DELIVERY_BOUND_INPUT')
    d = decode(files['descriptor.json']); manifest = decode(files['input-manifest.json'])['members']
    require(d['subject_id'] == subject and d['preparation_id'] == binding['input_id'] and
            d['preparation_id'] == 'parser-b:' + sha(raw(d['scientific_binding']).rstrip(b'\n')), 'DELIVERY_DESCRIPTOR')
    # The preparation uses compact JSON without the canonical helper's newline.
    for logical, role in [('components.json', 'components'), ('context.json', 'context'), ('profile.json', 'profile'),
                          ('runtime-binding.json', 'runtime_binding'), ('consumer.py', 'consumer')]:
        require(manifest[d['roles'][role]] == baseline.identity(files[logical]), 'DELIVERY_MANIFEST_ROLE:' + role)
    consumption = binding['consumption_profile']
    require(consumption['descriptor_sha256'] == binding['descriptor_sha256'] and consumption['input_id'] == binding['input_id'] and
            consumption['effective_constraints'] == binding['constraints'], 'DELIVERY_CONSUMPTION_PROFILE')
    require(sha(files['WITNESSES.json']) == m['witnesses_sha256'], 'DELIVERY_WITNESSES')
    events = baseline.journal(files['EVENTS.jsonl']); mh = sha(files['METHOD.json'])
    def one(kind):
        found = [e for e in events if e['kind'] == kind]; require(len(found) == 1, 'DELIVERY_EVENT:' + kind)
        return found[0]
    frozen = one('METHOD_FROZEN'); start = one('BUILD_START'); returned = one('BUILD_RETURN'); validated = one('BANK_VALIDATED')
    require(frozen['sha256'] == mh and returned['sha256'] == sha(files['RAW_BANK.json']) and
            events.index(frozen) < events.index(start) < events.index(returned) < events.index(validated), 'DELIVERY_BUILD_CHAIN')
    if m['schema'] == ENGINE_SCHEMA or profile is not None:
        recorded = one('BACKEND_RECORDED')
        require(recorded['sha256'] == sha(files['BACKEND.json']) and
                events.index(returned) < events.index(recorded) < events.index(validated), 'DELIVERY_BACKEND_EVENT')
    if m.get('expected_bank_sha256') is not None:
        require(decode(files['EQUIVALENCE.json']) == dict(expected_sha256=m['expected_bank_sha256'],
                actual_sha256=sha(files['RAW_BANK.json']), status='BYTE_IDENTICAL') and
                m['expected_bank_sha256'] == sha(files['RAW_BANK.json']), 'DELIVERY_REQUIRED_BANK_EQUIVALENCE')
    bank = decode(files['RAW_BANK.json']); selection = validate_bank(bank, binding, decode(files['components.json']))
    require(validated['selection'] == selection and validated['host_validated_cuts'] == 10, 'DELIVERY_VALIDATED_SELECTION')
    cut = next(c for c in bank['cuts'] if c['K'] == selection['K'])
    if profile is not None:
        cut = profile.validate_search(files, m, bank, selection)
    pair = validate_pair(files, binding, cut, mh, subject, condition=expected_condition)
    original_cfg = decode(files['context.json'])['configuration']
    expected_cfg = dict(original_cfg, num_services=cut['K'], service_ids=[f'S{i:02d}' for i in range(1, cut['K'] + 1)])
    require(decode(files['selected/consumer/configuration.json']) == expected_cfg, 'DELIVERY_ORIGINAL_CONFIGURATION')
    process = decode(files['selected/PROCESS.json']); receipt = decode(files['selected/consumer/bind-receipt.json'])
    command = receipt['command']; folder = Path(m['output']) / 'selected' / 'consumer'
    expected = [m['interpreter']['executable'], '-I', '-B', m['published_input']['consumer']['path'], 'bind',
                '--input-dir', str(Path(m['published_input']['descriptor']).parent),
                '--runtime-root', process['runtime_root'], '--output', str(folder / 'bind.json'),
                '--configuration', str(folder / 'configuration.json'), '--assignment', str(folder / 'assignment.json')]
    require(command == expected and process['command'] == command and process['status'] == 'RETURNED' and
            process['returncode'] == 0 and process['stdout'] == receipt['stdout'] and process['stderr'] == receipt['stderr'] and
            process['timeout_seconds'] == 600 and process['runtime_root'] == receipt['runtime_root'], 'DELIVERY_PROCESS_CHAIN')
    entered = one('CONSUMER_ENTER'); finished = one('CONSUMER_RETURN')
    require(entered['command'] == command and finished['process_sha256'] == sha(files['selected/PROCESS.json']) and
            events.index(validated) < events.index(entered) < events.index(finished), 'DELIVERY_CONSUMER_EVENT_CHAIN')
    return dict(schema=m['schema'], subject=subject, baseline_status='READY', method_sha256=mh,
                bank=baseline.identity(files['RAW_BANK.json']), selected=pair, selection=selection,
                candidates=[dict(K=c['K'], partition_identity=c['partition_identity'],
                                 status='ORIGINAL_CONSUMER_BOUND' if c['partition_identity'] == cut['partition_identity'] else 'HOST_VALIDATED_ONLY')
                            for c in bank['cuts']],
                automatic_promotion=False, architecture_correctness='UNASSESSED', downstream_R2_qualified=False,
                verification_scope='Saved complete bank and original selected-consumer chain; no consumer replay')


def source_files(root):
    root = Path(root)
    require(not list(root.glob('candidates/**/SEAL.json')), 'ALTERNATIVE_SEALS_FORBIDDEN')
    return {n: (root / n).read_bytes() for n in logical_files(read(root / 'METHOD.json'))}


def derived(files):
    card, rows = decision_card.make(decode(files['RAW_BANK.json']), decode(files['WITNESSES.json']),
                                    decode(files['METHOD.json'])['input']['cap'])
    return {'DECISION_CARD.json': raw(card), 'DECISION_CARD.md': decision_card.readable(card),
            'PLACEMENT_PROVENANCE.json': raw(rows)}


def inspect(root):
    root = Path(root)
    try:
        files = source_files(root); ready = authenticate(files)
        marker = root / 'READY.json'
        if marker.exists():
            require(read(marker) == ready, 'DELIVERY_READINESS_CONFLICT')
            publication = 'READY'
        else:
            publication = 'AUTHENTICATED_PAIR_WITHOUT_READINESS'
        return dict(status=publication, readiness=ready, scientific_dispatches=0)
    except Exception as exc:
        return dict(status='UNAVAILABLE', scientific_dispatches=0,
                    error=dict(type=type(exc).__name__, message=str(exc), traceback=traceback.format_exc()))


def write_zip(path, files):
    entries = [dict(path=n, **baseline.identity(b), origin='Selected delivery request',
                    purpose='Authenticated evidence or saved-only derivation', evidence_class='DELIVERY') for n, b in sorted(files.items())]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        schema = decode(files['METHOD.json'])['schema'] if 'METHOD.json' in files else ENGINE_SCHEMA
        for n, b in sorted({**files, 'MANIFEST.json': raw(dict(schema=schema, files=entries))}.items()):
            baseline.safe_member(n); z.writestr(n, b)


def verify(path, expected_sha256=None):
    if expected_sha256:
        require(sha(Path(path).read_bytes()) == expected_sha256, 'DELIVERY_EXPECTED_CAPSULE')
    receipt = baseline_only.verify_report(path)
    with zipfile.ZipFile(path) as z:
        method = decode(z.read('METHOD.json')); names = logical_files(method)
        require(decode(z.read('MANIFEST.json'))['schema'] == method['schema'], 'DELIVERY_CAPSULE_SCHEMA')
        require(set(z.namelist()) == set(names) | set(DERIVED) | {'MANIFEST.json', 'READY.json'}, 'DELIVERY_EXACT_MEMBERS')
        files = {n: z.read(n) for n in names}; ready = authenticate(files)
        require(decode(z.read('READY.json')) == ready, 'DELIVERY_READY_BYTES')
        for n, b in derived(files).items():
            require(z.read(n) == b, 'DELIVERY_DERIVED_BYTES:' + n)
    return dict(receipt, schema=method['schema'], subject=ready['subject'], selected=ready['selected'],
                host_validation_cut_occurrences=10, scientific_dispatches=0)


def export(root, output):
    root = Path(root); files = source_files(root); ready = authenticate(files)
    require(read(root / 'READY.json') == ready, 'DELIVERY_READY_REQUIRED')
    files['READY.json'] = raw(ready); files.update(derived(files))
    write_zip(output, files)
    return verify(output)


def recover(root, output=None):
    """Only complete authenticated pairs qualify; never resume a build or bind."""
    root = Path(root); files = source_files(root); ready = authenticate(files)
    storage.publish(root / 'READY.json', ready)
    for n, b in derived(files).items():
        if (root / n).exists():
            require((root / n).read_bytes() == b, 'RECOVERY_DERIVED_CONFLICT:' + n)
        else:
            baseline.write_new(root / n, b)
    processing = dict(schema=SCHEMA, operation='SAVED_ONLY_RECOVERY', method_sha256=sha(files['METHOD.json']),
                      processor_sha256=sha(Path(__file__).read_bytes()), scientific_dispatches=0)
    storage.publish(root / 'RECOVERY.json', processing)
    return dict(processing, baseline_status='READY', export=export(root, output) if output else None)


def _fault(point):
    """Offline tests patch this no-op; there is no public fault or scientific override."""


@contextlib.contextmanager
def bind_guard(root, meta, processes):
    original = subprocess.run; active = [True]; authorized = []
    def audit(event, args):
        if not active[0]:
            return
        if event.startswith('socket.') or event in ('os.system', 'os.posix_spawn', 'os.spawn'):
            raise ValueError('DELIVERY_FORBIDDEN_PROCESS_OR_NETWORK')
        if event == 'subprocess.Popen':
            require(authorized and args[1] == authorized[-1], 'DELIVERY_UNAUTHORIZED_PROCESS')
            processes.append(dict(command=args[1], status='ENTERED'))
    sys.addaudithook(audit)
    def run(command, *args, **kwargs):
        folder = root / 'selected' / 'consumer'; runtime = str((runner.MAINTAINED / 'source/consumer_runtime').resolve())
        expected = [sys.executable, '-I', '-B', meta['consumer']['path'], 'bind', '--input-dir', str(Path(meta['descriptor']).parent),
                    '--runtime-root', runtime, '--output', str(folder / 'bind.json'), '--configuration', str(folder / 'configuration.json'),
                    '--assignment', str(folder / 'assignment.json')]
        require(command == expected and not processes and kwargs.get('timeout') == 600, 'DELIVERY_ONE_ORIGINAL_BIND')
        record = dict(command=command, runtime_root=runtime, timeout_seconds=600, status='STARTED_OUTCOME_UNKNOWN')
        storage.publish(root / 'selected/PROCESS_START.json', record)
        runner.journal(root, dict(kind='CONSUMER_ENTER', command=command))
        authorized.append(subprocess.list2cmdline(command) if os.name == 'nt' else command)
        try:
            result = original(command, *args, **kwargs)
            record.update(status='RETURNED', returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
            return result
        except BaseException as exc:
            def text(value):
                return value.decode('utf8', errors='replace') if isinstance(value, bytes) else value
            record.update(status='TIMEOUT_TERMINATED' if isinstance(exc, subprocess.TimeoutExpired) else 'UNKNOWN',
                          exception=type(exc).__name__, message=str(exc), traceback=traceback.format_exc(),
                          stdout=text(getattr(exc, 'stdout', None)), stderr=text(getattr(exc, 'stderr', None)))
            raise
        finally:
            authorized.pop()
            digest = storage.publish(root / 'selected/PROCESS.json', record)
            runner.journal(root, dict(kind='CONSUMER_RETURN', process_sha256=digest, status=record['status']))
    subprocess.run = run
    try:
        yield
    finally:
        active[0] = False; subprocess.run = original


def fresh_verify(path):
    script = ('import sys;sys.path.insert(0,sys.argv[1]);'
              'from va_struct_core.selected_delivery import main;'
              'sys.argv=["selected_delivery","verify","--capsule",sys.argv[2],"--expected-sha256",sys.argv[3]];main()')
    command = [sys.executable, '-I', '-B', '-c', script, str(runner.MAINTAINED / 'source'), str(path), sha(Path(path).read_bytes())]
    done = subprocess.run(command, capture_output=True, text=True, encoding='utf8', timeout=120)
    result = dict(command=command, returncode=done.returncode, stdout=done.stdout, stderr=done.stderr,
                  scope='FRESH_PROCESS_SAVED_ONLY_VERIFICATION')
    require(done.returncode == 0, 'DELIVERY_FRESH_VERIFY:' + done.stderr)
    result['verification'] = decode(done.stdout)
    return result


def execute(output, descriptor, subject, descriptor_sha256, manifest_sha256, expected_source_sha256=None,
            *, engine='reference', expected_bank_sha256=None, metric_guided=False, evaluate=False, evaluation_reference=None,trial_backend=None,search_seconds=None):
    api = sys.modules[__name__]
    if metric_guided:
        from . import metric_delivery as api
        api = api.for_profile(metric_guided,trial_backend,search_seconds)
        require(engine == 'cached-v1' and expected_bank_sha256, 'METRIC_CACHED_CONTROL_REQUIRED')
    require(not evaluate or metric_guided, 'EVALUATION_REQUIRES_METRIC_PROFILE')
    require(metric_guided or trial_backend in (None,'reference'),'TRIAL_BACKEND_REQUIRES_METRIC_PROFILE')
    require(metric_guided or search_seconds is None,'SEARCH_SECONDS_REQUIRES_PRACTICAL_PROFILE')
    start = time.monotonic(); root = None; first = None; owned = False; initial_host_checks = HOST_CHECKS
    state = dict(schema=ENGINE_SCHEMA, subject=subject, engine=engine, outcome='INCOMPLETE', baseline_status='NOT_ESTABLISHED',
                 delivery_status='NOT_VERIFIED', diagnostics_status='NOT_CREATED', errors=[], stages={}, processes=[],
                 activity=dict(primary_charged=0, hierarchy_entered=0, hierarchy_returned=0, primary_host_cuts=0,
                               seal_entered=0, seal_returned=0, genuine_bind_attempts=0, diagnostic_builds=0,
                               evaluator_calls=0, model_calls=0, R2_calls=0), budget=BUDGET)
    def stage(name, fn):
        state['phase'] = name; require(time.monotonic() - start <= 3600, 'REQUEST_COOPERATIVE_DEADLINE')
        row = dict(status='STARTED_OUTCOME_UNKNOWN'); state['stages'][name] = row; t = time.monotonic()
        runner.journal(root, dict(kind='STAGE_START', stage=name))
        try:
            result = fn(); row['status'] = 'COMPLETE'; return result
        except BaseException:
            row['status'] = 'FAILED'; raise
        finally:
            row['wall_seconds'] = time.monotonic() - t
            runner.journal(root, dict(kind='STAGE_END', stage=name, **row))
    try:
        root = baseline_only.safe_output(output, descriptor)
        require(not root.exists(), 'FRESH_OUTPUT_REQUIRED_NO_REDISPATCH'); root.mkdir(); root = root.resolve(); owned = True
        require(sys.version_info >= (3, 12), 'EXISTING_PYTHON_312_REQUIRED')
        backend = backend_identity(engine)
        if expected_bank_sha256 is not None:
            require(len(expected_bank_sha256) == 64 and all(c in '0123456789abcdef' for c in expected_bank_sha256), 'DELIVERY_EXPECTED_BANK_HASH')
        source = baseline_only.code_bindings()
        if expected_source_sha256:
            require(sha(raw(source)) == expected_source_sha256, 'EXPECTED_DELIVERY_SOURCE')
        meta = stage('authentication', lambda: baseline_only.input_metadata(descriptor, subject, descriptor_sha256, manifest_sha256))
        stage('storage_preflight', lambda: baseline_only.storage_probe(root / 'preflight'))
        d = read(descriptor); copied = {'descriptor.json': Path(descriptor), 'input-manifest.json': Path(descriptor).parent / 'manifest.json'}
        for logical, role in [('components.json', 'components'), ('context.json', 'context'), ('profile.json', 'profile'),
                              ('runtime-binding.json', 'runtime_binding'), ('consumer.py', 'consumer')]:
            copied[logical] = Path(descriptor).parent / d['roles'][role]
        for logical, path in copied.items():
            baseline.write_new(root / logical, path.read_bytes())
        data = stage('load', lambda: storage.load(descriptor))
        stage('support', lambda: baseline_only.graph_support(data))
        binding = runner.identity(data)
        require(all(binding[k] == meta[k] for k in ('descriptor_sha256', 'manifest_sha256', 'input_id', 'N', 'cap',
                                                  'population_sha256', 'constraints', 'consumption_profile')), 'DELIVERY_LOAD_CHANGED')
        wh = storage.publish(root / 'WITNESSES.json', data['witnesses'])
        require(baseline_only.code_bindings() == source, 'DELIVERY_SOURCE_CHANGED')
        method = dict(schema=ENGINE_SCHEMA, subject=subject, condition=CONDITION, origin='CPU_STRUCTURAL', input=binding,
                      execution_backend=backend, expected_bank_sha256=expected_bank_sha256,
                      output=str(root), published_input=meta, source_closure=source, budget=BUDGET,
                      interpreter=dict(executable=sys.executable, version=sys.version, identity=baseline.identity(Path(sys.executable).read_bytes())),
                      algorithm=dict(K=list(core.KS), epsilon=core.EPS, selector='MOD_PEAK_PRIMARY'),
                      input_files={n: baseline.identity((root / n).read_bytes()) for n in copied}, witnesses_sha256=wh,
                      activation='EXPLICIT_OPT_IN_NO_DEFAULT_CHANGE', optional_work='NOT_SCHEDULED')
        if metric_guided:
            api.freeze(root, method, data)
        mh = storage.publish(root / 'METHOD.json', method); runner.journal(root, dict(kind='METHOD_FROZEN', sha256=mh))
        def construct():
            state['activity']['primary_charged'] += 1
            runner.journal(root, dict(kind='BUILD_START', ordinal=1)); _fault('before_build')
            state['activity']['hierarchy_entered'] += 1
            diagnostics = dict(execution_backend=backend, status='ENTERED_OUTCOME_UNKNOWN', timeout_seconds=120)
            original_error = None; build_start = time.monotonic()
            try:
                if engine == 'reference':
                    bank = core.build(data['nodes'], data['pairs'], data['typed'], binding['cap'], timeout_seconds=120)
                else:
                    bank = cached_core.build(data['nodes'], data['pairs'], data['typed'], binding['cap'], timeout_seconds=120, diagnostics=diagnostics)
                diagnostics['status'] = 'COMPLETE'
                state['activity']['hierarchy_returned'] += 1; _fault('before_capture')
                digest = storage.publish(root / 'RAW_BANK.json', bank)
                runner.journal(root, dict(kind='BUILD_RETURN', sha256=digest, trust='UNTRUSTED_UNTIL_HOST_VALIDATED'))
                _fault('after_capture'); return read(root / 'RAW_BANK.json')
            except BaseException as exc:
                original_error = exc
                diagnostics.update(delivery_error_type=type(exc).__name__, delivery_error=str(exc))
                raise
            finally:
                diagnostics['entry_wall_seconds'] = time.monotonic() - build_start
                try:
                    receipt_hash = storage.publish(root / 'BACKEND.json', diagnostics)
                    runner.journal(root, dict(kind='BACKEND_RECORDED', sha256=receipt_hash))
                except BaseException as secondary:
                    state['backend_receipt_error'] = dict(type=type(secondary).__name__, message=str(secondary), traceback=traceback.format_exc())
                    if original_error is None:
                        raise
        bank = stage('construction', construct)
        if expected_bank_sha256 is not None:
            def equivalence():
                actual = sha((root / 'RAW_BANK.json').read_bytes())
                result = dict(expected_sha256=expected_bank_sha256, actual_sha256=actual,
                              status='BYTE_IDENTICAL' if actual == expected_bank_sha256 else 'DIVERGENCE')
                storage.publish(root / 'EQUIVALENCE.json', result)
                require(actual == expected_bank_sha256, 'DELIVERY_BANK_DIVERGENCE_NO_BIND')
                return result
            stage('equivalence', equivalence)
        def host():
            def count():
                state['activity']['primary_host_cuts'] += 1
            selection = validate_bank(bank, binding, read(root / 'components.json'), count)
            runner.journal(root, dict(kind='BANK_VALIDATED', host_validated_cuts=10, selection=selection))
            return selection
        selection = stage('host_validation', host); cut = next(c for c in bank['cuts'] if c['K'] == selection['K'])
        if metric_guided:
            cut = stage('metric_search', lambda: api.prepare(root, data, bank, state))
        def bind():
            _fault('before_bind'); state['activity']['seal_entered'] += 1
            with bind_guard(root, meta, state['processes']):
                if metric_guided:
                    storage.seal(data, cut, root / 'selected', mh, condition=api.CONDITION)
                else:
                    storage.seal(data, cut, root / 'selected', mh)
            state['activity']['seal_returned'] += 1; _fault('after_bind')
        stage('selected_binding', bind)
        def readiness():
            ready = api.authenticate(api.source_files(root)); _fault('before_readiness')
            storage.publish(root / 'READY.json', ready); _fault('after_readiness'); return ready
        ready = stage('readiness', readiness); state['baseline_status'] = 'READY'; state['selected'] = ready['selected']
        def cards():
            _fault('card')
            for n, body in api.derived(api.source_files(root)).items():
                baseline.write_new(root / n, body)
        stage('card', cards); state['diagnostics_status'] = 'CREATED'
        def delivery():
            _fault('before_export'); out = root / 'delivery/selected.zip'; api.export(root, out); _fault('after_export')
            receipt = api.fresh_verify(out); storage.publish(root / 'delivery/VERIFIED.json', receipt); return receipt
        state['delivery'] = stage('export', delivery); state['delivery_status'] = 'VERIFIED'; state['outcome'] = 'DELIVERED'
        if evaluate:
            state['evaluation'] = stage('external_evaluation', lambda: api.evaluate(root, data, state, **({'reference':evaluation_reference} if evaluation_reference else {})))
    except BaseException as exc:
        first = exc; state['outcome'] = ('BLOCKED_ENVIRONMENT' if isinstance(exc, PermissionError) else
                                       'UNSUPPORTED' if 'UNSUPPORTED_' in str(exc) else
                                       'TIMEOUT' if 'CPU_BUILD_DEADLINE' in str(exc) or isinstance(exc, subprocess.TimeoutExpired) else 'FAILED')
        state['errors'].append(dict(phase=state.get('phase', 'output_preflight'), type=type(exc).__name__,
                                    message=str(exc), traceback=traceback.format_exc()))
        if owned and (root / 'READY.json').is_file():
            inspected = api.inspect(root)
            if inspected['status'] == 'READY':
                state['baseline_status'] = 'READY'; state['selected'] = inspected['readiness']['selected']
        traceback.print_exc(file=sys.stderr)
    state['activity']['genuine_bind_attempts'] = len(state['processes'])
    state['validation_work'] = dict(primary_host_cuts=state['activity']['primary_host_cuts'],
        saved_bank_host_cut_occurrences_in_process=HOST_CHECKS-initial_host_checks-state['activity']['primary_host_cuts'],
        original_seal_host_precondition_calls=state['activity']['seal_entered'],
        fresh_process_host_cut_occurrences=state.get('delivery', {}).get('verification', {}).get('host_validation_cut_occurrences', 0))
    state['scientific_outcome'] = ('COMPLETE' if state['baseline_status'] == 'READY' else
                                   'UNKNOWN' if state['activity']['hierarchy_entered'] and
                                   state['outcome'] not in ('TIMEOUT', 'UNSUPPORTED') else state['outcome'])
    if hasattr(api,'RUNTIME'):
        state['search_completion']=state.get('metric_search',{}).get('search_completion','NOT_ESTABLISHED')
        state['warning']=state.get('metric_search',{}).get('warning')
        if state['baseline_status']=='READY' and state['search_completion']=='INCOMPLETE_SAFETY':
            state['scientific_outcome']='INCOMPLETE_SAFETY'
    state['wall_seconds'] = time.monotonic() - start
    try:
        require(owned, 'NO_FRESH_REPORT_DIRECTORY')
        _fault('report'); storage.publish(root / 'STATUS.json', state)
        write_zip(root / 'delivery/runtime-report.zip', {'STATUS.json': raw(state)})
        storage.publish(root / 'delivery/REPORT_VERIFIED.json', baseline_only.verify_report(root / 'delivery/runtime-report.zip'))
    except BaseException as exc:
        state['errors'].append(dict(phase='report', type=type(exc).__name__, message=str(exc), traceback=traceback.format_exc()))
        state['report_status'] = 'FAILED'
        if first is None:
            first = exc
        traceback.print_exc(file=sys.stderr)
    return state, int(first is not None)


def saved_guard():
    """Fail closed if a saved-only command ever reaches scientific/process code."""
    from va import external_eval, receiver
    forbidden = {core.build.__code__, cached_core.build.__code__, storage.load.__code__, storage.seal.__code__, receiver.invoke.__code__,
                 external_eval.evidence.__code__, external_eval.call_graph.__code__, external_eval.measure.__code__}
    def profile(frame, event, arg):
        if event == 'call' and frame.f_code in forbidden:
            raise ValueError('SAVED_ONLY_SCIENCE_FORBIDDEN')
    def audit(event, args):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.spawn'):
            raise ValueError('SAVED_ONLY_PROCESS_NETWORK_FORBIDDEN')
    sys.setprofile(profile); sys.addaudithook(audit)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=('inspect-input', 'run', 'verify', 'inspect', 'export', 'recover'))
    for name in ('descriptor', 'subject', 'expected-descriptor-sha256', 'expected-manifest-sha256',
                 'expected-source-sha256', 'output', 'root', 'capsule', 'expected-sha256', 'expected-bank-sha256'):
        p.add_argument('--' + name)
    p.add_argument('--engine', choices=('reference', 'cached-v1'), default='reference')
    a = p.parse_args(); code = 0
    if a.command in ('inspect', 'verify', 'export', 'recover'):
        saved_guard()
        if a.command == 'verify':
            out = verify(a.capsule, a.expected_sha256)
        elif a.command == 'inspect':
            out = inspect(a.root); code = int(out['status'] == 'UNAVAILABLE')
        elif a.command == 'export':
            out = export(a.root, a.output)
        else:
            out = recover(a.root, a.output)
    else:
        require(all((a.descriptor, a.subject, a.expected_descriptor_sha256, a.expected_manifest_sha256)), 'EXPLICIT_INPUT_IDENTITIES_REQUIRED')
        args = (a.descriptor, a.subject, a.expected_descriptor_sha256, a.expected_manifest_sha256)
        if a.command == 'inspect-input':
            out = baseline_only.input_metadata(*args)
        else:
            require(a.output, 'FRESH_OUTPUT_REQUIRED'); out, code = execute(a.output, *args, a.expected_source_sha256,
                                                                         engine=a.engine, expected_bank_sha256=a.expected_bank_sha256)
    print(raw(out).decode(), end='', flush=True)
    if code:
        raise SystemExit(code)


if __name__ == '__main__':
    main()
