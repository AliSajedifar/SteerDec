"""Pinned NVIDIA distribution checks and evidence-based companion GPU gates.

Layout verified against Ollama v0.33.3 Dockerfile, scripts/build_linux.sh and
llama/server/CMakeLists.txt. CUDA backends are in the base archive, not a split
NVIDIA asset. No backend name is forced and no generation probe is used.
"""
import hashlib
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time

VERSION = '0.33.3'
ASSET_SHA256 = {
    'x86_64': ('amd64', 'c13cea8f3389db4145f8a6cb88d1747242a48639d7c13e3bda7c1ebdc6eebb2f'),
    'aarch64': ('arm64', '4425a112af999ae6572c1ce211fbabeaca7bab23ed5860972acdfc0cc2358420')}


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def distribution_inventory(target):
    target = Path(target).resolve()
    lib = target/'lib/ollama'
    patterns = ['bin/ollama', 'lib/ollama/llama-server', 'lib/ollama/libggml-base.so*',
                'lib/ollama/libggml.so*', 'lib/ollama/libllama.so*']
    for variant in ('cuda_v12', 'cuda_v13'):
        patterns.extend('lib/ollama/'+variant+'/'+p for p in
                        ('libggml-cuda.so*', 'libcudart.so*', 'libcublas.so*', 'libcublasLt.so*'))
    files, missing = {}, []
    for pattern in patterns:
        matches = [p for p in target.glob(pattern) if p.is_file() and p.stat().st_size > 0 and
                   p.resolve().is_relative_to(target)]
        if not matches:
            missing.append(pattern)
        for path in matches:
            files[path.relative_to(target).as_posix()] = {'bytes': path.stat().st_size,
                'resolved': str(path.resolve())}
    return {'complete': not missing, 'missing': missing, 'files': files,
            'layout': 'v0.33.3 base archive: CPU runner plus cuda_v12 and cuda_v13 libraries'}


def ensure_archive_tools(env, *, log=None):
    """Provision only missing archive tools once, on the supported Colab OS."""
    from .explainability_progress import setup_command
    env = dict(env)
    env.setdefault('PATH', os.defpath)
    def missing_tools():
        return [name for name in ('curl', 'tar', 'zstd')
                if shutil.which(name, path=env['PATH']) is None]
    missing = missing_tools()
    if not missing:
        print('Archive utilities already available; no OS package installation.', flush=True)
        return env
    release = platform.freedesktop_os_release()
    supported = {'debian', 'ubuntu'} & set((release.get('ID', '')+' '+release.get('ID_LIKE', '')).split())
    apt = shutil.which('apt-get', path=env['PATH'])
    if not supported or apt is None or os.geteuid() != 0:
        raise RuntimeError('Automatic archive prerequisites require root Debian/Ubuntu apt-get; missing: '+', '.join(missing))
    install_env = env | {'DEBIAN_FRONTEND': 'noninteractive', 'APT_LISTCHANGES_FRONTEND': 'none'}
    prefix = [apt, '-o', 'Acquire::Retries=0', '-o', 'DPkg::Lock::Timeout=30']
    for args, timeout in ((prefix+['update'], 180),
                          (prefix+['install', '--yes', '--no-install-recommends', *missing], 300)):
        print('OS prerequisite command (timeout '+str(timeout)+'s): '+shlex.join(args), flush=True)
        try:
            setup_command(args, env=install_env, timeout=timeout, log=log or sys.stdout)
        except (Exception, KeyboardInterrupt) as exc:
            print('OS prerequisite command failed: '+type(exc).__name__+': '+str(exc), flush=True)
            raise
        print('OS prerequisite command exited successfully.', flush=True)
    remaining = missing_tools()
    if remaining:
        raise RuntimeError('Archive utilities still unavailable after one installation sequence: '+', '.join(remaining))
    print('Archive utilities verified under the runtime subprocess PATH.', flush=True)
    return env


def ensure_distribution(workspace, *, setup_log=None):
    """Repair only local executable payloads from the verified fixed base archive."""
    from .colab_runtime import clean_environment
    if platform.system() != 'Linux' or platform.machine() not in ASSET_SHA256:
        raise ValueError('Pinned NVIDIA runtime installation requires Linux x86_64/aarch64')
    target = Path(workspace)/'runtime'/VERSION
    inventory = distribution_inventory(target)
    if inventory['complete']:
        return {'binary': str(target/'bin/ollama'), 'reused': True, 'distribution': inventory}
    arch, expected = ASSET_SHA256[platform.machine()]
    env = ensure_archive_tools(clean_environment(), log=setup_log)
    target.mkdir(parents=True, exist_ok=True)
    archive = target/'runtime.tar.zst'
    url = f'https://github.com/ollama/ollama/releases/download/v{VERSION}/ollama-linux-{arch}.tar.zst'
    if not archive.is_file() or file_hash(archive) != expected:
        print('Downloading the pinned base runtime archive; model weights are preserved.', flush=True)
        partial = target/'runtime.tar.zst.partial'
        subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location', '--proto', '=https',
            '--tlsv1.2', '--max-time', '600', '--output', str(partial), url], check=True, env=env, timeout=620)
        if file_hash(partial) != expected:
            raise ValueError('Pinned runtime asset checksum mismatch; installation stopped')
        os.replace(partial, archive)
    print('Restoring the pinned CUDA backend files from the verified local archive.', flush=True)
    subprocess.run(['tar', '--zstd', '-xf', str(archive), '-C', str(target), '--no-same-owner'],
                   check=True, env=env, timeout=180)
    inventory = distribution_inventory(target)
    if not inventory['complete']:
        raise ValueError('Pinned CUDA distribution remains incomplete: '+', '.join(inventory['missing']))
    return {'binary': str(target/'bin/ollama'), 'reused': False, 'distribution': inventory,
            'archive_sha256': expected, 'source': url}


