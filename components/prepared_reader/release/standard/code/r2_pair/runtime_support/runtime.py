"""Owner-only isolated Ollama 0.33.3 provisioning and full-profile fit verification."""
from pathlib import Path
import os,sys,json,subprocess,urllib.request,hashlib,time,tarfile,socket,uuid,signal
import http.client,tempfile
from .contract import require,sha,raw
from .profile import PROFILE,ASSETS,ROOT
from .native import Gate
from .model import Client,TransportUnknown
from .admission import admit_gpu
from .diagnostics import Diagnostics,diagnosed,endpoint
from .placement import receipt

def _archive_transient(exc):
    """Only transport failures of this idempotent GET; no HTTP status retries."""
    if isinstance(exc,urllib.error.HTTPError):return False
    if isinstance(exc,urllib.error.URLError):exc=exc.reason
    return isinstance(exc,(ConnectionResetError,ConnectionAbortedError,BrokenPipeError,
                           TimeoutError,http.client.IncompleteRead,http.client.RemoteDisconnected))

def acquire_runtime_archive(dist,diagnostics):
    """Pinned archive only: three fresh GETs, 60s socket timeout, 1/2s backoff.

    There is no transfer-duration deadline. Local I/O, integrity, HTTP errors
    and cancellation do not retry. Only owned attempt files are discarded.
    """
    from .diagnostics import exception_chain
    dist=Path(dist);url=PROFILE['runtime_archive_url'];expected=PROFILE['runtime_archive_sha256']
    with diagnostics.step('RUNTIME_ARCHIVE_DOWNLOAD',url=endpoint(url),http_method='GET',http_status=None,
            cached=dist.exists(),expected_sha256=expected,attempt_limit=3,attempts=0,
            socket_timeout_seconds=60,maximum_backoff_seconds=3,cache_outcome='NOT_PUBLISHED') as total:
        if dist.exists():
            total.update(http_method=None,archive_bytes=dist.stat().st_size,cache_outcome='CHECKING_EXISTING')
            with dist.open('rb') as f:total['actual_sha256']=hashlib.file_digest(f,'sha256').hexdigest()
            total['cache_outcome']='VERIFIED_REUSED' if total['actual_sha256']==expected else 'INTEGRITY_FAILURE'
            require(total['actual_sha256']==expected,'PINNED_RUNTIME_ARCHIVE_HASH')
            return dist
        for attempt in range(1,4):
            total['attempts']=attempt;started=time.monotonic();part=None;phase='local'
            with diagnostics.step('RUNTIME_ARCHIVE_ATTEMPT',attempt=attempt,url=endpoint(url),http_method='GET',
                    http_status=None,response_byte_count=0,expected_sha256=expected,cache_outcome='NOT_PUBLISHED') as row:
                try:
                    fd,name=tempfile.mkstemp(prefix=dist.name+'.',suffix='.part',dir=dist.parent);part=Path(name)
                    with os.fdopen(fd,'wb') as target:
                        phase='request'
                        with urllib.request.urlopen(url,timeout=60) as response:
                            row['http_status']=total['http_status']=response.status
                            length=response.headers.get('Content-Length')
                            length=int(length) if length is not None else None
                            row['content_length']=length;digest=hashlib.sha256()
                            while True:
                                phase='read'
                                try:chunk=response.read(4*1024*1024)
                                except http.client.IncompleteRead as exc:
                                    row['response_byte_count']+=len(exc.partial);raise
                                if not chunk:break
                                row['response_byte_count']+=len(chunk);phase='local'
                                target.write(chunk);digest.update(chunk)
                            if length is not None and row['response_byte_count']<length:
                                raise http.client.IncompleteRead(b'',length-row['response_byte_count'])
                        phase='verify';row['actual_sha256']=digest.hexdigest()
                        if row['actual_sha256']!=expected:
                            row['cache_outcome']=total['cache_outcome']='INTEGRITY_FAILURE'
                        require(row['actual_sha256']==expected,'PINNED_RUNTIME_ARCHIVE_HASH')
                        phase='local';target.flush();os.fsync(target.fileno())
                    # Publication occurs only after complete digest verification.
                    part.replace(dist);part=None
                    row['cache_outcome']=total['cache_outcome']='VERIFIED_PUBLISHED'
                    total.update(archive_bytes=row['response_byte_count'],actual_sha256=row['actual_sha256'])
                    return dist
                except BaseException as exc:
                    row.update(exception_chain=exception_chain(exc),failure_phase=phase,
                        transient_transport=phase in ('request','read') and _archive_transient(exc))
                    if isinstance(exc,urllib.error.HTTPError):row['http_status']=total['http_status']=exc.code
                    total.setdefault('primary_exception',exception_chain(exc))
                    retry=row['transient_transport'] and attempt<3
                    row.update(retry_scheduled=retry,backoff_seconds=attempt if retry else 0,status='RETRY' if retry else 'FAILED')
                    if not retry:raise
                finally:
                    row['elapsed_seconds']=round(time.monotonic()-started,6)
                    if part is not None:
                        pending=sys.exception()
                        try:part.unlink(missing_ok=True);row['owned_partial_discarded']=True
                        except OSError as cleanup:
                            row['partial_cleanup_error']=exception_chain(cleanup)
                            # Preserve the original error; never retry local cleanup failures.
                            if pending is None:raise
            time.sleep(attempt)
    raise AssertionError('UNREACHABLE_ARCHIVE_ATTEMPT_LIMIT')

