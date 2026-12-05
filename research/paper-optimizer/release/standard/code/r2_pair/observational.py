"""Immutable observational timing receipts, outside scientific decision state.

A STARTED receipt without END means interrupted/unknown, never zero duration.
CPU is current-process CPU. Wall scopes may nest; do not add them together.
"""
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from time import perf_counter,process_time
from uuid import uuid4
from .common import exact,read

def now():return datetime.now(timezone.utc).isoformat()

class Observations:
    def __init__(self,root):
        self.invocation_id=uuid4().hex
        self.folder=Path(root)/'observational'/self.invocation_id
        self.rows=[]
    @contextmanager
    def segment(self,scope,**fields):
        number=len(self.rows);tick=perf_counter();cpu=process_time()
        row=dict(invocation_id=self.invocation_id,segment=number,scope=scope,**fields,
            started_at=now(),ended_at=None,status='STARTED',wall_seconds=None,cpu_seconds=None,
            duration_status='UNKNOWN_UNTIL_END',cpu_scope='current_process',additive=False)
        exact(self.folder/(str(number)+'.start.json'),row);self.rows.append(row)
        primary=None
        try:yield row
        except BaseException as exc:
            primary=exc
            row.update(status='FAILED',error_type=type(exc).__name__)
            raise
        else:row['status']='COMPLETED'
        finally:
            row.update(ended_at=now(),wall_seconds=perf_counter()-tick,cpu_seconds=process_time()-cpu,duration_status='OBSERVED')
            try:exact(self.folder/(str(number)+'.end.json'),row)
            except Exception as secondary:
                if primary is None:raise
                primary.add_note('Observational end receipt unavailable: '+type(secondary).__name__+': '+str(secondary))

def saved_timings(root):
    rows=[]
    for start in sorted((Path(root)/'observational').glob('*/*.start.json')):
        try:
            end=start.with_name(start.name.replace('.start.json','.end.json'))
            row=read(end if end.exists() else start)
            if not end.exists():row=dict(row,status='INTERRUPTED_OR_IN_PROGRESS',duration_status='UNKNOWN_NO_END')
            rows.append(row)
        except (OSError,ValueError,KeyError) as exc:
            rows.append(dict(status='UNAVAILABLE',path=str(start),error_type=type(exc).__name__))
    return rows
