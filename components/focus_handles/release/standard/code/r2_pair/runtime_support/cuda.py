"""Preserve host driver paths and gate the exact Linux runtime before weights.

Native commands/environment follow pinned b79067b0: discover/native_probe.go,
discover/llama_server.go and llm/llama_server.go SetupLlamaServerCommandEnv.
No backend, driver, profile, sampler or transport binary is changed here.
"""
from pathlib import Path
import json,os,re,subprocess,sys
from .contract import require
from .diagnostics import safe_text

def driver_probe_path():
    """Subprocess resources are not Python imports; fail before provisioning."""
    helper=Path(__file__).with_name('cuda_driver_probe.py')
    require(helper.is_file(),'PACKAGE_RESOURCE_MISSING:r2_pair/runtime_support/cuda_driver_probe.py')
    return helper

def search_dirs(values):
    """Pinned directories must be supplied first; reject unsafe search entries."""
    out=[]
    for value in values:
        if not value:continue
        p=Path(value)
        if not p.is_absolute() or 'stubs' in p.parts or not p.is_dir():continue
        p=p.resolve()
        if 'stubs' in p.parts or p==Path.cwd().resolve():continue
        if str(p) not in out:out.append(str(p))
    return out

def resolved_driver_dirs(inherited,diagnostics):
    dirs=search_dirs(inherited.split(os.pathsep))
    if any((Path(p)/'libcuda.so.1').is_file() for p in dirs):return dirs
    # Read the actual host loader cache; never write it or invent a driver path.
    with diagnostics.step('CUDA_DRIVER_RESOLUTION') as row:
        matches=[]
        ldconfig=next((p for p in ('/sbin/ldconfig','/usr/sbin/ldconfig') if Path(p).is_file()),None)
        if ldconfig:
            try:
                r=subprocess.run([ldconfig,'-p'],capture_output=True,text=True,timeout=10,check=False)
                matches=[line.strip() for line in r.stdout.splitlines() if re.match(r'\s*libcuda\.so\.1\s',line)]
                row.update(command=[ldconfig,'-p'],returncode=r.returncode,libcuda_cache_entries=matches[:16],stderr=safe_text(r.stderr))
            except (OSError,subprocess.TimeoutExpired) as exc:row['cache_error']=safe_text(exc)
        # Standard NVIDIA container driver mount locations. Only actual files
        # qualify; toolkit lib64/stubs directories are never added.
        candidates=['/usr/local/nvidia/lib64/libcuda.so.1','/usr/local/nvidia/lib/libcuda.so.1']
        candidates.extend(line.split('=>',1)[1].strip() for line in matches if '=>' in line)
        actual=[]
        for value in candidates:
            p=Path(value)
            if p.is_absolute() and p.is_file() and 'stubs' not in p.parts and 'stubs' not in p.resolve().parts:
                actual.append(str(p.parent));actual.append(str(p.resolve().parent))
        dirs=search_dirs([*dirs,*actual]);row['effective_host_search_directories']=dirs
        return dirs

def environment(install,inherited,driver_dirs):
    base=Path(install)/'lib/ollama'
    paths=search_dirs([str(base),*driver_dirs,*inherited.get('LD_LIBRARY_PATH','').split(os.pathsep)])
    require(paths and paths[0]==str(base.resolve()),'PINNED_LIBRARY_DIRECTORY_REQUIRED')
    env={k:v for k,v in inherited.items() if not k.startswith(('OLLAMA_','LLAMA_','GGML_')) and k!='LD_PRELOAD'}
    env['LD_LIBRARY_PATH']=os.pathsep.join(paths)
    return env

def native_environment(install,variant,server_env):
    # Mirrors the pinned Go helper: executable dir, variant, inherited paths.
    base=Path(install)/'lib/ollama';backend=Path(variant)/'libggml-cuda.so'
    require(backend.is_file(),'CUDA_PINNED_BACKEND_MISSING')
    paths=search_dirs([str(base),str(variant),*server_env['LD_LIBRARY_PATH'].split(os.pathsep)])
    return dict(server_env,LD_LIBRARY_PATH=os.pathsep.join(paths),GGML_BACKEND_PATH=str(backend))

def probe(install,binary,env,diagnostics):
    """Same child environment, real Driver API and two pinned no-weight commands."""
    selected=env['CUDA_VISIBLE_DEVICES']
    with diagnostics.step('CUDA_PREMODEL_DISCOVERY',effective_search_directories=env['LD_LIBRARY_PATH'].split(os.pathsep),
            selected_gpu=selected,model_loads=0,inference_calls=0) as row:
        command=[sys.executable,str(driver_probe_path()),selected]
        try:r=diagnostics.subprocess('CUDA_DRIVER_CHILD',command,env=env,timeout=30)
        except subprocess.CalledProcessError as exc:
            try:driver=json.loads(exc.stdout)
            except (ValueError,TypeError):driver=dict(status='CUDA_DRIVER_PROBE_FAILED')
            row['driver']=driver
            raise ValueError(driver.get('status','CUDA_DRIVER_PROBE_FAILED')) from exc
        driver=json.loads(r.stdout);row['driver']=driver
        require(driver.get('status')=='PASS' and driver.get('resolved_libraries') and
            any(d.get('uuid','').lower()==selected.lower() for d in driver.get('devices',[])),'CUDA_DRIVER_PROBE_FAILED')
        base=Path(install)/'lib/ollama';llama=base/'llama-server'
        require(llama.is_file(),'CUDA_NATIVE_EXECUTABLE_MISSING')
        variants=[p for p in (base/'cuda_v12',base/'cuda_v13') if (p/'libggml-cuda.so').is_file()]
        require(variants,'CUDA_PINNED_BACKEND_MISSING')
        checks=[]
        for variant in variants:
            child=native_environment(install,variant,env)
            record=dict(variant=variant.name,effective_search_directories=child['LD_LIBRARY_PATH'].split(os.pathsep),
                backend=child['GGML_BACKEND_PATH'],status='FAILED')
            checks.append(record)
            try:
                # Commands taken from the pinned runtime source, never --model.
                r=diagnostics.subprocess('CUDA_NATIVE_'+variant.name,[str(binary),'gpu-discover','--lib-dir',str(base),'--lib-dir',str(variant)],env=child,timeout=30)
                devices=json.loads(r.stdout).get('devices') or [];record['devices']=devices
                require(any(d.get('library')=='CUDA' and d.get('total_memory',0)>0 for d in devices),'CUDA_NATIVE_NO_DEVICE')
                r=diagnostics.subprocess('CUDA_LLAMA_'+variant.name,[str(llama),'--list-devices','--offline','--verbose'],env=child,timeout=30)
                record['device_list']=safe_text(r.stdout+'\n'+r.stderr)
                require(re.search(r'(?m)^\s*CUDA\d+\s*:',record['device_list']) is not None,'CUDA_LLAMA_NO_DEVICE')
                record['status']='PASS'
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                record['error']=safe_text(type(exc).__name__+': '+str(exc))
        row['native_checks']=checks
        require(any(r['status']=='PASS' for r in checks),'CUDA_NATIVE_DISCOVERY_FAILED_AFTER_DRIVER_PASS')
        # This certifies visibility only. The existing post-load GPU placement
        # check remains mandatory and is the authority for actual model fit.
        row['scope']='DRIVER_AND_PINNED_NATIVE_VISIBILITY_ONLY_NOT_MODEL_FIT'
        return dict(driver=driver,native_checks=checks,scope=row['scope'])
