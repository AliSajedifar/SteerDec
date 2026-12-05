from pathlib import Path
from hashlib import sha256
import json
from steerdec.weighted_pair_export import raw_json
from steerdec.v3_journal import _decode
ROOT=Path(__file__).resolve().parents[1]
def sha(b):return sha256(b).hexdigest()
def read(p):return _decode(Path(p).read_bytes())
def raw(v):return raw_json(v)
def require(ok,msg):
    if not ok:raise ValueError(msg)
def exact(p,v):
    p=Path(p);b=raw(v);p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():require(p.read_bytes()==b,'Immutable pair binding changed: '+str(p))
    else:
        with p.open('xb') as f:
            import os
            f.write(b);f.flush();os.fsync(f.fileno())
    require(p.read_bytes()==b,'Pair publication readback failed')
