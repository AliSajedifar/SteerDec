"""Owner entry: bound pair, two-call preflight, global seal, detached diagnostics."""
from pathlib import Path
import zipfile,sys
from .contract import raw,decode,sha,identity,require
from .study import validate,expected_authorization
from .profile import PROFILE,ROOT
from .runtime import Resources
from .runner import plan_or_resume
from . import handoff
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=decode(z.read('MANIFEST.json'));names=z.namelist()
        require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'PAIR_MEMBER_HASH:'+n)
        study=decode(z.read('STUDY.json'));auth=decode(z.read('AUTHORIZATION.json'));meta=decode(z.read('bundle.json'));ready=decode(z.read('READINESS.json'))
        prepared={n:z.read('PROJECTS/'+n+'.prepared.json') for n in study['project_order']}
    validate(study);require(auth==expected_authorization(study),'V5_OWNER_AUTHORIZATION')
    require(meta['default_enabled'] is True and meta['study_identity']==identity(study) and ready['status']=='PASS','ENABLED_MATCHED_PAIR')
    require(ready['profile']==PROFILE,'QUALIFIED_PROFILE')
    binding=meta['source_binding'];require(binding['identity']==identity(binding['files']),'SOURCE_BINDING_IDENTITY')
    for n,h in binding['files'].items():require(sha((ROOT/n).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+n)
    for n,m in list(sys.modules.items()):
        if n in ('steerdec','experiments') or n.startswith(('steerdec.','experiments.')):
            origin=getattr(m,'__file__',None)
            if origin:require(Path(origin).resolve().is_relative_to(ROOT.resolve()),'CURRENT_MODULE_ORIGIN:'+n)
    return study,auth,meta,prepared

def _point(name):pass

def hosted_run(input_path,folder,output,*,local_runtime,resource_factory=None,resume=False,diagnostics=None):
    from .report import assess_initializers
    from .export import export
    study,auth,meta,prepared=load_pair(input_path)
    from .roots import open_root
    from .admission import admit_gpu
    from .diagnostics import Diagnostics,environment_failure
    require(Path(folder).name=='V5-l4-executable-repair-2718','SEED_ROOT_NAME')
    require(not Path(output).resolve().is_relative_to(Path(folder).resolve()),'DIAGNOSTICS_OUTSIDE_SCIENTIFIC_ROOT')
    if Path(folder).exists() and not resume:raise FileExistsError('SCIENTIFIC_ROOT_ALREADY_EXISTS')
    diagnostics=diagnostics or Diagnostics(output)
    resources=resource_factory or Resources(local_runtime,output,diagnostics=diagnostics)
    try:
        admission=admit_gpu(diagnostics)
        resources.prepare_cuda(admission)
    except (Exception,KeyboardInterrupt) as exc:
        resources.close()
        return environment_failure(output,folder,exc)
    root=open_root(folder,study,meta['source_binding']['identity'],sha(Path(input_path).read_bytes()),resume=resume)
    diagnostics.root_claimed=True
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    for n,p in study['projects'].items():
        require(sha(prepared[n])==p['prepared_sha256'],'BOUND_PREPARED_IDENTITY');exact(root/'bound-inputs'/(n+'.json'),prepared[n])
    flowpath=root/'execution.jsonl'
    try:
        with writer_lock(flowpath):
            recovered,flow=read(flowpath) if flowpath.exists() else (None,None)
            claim=identity(dict(study=identity(study),source=meta['source_binding']['identity'],authorization=auth))
            if flow:require(flow['claim']==claim,'EXECUTION_BINDING')
            if flow and flow['closed']:
                require(not recovered['torn_tail'],'CLOSED_EXECUTION_TAIL');return export(study,flow,root,output,input_path)
            with JournalWriter(flowpath,recovered=recovered) as writer:
                if flow is None:flow=dict(claim=claim,closed=False,planning=None,starts=None,initial_report=None,handoff=None,optimizer_authorized=False)
                def save():writer.append('checkpoint',flow)
                save()
                if not flow['planning']:
                    state=plan_or_resume(study,prepared,auth,root/'planning',output,resources=resources,source_identity=meta['source_binding']['identity'])
                    flow['planning']=put(root,state);save()
                planning=get(root,flow['planning']);require(planning['sealed'] and all(p['sealed'] for p in planning['projects'].values()),'GLOBAL_SEAL_REQUIRED')
                initializers={n:get(root/'planning',p['initializer']) if p['initializer'] else None for n,p in planning['projects'].items()}
                catalogs={n:get(root/'planning',p['catalog']) if p['catalog'] else None for n,p in planning['projects'].items()}
                documents={n:decode(b) for n,b in prepared.items()}
                if not flow['starts']:flow['starts']=put(root,handoff.initial_catalog(study,documents,initializers,catalogs));save();_point('after_starts_sealed')
                if not flow['initial_report']:
                    flow['initial_report']=put(root,assess_initializers(study,documents,planning,initializers,catalogs,get(root,flow['starts']),root,None));save();_point('after_initial_metrics')
                if not flow['handoff']:flow['handoff']=put(root,handoff.export_p0(study,documents,initializers,meta['source_binding']['identity'],root));save()
                flow['closed']=True;save()
            return export(study,flow,root,output,input_path)
    except Exception as exc:
        from .failure import export_failure
        return export_failure(study,root,output,exc)
    finally:resources.close()
