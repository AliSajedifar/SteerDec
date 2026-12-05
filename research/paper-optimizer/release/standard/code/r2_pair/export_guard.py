"""Export-only accidental misuse guard; no recovery is run by this module."""
import sys,os,types,hashlib
from pathlib import Path
def digest(body):return hashlib.sha256(body).hexdigest()

def install_export_guard(read_root,source,provenance):
    """Persistently deny execution entries; preserve allowed reader/scientific functions."""
    roots=[Path(read_root).resolve(),Path(source).resolve()]
    forbidden={('r2_pair.cli','main'),('r2_pair.cli','provider'),('r2_pair.runner','run_pair'),
      ('steerdec.verifier_refinement','run'),('steerdec.weighted_pilot','run_project'),
      ('steerdec.weighted_pilot','scan_focus'),('steerdec.weighted_assessment_p1','scan_focus'),('steerdec.weighted_episode_protocol','evaluate'),
      ('steerdec.v3_engine','run'),('steerdec.v3_engine','evaluate_candidates'),
      ('steerdec.v3_focus','focused_operations')}
    # Persistent entry trampolines update the function object itself, so aliases
    # imported before installation are covered too. No profiler that Python can
    # silently remove after a raised callback. Dedicated export process only:
    # no restore/unlock API, no hostile-code containment claim.
    import importlib
    targets=[]
    for module,name in sorted(forbidden):
        targets.append((module+'.'+name,getattr(importlib.import_module(module),name)))
    admission=importlib.import_module('r2_pair.runtime_support.admission')
    runtime=importlib.import_module('r2_pair.runtime_support.runtime')
    targets.append(('r2_pair.runtime_support.admission.admit_gpu',admission.admit_gpu))
    targets.extend(('r2_pair.runtime_support.runtime.Resources.'+name,getattr(runtime.Resources,name))
                   for name in ('prepare_cuda','load_and_verify'))
    def deny(label):
        provenance['forbidden_entries'].append(label)
        raise RuntimeError('EXPORT_ONLY_FORBIDDEN_ENTRY:'+label)
    guarded=set()
    for label,function in targets:
        if id(function) in guarded:continue
        if not isinstance(function,types.FunctionType):raise TypeError('Unsupported export guard entry:'+label)
        key='__b6_export_only_deny_'+digest(label.encode())[:16]
        function.__globals__[key]=deny
        # Match existing closure arity without reading or changing closure cells.
        freevars=function.__code__.co_freevars
        definitions=''.join('    '+name+'=None\n' for name in freevars)
        references='        '+repr(None)+'\n' if not freevars else '        ('+','.join(freevars)+',)\n'
        code='def factory():\n'+definitions+'    def blocked(*args,**kwargs):\n'+references+'        '+key+'('+repr(label)+')\n    return blocked\n'
        namespace={};exec(compile(code,'<B6 export-only entry>','exec'),namespace)
        function.__code__=namespace['factory']().__code__
        guarded.add(id(function))
    provenance['entry_guard']=dict(revision='B6-DELIVERY-MAINT-2',mode='persistent_same_function_object',
        targets=[name for name,_ in targets],scope='Named campaign/provider/scan/GPU entries and their imported aliases; accidental misuse protection, not a security sandbox. Lower-level solver APIs are not separately sandboxed; recovery has no direct solver call.')
    def audit(event,args):
        if event in ('subprocess.Popen','os.system','socket.connect','socket.getaddrinfo'):
            raise RuntimeError('EXPORT_ONLY_EXTERNAL_EXECUTION:'+event)
        paths=[]
        if event=='open':
            path,mode,flags=args
            if isinstance(path,(str,bytes,os.PathLike)) and ((isinstance(mode,str) and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)):paths=[path]
        elif event in ('os.remove','os.rmdir','os.mkdir','os.chmod','os.truncate','os.utime'):paths=[args[0]]
        elif event in ('os.rename','os.link','os.symlink'):paths=list(args[:2])
        for path in paths:
            if isinstance(path,(str,bytes,os.PathLike)) and any(Path(os.fsdecode(path)).resolve().is_relative_to(r) for r in roots):
                raise RuntimeError('EXPORT_READ_ROOT_IMMUTABLE:'+str(path))
    sys.addaudithook(audit)

