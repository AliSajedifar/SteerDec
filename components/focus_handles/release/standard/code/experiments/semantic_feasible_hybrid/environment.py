"""Pre-root dependency/import verification only. Never invokes scientific main."""
import hashlib,importlib,importlib.machinery,importlib.metadata as metadata,json,platform,site,sys,sysconfig
from pathlib import Path

PINS={'ortools':'9.14.6206','javalang':'0.13.0','zstandard':'0.23.0','protobuf':'6.31.1'}
DEPENDENCY_FAMILIES=('google.protobuf','google._upb','ortools','javalang','zstandard',
                     'numpy','pandas','absl','immutabledict','typing_extensions','six','dateutil')

def verify(expected):
    expected=Path(expected).resolve();source=Path(__file__).resolve().parents[2]
    receipt=dict(probe='hyb-private-imports',status='CHECKING',phase='PREFIX_AND_PATHS',
        python=sys.version,executable=sys.executable,platform=platform.platform(),prefix=sys.prefix,base_prefix=sys.base_prefix,
        isolated=sys.flags.isolated,user_site=site.ENABLE_USER_SITE,system_site_packages=False,
        sys_path=[str(p)[:2048] for p in sys.path[:32]],source=str(source),packages={},modules={},real_project_solves=0)
    def emit():print(json.dumps(receipt,separators=(',',':')),flush=True)
    def require(ok,message):
        if not ok:raise ValueError(message)
    def private(path):return Path(path).resolve().is_relative_to(expected)
    def family(name,roots):return any(name==root or name.startswith(root+'.') for root in roots)
    def runtime_origins():
        # Provenance only: neither a name nor a location certifies a hook's code.
        stdlib=Path(sysconfig.get_path('stdlib')).resolve();rows=[];count=0;used=0
        hooks=('sitecustomize','usercustomize','site')
        for name,mod in sorted(tuple(sys.modules.items()),key=lambda item:(item[0] not in hooks,item[0])):
            if family(name,DEPENDENCY_FAMILIES+('experiments','steerdec')) or name=='google':continue
            origin=getattr(mod,'__file__',None)
            if not origin or str(origin).startswith('<'):continue
            try:path=Path(origin).resolve();resolve_error=None
            except (OSError,RuntimeError) as exc:path=None;resolve_error=type(exc).__name__
            if path is not None and name not in hooks and (private(path) or path.is_relative_to(source) or path.is_relative_to(stdlib)):continue
            count+=1
            if len(rows)>=32:continue
            row=dict(module=name[:128],reported_origin=str(origin)[:1024],resolved_origin=str(path)[:1024] if path is not None else None)
            if resolve_error:row['resolve_error']=resolve_error
            if name in ('sitecustomize','usercustomize'):
                try:
                    if path is None or not path.is_file():raise OSError('Not a readable regular hook file')
                    with path.open('rb') as stream:body=stream.read(65537)
                    row['sha256']=hashlib.sha256(body).hexdigest() if len(body)<=65536 else None
                    row['content_status']='HASHED' if len(body)<=65536 else 'NOT_HASHED_SIZE_LIMIT'
                except OSError as exc:row.update(sha256=None,content_status='UNAVAILABLE',read_error=type(exc).__name__)
            size=len(json.dumps(row).encode())
            if used+size<=8192:rows.append(row);used+=size
        receipt['runtime_origins']=dict(scope='DIAGNOSTIC_ONLY_NOT_A_TRUST_OR_HERMETICITY_CLAIM',
            entries=rows,total=count,truncated=count>len(rows),entries_byte_limit=8192)
    def paths_and_distributions():
        receipt['sys_path']=[str(p)[:2048] for p in sys.path[:32]]
        require(len(sys.path)<=32 and all(len(str(p))<=2048 for p in sys.path),'BOUNDED_IMPORT_PATH_REQUIRED')
        for p in sys.path:
            require(not ({'site-packages','dist-packages'} & set(Path(p).parts)) or private(p),'FOREIGN_SITE_PATH:'+p)
        receipt['packages']={}
        for dist in metadata.distributions():
            name=dist.metadata['Name'];path=str(Path(dist.locate_file('')).resolve())
            receipt['packages'][name]=dict(version=dist.version,path=path)
            require(private(path),'FOREIGN_DISTRIBUTION:'+name)
        require(len(receipt['packages'])<=64,'BOUNDED_DEPENDENCY_SET_REQUIRED')
        for name,pin in PINS.items():require(metadata.version(name)==pin,'EXACT_PIN_REQUIRED:'+name)
    def module(name):
        mod=importlib.import_module(name);path=str(Path(mod.__file__).resolve())
        receipt['modules'][name]=dict(path=path,version=getattr(mod,'__version__',None))
        require(private(path),'EXTERNAL_MODULE_OUTSIDE_PRIVATE_ENV:'+name+':'+path)
        return mod
    try:
        runtime_origins()
        emit()
        require(Path(sys.prefix).resolve()==expected and sys.prefix!=sys.base_prefix,'TARGET_PRIVATE_VENV_PREFIX_REQUIRED')
        require(sys.flags.isolated==1 and site.ENABLE_USER_SITE is False,'ISOLATED_NO_USER_SITE_REQUIRED')
        require('include-system-site-packages = false' in (expected/'pyvenv.cfg').read_text().lower(),'NO_SYSTEM_SITE_INHERITANCE_REQUIRED')
        paths_and_distributions()
        receipt['phase']='PROTOBUF_RUNTIME';emit()
        protobuf=module('google.protobuf');runtime=module('google.protobuf.runtime_version')
        receipt['protobuf_runtime_version']='.'.join(str(getattr(runtime,n)) for n in ('MAJOR','MINOR','PATCH'))
        google=importlib.import_module('google');receipt['google_path']=[str(p) for p in google.__path__]
        require(len(receipt['google_path'])<=16 and all(len(p)<=2048 and private(p) for p in receipt['google_path']),'PRIVATE_GOOGLE_NAMESPACE_REQUIRED')
        require(protobuf.__version__==metadata.version('protobuf')==receipt['protobuf_runtime_version']=='6.31.1','PROTOBUF_MODULE_METADATA_MISMATCH')
        for name in ('ortools','javalang','zstandard'):
            require(module(name).__version__==metadata.version(name),'MODULE_METADATA_VERSION_MISMATCH:'+name)
        # Record origins before importing generated OR-Tools protobuf code.
        receipt['phase']='ORTOOLS_COMPILED_IMPORT';emit()
        cp=module('ortools.sat.python.cp_model')
        extensions={}
        for value in vars(cp).values():
            path=getattr(value,'__file__',None)
            if path and any(str(path).endswith(s) for s in importlib.machinery.EXTENSION_SUFFIXES):
                extensions[value.__name__]=str(Path(path).resolve())
        receipt['cp_model_extensions']=extensions
        require(bool(extensions) and all(private(p) for p in extensions.values()),'PRIVATE_CP_MODEL_EXTENSION_REQUIRED')
        api=module('google.protobuf.internal.api_implementation')
        receipt['protobuf_implementation']=api.Type()
        native=getattr(api,'_c_module',None)
        if native is not None:module(native.__name__)
        for name,dist in (('numpy','numpy'),('pandas','pandas'),('absl','absl-py'),('immutabledict','immutabledict'),
                          ('typing_extensions','typing-extensions'),('six','six'),('dateutil','python-dateutil')):
            mod=module(name);version=getattr(mod,'__version__',None)
            require(version is None or version==metadata.version(dist),'MODULE_METADATA_VERSION_MISMATCH:'+name)
        receipt['phase']='PACKAGED_ENTRY_IMPORTS';emit()
        entries=['experiments.semantic_feasible_hybrid.cli','experiments.semantic_feasible_hybrid.solver',
                 'experiments.semantic_feasible_hybrid.reviewed','experiments.single_map_patch.contract']
        receipt['entry_imports']={}
        for name in entries:
            mod=importlib.import_module(name);path=str(Path(mod.__file__).resolve())
            receipt['entry_imports'][name]=path
            require(Path(path).is_relative_to(source),'AUTHENTICATED_ENTRY_ORIGIN_REQUIRED:'+name)
        receipt['phase']='FINAL_IMPORT_ORIGINS'
        runtime_origins();paths_and_distributions()
        # Check every loaded child/namespace in the required families, including
        # anything preloaded by startup hooks. Unrelated startup code is recorded,
        # not accepted or rejected as an application dependency by its location.
        checked={}
        for name,mod in sorted(tuple(sys.modules.items())):
            project=family(name,('experiments','steerdec'))
            if not (project or name=='google' or family(name,DEPENDENCY_FAMILIES)):continue
            origin=getattr(mod,'__file__',None)
            locations=[] if not origin or str(origin).startswith('<') else [('file',str(origin))]
            locations.extend(('namespace',str(p)) for p in getattr(mod,'__path__',()))
            checked[name]=[]
            for kind,origin in locations:
                path=Path(origin).resolve();checked[name].append([kind,str(path)])
                if not (path.is_relative_to(source) if project else private(path)):
                    receipt['origin_violation']=dict(module=name,kind=kind,origin=str(path),required_root=str(source if project else expected))
                    require(False,'PROTECTED_IMPORT_ORIGIN:'+name+':'+kind+':'+str(path))
        receipt['google_path']=[str(p) for p in sys.modules['google'].__path__]
        receipt['protected_origin_check']=dict(status='PASS',modules=len(checked),
            locations=sum(map(len,checked.values())),origins_sha256=hashlib.sha256(json.dumps(checked,sort_keys=True).encode()).hexdigest())
        receipt['phase']='TINY_CPU_BOOLEAN_SOLVE';emit()
        solver=cp.CpSolver();model=cp.CpModel();x=model.new_bool_var('x');model.add(x==1)
        require(solver.solve(model)==cp.OPTIMAL and solver.value(x)==1,'TINY_CPU_INSTALLATION_SOLVE_FAILED')
        receipt.update(status='PASS',smoke='PASS_TINY_CPU_BOOLEAN_INSTALLATION_ONLY');emit()
        return receipt
    except (Exception,KeyboardInterrupt) as exc:
        receipt.update(status='FAILED',error_type=type(exc).__name__,error=str(exc)[:2048]);emit();raise

if __name__=='__main__':verify(sys.argv[1])