def library_resolution(workspace):
    """Inspect both actual shipped backends; discovery chooses the supported one."""
    from .colab_runtime import local_environment
    base = Path(workspace)/'runtime'/VERSION/'lib/ollama'
    results = {}
    for variant in ('cuda_v12', 'cuda_v13'):
        env = local_environment(workspace)
        env['LD_LIBRARY_PATH'] = str(base/variant)+os.pathsep+env['LD_LIBRARY_PATH']
        try:
            probe = subprocess.run(['ldd', str(base/variant/'libggml-cuda.so')], env=env,
                capture_output=True, text=True, timeout=10, check=False)
            text = probe.stdout+'\n'+probe.stderr
            results[variant] = {'resolved': probe.returncode == 0 and 'not found' not in text,
                'returncode': probe.returncode, 'output': text[:16384], 'output_truncated': len(text)>16384}
        except (OSError, subprocess.SubprocessError) as exc:
            results[variant] = {'resolved': False, 'error': str(exc)}
    return {'backends': results, 'any_resolved': any(r['resolved'] for r in results.values()),
            'limitation': 'Loader resolution is not proof of GPU discovery or execution.'}


def discovery_from_log(text):
    devices, cpu = [], False
    for line in text.splitlines():
        if 'inference compute' not in line:
            continue
        try:
            fields = dict(part.split('=', 1) for part in shlex.split(line) if '=' in part)
        except ValueError:
            continue
        if fields.get('msg') != 'inference compute':
            continue
        library = fields.get('library', '').lower()
        cpu |= library == 'cpu'
        total = re.match(r'([0-9.]+)\s*(?:[KMGT]i?B|B)$', fields.get('total', ''))
        if library == 'cuda' and fields.get('id') not in (None, '', 'cpu') and total and float(total[1]) > 0:
            devices.append(fields)
    status = 'gpu_backend_discovered' if devices else ('cpu_only_backend' if cpu else 'gpu_discovery_unknown')
    return {'ready': bool(devices), 'status': status, 'devices': devices,
            'source': 'current invocation owned-server inference-compute log',
            'limitation': 'Discovery does not prove model offload, full placement or adequate performance.'}


def owned_discovery(owner, *, deadline_seconds=30):
    deadline = time.monotonic()+deadline_seconds
    while True:
        if owner.process is None or owner.process.poll() is not None:
            return {'ready': False, 'status': 'owned_server_not_running'}
        path = owner.session/'server.log'
        with path.open('rb') as stream:
            raw = stream.read(1024*1024)
        decision = discovery_from_log(raw.decode('utf-8', errors='replace'))
        if decision['ready'] or decision['status'] == 'cpu_only_backend' or time.monotonic() >= deadline:
            return decision
        time.sleep(0.25)


def model_gpu(ps, profile, discovery, *, allow_unloaded=False):
    models = ps.get('models') if isinstance(ps, dict) else None
    if not isinstance(models, list) or any(not isinstance(m, dict) for m in models):
        return {'ready': False, 'status': 'gpu_model_metadata_unknown'}
    matches = [m for m in models if m.get('name') == profile['model'] or m.get('model') == profile['model']]
    if not matches:
        return {'ready': bool(allow_unloaded and discovery.get('ready')),
                'status': 'unloaded_backend_discovered' if discovery.get('ready') else 'unloaded_gpu_unknown'}
    if len(matches) != 1:
        return {'ready': False, 'status': 'ambiguous_gpu_model'}
    model = matches[0]
    memory = model.get('size_vram')
    ready = (model.get('digest') == profile['model_digest'] and type(memory) is int and memory > 0)
    size = model.get('size')
    return {'ready': ready, 'status': 'model_gpu_memory_observed' if ready else 'cpu_only_or_unknown_model_gpu',
        'size_vram': memory, 'size': size,
        'placement': 'partial_offload_reported' if ready and type(size) is int and memory < size else 'full_placement_unverified',
        'limitation': 'Positive model-associated GPU memory does not prove full GPU placement or adequate performance.'}
