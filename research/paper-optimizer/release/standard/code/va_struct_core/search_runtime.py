"""Opt-in runtime allowance; logical work and historical defaults stay fixed."""
import math
from va.common import require

SCHEMA='VA-B6-SEARCH-RUNTIME-1'
PROFILE='PRACTICAL_WORK_V2_EXACT_V1'
DEFAULT_SECONDS=600

def practical(seconds=DEFAULT_SECONDS):
    require(type(seconds) in (int,float) and math.isfinite(seconds) and seconds>0,'SEARCH_SECONDS_POSITIVE_FINITE')
    return dict(schema=SCHEMA,profile=PROFILE,search_seconds=seconds)

def validate(value):
    require(isinstance(value,dict) and set(value)=={'schema','profile','search_seconds'},'SEARCH_RUNTIME_FIELDS')
    expected=practical(value['search_seconds'])
    require(value==expected,'SEARCH_RUNTIME_IDENTITY')
    return expected
