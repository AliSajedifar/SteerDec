"""Self-contained owner entry, lazy pinned setup and resource-free closed reopen."""
from pathlib import Path
import zipfile,time
from .contract import decode,raw,sha,identity,require,structural_plan
from .ledger import exact
from .model import ROOT,registered_profile,check_runtime,accounting,NativeGate,PlannerClient
from .runner import run
from .report import export

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        names=z.namelist();mf=decode(z.read('MANIFEST.json'))
        require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'INPUT_ROSTER')
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'INPUT_HASH:'+n)
        plan=decode(z.read('PLAN.json'));authorization=decode(z.read('AUTHORIZATION.json'));meta=decode(z.read('bundle.json'))
        readiness=decode(z.read('READINESS.json'));prepared=z.read('AcmeAir.prepared.json');history=decode(z.read('SAVED_P0.json'))
    structural_plan(plan)
    require(meta['default_enabled'] is True and meta['plan_sha256']==identity(plan) and readiness['status']=='PASS','ENABLED_QUALIFIED_PAIR')
    # Imported source must still equal the manifest, not merely the archive bytes.
    for n,digest in meta['source_binding']['files'].items():require(sha((ROOT/n).read_bytes())==digest,'LOADED_SOURCE_BINDING:'+n)
    return plan,authorization,meta,readiness,prepared,history

class OwnerResources:
    def __init__(self,prepare,local,output):self.prepare=prepare;self.local=Path(local);self.output=Path(output);self.acc=None;self.shutdown=None
    def __call__(self,plan,output):
        tick=time.perf_counter()
        check_runtime(plan['runtime_profile']);base=registered_profile();base.validate_assets(ROOT)
        client,digest,self.shutdown=self.prepare();require(digest==base.digest,'PINNED_MODEL_DIGEST')
        observed=decode((self.output/'runtime.json').read_bytes());runtime=plan['runtime_profile']
        require(observed['runtime_repair_binding']==runtime and observed['binary_sha256']==runtime['artifact_sha256'] and observed['downstream_transport_patch'] is True,'ACTUAL_RUNTIME_BINDING')
        require(sha(Path(observed['binary']).read_bytes())==runtime['artifact_sha256'],'ACTUAL_RUNTIME_BINARY')
        require(client.model==base.model and client.settings.max_retries==0 and client.transport_timeout==900,'PINNED_PROVIDER')
        from steerdec.graph_reference_delivery import setup_accounting
        target=self.output/'tokenizer';target.mkdir(exist_ok=True)
        self.acc=setup_accounting(client,self.local,target)
        acc=accounting(self.acc.tokenizer);converter=ROOT/base.value['native']['converter'];converter.chmod(0o755)
        exact(self.output/'SETUP_TIMING.json',raw(dict(seconds=time.perf_counter()-tick,
            scope='pinned runtime, model empty readiness load, GPU and tokenizer metadata; no proposal warmup',scientific_generation_calls=0)))
        return PlannerClient(client),acc,NativeGate(converter,acc.tokenizer)
    def close(self):
        try:
            if self.acc:self.acc.tokenizer.close()
        finally:
            if self.shutdown:self.shutdown()

def hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None,evaluator=None):
    plan,auth,meta,ready,prepared,history=load_pair(input_path)
    root=Path(folder)/'boundary-planner-ledger'/plan['study_id'];output=Path(output)
    resources=resource_factory if resource_factory is not None else OwnerResources(prepare,local_runtime,output)
    try:
        state=run(plan,prepared,auth,root,output,resources=resources,readiness=ready,source_identity=meta['source_binding']['identity'],progress=progress,evaluator=evaluator)
        return export(plan,state,root,output,input_path,history=history,progress=progress)
    finally:
        if hasattr(resources,'close'):resources.close()
