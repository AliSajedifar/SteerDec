"""Profile-local owner prefix; unchanged catalog, evidence body and ownership rules."""
from pathlib import Path
from types import SimpleNamespace
import sys
from .binding import raw,sha,require
from . import kfirst35 as base, occupied31 as occupied, paged_evidence as evidence

PROFILE=base.ROLE_ALIGNED_PROFILE
PREFIX_PATH=Path(__file__).with_name('ROLE_ALIGNED36_OWNER_INSTRUCTIONS.txt')
OWNER_PREFIX=PREFIX_PATH.read_bytes().decode('utf-8')
require(sha(OWNER_PREFIX.encode())=='eedf7448d67e06f028213a2b8cad908cad233a953151b735aaf33e2764748f99'
        and OWNER_PREFIX.endswith('\n'), 'ROLE_ALIGNED_PREFIX_IDENTITY')
catalog_request=base.catalog_request
catalog_records=base.catalog_records

def owner_request(view,p,q,seed=1730):
    payload,exposure=evidence.owner_request(view,p,q,seed)
    _,body=payload['prompt'].split('\n',1)
    payload=dict(payload,prompt=OWNER_PREFIX+body)
    return payload,dict(exposure,request_sha256=sha(raw(payload)))

def check_page(view,p,q,payload,exposure,seed=1730):
    expected,manifest=owner_request(view,p,q,seed)
    require(payload==expected and exposure==manifest,'PAGE_EXPOSURE_MISMATCH')
    return True

_renderer=SimpleNamespace(owner_request=owner_request,check_page=check_page)
def fitted(view,p,e,accounting,native,seed=1730):
    return occupied.fitted(view,p,e,accounting,native,seed,request_policy=_renderer)

def decode_catalog(value,e,req,received,cell):
    return base.decode_catalog(value,e,req,received,cell,profile=PROFILE)

def authenticate_catalog(store,e,view,cell,accounting,native,required=False):
    return base.authenticate_catalog(store,e,view,cell,accounting,native,required,profile=PROFILE)

def __getattr__(name):
    return getattr(base,name)

policy=SimpleNamespace(io=sys.modules[__name__],ev=SimpleNamespace(catalog_request=catalog_request,
    check_page=check_page,fitted=fitted,union=evidence.union),checked_final=occupied.checked_final,
    finalize=occupied.finalize,decode_catalog=decode_catalog,catalog_records=catalog_records,
    authenticate_catalog=authenticate_catalog)
