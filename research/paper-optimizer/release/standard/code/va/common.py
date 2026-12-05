"""Small durable data helpers, also usable without scientific dependencies."""
import hashlib,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def require(ok,message):
    if not ok:raise ValueError(message)
def unique(pairs):
    result={}
    for k,v in pairs:
        require(k not in result,'Duplicate key: '+k);result[k]=v
    return result
def decode(value):return json.loads(value,object_pairs_hook=unique,parse_constant=lambda x:(_ for _ in ()).throw(ValueError('Nonfinite JSON')))
def raw(value):return (json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(value):return hashlib.sha256(value).hexdigest()
def read(path):return decode(Path(path).read_bytes())
def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);body=raw(value);part=path.with_name(path.name+'.part')
    with part.open('wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
    os.replace(part,path);require(path.read_bytes()==body,'Durable readback failed')
def exact(path,value):
    path=Path(path);body=raw(value)
    if path.exists():require(path.read_bytes()==body,'Immutable binding changed: '+str(path))
    else:save(path,value)

