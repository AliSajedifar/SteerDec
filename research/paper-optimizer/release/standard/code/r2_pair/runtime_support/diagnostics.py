"""Bounded provisioning evidence only; no prompts, headers or environment dumps."""
from pathlib import Path
from contextlib import contextmanager
from functools import wraps
import datetime, hashlib, json, os, re, subprocess, threading, traceback, urllib.error, urllib.parse, urllib.request, zipfile
import math
from .setup_summary import Summary

TEXT_LIMIT=16*1024
LOG_LIMIT=64*1024
JOURNAL_LIMIT=2*1024*1024
RECORD_LIMIT=128
SECRET_KEY=re.compile(r'(?i)(?:authorization|cookie|token|secret|password|passwd|credential|api[_-]?key|access[_-]?key|private[_-]?key)')

def bounded(value,limit=TEXT_LIMIT):
    b=value if isinstance(value,bytes) else str(value).encode('utf-8',errors='replace')
    return b[:limit].decode('utf-8',errors='ignore')

def endpoint(value):
    p=urllib.parse.urlsplit(str(value))
    host=p.hostname or ''
    if ':' in host:host='['+host+']'
    try:port=':'+str(p.port) if p.port else ''
    except ValueError:port=''
    return urllib.parse.urlunsplit((p.scheme,host+port,p.path,'',''))

def safe_text(value,limit=TEXT_LIMIT):
    text=value.decode('utf-8',errors='replace') if isinstance(value,bytes) else str(value)
    # Ollama emits its configuration map at startup. Do not export that dump.
    text=re.sub(r'(?im)^.*msg="server config".*\benv=.*$','[REDACTED ENVIRONMENT CONFIG]',text)
    # Match known secret values before truncation (also URL-encoded variants).
    for key,value in os.environ.items():
        if SECRET_KEY.search(key) and len(value)>=4:
            for token in (value,urllib.parse.quote(value,safe=''),urllib.parse.quote_plus(value)):
                text=text.replace(token,'[REDACTED]')
    text=re.sub(r'https?://[^\s\"\'<>]+',lambda m:endpoint(m.group()),text)
    text=re.sub(r'(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)','[REDACTED PRIVATE KEY]',text)
    text=re.sub(r'(?i)\b(Bearer|Basic)\s+[^\s\"\',;}]+',r'\1 [REDACTED]',text)
    # Quoted JSON credentials and whole credential/header assignment lines.
    text=re.sub(r'(?i)([\"\'](?:[^\"\']*(?:token|secret|password|passwd|credential|api[_-]?key|authorization|cookie)[^\"\']*)[\"\']\s*:\s*)[\"\'][^\"\']*[\"\']',r'\1"[REDACTED]"',text)
    text=re.sub(r'(?im)(\b(?:authorization|cookie|set-cookie|[\w-]*(?:token|secret|password|passwd|credential|api[_-]?key|access[_-]?key)[\w-]*)\s*[:=]\s*)[^\r\n]+',r'\1[REDACTED]',text)
    text=re.sub(r'\b(?:sk-[A-Za-z0-9_-]{12,}|AKIA[A-Z0-9]{16})\b','[REDACTED]',text)
    return bounded(text,limit)

