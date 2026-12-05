"""Fresh-root runtime setup, four-project seal, diagnostics, and conditional R2."""
from pathlib import Path
from time import perf_counter
import zipfile,sys
from .contract import raw,decode,sha,identity,require
from .study import validate,expected_authorization
from .model import ROOT,profile,accounting,NativeGate,PlannerClient
from .runner import plan_or_resume
from . import handoff,downstream
from experiments.bounded_revision.host import Resources as ExistingResources
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from experiments.focus_k.model import registered_profile,check_runtime,accounting_for
from steerdec.study_progress import notify

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=decode(z.read('MANIFEST.json'));names=z.namelist()
        require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            body=z.read(n);require(r==dict(bytes=len(body),sha256=sha(body)),'PAIR_MEMBER_HASH:'+n)
        study=decode(z.read('STUDY.json'));auth=decode(z.read('AUTHORIZATION.json'));meta=decode(z.read('bundle.json'));ready=decode(z.read('READINESS.json'))
        prepared={n:z.read('PROJECTS/'+n+'.prepared.json') for n in study['project_order']}
    validate(study)
    require(meta['default_enabled'] is True and meta['study_identity']==identity(study) and ready['status']=='PASS','ENABLED_QUALIFIED_PAIR')
    require(ready['profile']==profile().value and ready['focus_wire_profile']=='R2-UF6','PINNED_QUALIFIED_GENERATION')
    require(bool(ready.get('qualified_files')),'QUALIFIED_SOURCE_HASHES_REQUIRED')
    for n,h in ready['qualified_files'].items():require(sha((ROOT/n).read_bytes())==h,'QUALIFIED_SOURCE_IDENTITY:'+n)
    for n,h in meta['source_binding']['files'].items():require(sha((ROOT/n).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+n)
    for n,m in list(sys.modules.items()):
        if n in ('steerdec','experiments') or n.startswith(('steerdec.','experiments.')):
            origin=getattr(m,'__file__',None)
            if origin:require(Path(origin).resolve().is_relative_to(ROOT.resolve()),'CURRENT_MODULE_ORIGIN:'+n)
    return study,auth,meta,prepared

class Resources(ExistingResources):
    def planner(self,plan,output):
        self.plan=plan;self.ensure(plan);acc=accounting(self.acc.tokenizer)
        converter=ROOT/profile().value['native']['converter'];converter.chmod(0o755)
        return PlannerClient(self.client),acc,NativeGate(converter,self.acc.tokenizer)
    def r2(self,model,runtime,k,arm_root,observation_root):
        from .uf6 import check_runtime
        self.ensure(self.plan);check_runtime(runtime)
        require(k==6 and model.value['options']['seed']==2718 and model.value['options']['num_predict']==2048,'ORDINARY_R2_PROFILE')
        exact(Path(arm_root)/'runtime.json',(self.output/'runtime.json').read_bytes())
        _,reference=registered_profile().validate_assets(ROOT)
        acc=accounting_for(model,self.acc.tokenizer,reference,{c['request_file']:(ROOT/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
        from .uf6 import native_gate
        converter=ROOT/model.value['native']['converter'];converter.chmod(0o755)
        gate=native_gate(model,converter,self.acc.tokenizer,Path(arm_root)/'native',focus_k=6)
        return self.client,acc,gate,lambda:None

def _point(name):pass

def hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None):
    from .uf6 import scope
    from .presentation import activate
    activate()
    with scope():
        return _hosted_run(input_path,folder,output,prepare=prepare,local_runtime=local_runtime,progress=progress,resource_factory=resource_factory)

def _hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None):
    from .report import export,assess_initializers
    study,auth,meta,prepared=load_pair(input_path)
    root=Path(folder)/'initializer-repair-ledger'/study['study_id'];root.mkdir(parents=True,exist_ok=True)
    Path(output).mkdir(parents=True,exist_ok=True)
    for n,p in study['projects'].items():
        require(sha(prepared[n])==p['prepared_sha256'],'BOUND_PREPARED_IDENTITY:'+n)
        exact(root/'bound-inputs'/(n+'.json'),prepared[n])
    resources=resource_factory if resource_factory is not None else Resources(prepare,local_runtime,output)
    resources.plan=study['projects'][study['downstream_project']];flowpath=root/'execution.jsonl'
    try:
        with writer_lock(flowpath):
            recovered,flow=read(flowpath) if flowpath.exists() else (None,None)
            claim=identity(dict(study=identity(study),source=meta['source_binding']['identity'],authorization=auth))
            if flow:require(flow['claim']==claim,'EXECUTION_BINDING')
            if flow and flow['closed']:
                require(not recovered['torn_tail'],'CLOSED_EXECUTION_TAIL')
                return export(study,flow,root,output,input_path,progress=progress)
            with JournalWriter(flowpath,recovered=recovered) as writer:
                if flow is None:flow=dict(claim=claim,closed=False,planning=None,starts=None,initial_report=None,registration_reserved=False,registry=None,r2_result=None)
                def save():writer.append('checkpoint',flow)
                save()
                if not flow['planning']:
                    state=plan_or_resume(study,prepared,auth,root/'planning',output,resources=resources,source_identity=meta['source_binding']['identity'],progress=progress)
                    flow['planning']=put(root,state);save()
                planning=get(root,flow['planning'])
                require(planning['sealed'] and all(p['sealed'] and all(b['sealed'] for b in p['pipelines'].values()) for p in planning['projects'].values()),'ALL_PROJECTS_GLOBAL_SEAL')
                initializers={n:{m:get(root/'planning',p['initializer']) for m,p in project['pipelines'].items() if p['initializer']} for n,project in planning['projects'].items()}
                documents={n:decode(body) for n,body in prepared.items()}
                if not flow['starts']:
                    tick=perf_counter();starts=handoff.initial_catalog(study,documents,initializers)
                    flow['starts']=put(root,starts);flow['start_construction_seconds']=perf_counter()-tick;save();_point('after_starts_sealed')
                if not flow['initial_report']:
                    notify(progress,'reporting',phase='INITIALIZER DIAGNOSTICS',task='All attempts sealed; detached P0 observations and FQN references')
                    report=assess_initializers(study,documents,planning,initializers,get(root,flow['starts']),root,progress)
                    flow['initial_report']=put(root,report);save();_point('after_initial_metrics')
                if planning['downstream_eligible']:
                    if not flow['registry']:
                        if flow['registration_reserved']:flow['failure']='REGISTRATION_INTERRUPTED_NOT_REISSUED'
                        else:
                            flow['registration_reserved']=True;save();_point('after_registration_intent')
                            notify(progress,'registering',phase='ACMEAIR R2-UF6 REGISTRATION',task='Fresh FQN S6 and each independently valid model start')
                            tick=perf_counter()
                            try:
                                registry=handoff.register(study,documents,initializers,sealed=True,starts=get(root,flow['starts']))
                                flow['registration_seconds']=perf_counter()-tick;flow['registry']=put(root,registry);save();_point('after_registration')
                            except Exception as exc:flow['registration_seconds']=perf_counter()-tick;flow['failure']='REGISTRATION_FAILED:'+type(exc).__name__+': '+str(exc);save()
                    if flow['registry'] and not flow['r2_result']:
                        registry=get(root,flow['registry']);resources.plan=study['projects'][study['downstream_project']]
                        notify(progress,'r2',phase='ACMEAIR R2-UF6',task='Up to four independent cold roles; 15 rounds and 45 starts/scans each')
                        result=downstream.execute(registry,root/'r2-study',Path(output)/'r2',resources,progress)
                        flow['r2_result']=put(root,result);save()
                flow['closed']=True;save()
                notify(progress,'science_closed',phase='EXPORT',task='Initial attempts and last confirmed downstream endpoints preserved',science_closed=True)
            return export(study,flow,root,output,input_path,progress=progress)
    finally:
        if hasattr(resources,'close'):resources.close()
