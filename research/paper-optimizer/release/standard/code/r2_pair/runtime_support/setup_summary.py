"""Bounded setup observations. No provider execution or scientific authority."""
from pathlib import Path
import datetime, hashlib, json, math, os, tempfile, time, uuid

SCHEMA = 'steerdec-setup-summary-v1'
RECEIPT = 'steerdec-setup-observation-v1'
STAGES = ('PROVIDER_PREPARATION', 'GPU_ADMISSION', 'CUDA_PREMODEL_PREFLIGHT',
          'RUNTIME_PROVISIONING', 'LOAD_AND_VERIFY', 'LOAD_ONLY')
LIMIT = 32768
LIVE = 'SETUP_SUMMARY.json'
FINAL = 'SETUP_SUMMARY.final.json'
OWNER = 'SETUP_OBSERVATION.json'
INVOCATION = 'SETUP_INVOCATION.json'

def raw(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()

def sha(body): return hashlib.sha256(body).hexdigest()
def utc(): return datetime.datetime.now(datetime.timezone.utc).isoformat()

def write(path, body, *, immutable=False):
    """Atomic namespace publication, not a power-loss durability guarantee."""
    if len(body) > LIMIT: raise ValueError('SETUP_SUMMARY_BYTE_LIMIT')
    fd, name = tempfile.mkstemp(prefix=path.name+'.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(body); stream.flush(); os.fsync(stream.fileno())
        if immutable:
            try: os.link(name, path)
            except FileExistsError:
                if path.read_bytes() != body: raise ValueError('IMMUTABLE_SETUP_CONFLICT')
        else: os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)

def read(path, *, expected_sha256=None):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value: raise ValueError('DUPLICATE_SETUP_KEY')
            value[key] = item
        return value
    with path.open('rb') as stream: body = stream.read(LIMIT+1)
    if len(body) > LIMIT: raise ValueError('SETUP_SUMMARY_BYTE_LIMIT')
    if expected_sha256 is not None: assert sha(body) == expected_sha256
    return json.loads(body, object_pairs_hook=unique)

def stage():
    return dict(starts=0, completed=0, failed=0, cancelled=0, first_start_utc=None,
        last_start_utc=None, last_finish_utc=None, last_status='UNOBSERVED',
        host_elapsed_seconds_subtotal=None, measured_finishes=0,
        provider_nanoseconds={k:dict(observations=0, subtotal=None) for k in ('load_duration','total_duration')})

def describe(value):
    value = json.loads(raw(value))
    terminal = sum(value[k] for k in ('completed','failed','cancelled'))
    value['incomplete'] = value['starts']-terminal
    complete = value['starts'] > 0 and value['incomplete'] == 0 and value['measured_finishes'] == terminal
    value['host_elapsed_seconds'] = value['host_elapsed_seconds_subtotal'] if complete else None
    value['duration_status'] = 'COMPLETE_RECORDED_SPANS' if complete else 'PARTIAL' if value['measured_finishes'] else 'UNAVAILABLE'
    value['missing_reason'] = None if complete else 'INCOMPLETE_OR_UNOBSERVED_SPAN'
    for duration in value['provider_nanoseconds'].values():
        observed=duration['observations']
        all_observed=complete and observed==value['starts']
        duration['nanoseconds']=duration['subtotal'] if all_observed else None
        duration['duration_status']='COMPLETE_RECORDED_SPANS' if all_observed else 'PARTIAL' if observed else 'UNAVAILABLE'
        duration['missing_reason']=None if all_observed else 'MISSING_TYPED_DURATION_OR_INCOMPLETE_SPAN' if observed else 'NO_TYPED_PROVIDER_DURATION'
    return value

class Summary:
    def __init__(self, output, on_error, redact):
        self.output=Path(output); self.on_error=on_error; self.redact=redact
        self.errors=[]; self.revision=0; self.finalized=False
        for name in (LIVE, FINAL, OWNER, INVOCATION):
            if (self.output/name).exists(): raise FileExistsError('SETUP_INVOCATION_ALREADY_EXISTS')
        release=Path(__file__).resolve().parents[3]
        marker=release/'metadata/RELEASE_IDENTITIES.json'
        source=dict(release_manifest_sha256=sha(marker.read_bytes()) if marker.is_file() else None,
                    observer_sha256=sha(Path(__file__).read_bytes()))
        self.identity=dict(schema=SCHEMA, invocation_id=uuid.uuid4().hex, source=source,
                           started_utc=utc(), output_namespace=self.redact(str(self.output.resolve()),512))
        self.data=dict(self.identity, expected_profile={}, observed_runtime={}, stages={n:stage() for n in STAGES})
        self.attempt('INVOCATION', lambda:write(self.output/INVOCATION,raw(self.identity),immutable=True))
        self.persist()

    def error(self, phase, exc):
        row=dict(phase=phase, error_type=type(exc).__name__, detail=self.redact(str(exc),512))
        self.errors=(self.errors+[row])[-8:]
        self.on_error(row)

    def attempt(self, phase, fn):
        try: return fn()
        except Exception as exc: self.error(phase,exc)

    def body(self):
        return dict(self.data, revision=self.revision, updated_utc=utc(),
                    stages={n:describe(v) for n,v in self.data['stages'].items()},
                    publication_errors=self.errors, additive=False)

    def persist(self):
        self.revision+=1
        self.attempt('SUMMARY_UPDATE',lambda:write(self.output/LIVE,raw(self.body())))

    def bind(self, expected=None, observed=None):
        # Only a fixed scalar allowlist; expected profile is never an observation.
        for key, source, names in (
            ('expected_profile',expected,('model','model_digest','runtime_version','runtime_archive_sha256','profile_sha256')),
            ('observed_runtime',observed,('runtime_version','model_digest','binary_sha256','runtime_invocation_id','gpu_uuid'))):
            if source:
                for name in names:
                    value=source.get(name)
                    if isinstance(value,str): self.data[key][name]=self.redact(value,256)
        self.persist()

    def start(self, name, started_utc):
        if name not in STAGES: return None
        tick=time.monotonic()
        if self.finalized: self.error('AFTER_FINALIZATION',ValueError('Tracked stage after summary publication'))
        row=self.data['stages'][name]; row['starts']+=1
        row['first_start_utc']=row['first_start_utc'] or started_utc
        row.update(last_start_utc=started_utc,last_status='STARTED')
        self.persist()
        return tick

    def finish(self, name, tick, record, outcome):
        if tick is None: return
        row=self.data['stages'][name]; row[outcome]+=1
        elapsed=time.monotonic()-tick
        if math.isfinite(elapsed) and elapsed>=0:
            row['host_elapsed_seconds_subtotal']=(row['host_elapsed_seconds_subtotal'] or 0)+elapsed
            row['measured_finishes']+=1
        row.update(last_finish_utc=record['end_utc'],last_status=outcome.upper())
        if name=='LOAD_ONLY':
            for key,value in record.get('provider_duration_nanoseconds',{}).items():
                if key in row['provider_nanoseconds'] and type(value) in (int,float) and math.isfinite(value) and value>=0:
                    total=row['provider_nanoseconds'][key]; total['observations']+=1
                    total['subtotal']=(total['subtotal'] or 0)+value
        self.persist()

    def publish(self):
        # Called by the invocation owner after cleanup, not at provider return.
        # This immutable copy will never acquire a checksum and then change.
        if not self.finalized:
            self.attempt('FINAL_SUMMARY',lambda:write(self.output/FINAL,raw(self.body()),immutable=True))
            self.finalized=True
        def receipt():
            reference=None
            if (self.output/FINAL).is_file():
                reference=dict(path=FINAL,sha256=sha((self.output/FINAL).read_bytes()))
            marker=None
            if (self.output/INVOCATION).is_file():
                marker=dict(path=INVOCATION,sha256=sha((self.output/INVOCATION).read_bytes()))
            incomplete=any(r['starts']!=sum(r[k] for k in ('completed','failed','cancelled')) for r in self.data['stages'].values())
            return dict(schema=RECEIPT,invocation_id=self.identity['invocation_id'],source=self.identity['source'],
                invocation=marker,summary=reference,attempted_revision=self.revision,
                status='PARTIAL_PUBLICATION_ERROR' if self.errors or not reference or not marker else 'PARTIAL_INCOMPLETE' if incomplete else 'RECORDED',
                publication_errors=list(self.errors))
        result=receipt()
        infrastructure=self.output/'infrastructure.json'
        if infrastructure.exists():
            def attach():
                value=json.loads(infrastructure.read_bytes());value['setup_summary']=result
                # Infrastructure can exceed the small summary's byte limit.
                temporary=infrastructure.with_suffix('.summary.tmp')
                temporary.write_bytes(raw(value));temporary.replace(infrastructure)
            self.attempt('INFRASTRUCTURE_BINDING',attach)
            result=receipt()
        self.attempt('OBSERVATION_RECEIPT',lambda:write(self.output/OWNER,raw(result)))
        result=receipt()
        return result

def timing_readback(output):
    """Read this invocation only. Invalid new evidence never falls back to zero."""
    output=Path(output)
    result=dict(setup_observation_schema=RECEIPT,provider_preparation_total_seconds=None,
        empty_preload_seconds=None,provider_preparation_missing_reason='UNAVAILABLE',
        empty_preload_missing_reason='UNAVAILABLE',setup_summary_status='ABSENT',
        provider_preparation_root_spans=[],missing_provider_preparation_spans=list(STAGES[:3]),
        retained_empty_preload_operations=0,preload_count_complete=False)
    if not (output/OWNER).exists():
        if any((output/n).exists() for n in (INVOCATION,LIVE,FINAL)):
            result.update(setup_summary_status='UNPUBLISHED',provider_preparation_missing_reason='SUMMARY_NOT_FINALIZED',empty_preload_missing_reason='SUMMARY_NOT_FINALIZED')
            return result
        path=output/'PROVISIONING_DIAGNOSTICS.jsonl'
        rows=[json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []
        finished=[r for r in rows if r.get('event')=='FINISHED' and r.get('end_utc') and r.get('start_utc')]
        roots=[r for r in finished if r.get('parent_step') is None and r['step'] in STAGES[1:3]+('LOAD_AND_VERIFY',)]
        preload=[r for r in finished if r['step']=='LOAD_ONLY']
        occurrences={}
        for r in rows:
            if r.get('step')=='LOAD_ONLY':
                key=(r.get('start_utc'),r.get('parent_step'))
                occurrences.setdefault(key,[]).append((r.get('event'),bool(r.get('end_utc'))))
        # Terminal-only records retain their explicit span; duplicate or unmatched
        # events cannot establish completeness. No historical operation IDs exist.
        incomplete=any(not key[0] or events not in (
            [('STARTED',False),('FINISHED',True)],[('FINISHED',True)])
            for key,events in occurrences.items())
        dropped=rows[0].get('earlier_records_dropped',0) if rows else None
        complete=bool(rows) and not dropped and not incomplete
        seconds=lambda r:(datetime.datetime.fromisoformat(r['end_utc'])-datetime.datetime.fromisoformat(r['start_utc'])).total_seconds()
        result.update(setup_summary_status='LEGACY_DIAGNOSTICS',provider_preparation_root_spans=[dict(step=r['step'],seconds=seconds(r)) for r in roots],
            missing_provider_preparation_spans=sorted(set(STAGES[1:3]+('LOAD_AND_VERIFY',))-{r['step'] for r in roots}),
            provider_diagnostic_earlier_records_dropped=dropped,
            retained_empty_preload_operations=len(preload),preload_count_complete=complete,
            empty_preload_seconds=sum(seconds(r) for r in preload) if preload and complete else None,
            empty_preload_retained_seconds_subtotal=sum(seconds(r) for r in preload) if preload else None,
            empty_preload_missing_reason='INCOMPLETE_RETAINED_LEGACY_PRELOAD_HISTORY' if incomplete else 'PARTIAL_RETAINED_JOURNAL' if preload and dropped else None if preload else 'LOAD_ONLY_NOT_OBSERVED',
            provider_preparation_missing_reason='NO_EXPLICIT_COMPLETE_PREPARATION_SPAN')
        # Legacy root spans remain visible; they are not a measured whole setup.
        return result
    try:
        owner=read(output/OWNER)
        assert owner['schema']==RECEIPT
        if owner['status']=='PARTIAL_PUBLICATION_ERROR' and (owner['summary'] is None or owner['invocation'] is None):
            result.update(setup_summary_status=owner['status'],setup_summary_reference=owner,
                provider_preparation_missing_reason=owner['status'],empty_preload_missing_reason=owner['status'])
            return result
        def checked(ref,name):
            assert ref['path']==name and isinstance(ref['sha256'],str)
            return read(output/name,expected_sha256=ref['sha256'])
        identity=checked(owner['invocation'],INVOCATION); summary=checked(owner['summary'],FINAL)
        assert summary['schema']==identity['schema']==SCHEMA
        assert summary['invocation_id']==identity['invocation_id']==owner['invocation_id']
        assert summary['source']==identity['source']==owner['source']
        assert set(summary['stages'])==set(STAGES)
        infrastructure=output/'infrastructure.json'
        if infrastructure.exists():
            actual=json.loads(infrastructure.read_bytes())
            assert actual['setup_summary']==owner and actual['setup_invocation_id']==owner['invocation_id']
            observed=summary['observed_runtime']
            runtime=actual.get('runtime') or {}
            if observed.get('runtime_invocation_id'):
                assert runtime['invocation']['id']==observed['runtime_invocation_id']
            if observed.get('model_digest'): assert runtime['model']['digest']==observed['model_digest']
        for row in summary['stages'].values():
            assert all(type(row[k]) is int and row[k]>=0 for k in ('starts','completed','failed','cancelled','incomplete','measured_finishes'))
            assert row['starts']==sum(row[k] for k in ('completed','failed','cancelled','incomplete'))
        partial=owner['status']!='RECORDED' or bool(owner['publication_errors'])
        prep=summary['stages']['PROVIDER_PREPARATION']; preload=summary['stages']['LOAD_ONLY']
        result.update(setup_summary_status=owner['status'],setup_summary_reference=owner,
            setup_stage_observations=summary['stages'],setup_expected_profile=summary['expected_profile'],setup_observed_runtime=summary['observed_runtime'],
            provider_preparation_total_seconds=None if partial else prep['host_elapsed_seconds'],
            provider_preparation_missing_reason=owner['status'] if partial else prep['missing_reason'],
            empty_preload_seconds=None if partial else preload['host_elapsed_seconds'],
            empty_preload_missing_reason=owner['status'] if partial else preload['missing_reason'],
            retained_empty_preload_operations=preload['starts'],preload_count_complete=not partial and preload['incomplete']==0,
            missing_provider_preparation_spans=[n for n in STAGES[:3] if summary['stages'][n]['host_elapsed_seconds'] is None],
            provider_load_duration_nanoseconds=preload['provider_nanoseconds'],
            timing_scope='Explicit host preparation span only; nested preload/wrapper/provider durations are not additive.')
    except (OSError,ValueError,KeyError,TypeError,AssertionError) as exc:
        result.update(setup_summary_status='INVALID',provider_preparation_missing_reason='INVALID_SUMMARY_BINDING',
                      empty_preload_missing_reason='INVALID_SUMMARY_BINDING',setup_summary_error=type(exc).__name__)
    return result
