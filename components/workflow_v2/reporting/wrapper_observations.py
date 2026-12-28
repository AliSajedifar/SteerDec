"""Reconcile composite observations after the native endpoint has been verified."""
from datetime import datetime, timedelta
import math
from bundle_runtime import need, raw, read


# PhaseClock numbers by entry, including the two nested provider phases.
PHASES = (
    ('preparation', 'parser_preparation'),
    ('scientific_arm', 'baseline_maker'),
    ('preparation', 'native_bind'),
    ('scientific_arm', 'optimizer'),
    ('provider_setup', 'optimizer'),
    ('cleanup', 'optimizer_provider'),
    ('report_packaging', 'official_report'),
)


def utc(value):
    need(isinstance(value, str), 'INVALID_COMPOSITE_TIMESTAMP')
    stamp = datetime.fromisoformat(value)
    need(stamp.utcoffset() == timedelta(0), 'INVALID_COMPOSITE_UTC')
    return stamp


def seconds(value):
    need(type(value) in (float, int) and math.isfinite(value) and value >= 0, 'INVALID_COMPOSITE_DURATION')
    return value


def interval(row, start, end, duration):
    left, right = utc(row[start]), utc(row[end])
    need(left <= right, 'REVERSED_COMPOSITE_INTERVAL')
    seconds(row[duration])
    return left, right


def phase(row, *, start=False):
    key = (row['scope'], row['labels']['stage'])
    need(key in PHASES and row['labels'] == {'stage':key[1]} and row['additive'] is False
         and row['model_time_nested_in_arm'] is True and row['cpu_scope'] == 'current_process',
         'UNSUPPORTED_WRAPPER_PHASE')
    if start or row['duration_status'] == 'UNKNOWN_NO_END':
        utc(row['started_at'])
        state = ('STARTED', 'UNKNOWN_UNTIL_END') if start else ('INTERRUPTED_OR_IN_PROGRESS', 'UNKNOWN_NO_END')
        need((row['status'], row['duration_status']) == state and
             all(row[k] is None for k in ('ended_at', 'wall_seconds', 'cpu_seconds')), 'INVALID_OPEN_WRAPPER_PHASE')
    else:
        need(row['status'] in ('COMPLETED', 'FAILED') and row['duration_status'] == 'OBSERVED',
             'INVALID_CLOSED_WRAPPER_PHASE')
        interval(row, 'started_at', 'ended_at', 'wall_seconds')
        seconds(row['cpu_seconds'])
        if row['status'] == 'FAILED':
            need(key[0] in ('cleanup', 'report_packaging') and isinstance(row['error_type'], str),
                 'FAILED_PRE_ENDPOINT_PHASE')
    return PHASES.index(key)


def phase_files(out):
    folder = out/'wrapper_phases'
    return {'wrapper_phase/' + path.relative_to(folder).as_posix():path
            for suffix in ('start', 'end') for path in sorted(folder.glob('*/*.' + suffix + '.json'))}


def historical_usage(reader, out, files):
    """Use the frozen calculation even when a command clock is missing.

    Both earlier writers unconditionally read the two command files. Supply
    None only for a lost clock, without changing their modules or creating a
    replacement file. No other missing input gets this exception.
    """
    from types import FunctionType
    absent = {files[key] for key in ('parser_command', 'maker_command') if not files[key].exists()}
    if not absent:
        return reader(out)
    original = reader.__globals__['read']

    def retained(path):
        return None if path in absent else original(path)

    scoped = FunctionType(reader.__code__, dict(reader.__globals__, read=retained), reader.__name__)
    return scoped(out)


def fits_elapsed(observed, total):
    """Allow only numerical noise in nested and summed monotonic durations."""
    return observed <= total or math.isclose(observed, total, rel_tol=1e-12, abs_tol=1e-9)


def check_elapsed(spans, command_seconds, statuses):
    """Both pinned wrapper generations use one perf_counter around these phases.

    Known child durations are lower bounds if a parent clock was lost. They
    never fill its missing observation or contribute twice to the total.
    """
    durations = {i: row['wall_seconds'] for i, row in spans.items() if row['wall_seconds'] is not None}
    nested = math.fsum(durations[i] for i in (4, 5) if i in durations)
    if 3 in durations:
        need(fits_elapsed(nested, durations[3]), 'WRAPPER_PROVIDER_SUM_EXCEEDS_ARM')
    children = {**command_seconds, 3: nested}
    lower = math.fsum(max(durations.get(i, 0), children.get(i, 0)) for i in (0, 1, 2, 3, 6))
    for status in statuses:
        if status.get('wall_seconds') is not None:
            need(fits_elapsed(lower, status['wall_seconds']), 'WRAPPER_PHASE_SUM_EXCEEDS_COMPOSITE')