def process_identity(pid):
    stat=(Path('/proc')/str(pid)/'stat').read_text()
    return dict(pid=pid,start_ticks=stat[stat.rfind(')')+2:].split()[19])

def manifest_locator(models):
    """Repository/tag are locators derived from the immutable pinned model name."""
    import re
    repository,tag=PROFILE['model'].rsplit(':',1)
    require(re.fullmatch(r'[a-z0-9][a-z0-9._-]*',repository) is not None and
        re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*',tag) is not None,'PINNED_MODEL_LOCATOR')
    base='https://registry.ollama.ai/v2/library/'+repository+'/'
    path=Path(models)/'manifests/registry.ollama.ai/library'/repository/tag
    return path,base,base+'manifests/'+tag

def acquire_exact_manifest(models,diagnostics):
    """Reuse exact local bytes or fetch the tag once; the byte hash is authority.

    This helper cannot fetch any blob. Qualification uses this same helper for
    its one read-only manifest GET, with redirects and other URLs forbidden.
    """
    from .diagnostics import safe_text,TEXT_LIMIT,LOG_LIMIT
    manifest,_,url=manifest_locator(models);expected=PROFILE['model_digest']
    local=manifest.exists();limit=1024*1024
    try:
        with diagnostics.step('EXACT_MODEL_MANIFEST',locator_type='verified_local' if local else 'registry_tag',
                url=endpoint(url),requested_endpoint=endpoint(url),http_method=None if local else 'GET',http_status=None,
                response_byte_count=0,computed_manifest_sha256=None,expected_manifest_sha256=expected,
                content_digest_header=None,layer_download_began=False) as row:
            if local:
                row['response_byte_count']=manifest.stat().st_size
                with manifest.open('rb') as f:row['computed_manifest_sha256']=hashlib.file_digest(f,'sha256').hexdigest()
                require(row['computed_manifest_sha256']==expected,'PINNED_MANIFEST_UNAVAILABLE:LOCAL_MANIFEST_HASH_MISMATCH')
                row['local_manifest_verified']=True
                return manifest
            manifest.parent.mkdir(parents=True,exist_ok=True);part=manifest.with_suffix('.part')
            request=urllib.request.Request(url,headers={'Accept':'application/vnd.docker.distribution.manifest.v2+json'},method='GET')
            digest=hashlib.sha256();preview=bytearray()
            try:
                with urllib.request.urlopen(request,timeout=900) as response,part.open('wb') as target:
                    row['http_status']=response.status
                    content_digest=response.headers.get('Docker-Content-Digest')
                    row['content_digest_header']=content_digest
                    while block:=response.read(65536):
                        row['response_byte_count']+=len(block)
                        preview.extend(block[:max(0,TEXT_LIMIT-len(preview))])
                        require(row['response_byte_count']<=limit,'PINNED_MANIFEST_UNAVAILABLE:MANIFEST_BYTE_LIMIT')
                        digest.update(block);target.write(block)
                    target.flush();os.fsync(target.fileno())
                row['computed_manifest_sha256']=digest.hexdigest()
                require(row['computed_manifest_sha256']==expected,'PINNED_MANIFEST_UNAVAILABLE:TAG_BODY_HASH_MISMATCH')
                require(content_digest is None or content_digest=='sha256:'+expected,'PINNED_MANIFEST_UNAVAILABLE:CONTENT_DIGEST_HEADER_MISMATCH')
                part.replace(manifest)
                row['local_manifest_verified']=True
                return manifest
            except urllib.error.HTTPError as exc:
                body=exc.read(LOG_LIMIT+1);complete=len(body)<=LOG_LIMIT
                row.update(http_status=exc.code,response_byte_count=len(body),response_body_complete=complete,
                    computed_manifest_sha256=hashlib.sha256(body).hexdigest() if complete else None,
                    content_digest_header=exc.headers.get('Docker-Content-Digest') if exc.headers else None)
                # The inherited diagnostics handler exports only this bounded,
                # redacted body, while preserving the real HTTP exception/status.
                exc._v5_bounded_body=safe_text(body,TEXT_LIMIT)
                raise
            except Exception:
                row.update(response_body=safe_text(bytes(preview),TEXT_LIMIT),response_body_limit_bytes=TEXT_LIMIT)
                raise
    except urllib.error.HTTPError as exc:
        raise ValueError('PINNED_MANIFEST_UNAVAILABLE:HTTP_'+str(exc.code)) from exc
    except (urllib.error.URLError,OSError) as exc:
        raise ValueError('PINNED_MANIFEST_UNAVAILABLE:'+type(exc).__name__) from exc

def install_exact_model(models,diagnostics):
    """Tag-located, byte-pinned manifest; every blob remains digest-addressed."""
    import re
    models=Path(models);manifest=acquire_exact_manifest(models,diagnostics)
    _,base,_=manifest_locator(models)
    # Parsing and every layer request are strictly after manifest verification.
    parsed=json.loads(manifest.read_bytes())
    require(any(i['digest']==PROFILE['model_blob_digest'] for i in parsed['layers']),'EXACT_14B_MODEL_LAYER')
    items=[parsed['config']]+parsed['layers']
    for item in items:require(re.fullmatch('sha256:[0-9a-f]{64}',item['digest']) is not None,'EXACT_LAYER_ADDRESS')
    def fetch(path,url,digest):
        with diagnostics.step('EXACT_MODEL_LAYER',url=endpoint(url),expected_sha256=digest,layer_download_began=False) as row:
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                part=path.with_suffix('.part');row['layer_download_began']=True
                request=urllib.request.Request(url)
                with urllib.request.urlopen(request,timeout=900) as response,part.open('wb') as target:
                    while block:=response.read(4*1024*1024):target.write(block)
                with part.open('rb') as f:require(hashlib.file_digest(f,'sha256').hexdigest()==digest,'EXACT_MODEL_DOWNLOAD_DIGEST')
                part.replace(path)
            with path.open('rb') as f:require(hashlib.file_digest(f,'sha256').hexdigest()==digest,'EXACT_MODEL_LOCAL_DIGEST')
    for item in items:
        digest=item['digest']
        fetch(models/'blobs'/digest.replace(':','-'),base+'blobs/'+digest,digest[7:])
    return manifest

class ProvisioningClient(Client):
    def __init__(self,*args,diagnostics,**kwargs):
        super().__init__(*args,**kwargs);self.diagnostics=diagnostics
    def get(self,path):
        names={'/api/version':'SERVER_VERSION','/api/tags':'MODEL_TAGS','/api/ps':'PLACEMENT_STATE'}
        return self.diagnostics.http_json(names.get(path,'PROVISIONING_GET'),self.base+path)
    def post(self,path,value,timeout=900):
        if path=='/api/generate' and value.get('prompt'):return super().post(path,value,timeout=timeout)
        names={'/api/pull':'MODEL_PULL','/api/show':'MODEL_SHOW','/api/generate':'LOAD_ONLY'}
        return self.diagnostics.http_json(names.get(path,'PROVISIONING_POST'),self.base+path,method='POST',value=value,timeout=timeout)

class Resources:
    def __init__(self,local,output,*,diagnostics=None):
        self.local=Path(local);self.output=Path(output);self.gate=None;self.process=None;self.log=None;self.client=None;self.runtime=None;self.prepared=None;self.loaded=None;self.invocation=None;self.placement=None
        self.diagnostics=diagnostics or Diagnostics(output,root_claimed=True)
        self.diagnostics.state=self.diagnostic_state
        self.diagnostics.summary_call('bind',expected=dict(PROFILE,profile_sha256=sha(raw(PROFILE))))
    def diagnostic_state(self):
        state=dict(process=None,listener_status='NOT_STARTED',log_path=str(getattr(self,'log_path','')))
        if self.process:
            state.update(process=dict(pid=self.process.pid,returncode=self.process.poll()),listener_status='UNKNOWN')
            if state['process']['returncode'] is not None:
                state['listener_status']='PROCESS_EXITED'
                return state
            try:
                state['process'].update(process_identity(self.process.pid))
                if self.invocation:
                    sockets={p.readlink().as_posix() for p in (Path('/proc')/str(self.process.pid)/'fd').iterdir() if p.is_symlink()}
                    rows=[line.split() for line in Path('/proc/net/tcp').read_text().splitlines()[1:]]
                    owned=any(int(x[1].split(':')[1],16)==self.invocation['port'] and x[3]=='0A' and 'socket:['+x[9]+']' in sockets for x in rows)
                    state['listener_status']='LISTENING_OWNED' if owned else 'NOT_LISTENING_OWNED'
            except (OSError,ValueError,IndexError):state['listener_status']='UNAVAILABLE_OR_EXITED'
        return state
    @diagnosed('CUDA_PREMODEL_PREFLIGHT')
    def prepare_cuda(self,admission=None):
        from .cuda import driver_probe_path
        driver_probe_path()
        if self.prepared:return self.prepared
        admission=admission or admit_gpu(self.diagnostics)
        self.local.mkdir(parents=True,exist_ok=True);dist=self.local/'ollama-0.33.3.tar.zst';install=self.local/'ollama-0.33.3'
        acquire_runtime_archive(dist,self.diagnostics)
        with self.diagnostics.step('RUNTIME_ARCHIVE_HASH',expected_sha256=PROFILE['runtime_archive_sha256']) as step:
            with dist.open('rb') as f:step['actual_sha256']=hashlib.file_digest(f,'sha256').hexdigest()
            require(step['actual_sha256']==PROFILE['runtime_archive_sha256'],'PINNED_RUNTIME_ARCHIVE_HASH')
        # Restore only the verified pinned distribution, with the original path guard.
        with self.diagnostics.step('RUNTIME_ARCHIVE_EXTRACT'):
            import zstandard
            install.mkdir(exist_ok=True)
            with dist.open('rb') as f,zstandard.ZstdDecompressor().stream_reader(f) as stream,tarfile.open(fileobj=stream,mode='r|') as t:
                for member in t:
                    target=(install/member.name).resolve();require(target.is_relative_to(install.resolve()),'RUNTIME_ARCHIVE_PATH')
                    t.extract(member,install,filter='data')
        models=self.local/'models'
        pinned=PROFILE['runtime_binding'];artifact=ROOT/'transport_phase'/pinned['artifact_member']
        artifact_bytes=artifact.read_bytes()
        require(sha(artifact_bytes)==pinned['artifact_sha256'],'EXACT_QUALIFIED_RUNTIME_ARTIFACT')
        binary=install/'bin'/('ollama-steerdec-transport-'+pinned['artifact_sha256'][:16])
        binary.write_bytes(artifact_bytes);binary.chmod(0o755)
        require(sha(binary.read_bytes())==pinned['artifact_sha256'],'EXACT_INSTALLED_RUNTIME')
        selected=admission['selected']
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        from .cuda import resolved_driver_dirs,environment,probe
        driver_dirs=resolved_driver_dirs(os.environ.get('LD_LIBRARY_PATH',''),self.diagnostics)
        env=environment(install,os.environ,driver_dirs)
        env.update(OLLAMA_HOST='127.0.0.1:'+str(port),OLLAMA_MODELS=str(models),OLLAMA_NUM_PARALLEL='1',
            CUDA_VISIBLE_DEVICES=selected[3].strip(),OLLAMA_MAX_LOADED_MODELS='1',
            OLLAMA_CONTEXT_LENGTH=str(PROFILE['options']['num_ctx']),OLLAMA_KV_CACHE_TYPE='f16',
            OLLAMA_NO_CLOUD='1',OLLAMA_DEBUG='1')
        discovery=probe(install,binary,env,self.diagnostics)
        self.prepared=dict(admission=admission,install=install,binary=binary,models=models,port=port,env=env,discovery=discovery)
        return self.prepared
    @diagnosed('RUNTIME_PROVISIONING')
    def ensure(self):
        if self.client:return
        prepared=self.prepare_cuda()
        install,binary,models,port,env=(prepared[k] for k in ('install','binary','models','port','env'))
        admission=prepared['admission'];gpu=admission['gpu'];selected=admission['selected']
        manifest=install_exact_model(models,self.diagnostics)
        self.output.mkdir(parents=True,exist_ok=True)
        self.log_path=self.output/'ollama-runtime.log';self.log=self.log_path.open('ab');offset=self.log.tell()
        with self.diagnostics.step('OLLAMA_START',command=[str(binary),'serve'],stdout='',stderr='',stdout_stderr_merged=True) as step:
            self.process=subprocess.Popen([str(binary),'serve'],env=env,stdout=self.log,stderr=subprocess.STDOUT,start_new_session=True)
            self.invocation=dict(id=uuid.uuid4().hex,process=process_identity(self.process.pid),log_path=str(self.log_path.resolve()),log_start=offset,gpu_uuid=selected[3].strip(),port=port)
            step['returncode']=self.process.poll()
        with self.diagnostics.step('NATIVE_GATE_INITIALIZATION'):
            libraries=sorted({p.resolve() for p in (install/'lib/ollama').glob('libllama.so*')})
            require(len(libraries)==1,'PINNED_NATIVE_LIBRARY')
            self.gate=Gate(library=libraries[0]);client=ProvisioningClient(base='http://127.0.0.1:'+str(port),tokenizer=self.gate.vocab,diagnostics=self.diagnostics)
        with self.diagnostics.step('OLLAMA_STARTUP',command=[str(binary),'serve'],stdout=None,stderr=None,stdout_stderr_merged=True) as step:
            for _ in range(120):
                step['returncode']=self.process.poll()
                if step['returncode'] is not None:raise ValueError('PINNED_RUNTIME_PROCESS_EXIT')
                try:
                    version=client.get('/api/version');break
                except urllib.error.HTTPError:raise
                except (OSError,urllib.error.URLError):time.sleep(.5)
            else:raise ValueError('PINNED_RUNTIME_START_TIMEOUT')
            require(version['version']=='0.33.3','PINNED_RUNTIME_VERSION')
        matches=[m for m in client.get('/api/tags')['models'] if m['name']==PROFILE['model']]
        require(len(matches)==1 and matches[0]['digest']==PROFILE['model_digest'],'EXACT_MANIFEST_DIGEST')
        show=client.post('/api/show',dict(model=PROFILE['model'],verbose=True))
        require(show['details']['quantization_level']==PROFILE['quantization'],'EXACT_QUANTIZATION')
        binding=json.loads((ROOT/'tokenizer/BINDING.json').read_bytes())
        from steerdec.v3_turbomq import fingerprint
        require(sha(show['template'].encode())==binding['template_sha256'],'EXACT_TEMPLATE')
        require(fingerprint({k:show['model_info'].get(k) for k in binding['gguf_tokenizer_keys']})==binding['gguf_tokenizer_sha256'],'EXACT_MODEL_VOCABULARY')
        self.runtime=dict(version=version,gpu=gpu,model=matches[0],show=dict(template_sha256=binding['template_sha256'],details=show['details']),
            binary_sha256=sha(binary.read_bytes()),invocation=self.invocation,manifest_sha256=sha(manifest.read_bytes()),
            model_vocabulary_metadata_equal=True,runtime_archive_sha256=PROFILE['runtime_archive_sha256'],
            runtime_binding=PROFILE['runtime_binding'],options=PROFILE['options'],max_loaded_models=1,native=self.gate.identity)
        self.client=client;(self.output/'runtime.json').write_bytes(raw(self.runtime))
        self.diagnostics.summary_call('bind',observed=dict(runtime_version=version['version'],
            model_digest=matches[0]['digest'],binary_sha256=self.runtime['binary_sha256'],
            runtime_invocation_id=self.invocation['id'],gpu_uuid=self.invocation['gpu_uuid']))
    @diagnosed('PLACEMENT_VERIFY')
    def verify_loaded(self):
        from .availability import OwnedProcessTerminated
        require(self.process is not None,'OWNED_RUNTIME_PROCESS_IDENTITY')
        code=self.process.poll()
        if code is not None:raise OwnedProcessTerminated(self.process.pid,code)
        require(process_identity(self.process.pid)==self.invocation['process'],'OWNED_RUNTIME_PROCESS_IDENTITY')
        environment=(Path('/proc')/str(self.process.pid)/'environ').read_bytes().split(b'\0')
        require(b'OLLAMA_MAX_LOADED_MODELS=1' in environment and b'OLLAMA_NUM_PARALLEL=1' in environment,'ONE_MODEL_SEQUENTIAL_RUNTIME')
        # The listening socket must belong to this owned server, not a stale server.
        sockets={p.readlink().as_posix() for p in (Path('/proc')/str(self.process.pid)/'fd').iterdir() if p.is_symlink()}
        listeners=[line.split() for line in Path('/proc/net/tcp').read_text().splitlines()[1:]]
        require(any(int(x[1].split(':')[1],16)==self.invocation['port'] and x[3]=='0A' and 'socket:['+x[9]+']' in sockets for x in listeners),'OWNED_RUNTIME_LISTENER')
        require(self.client.get('/api/version')['version']==PROFILE['runtime_version'],'CURRENT_RUNTIME_VERSION')
        values=self.client.get('/api/ps')['models'];matches=[x for x in values if x['name']==PROFILE['model']]
        require(len(values)==len(matches)==1,'EXACTLY_ONE_LOADED_MODEL');m=matches[0]
        require(m['digest']==PROFILE['model_digest'] and m['context_length']==PROFILE['options']['num_ctx'],'EXACT_LOADED_DIGEST_CONTEXT')
        require(m['size_vram']>=m['size']>0,'FULL_GPU_PROFILE_FIT_REQUIRED')
        self.loaded=m
        self.log.flush()
        with self.log_path.open('rb') as f:
            f.seek(self.invocation['log_start']);body=f.read();end=f.tell()
        self.placement=receipt(body,self.invocation,m,self.runtime,current_process=process_identity(self.process.pid),log_end=end)
        (self.output/('placement-'+self.placement['identity']+'.json')).write_bytes(raw(self.placement))
    @diagnosed('LOAD_AND_VERIFY')
    def load_and_verify(self):
        self.ensure()
        response=self.client.post('/api/generate',dict(model=PROFILE['model'],prompt='',stream=False,shift=False,keep_alive='30m',options=PROFILE['options']))
        require(response.get('done') is True and response.get('done_reason')=='load' and response.get('model')==PROFILE['model'],'LOAD_ONLY_ACKNOWLEDGEMENT')
        self.verify_loaded()
    def close(self):
        if self.gate:self.gate.close()
        if self.process:
            # Kill the owned process group, including an ambiguous busy runner.
            try:os.killpg(self.process.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:pass
            try:os.killpg(self.process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            self.process.wait(timeout=5);self.process_returncode=self.process.returncode
            self.group_terminated=False
            for _ in range(50):
                try:os.killpg(self.process.pid,0)
                except ProcessLookupError:self.group_terminated=True;break
                time.sleep(.1)
        if self.log:self.log.close()
