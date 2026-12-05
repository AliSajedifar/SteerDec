"""Lazy shared runtime; new planning/flow/R2 ledgers and closed read-only reopen."""
from pathlib import Path
from time import perf_counter
import zipfile
from .contract import *
from .model import ROOT,profile,accounting,NativeGate,PlannerClient
from .runner import plan_or_resume,expected_authorization
from . import handoff,downstream
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from experiments.focus_k.model import registered_profile,check_runtime,accounting_for,native_gate
from steerdec.study_progress import notify

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=decode(z.read('MANIFEST.json'));names=z.namelist();require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'PAIR_MEMBER_HASH:'+n)
        plan=decode(z.read('PLAN.json'));auth=decode(z.read('AUTHORIZATION.json'));meta=decode(z.read('bundle.json'));ready=decode(z.read('READINESS.json'));prepared=z.read('AcmeAir.prepared.json')
    validate_plan(plan);require(meta['default_enabled'] is True and meta['plan_identity']==identity(plan) and ready['status']=='PASS' and ready['profile']==profile().value,'ENABLED_QUALIFIED_PAIR')
    for n,h in meta['source_binding']['files'].items():require(sha((ROOT/n).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+n)
    return plan,auth,meta,prepared

class Resources:
    def __init__(self,prepare,local,output):self.prepare=prepare;self.local=Path(local);self.output=Path(output);self.client=None;self.acc=None;self.shutdown=None;self.capability=None
    def ensure(self,plan):
        check_runtime(plan['runtime_profile'])
        if self.client is not None:return
        tick=perf_counter();client,digest,self.shutdown=self.prepare();require(digest==registered_profile().digest,'PINNED_MODEL_DIGEST')
        runtime=plan['runtime_profile'];observed=decode((self.output/'runtime.json').read_bytes())
        require(observed['runtime_repair_binding']==runtime and observed['binary_sha256']==runtime['artifact_sha256'] and observed['downstream_transport_patch'] is True,'ACTUAL_RUNTIME_IDENTITY')
        require(sha(Path(observed['binary']).read_bytes())==runtime['artifact_sha256'],'ACTUAL_RUNTIME_BINARY')
        require(client.model==profile().model and client.settings.max_retries==0 and client.transport_timeout==900,'PINNED_PROVIDER')
        from steerdec.graph_reference_delivery import setup_accounting
        target=self.output/'tokenizer';target.mkdir(exist_ok=True);self.acc=setup_accounting(client,self.local,target);self.client=client
        exact(self.output/'SETUP_TIMING.json',raw(dict(seconds=perf_counter()-tick,scope='runtime/GPU/model empty readiness load and tokenizer metadata; no warmup proposal')))
    def planner(self,plan,output):
        self.plan=plan;self.ensure(plan);acc=accounting(self.acc.tokenizer);converter=ROOT/profile().value['native']['converter'];converter.chmod(0o755)
        return PlannerClient(self.client),acc,NativeGate(converter,self.acc.tokenizer)
    def r2(self,model,runtime,k,arm_root,observation_root):
        self.ensure(self.plan);check_runtime(runtime);require(k==6 and model.value['options']['seed']==2718 and model.value['options']['num_predict']==2048,'ORDINARY_R2_PROFILE')
        exact(Path(arm_root)/'runtime.json',(self.output/'runtime.json').read_bytes())
        _,reference=registered_profile().validate_assets(ROOT)
        acc=accounting_for(model,self.acc.tokenizer,reference,{c['request_file']:(ROOT/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
        converter=ROOT/model.value['native']['converter'];converter.chmod(0o755)
        if self.capability is None:self.capability=decode((ROOT/'native/SERVICE_COUNT_K6_CAPABILITY.json').read_bytes())
        gate=native_gate(model,converter,acc.tokenizer,Path(arm_root)/'native',focus_k=6,recorded=self.capability);self.capability=gate.qualify_memory()
        return self.client,acc,gate,lambda:None
    def close(self):
        try:
            if self.acc:self.acc.tokenizer.close()
        finally:
            if self.shutdown:self.shutdown()

def _point(name):pass

def hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None,register=None,dispatch=None):
    from .report import export
    plan,auth,meta,prepared=load_pair(input_path);root=Path(folder)/'bounded-revision-ledger'/plan['study_id'];root.mkdir(parents=True,exist_ok=True)
    Path(output).mkdir(parents=True,exist_ok=True)
    require(sha(prepared)==plan['prepared_sha256'],'BOUND_PREPARED_IDENTITY')
    exact(root/'BOUND_PREPARED.json',prepared)
    resources=resource_factory if resource_factory is not None else Resources(prepare,local_runtime,output);resources.plan=plan
    flowpath=root/'execution.jsonl'
    try:
        with writer_lock(flowpath):
            recovered,flow=read(flowpath) if flowpath.exists() else (None,None)
            claim=identity(dict(plan=identity(plan),source=meta['source_binding']['identity'],authorization=auth))
            if flow:require(flow['claim']==claim,'EXECUTION_BINDING')
            if flow and flow['closed']:
                require(not recovered['torn_tail'],'CLOSED_EXECUTION_TAIL');return export(plan,flow,root,output,input_path,progress=progress)
            with JournalWriter(flowpath,recovered=recovered) as writer:
                if flow is None:flow=dict(claim=claim,closed=False,planning=None,starts=None,registration_reserved=False,registry=None,r2_result=None)
                def save():writer.append('checkpoint',flow)
                save()
                if not flow['planning']:
                    state=plan_or_resume(plan,prepared,auth,root/'planning',output,resources=resources,source_identity=meta['source_binding']['identity'],progress=progress)
                    flow['planning']=put(root,state);save()
                planning=get(root,flow['planning']);require(planning['sealed'],'PLANNING_GLOBAL_SEAL')
                if planning['downstream_eligible']:
                    initializers={mode:get(root/'planning',pipe['initializer']) for mode,pipe in planning['pipelines'].items() if pipe['initializer']}
                    require(all(pipe['sealed'] for pipe in planning['pipelines'].values()),'ALL_BRANCHES_SEALED')
                    if not flow['starts']:
                        starts=handoff.initial_catalog(plan,decode(prepared),initializers);flow['starts']=put(root,starts);save()
                    if not flow['registry']:
                        if flow['registration_reserved']:flow['failure']='REGISTRATION_INTERRUPTED_NOT_REISSUED'
                        else:
                            flow['registration_reserved']=True;save();_point('after_registration_intent')
                            notify(progress,'registering',phase='R2 ARM REGISTRATION',task='All complete starts sealed; qualify S/P0 identities and exact control aliases')
                            tick=perf_counter()
                            try:
                                registry=(register or handoff.register)(plan,decode(prepared),initializers,sealed=True,starts=get(root,flow['starts']))
                                flow['registration_seconds']=perf_counter()-tick
                                flow['registry']=put(root,registry);save();_point('after_registration')
                            except Exception as exc:flow['registration_seconds']=perf_counter()-tick;flow['failure']='REGISTRATION_FAILED:'+type(exc).__name__+': '+str(exc);save()
                    if flow['registry'] and not flow['r2_result']:
                        registry=get(root,flow['registry']);notify(progress,'r2',phase='R2 ARMS',task='Ordinary R2, separate cold ledgers; budgets are ceilings')
                        result=(dispatch or downstream.execute)(registry,root/'r2-study',Path(output)/'r2',resources,progress)
                        flow['r2_result']=put(root,result);save()
                flow['closed']=True;save()
                notify(progress,'science_closed',phase='DIAGNOSTICS AND EXPORT',task='Preserved sealed initializer and last-confirmed R2 endpoints',science_closed=True)
            return export(plan,flow,root,output,input_path,progress=progress)
    finally:
        if hasattr(resources,'close'):resources.close()
