"""Planner-only entry point: seal four projects, diagnose, export, close."""
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
import zipfile,sys
from .contract import raw,decode,sha,identity,require
from .study import validate,expected_authorization
from .model import ROOT,profile,accounting,NativeGate,PlannerClient
from .runner import plan_or_resume
from . import handoff
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from experiments.initializer_repair.uf6 import runtime_profile,check_runtime,DATA
from steerdec.study_progress import notify

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=decode(z.read('MANIFEST.json'));names=z.namelist()
        require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            body=z.read(n);require(r==dict(bytes=len(body),sha256=sha(body)),'PAIR_MEMBER_HASH:'+n)
        study=decode(z.read('STUDY.json'));auth=decode(z.read('AUTHORIZATION.json'));meta=decode(z.read('bundle.json'));ready=decode(z.read('READINESS.json'))
        prepared={n:z.read('PROJECTS/'+n+'.prepared.json') for n in study['project_order']}
    validate(study);require(auth==expected_authorization(study),'PLANNER_ONLY_AUTHORIZATION')
    require(meta['default_enabled'] is True and meta['study_identity']==identity(study) and ready['status']=='PASS','ENABLED_QUALIFIED_PAIR')
    require(ready['profile']==profile().value and meta['runtime_binding']==runtime_profile(),'PINNED_QUALIFIED_PROFILE')
    require(bool(ready.get('qualified_files')),'QUALIFIED_SOURCE_HASHES_REQUIRED')
    for n,h in ready['qualified_files'].items():require(sha((ROOT/n).read_bytes())==h,'QUALIFIED_SOURCE_IDENTITY:'+n)
    for n,h in meta['source_binding']['files'].items():require(sha((ROOT/n).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+n)
    for n,m in list(sys.modules.items()):
        if n in ('steerdec','experiments') or n.startswith(('steerdec.','experiments.')):
            origin=getattr(m,'__file__',None)
            if origin:require(Path(origin).resolve().is_relative_to(ROOT.resolve()),'CURRENT_MODULE_ORIGIN:'+n)
    return study,auth,meta,prepared

class Resources:
    """Only planner resources exist; no optimizer adapter or registration API."""
    def __init__(self,prepare,local,output):self.prepare=prepare;self.local=Path(local);self.output=Path(output);self.client=None;self.acc=None;self.shutdown=None
    def ensure(self,plan):
        check_runtime(plan['runtime_profile'])
        if self.client is not None:return
        tick=perf_counter();client,digest,self.shutdown=self.prepare();require(digest==profile().value['model_digest'],'PINNED_MODEL_DIGEST')
        observed=decode((self.output/'runtime.json').read_bytes());runtime=plan['runtime_profile']
        require(observed['runtime_repair_binding']==runtime and observed['binary_sha256']==runtime['artifact_sha256'] and observed['downstream_transport_patch'] is True,'ACTUAL_RUNTIME_IDENTITY')
        require(sha(Path(observed['binary']).read_bytes())==runtime['artifact_sha256'],'ACTUAL_RUNTIME_BINARY')
        require(client.model==profile().model and client.settings.max_retries==0 and client.transport_timeout==900,'PINNED_PROVIDER')
        from steerdec.graph_reference_delivery import setup_accounting
        target=self.output/'tokenizer';target.mkdir(exist_ok=True);self.acc=setup_accounting(client,self.local,target);self.client=client
        exact(self.output/'SETUP_TIMING.json',raw(dict(seconds=perf_counter()-tick,scope='runtime/model readiness and tokenizer metadata; no proposal warmup')))
    def planner(self,plan,output):
        self.ensure(plan);acc=accounting(self.acc.tokenizer);converter=ROOT/profile().value['native']['converter'];converter.chmod(0o755)
        return PlannerClient(self.client),acc,NativeGate(converter,self.acc.tokenizer)
    def close(self):
        try:
            if self.acc:self.acc.tokenizer.close()
        finally:
            if self.shutdown:self.shutdown()

def _point(name):pass

def hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None):
    from steerdec import transport_phase
    # Only the existing runtime installation lookup is selected. No UF6 scope or
    # optimizer generation/runner hook is activated by this planner-only entry.
    with patch.object(transport_phase,'DATA',DATA):
        return _hosted_run(input_path,folder,output,prepare=prepare,local_runtime=local_runtime,progress=progress,resource_factory=resource_factory)

def _hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None):
    from .report import assess_initializers
    from experiments.indexed_deliberative_v4.export import export
    study,auth,meta,prepared=load_pair(input_path)
    root=Path(folder)/'indexed-deliberative-v4-ledger'/study['study_id'];root.mkdir(parents=True,exist_ok=True);Path(output).mkdir(parents=True,exist_ok=True)
    for n,p in study['projects'].items():
        require(sha(prepared[n])==p['prepared_sha256'],'BOUND_PREPARED_IDENTITY:'+n);exact(root/'bound-inputs'/(n+'.json'),prepared[n])
    resources=resource_factory if resource_factory is not None else Resources(prepare,local_runtime,output);flowpath=root/'execution.jsonl'
    try:
        with writer_lock(flowpath):
            recovered,flow=read(flowpath) if flowpath.exists() else (None,None)
            claim=identity(dict(study=identity(study),source=meta['source_binding']['identity'],authorization=auth))
            if flow:require(flow['claim']==claim,'EXECUTION_BINDING')
            if flow and flow['closed']:
                require(not recovered['torn_tail'],'CLOSED_EXECUTION_TAIL');return export(study,flow,root,output,input_path,progress=progress)
            with JournalWriter(flowpath,recovered=recovered) as writer:
                if flow is None:flow=dict(claim=claim,closed=False,planning=None,starts=None,initial_report=None,handoff=None,optimizer_authorized=False)
                def save():writer.append('checkpoint',flow)
                save()
                if not flow['planning']:
                    state=plan_or_resume(study,prepared,auth,root/'planning',output,resources=resources,source_identity=meta['source_binding']['identity'],progress=progress)
                    flow['planning']=put(root,state);save()
                planning=get(root,flow['planning']);require(planning['sealed'] and all(p['sealed'] for p in planning['projects'].values()),'ALL_PROJECTS_GLOBAL_SEAL')
                initializers={n:get(root/'planning',p['initializer']) if p['initializer'] else None for n,p in planning['projects'].items()}
                catalogs={n:get(root/'planning',p['catalog']) if p['catalog'] else None for n,p in planning['projects'].items()};documents={n:decode(body) for n,body in prepared.items()}
                if not flow['starts']:
                    tick=perf_counter();flow['starts']=put(root,handoff.initial_catalog(study,documents,initializers,catalogs));flow['start_construction_seconds']=perf_counter()-tick;save();_point('after_starts_sealed')
                if not flow['initial_report']:
                    flow['initial_report']=put(root,assess_initializers(study,documents,planning,initializers,catalogs,get(root,flow['starts']),root,progress));save();_point('after_initial_metrics')
                if not flow['handoff']:
                    flow['handoff']=put(root,handoff.export_p0(study,documents,initializers,meta['source_binding']['identity'],root));save();_point('after_handoff')
                flow['closed']=True;save();notify(progress,'science_closed',phase='EXPORT',task='Four planner attempts closed; zero optimizer authority',science_closed=True)
            return export(study,flow,root,output,input_path,progress=progress)
    finally:resources.close()
