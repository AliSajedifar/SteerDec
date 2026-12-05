"""Reuses existing fsynced hash-chain writer without importing any R2 replay."""
from pathlib import Path
import os
from steerdec.v3_journal import JournalWriter,writer_lock,_decode,_envelope,ZERO_HASH
from steerdec.v3_turbomq import canonical_json
from .contract import raw,sha,decode,require

def exact(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():require(path.read_bytes()==data,'IMMUTABLE_FILE_CONFLICT:'+path.name);return
    with path.open('xb') as f:
        require(f.write(data)==len(data),'SHORT_FILE_WRITE');f.flush();os.fsync(f.fileno())

def put(root,value):
    data=raw(value);digest=sha(data);exact(Path(root)/'objects'/digest,data);return digest
def get(root,digest):
    require(type(digest) is str and len(digest)==64 and all(c in '0123456789abcdef' for c in digest),'OBJECT_ID')
    data=(Path(root)/'objects'/digest).read_bytes();require(sha(data)==digest,'OBJECT_HASH');return decode(data)

def read(path):
    events=[];previous=ZERO_HASH;boundary=0;tail=b'';state=None
    with Path(path).open('rb') as f:
        for line in f:
            if not line.endswith(b'\n'):tail=line;break
            e=_decode(line);expected=_envelope(e['event'],e['payload'],len(events),previous)
            require(line==(canonical_json(expected)+'\n').encode() and e['event']=='checkpoint','PLANNER_CHAIN')
            state=e['payload'];events.append(e);previous=e['event_hash'];boundary+=len(line)
    require(events,'MISSING_PLANNER_GENESIS')
    return dict(events=events,valid_bytes=boundary,torn_tail=tail),state
