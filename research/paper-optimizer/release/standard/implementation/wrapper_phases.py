"""Wrapper-only observations; no scientific controller imports or dispatch.

Uses the retained r2_pair.observational start/end convention. Native journals
are not opened. Missing END is unknown, never an invented duration.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, process_time
from uuid import uuid4
import json, os

SCOPES = {'preparation', 'provider_setup', 'scientific_arm',
          'report_packaging', 'transfer', 'cleanup'}

def now():
    return datetime.now(timezone.utc).isoformat()

def exact(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as out:
        json.dump(value, out, indent=2); out.flush(); os.fsync(out.fileno())

class PhaseClock:
    def __init__(self, root):
        self.folder = Path(root) / 'wrapper_phases' / uuid4().hex
        self.rows = []

    @contextmanager
    def segment(self, scope, **labels):
        if scope not in SCOPES:
            raise ValueError('UNKNOWN_WRAPPER_SCOPE')
        tick, cpu = perf_counter(), process_time()
        row = dict(labels=labels, scope=scope, started_at=now(), ended_at=None,
                   status='STARTED', wall_seconds=None, cpu_seconds=None,
                   additive=False, duration_status='UNKNOWN_UNTIL_END',
                   cpu_scope='current_process', model_time_nested_in_arm=True)
        number = len(self.rows)
        exact(self.folder / f'{number}.start.json', row); self.rows.append(row)
        primary = None
        try:
            yield row
        except BaseException as exc:
            primary = exc
            row.update(status='FAILED', error_type=type(exc).__name__)
            raise
        else:
            row['status'] = 'COMPLETED'
        finally:
            row.update(ended_at=now(), wall_seconds=perf_counter()-tick,
                       cpu_seconds=process_time()-cpu, duration_status='OBSERVED')
            try:
                exact(self.folder / f'{number}.end.json', row)
            except Exception as secondary:
                if primary is None:
                    raise
                primary.add_note('Wrapper END unavailable: '+str(secondary))

def saved_phases(root):
    rows = []
    for start in sorted((Path(root)/'wrapper_phases').glob('*/*.start.json')):
        end = start.with_name(start.name.replace('.start.json', '.end.json'))
        row = json.loads((end if end.exists() else start).read_bytes())
        if not end.exists():
            row.update(status='INTERRUPTED_OR_IN_PROGRESS',
                       duration_status='UNKNOWN_NO_END', ended_at=None,
                       wall_seconds=None, cpu_seconds=None)
        rows.append(row)
    return rows
