"""Small durable helpers and fixed method constants; no historical data inputs."""
from pathlib import Path
import datetime,hashlib,json,os
VERSION='TASK56_EXPLICIT_K_LOCAL_KEYED_OWNERSHIP_V1'
EPS=1e-12
METRICS=('SM','Static_ICP','IFN','NED_5_20','NED_R')
def require(ok,message):
 if not ok:raise ValueError(message)
def unique(pairs):
 d={}
 for k,v in pairs:
  require(k not in d,'DUPLICATE_OBJECT_KEY:'+k);d[k]=v
 return d
def raw(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(x):return sha(raw(x))
def read(p):return json.loads(Path(p).read_bytes(),object_pairs_hook=unique)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(p,x):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);b=raw(x);part=p.with_name(p.name+'.part')
 with part.open('wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
 os.replace(part,p);require(p.read_bytes()==b,'DURABLE_READBACK')
def exact(p,x):
 if Path(p).exists():require(Path(p).read_bytes()==raw(x),'IMMUTABLE_RECEIPT_DRIFT:'+str(p))
 else:save(p,x)
