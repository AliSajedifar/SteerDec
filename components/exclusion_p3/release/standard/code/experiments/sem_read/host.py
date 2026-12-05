"""SEM entry over unchanged bootstrap, native resources and durable primitives."""
from pathlib import Path
import sys,zipfile
from experiments.semantic_feasible_hybrid.contract import raw,decode,sha,identity,require
from experiments.semantic_feasible_hybrid.profile import ROOT
from experiments.boundary_planner.ledger import exact,read
from . import requests,driver
from .export import export

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=decode(z.read('MANIFEST.json'));names=z.namelist()
        require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'PAIR_MEMBER_HASH:'+n)
        meta=decode(z.read('bundle.json'));cap=decode(z.read('CAPACITY.json'))
        require(meta['experiment']=='sem-read-2718' and meta['default_enabled'] is True,'SEM_IDENTITY')
        binding=meta['source_binding'];require(binding['identity']==identity(binding['files']),'SOURCE_BINDING')
        require(cap['source_identity']==binding['identity'] and cap['status']=='PASS','OFFLINE_CAPACITY_BINDING')
        for n,h in binding['files'].items():require(sha((ROOT/n).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+n)
        for n,m in list(sys.modules.items()):
            if n in ('steerdec','experiments') or n.startswith(('steerdec.','experiments.')):
                origin=getattr(m,'__file__',None)
                if origin:require(Path(origin).resolve().is_relative_to(ROOT.resolve()),'CURRENT_MODULE_ORIGIN:'+n)
        rows=requests.inputs()
        require(set(rows)==set(requests.ORDER),'EXACT_PROJECTS')
        for r in rows.values():require(sha(z.read('ORIGINALS/'+r['project']+'.prepared.json'))==r['prepared_sha256'],'ORIGINAL_PREPARED')
        require([identity(s['request']) for s in requests.schedule(rows)]==cap['payload_identities'],'PROSPECTIVE_PAYLOAD_BINDING')
    return rows,meta

def execute(rows,root,output,resources,bindings,*,scripted=False,slots=None):
    state=None;failure=None
    try:state=driver.run(rows,root,resources,bindings['source_identity'],slots=slots,scripted=scripted)
    except (Exception,KeyboardInterrupt) as exc:
        failure=type(exc).__name__+': '+str(exc)
        if (Path(root)/'reading.jsonl').exists():state=read(Path(root)/'reading.jsonl')[1]
    bindings.update(runtime=resources.runtime)
    return export(rows,state,root,output,bindings=bindings,failure=failure)

def hosted_run(input_path,folder,output,*,local_runtime,resume=False):
    from experiments.semantic_feasible_hybrid.runtime import Resources
    from experiments.catalog_bound_keyed_v5.admission import admit_gpu
    from experiments.catalog_bound_keyed_v5.diagnostics import Diagnostics
    rows,meta=load_pair(input_path);root=Path(folder)
    require(root.name=='sem-read-2718','SEM_FRESH_ROOT')
    require(not Path(output).resolve().is_relative_to(root.resolve()),'OUTPUT_OUTSIDE_ROOT')
    claim=dict(source_identity=meta['source_binding']['identity'],input_sha256=sha(Path(input_path).read_bytes()),experiment='SEM-READ')
    if not resume:root.mkdir(parents=True,exist_ok=False);exact(root/'ROOT_CLAIM.json',raw(claim))
    else:require(decode((root/'ROOT_CLAIM.json').read_bytes())==claim,'SAME_PAIR_RESUME_ONLY')
    diagnostics=Diagnostics(output);resources=Resources(local_runtime,output,diagnostics=diagnostics)
    bindings=dict(claim,provisioning_diagnostics=diagnostics.records)
    try:
        for r in rows.values():exact(root/'frozen-inputs'/(r['project']+'.json'),raw(r))
        with zipfile.ZipFile(input_path) as z:
            for n in z.namelist():
                if n.startswith('ORIGINALS/'):exact(root/n,z.read(n))
        admission=admit_gpu(diagnostics);resources.prepare_cuda(admission)
        diagnostics.root_claimed=True
        result=execute(rows,root,output,resources,bindings)
        return result
    except (Exception,KeyboardInterrupt) as exc:
        state=read(root/'reading.jsonl')[1] if (root/'reading.jsonl').exists() else None
        bindings.update(runtime=resources.runtime)
        return export(rows,state,root,output,bindings=bindings,failure=type(exc).__name__+': '+str(exc))
    finally:resources.close()
