"""Compact, losslessly referenced routine evidence; complete audit retained separately."""
import base64
import hashlib
import json
from pathlib import Path
import zipfile

VERSION='steerdec-focus-compact-results-v1'
EXCLUDED_DIRS={'inputs','preflight-inputs','runtime-workspace','delivery'}


def file_hash(path):
    # Packaging setup failures must work before scientific dependencies install.
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()


def json_bytes(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')


def archive_audit(root,target):
    """One complete audit, with no inner archive or copied delivery folder."""
    root,target=Path(root),Path(target)
    files={}
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob('*')):
            relative=p.relative_to(root)
            if not p.is_file() or any(n in ('runtime-workspace','delivery') for n in relative.parts) or p.suffix=='.zip': continue
            name=relative.as_posix(); files[name]={'bytes':p.stat().st_size,'sha256':file_hash(p)}
            z.write(p,name)
        z.writestr('AUDIT_MANIFEST.json',json_bytes({'files':files}))
    return {'path':str(target.resolve()),'bytes':target.stat().st_size,'sha256':file_hash(target)}


class ObjectStore:
    """Intern repeated recorded payloads/schema/text and raw provider bytes once."""
    def __init__(self): self.blobs={}; self.raw_json={}

    def put(self,raw,decode):
        sha=hashlib.sha256(raw).hexdigest(); self.blobs[sha]=raw
        return {'$steerdec_blob':sha,'decode':decode}

    def collect_raw(self,value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key=='raw_body_base64' and isinstance(item,str):
                    raw=base64.b64decode(item,validate=True); ref=self.put(raw,'base64')
                    try: self.raw_json[json_bytes(json.loads(raw))]=ref['$steerdec_blob']
                    except (ValueError,UnicodeError): pass
                else: self.collect_raw(item)
        elif isinstance(value,list):
            for item in value: self.collect_raw(item)

    def encode(self,value,field=None):
        if field=='raw_body_base64' and isinstance(value,str):
            return self.put(base64.b64decode(value,validate=True),'base64')
        if isinstance(value,dict):
            raw=self.raw_json.get(json_bytes(value))
            if raw is not None: return {'$steerdec_blob':raw,'decode':'json'}
            result={k:self.encode(v,k) for k,v in value.items()}
            if '$steerdec_blob' in result or '$steerdec_literal' in result:
                result={'$steerdec_literal':list(result.items())}
        elif isinstance(value,list): result=[self.encode(v) for v in value]
        elif isinstance(value,str) and len(value)>512: return self.put(value.encode('utf-8'),'utf8')
        else: return value
        raw=json_bytes(result)
        return self.put(raw,'tree') if len(raw)>512 else result


def expand(value,read_blob):
    """Recover original JSON values; raw_body_base64 recovers exact original bytes."""
    if isinstance(value,dict):
        if set(value)=={'$steerdec_blob','decode'}:
            raw=read_blob(value['$steerdec_blob'])
            if hashlib.sha256(raw).hexdigest()!=value['$steerdec_blob']: raise ValueError('Compact blob checksum mismatch')
            mode=value['decode']
            if mode=='base64': return base64.b64encode(raw).decode('ascii')
            if mode=='utf8': return raw.decode('utf-8')
            if mode=='json': return json.loads(raw)
            if mode=='tree': return expand(json.loads(raw),read_blob)
            raise ValueError('Unknown compact encoding')
        if set(value)=={'$steerdec_literal'}:
            return {k:expand(v,read_blob) for k,v in value['$steerdec_literal']}
        return {k:expand(v,read_blob) for k,v in value.items()}
    if isinstance(value,list): return [expand(v,read_blob) for v in value]
    return value


def routine_member(relative):
    if any(p in EXCLUDED_DIRS for p in relative.parts) or relative.suffix=='.zip': return False
    name=relative.name
    if (name.startswith(('random-','graph.','frozen-control-focuses')) or name in
        ('public-context.json','reference.json.gz','OUTPUT_MANIFEST.json','MANIFEST.json')): return False
    return True


def package_results(root,target,*,audit,input_reference):
    root,target=Path(root),Path(target); store=ObjectStore(); records={}; originals={}; direct={}
    for p in sorted(root.rglob('*')):
        rel=p.relative_to(root)
        if not p.is_file() or not routine_member(rel): continue
        name=rel.as_posix(); raw=p.read_bytes()
        originals[name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
        if p.suffix in ('.json','.jsonl'):
            try:
                value=json.loads(raw) if p.suffix=='.json' else [json.loads(line) for line in raw.splitlines() if line.strip()]
            except (ValueError,UnicodeError): direct[name]=raw; continue
            if p.name=='summary.json' and isinstance(value,dict) and 'results' in value:
                # Human-readable exact summary beside table.md; no provider payloads.
                direct[name]=raw; continue
            records[name]={'format':'json' if p.suffix=='.json' else 'jsonl','value':value}
            store.collect_raw(value)
        else: direct[name]=raw
    encoded={name:{'format':r['format'],'value':store.encode(r['value'])} for name,r in records.items()}
    for name,r in records.items():
        if expand(encoded[name]['value'],store.blobs.__getitem__)!=r['value']:
            raise ValueError('Compact/full audit mismatch: '+name)
    receipt={'schema':VERSION,'standalone':False,'requires':'Referenced immutable input/control bundle for reproduction',
        'full_audit':audit,'input_bundle':input_reference,'source_file_hashes':originals,
        'record_encoding':'records.json uses content-addressed blobs; expand() restores every JSON value and exact provider raw bytes',
        'compact_full_json_roundtrip':'PASS','nested_archives':0,
        'architecture_commits':0,'historical_outcomes_are_not_repaired':True}
    payloads={'records.json':json_bytes(encoded),'RECEIPT.json':json_bytes(receipt)}
    payloads.update({'blobs/'+sha:raw for sha,raw in store.blobs.items()})
    payloads.update(direct)
    manifest={n:{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()} for n,raw in payloads.items()}
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        for n,raw in payloads.items(): z.writestr(n,raw)
        z.writestr('MANIFEST.json',json_bytes({'files':manifest}))
    with zipfile.ZipFile(target) as z:
        if z.testzip() is not None: raise ValueError('Result ZIP CRC failure')
        if any(n.endswith('.zip') for n in z.namelist()): raise ValueError('Nested routine ZIP')
        for n,f in manifest.items():
            if hashlib.sha256(z.read(n)).hexdigest()!=f['sha256']: raise ValueError('Result member checksum failure')
    return {'path':str(target.resolve()),'bytes':target.stat().st_size,'sha256':file_hash(target),
        'members':len(payloads)+1,'nested_archives':0,'roundtrip':'PASS','full_audit':audit}
