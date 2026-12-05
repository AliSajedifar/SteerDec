"""Explicit Linux setup and owned-process lifecycle. No action occurs on import."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time

# Published stable release with the official Linux .tar.zst layout. No latest lookup
# occurs at runtime. Selection is setup policy, not a claim of live compatibility.
PINNED_OLLAMA_VERSION = '0.33.3'


def gpu_facts():
    """Read bounded driver facts without allocating a GPU or changing drivers."""
    binary = shutil.which('nvidia-smi')
    if binary is None: return {'status':'unavailable','reason':'nvidia-smi not found'}
    try:
        result = subprocess.run([binary,'--query-gpu=name,driver_version,memory.total',
                                 '--format=csv,noheader,nounits'], env=clean_environment(),
                                text=True,capture_output=True,check=True,timeout=10)
        return {'status':'observed','query':'name,driver_version,memory.total (MiB)',
                'rows':result.stdout[:8192].splitlines()[:16],
                'limitation':'Driver observation does not establish model fit, context or runtime readiness.'}
    except (OSError,subprocess.SubprocessError):
        return {'status':'unavailable','reason':'bounded nvidia-smi query failed'}


def ensure_pinned_binary(workspace, *, managed_only=False, require_gpu=False, setup_log=None):
    """Reuse a matching binary or explicitly install the fixed isolated release."""
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'aarch64'):
        raise ValueError('Automatic runtime setup requires Linux x86_64/aarch64.')
    local = Path(workspace)/'runtime'/PINNED_OLLAMA_VERSION/'bin/ollama'
    existing = str(local) if local.is_file() else (None if managed_only else shutil.which('ollama'))
    installed = None
    if require_gpu:
        from .explainability_gpu import ensure_distribution
        installed = ensure_distribution(workspace, setup_log=setup_log)
        existing = installed['binary']
    elif existing is None:
        installed = install(workspace, PINNED_OLLAMA_VERSION, allow=True)
        existing = installed['binary']
    binary = Path(existing).resolve(strict=True)
    if managed_only and not binary.is_relative_to(Path(workspace).resolve()):
        raise ValueError('Managed binary must resolve inside the local runtime workspace')
    observed = subprocess.run([str(binary), '--version'],
                              env=local_environment(workspace) if managed_only else clean_environment(),
                              capture_output=True, text=True, timeout=30, check=True)
    text = observed.stdout+'\n'+observed.stderr
    client = re.search(r'client version is (\d+\.\d+\.\d+)', text)
    generic = re.search(r'(?:ollama )?version(?: is)?\s+(\d+\.\d+\.\d+)', text)
    version = (client or generic).group(1) if (client or generic) else None
    if version != PINNED_OLLAMA_VERSION:
        raise ValueError('Existing Ollama version does not match pinned '+PINNED_OLLAMA_VERSION+
                         '; it was not replaced. Use a fresh Colab runtime or an explicitly managed matching installation.')
    import hashlib
    return {'requested_version': PINNED_OLLAMA_VERSION, 'observed_version': version,
            'binary': str(binary), 'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
            'reused': installed is None or installed.get('reused', False),
            'distribution': installed.get('distribution') if installed else None,
            'platform': platform.platform(), 'machine': platform.machine(),
            'gpu_visibility': {k: os.environ[k] for k in ('CUDA_VISIBLE_DEVICES','NVIDIA_VISIBLE_DEVICES') if k in os.environ},
            'gpu_probe': gpu_facts()}


def workflow_inventory(session):
    """Bounded setup metadata, separately accounted from scientific architect slots."""
    from .pilot_ollama import PilotOllamaClient
    from .pilot_runtime import PilotRuntime
    from .pilot_readiness import observed_request
    client = PilotOllamaClient(PilotRuntime(), base_url='http://127.0.0.1:11434', allow_live=True)
    observations = {}
    with (Path(session)/'runtime-inventory.jsonl').open('a', encoding='utf-8') as log:
        def record(event, **fields):
            log.write(json.dumps({'event_type':event, **fields}, allow_nan=False)+'\n')
            log.flush(); os.fsync(log.fileno())
        for endpoint in ('version','tags'):
            value, failure = observed_request(client, record, request_id='workflow-setup:'+endpoint+':'+str(time.monotonic_ns()), endpoint=endpoint)
            if failure: raise RuntimeError('Runtime setup metadata failed: '+str(failure))
            observations[endpoint] = value
    if observations['version'].get('version') != PINNED_OLLAMA_VERSION:
        raise ValueError('Loopback Ollama server version does not match the pinned release; no replacement or model request was made.')
    models = observations['tags'].get('models')
    if not isinstance(models, list): raise ValueError('Installed-model inventory is unavailable.')
    matching = [m for m in models if isinstance(m,dict) and m.get('name')=='qwen2.5:7b']
    if len(matching)>1: raise ValueError('Ambiguous qwen2.5:7b installation; inspect the runtime.')
    return {'server_version': observations['version']['version'], 'model_present': len(matching)==1,
            'model': 'qwen2.5:7b', 'observations': observations, 'architect_slots': 0}


def clean_environment():
    # Acquisition never mutates os.environ; also do not inherit unrelated credentials.
    keys = ('PATH', 'HOME', 'USER', 'LANG', 'LC_ALL', 'TMPDIR', 'SYSTEMROOT', 'WINDIR',
            'LD_LIBRARY_PATH', 'CUDA_VISIBLE_DEVICES', 'NVIDIA_VISIBLE_DEVICES', 'NVIDIA_DRIVER_CAPABILITIES')
    return {k: os.environ[k] for k in keys if k in os.environ}


def local_environment(workspace):
    """Keep executable libraries and temporary files with the managed local runtime."""
    workspace = Path(workspace).resolve()
    temporary = workspace/'tmp'
    temporary.mkdir(parents=True, exist_ok=True)
    libraries = [str(workspace/'runtime'/PINNED_OLLAMA_VERSION/'lib/ollama')]
    for entry in os.environ.get('LD_LIBRARY_PATH', '').split(os.pathsep):
        path = Path(entry)
        if (entry and path.is_absolute() and path.is_dir() and
                not path.resolve().is_relative_to(Path('/content/drive').resolve()) and
                'stubs' not in path.parts and str(path) not in libraries):
            libraries.append(str(path))
    return clean_environment() | {'TMPDIR': str(temporary), 'LD_LIBRARY_PATH': os.pathsep.join(libraries)}


def install(workspace, version, *, allow=False):
    """Official Linux release archive layout, in an isolated version directory; no service start."""
    if allow is not True:
        return {'status': 'disabled'}
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'aarch64'):
        raise ValueError('This install cell supports Linux x86_64/aarch64; inspect the host before selecting a runtime')
    if not isinstance(version, str) or not re.fullmatch(r'\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?', version):
        raise ValueError('Set an explicit Ollama release version with a Linux .tar.zst asset; no latest default')
    target = Path(workspace)/'runtime'/version
    binary = target/'bin/ollama'
    receipt = target/'installation.json'
    if receipt.exists() and binary.is_file():
        return json.loads(receipt.read_text())
    if target.exists():
        raise ValueError('Partial runtime installation preserved; inspect it and choose a fresh workspace')
    arch = 'amd64' if platform.machine() == 'x86_64' else 'arm64'
    url = f'https://github.com/ollama/ollama/releases/download/v{version}/ollama-linux-{arch}.tar.zst'
    print(json.dumps({'operation': 'install', 'version': version, 'source': url, 'destination': str(target)}), flush=True)
    env = clean_environment()
    utilities = [x for x in ('curl', 'zstd', 'tar') if shutil.which(x) is None]
    if utilities:
        prefix = [] if os.geteuid() == 0 else ['sudo']
        subprocess.run(prefix+['apt-get', 'update'], check=True, env=env, timeout=300)
        subprocess.run(prefix+['apt-get', 'install', '-y', *utilities], check=True, env=env, timeout=300)
    target.mkdir(parents=True, exist_ok=False)
    archive = target/'runtime.tar.zst'
    subprocess.run(['curl', '--fail', '--location', '--proto', '=https', '--tlsv1.2', '--max-time', '600',
                    '--output', str(archive), url], check=True, env=env, timeout=620)
    # Manual install follows the official bin/ + lib/ layout without systemd or global replacement.
    subprocess.run(['tar', '--zstd', '-xf', str(archive), '-C', str(target), '--no-same-owner'],
                   check=True, env=env, timeout=180)
    if not binary.is_file():
        raise RuntimeError('Downloaded release has no bin/ollama; inspect preserved installation files')
    import hashlib
    result = {'version_selected': version, 'binary': str(binary), 'source': url,
              'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(), 'server_started': False}
    receipt.write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


class OwnedOllama:
    """The live Popen object is the ownership capability; a saved PID alone never permits a kill."""
    def __init__(self, workspace, session, binary, *, local_execution=False):
        self.workspace, self.session, self.binary = Path(workspace), Path(session), str(binary)
        self.process = None
        self.log = None
        self.local_execution = local_execution

    def _env(self):
        env = local_environment(self.workspace) if self.local_execution else clean_environment()
        if self.local_execution:
            env['OLLAMA_DEBUG'] = '1'
        return env | {'OLLAMA_HOST': '127.0.0.1:11434',
            'OLLAMA_MODELS': str(self.workspace/'models'), 'OLLAMA_NO_CLOUD': '1'}

    def _health(self):
        from .pilot_ollama import PilotOllamaClient
        from .pilot_runtime import PilotRuntime
        from .pilot_readiness import observed_request
        client = PilotOllamaClient(PilotRuntime(timeout_seconds=2), base_url='http://127.0.0.1:11434', allow_live=True)
        with (self.session/'server-metadata.jsonl').open('a', encoding='utf-8') as log:
            def record(event, **fields):
                log.write(json.dumps({'event_type': event, **fields})+'\n')
                log.flush(); os.fsync(log.fileno())
            obj, failure = observed_request(client, record, request_id='server-health:'+str(time.monotonic_ns()), endpoint='tags')
        return failure is None and isinstance(obj, dict) and isinstance(obj.get('models'), list)

    def start(self, *, allow=False, deadline_seconds=45):
        if allow is not True:
            return {'status': 'disabled'}
        if self.process is not None:
            if self.process.poll() is None:
                return {'status': 'owned_process_running', 'pid': self.process.pid, 'ready': 'Run structured pilot-readiness'}
            raise RuntimeError('Owned server exited; logs preserved. Start a fresh session after inspecting the cause')
        if self._health():
            return {'status': 'existing_loopback_server', 'owned': False, 'ready': 'Run structured pilot-readiness'}
        if (self.session/'server-process.json').exists():
            raise RuntimeError('Prior server ownership record exists but Popen handle was lost. Do not kill by PID; use a fresh runtime')
        self.log = (self.session/'server.log').open('xb')
        try:
            self.process = subprocess.Popen([self.binary, 'serve'], env=self._env(), stdout=self.log,
                                            stderr=subprocess.STDOUT, start_new_session=True)
            from .pilot_paired import durable_json
            durable_json(self.session/'server-process.json', {'pid': self.process.pid, 'binary': self.binary,
                         'host': '127.0.0.1:11434', 'owned_by_notebook': True})
            deadline = time.monotonic()+deadline_seconds
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError('Owned Ollama server exited; inspect server.log (possible occupied port/resources)')
                if self._health():
                    return {'status': 'owned_loopback_server', 'pid': self.process.pid, 'ready': 'Run structured pilot-readiness'}
                time.sleep(0.5)
            raise TimeoutError('Owned server startup deadline exceeded; inspect server.log')
        except BaseException:
            try:
                self.stop(allow=True)
            except BaseException:
                pass  # Retain the original startup exception and the live ownership handle.
            raise

    def pull(self, *, allow=False):
        if allow is not True:
            return {'status': 'disabled'}
        receipt = self.session/'model-download.json'
        if receipt.exists():
            return json.loads(receipt.read_text())
        started = self.session/'model-download-started.json'
        if started.exists() or (self.session/'T8-started.json').exists():
            raise ValueError('Partial download or architect stage exists; preserve it and choose a fresh session')
        from .pilot_paired import durable_json
        durable_json(started, {'model': 'qwen2.5:7b', 'operation': 'explicit model download'})
        with (self.session/'model-download.log').open('xb') as log:
            subprocess.run([self.binary, 'pull', 'qwen2.5:7b'], env=self._env(), stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=1800)
        result = {'model': 'qwen2.5:7b', 'download_command_completed': True, 'ready': 'Inspect metadata; download does not establish readiness'}
        durable_json(receipt, result)
        return result

    def stop(self, *, allow=False):
        if allow is not True:
            return {'status': 'disabled'}
        if self.process is not None and self.process.poll() is None:
            if self.local_execution and os.name == 'posix':
                import signal
                os.killpg(self.process.pid, signal.SIGTERM)
            else:
                self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                if self.local_execution and os.name == 'posix':
                    import signal
                    os.killpg(self.process.pid, signal.SIGKILL)
                else:
                    self.process.kill()
                self.process.wait(timeout=5)
        if self.log is not None:
            self.log.close()
        if self.process is not None and not (self.session/'server-stopped.json').exists():
            from .pilot_paired import durable_json
            durable_json(self.session/'server-stopped.json', {'pid': self.process.pid,
                'owned_process_stopped': True, 'captured_log_closed': True})
        return {'status': 'owned_process_stopped' if self.process is not None else 'no_owned_process'}