def reconcile_phases(files, statuses, created, sealed, commands):
    """Match the pinned wrapper's snapshot without synthesizing absent ENDs."""
    from wrapper_phases import saved_phases
    observations = {k:v for k,v in files.items() if k.startswith('wrapper_phase/')}
    need(len({p.parent for p in observations.values()}) <= 1, 'MULTIPLE_COMPOSITE_PHASE_OWNERS')
    starts, ends = {}, {}
    for path in observations.values():
        row = read(path)
        start = path.name.endswith('.start.json')
        i = phase(row, start=start)
        need(path.name == str(i) + ('.start.json' if start else '.end.json')
             and (start or row['duration_status'] == 'OBSERVED'), 'WRONG_WRAPPER_PHASE_ID')
        (starts if start else ends)[i] = row
    if starts:
        snapshot = saved_phases(files['composite_status'].parent)
        need(len(snapshot) == len(starts), 'WRAPPER_PHASE_SET_CHANGED')
        for i, row in zip(sorted(starts), snapshot):
            need(phase(row) == i and (i not in ends or raw(ends[i]) == raw(row)), 'WRAPPER_SNAPSHOT_CHANGED')
    summaries = []
    previous_time = previous_wall = None
    for status in statuses:
        stamp, wall = status.get('completed_UTC'), status.get('wall_seconds')
        if stamp is not None:
            stamp = utc(stamp)
            need(stamp >= created and (previous_time is None or stamp >= previous_time), 'COMPOSITE_TIME_ORDER')
            previous_time = stamp
        if wall is not None:
            wall = seconds(wall)
            need(previous_wall is None or wall >= previous_wall, 'COMPOSITE_WALL_ORDER')
            previous_wall = wall
        if status.get('phase_clocks') is not None:
            rows = status['phase_clocks']
            need(isinstance(rows, list), 'INVALID_COMPOSITE_PHASE_LIST')
            indexes = [phase(row) for row in rows]
            need(indexes == sorted(set(indexes)) and (set(starts) | set(ends)) <= set(indexes),
                 'CONFLICTING_COMPOSITE_PHASE_COVERAGE')
            summaries.append(dict(zip(indexes, rows)))
    if len(summaries) > 1:
        need(raw(list(summaries[0].values())) == raw(list(summaries[1].values())), 'CONFLICTING_SECONDARY_PHASES')
    reported = summaries[0] if summaries else {}
    for i, row in reported.items():
        if i in ends:
            need(raw(row) == raw(ends[i]), 'CONFLICTING_WRAPPER_END')
    spans = {**starts, **reported, **ends}
    for i, row in sorted(spans.items()):
        if i in starts:
            need(starts[i]['started_at'] == row['started_at'], 'CONFLICTING_WRAPPER_START')
        start = utc(row['started_at'])
        need(start >= created, 'WRAPPER_BEFORE_COMPOSITE')
        if i == 6:
            need(start >= sealed, 'WRAPPER_REPORT_BEFORE_SEAL')
        else:
            need(utc(row['ended_at'] or row['started_at']) <= sealed, 'WRAPPER_PHASE_AFTER_SEAL')
        for status in statuses:
            if status.get('completed_UTC') is not None:
                need(utc(row['ended_at'] or row['started_at']) <= utc(status['completed_UTC']),
                     'WRAPPER_AFTER_COMPOSITE')
            if status.get('wall_seconds') is not None and row['wall_seconds'] is not None:
                need(fits_elapsed(row['wall_seconds'], status['wall_seconds']), 'WRAPPER_EXCEEDS_COMPOSITE')
            if i == 6 and (status['status'] == 'COMPLETE' or status.get('report_complete') is True):
                need(row['status'] != 'FAILED', 'FAILED_PHASE_FOR_COMPLETE_REPORT')
    command_seconds = {}
    for i, (stage, key) in enumerate((('parser', 'parser_command'), ('Maker', 'maker_command'))):
        path = files[key]
        command = read(path) if path.is_file() else commands.get(stage)
        if command is None:
            need(not path.is_file(), 'INVALID_COMPOSITE_COMMAND')
            continue
        left, right = interval(command, 'started_UTC', 'ended_UTC', 'seconds')
        need(type(command['returncode']) is int and command['returncode'] == 0 and
             created <= left <= right <= sealed, 'INVALID_COMPOSITE_COMMAND')
        command_seconds[i] = command['seconds']
        if i in spans:
            parent = spans[i]
            need(utc(parent['started_at']) <= left and
                 (parent['ended_at'] is None or right <= utc(parent['ended_at'])) and
                 (parent['wall_seconds'] is None or fits_elapsed(command['seconds'], parent['wall_seconds'])),
                 'COMMAND_OUTSIDE_WRAPPER_PHASE')
    for sequence in ((0, 1, 2, 3, 6), (4, 5)):
        previous = None
        for i in sequence:
            if i in spans:
                row = spans[i]
                need(previous is None or previous <= utc(row['started_at']), 'WRAPPER_PHASE_ORDER')
                previous = utc(row['ended_at'] or row['started_at'])
    for inner in (4, 5):
        if inner in spans and 3 in spans:
            parent, child = spans[3], spans[inner]
            need(utc(parent['started_at']) <= utc(child['started_at']), 'WRAPPER_PROVIDER_ORDER')
            if parent['ended_at']:
                need(utc(child['ended_at'] or child['started_at']) <= utc(parent['ended_at']),
                     'WRAPPER_PROVIDER_OUTSIDE_ARM')
    check_elapsed(spans, command_seconds, statuses)
    missing = [dict(scope=scope, stage=stage) for i, (scope, stage) in enumerate(PHASES) if i not in starts or i not in ends]
    complete = not missing and files['composite_status'].is_file() and all(
        s.get('wall_seconds') is not None and s.get('completed_UTC') is not None for s in statuses)
    return dict(status='RECORDED' if complete else 'PARTIAL' if spans or statuses else 'UNAVAILABLE',
                missing_phase_pairs=missing, additive=False,
                elapsed_source='COMPOSITE_STATUS.wall_seconds', cleanup=(ends.get(5) or {}).get('status', 'UNKNOWN'))