def clean(value):
    if isinstance(value,dict):return {safe_text(k,256):clean(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [clean(v) for v in value]
    if isinstance(value,(str,bytes)):return safe_text(value)
    if value is None or type(value) in (bool,int,float):return value
    return safe_text(value)

def raw(value):return (json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()

def exception_chain(exc):
    """Bounded original causes, including child failure tails; no environment dump."""
    rows=[];seen=set()
    while exc is not None and id(exc) not in seen and len(rows)<8:
        seen.add(id(exc));row=dict(type=type(exc).__name__,detail=safe_text(exc))
        if isinstance(exc,(subprocess.CalledProcessError,subprocess.TimeoutExpired)):
            command=getattr(exc,'cmd',None)
            row.update(command=clean(command[:64] if isinstance(command,(list,tuple)) else command),
                returncode=getattr(exc,'returncode',None),timeout=getattr(exc,'timeout',None),
                stdout=safe_text(exc.stdout or ''),stderr=safe_text(exc.stderr or ''))
        rows.append(row)
        exc=exc.__cause__ if exc.__cause__ is not None else None if exc.__suppress_context__ else exc.__context__
    return rows

class Diagnostics:
    def __init__(self,output,*,root_claimed=False):
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.path=self.output/'PROVISIONING_DIAGNOSTICS.jsonl'
        self.root_claimed=root_claimed;self.sequence=0;self.records=[];self.dropped=0;self.stack=[];self.state=lambda:{}
        self.publication_errors=[]
        # Each notebook invocation has a unique outside-root result directory.
        if self.path.exists():raise FileExistsError('DIAGNOSTICS_INVOCATION_ALREADY_EXISTS')
        self.summary=Summary(self.output,self.summary_error,safe_text)
    def summary_error(self,row):
        self.publication_errors=(self.publication_errors+[dict(phase='SETUP_OBSERVATION',error=row)])[-8:]
    def summary_call(self,method,*args,**kwargs):
        try:return getattr(self.summary,method)(*args,**kwargs)
        except Exception as exc:
            self.summary.error('SUMMARY_'+method.upper(),exc)
    def publish_setup(self):
        return self.summary_call('publish')
    def emit(self,row):
        self.sequence+=1
        try:state=self.state()
        except Exception as exc:state=dict(observation_error=safe_text(exc))
        row=clean(dict(row,sequence=self.sequence,scientific_root_claimed=self.root_claimed,runtime=state))
        self.records.append(row)
        while len(self.records)>RECORD_LIMIT or sum(len(raw(r)) for r in self.records)>JOURNAL_LIMIT-256:
            self.records.pop(0);self.dropped+=1
        self.records[0]['earlier_records_dropped']=self.dropped
        body=b''.join(raw(r) for r in self.records)
        assert len(body)<=JOURNAL_LIMIT
        try:
            tmp=self.path.with_suffix('.tmp');tmp.write_bytes(body);tmp.replace(self.path)
        except OSError as exc:
            self.publication_errors=(self.publication_errors+[dict(phase='DIAGNOSTIC_PUBLICATION',error=exception_chain(exc))])[-8:]
    def snapshot(self,exc):
        # Records are already bounded/redacted by emit; copy before cleanup.
        return clean(dict(records=self.records,earlier_records_dropped=self.dropped,
            exception_chain=exception_chain(exc),secondary_errors=self.publication_errors,
            setup_invocation=self.summary.identity,
            limits=dict(record_count=RECORD_LIMIT,journal_bytes=JOURNAL_LIMIT,text_bytes=TEXT_LIMIT,exception_depth=8),
            scope='Provisioning only; no prompts, headers or broad environment dump'))
    @contextmanager
    def step(self,name,**metadata):
        start=utc();parent=self.stack[-1] if self.stack else None
        tick=self.summary_call('start',name,start);outcome='completed'
        record=dict(step=name,parent_step=parent,start_utc=start,end_utc=None,**metadata)
        self.emit(dict(record,event='STARTED'));self.stack.append(name)
        try:
            yield record
        except BaseException as exc:
            outcome='failed' if isinstance(exc,Exception) else 'cancelled'
            record.update(status='FAILED',exception_type=type(exc).__name__,exception=safe_text(exc),traceback=safe_text(traceback.format_exc()))
            if isinstance(exc,urllib.error.HTTPError):
                body=getattr(exc,'_v5_bounded_body',None)
                if body is None:
                    try:body=safe_text(exc.read(LOG_LIMIT+1))
                    except Exception:body='[HTTP error body unavailable]'
                    exc._v5_bounded_body=body
                record.update(url=endpoint(exc.url),http_status=exc.code,response_body=body,response_body_limit_bytes=TEXT_LIMIT)
                try:(self.output/'HTTP_ERROR_BODY.txt').write_bytes(body.encode())
                except OSError as secondary:
                    self.publication_errors=(self.publication_errors+[dict(phase='HTTP_ERROR_PUBLICATION',error=exception_chain(secondary))])[-8:]
            if isinstance(exc,(subprocess.CalledProcessError,subprocess.TimeoutExpired)):
                record.update(returncode=getattr(exc,'returncode',None),stdout=safe_text(exc.stdout or b''),stderr=safe_text(exc.stderr or b''))
            raise
        else:record.setdefault('status','PASS')
        finally:
            self.stack.pop();record['end_utc']=utc();self.emit(dict(record,event='FINISHED'))
            self.summary_call('finish',name,tick,record,outcome)
    def http_json(self,name,url,*,method='GET',value=None,timeout=30):
        with self.step(name,url=endpoint(url),http_method=method,http_status=None) as row:
            data=raw(value) if value is not None else None
            req=urllib.request.Request(url,data=data,headers={'Content-Type':'application/json'} if data else {},method=method)
            with urllib.request.urlopen(req,timeout=timeout) as response:
                row['http_status']=response.status
                body=response.read();row['response_body']=safe_text(body);row['response_body_limit_bytes']=TEXT_LIMIT
                value=json.loads(body)
                if name=='LOAD_ONLY' and isinstance(value,dict):
                    row['provider_duration_nanoseconds']={k:value[k] for k in ('load_duration','total_duration')
                        if type(value.get(k)) in (int,float) and math.isfinite(value[k]) and value[k]>=0}
                return value
    def subprocess(self,name,command,*,timeout,env=None):
        # Drain both pipes continuously into fixed-size tails; never capture an unbounded stream.
        with self.step(name,command=command,returncode=None,stdout='',stderr='') as row:
            process=subprocess.Popen(command,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            tails={'stdout':bytearray(),'stderr':bytearray()};counts={'stdout':0,'stderr':0}
            def drain(key,stream):
                try:
                    while chunk:=stream.read(4096):
                        counts[key]+=len(chunk);tails[key].extend(chunk);del tails[key][:-TEXT_LIMIT]
                finally:stream.close()
            threads=[threading.Thread(target=drain,args=(key,getattr(process,key)),daemon=True) for key in tails]
            for t in threads:t.start()
            timed_out=False
            try:process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out=True;process.kill();process.wait(timeout=5)
            finally:
                for t in threads:t.join(timeout=2)
                for key in tails:
                    if counts[key]>TEXT_LIMIT:
                        # A tail can start inside a credential; discard its incomplete first line.
                        tails[key]=tails[key].partition(b'\n')[2]
                row.update(returncode=process.returncode,stdout=safe_text(bytes(tails['stdout'])),stderr=safe_text(bytes(tails['stderr'])),
                           captured_bytes=counts,output_tail_limit_bytes=TEXT_LIMIT)
            if any(t.is_alive() for t in threads):raise RuntimeError('SUBPROCESS_OUTPUT_DRAIN_TIMEOUT')
            if timed_out:raise subprocess.TimeoutExpired(command,timeout,output=row['stdout'],stderr=row['stderr'])
            if process.returncode:raise subprocess.CalledProcessError(process.returncode,command,output=row['stdout'],stderr=row['stderr'])
            return subprocess.CompletedProcess(command,process.returncode,row['stdout'],row['stderr'])

def diagnosed(name):
    def decorate(fn):
        @wraps(fn)
        def run(self,*args,**kwargs):
            with self.diagnostics.step(name):return fn(self,*args,**kwargs)
        return run
    return decorate

def diagnostic_files(output):
    output=Path(output);files={}
    for name,limit in (('PROVISIONING_DIAGNOSTICS.jsonl',JOURNAL_LIMIT),('HTTP_ERROR_BODY.txt',TEXT_LIMIT)):
        p=output/name
        if p.exists():
            with p.open('rb') as f:files[name]=f.read(limit)
    log=output/'ollama-runtime.log'
    if log.exists():
        offset=max(0,log.stat().st_size-LOG_LIMIT)
        with log.open('rb') as f:f.seek(offset);body=f.read(LOG_LIMIT)
        if offset:body=body.partition(b'\n')[2]
        files['OLLAMA_RUNTIME_LOG.txt']=safe_text(body,LOG_LIMIT).encode()
    return files

def environment_failure(output,root,exc,*,status='ENVIRONMENT_BLOCKED_NO_ROOT'):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    diagnostics=diagnostic_files(output)
    audit=dict(status=status,reason=safe_text(type(exc).__name__+': '+str(exc)),intended_scientific_root=str(root),
        scientific_root_claimed=False,project_starts=0,infrastructure_reservations=0,model_loads=0,
        optimizer_authorized=False,optimizer=dict(starts=0,scans=0,commits=0,movements=0),
        diagnostics_files=list(diagnostics))
    payload={'REPORT.md':('# V5 environment blocked before root claim\n\n'+audit['reason']+'\n\nScientific root not created or claimed. Capability/project reservations: 0. Model loads: 0. R2: 0/0/0/0.\n').encode(),
             'AUDIT.json':raw(audit),**diagnostics}
    target=output/'v5_fix_result.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name,body in payload.items():z.writestr(name,body)
    return dict(status=status,reason=audit['reason'],project_starts=0,review=dict(path=str(target),sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