def check_status(status, historical, result, usage, *, secondary=False):
    need(isinstance(status, dict) and status['mode'] == 'FRESH_RAW_COMPOSITE', 'UNSUPPORTED_COMPOSITE_STATUS')
    failed = status['status'] == 'FAILED'
    if failed:
        stages = ('official_report',) if historical else ('official_report', 'status_publication')
        if secondary:
            stages = ('status_publication', 'delivery')
        need(status['stage'] in stages and status['quality_retry'] is False and isinstance(status['error'], str),
             'CONFLICTING_COMPOSITE_FAILURE_STAGE')
    else:
        need(not secondary and status['status'] == 'COMPLETE' and status['one_public_invocation'] is True
             and status['source_fallback_v2'] == status['experimental_repair'] == 'OFF', 'CONFLICTING_COMPOSITE_STATUS')
    if historical:
        need(not secondary, 'UNSUPPORTED_HISTORICAL_SECONDARY_FAILURE')
        return
    need(status['scientific_endpoint_complete'] is True and status['scientifically_closed'] is True and
         status['delivery_complete'] is False, 'CONFLICTING_COMPOSITE_CLOSURE')
    if failed:
        need(raw(status['closure']) == raw(result['arms'][0]['closure']) and status['endpoint_seal_retained'] is True
             and status['baseline_seal_retained'] is True
             and raw(status['known_maker_calls']) == raw(usage['invocation']['maker_calls'])
             and type(status['report_complete']) is bool
             and (status['stage'] == 'official_report' or status['report_complete']), 'CONFLICTING_COMPOSITE_FAILURE')
    else:
        need(status['baseline_sealed'] is True and status['report_complete'] is True, 'CONFLICTING_COMPOSITE_REPORT_STATUS')
    if failed and not status['report_complete'] and status.get('invocation') is None:
        need(status['new_model_calls'] is None, 'CONFLICTING_COMPOSITE_COUNT')
    else:
        need(raw(status['invocation']) == raw(usage['invocation']) and
             raw(status['new_model_calls']) == raw(usage['total_scientific_calls']), 'CONFLICTING_COMPOSITE_INVOCATION')


def usage_times(value, historical):
    need(value['stage_commands'].keys() == {'parser', 'Maker'}, 'INVALID_COMPOSITE_COMMANDS')
    if historical:
        for record in value['calls']:
            interval(record, 'started_UTC', 'ended_UTC', 'model_wall_seconds')
    else:
        for name in ('Maker_concern', 'Maker_K'):
            for record in value['stages'][name]['occurrences']:
                interval(record, 'started_UTC', 'ended_UTC', 'generation_transport_seconds')
