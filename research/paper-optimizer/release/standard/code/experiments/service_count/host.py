"""Owner notebook integration; setup is lazy and closed reopening is resource-free."""
from pathlib import Path
import json,time,zipfile
from steerdec.weighted_pair_export import raw_json,sha
from steerdec.weighted_representation import require
from steerdec.study_progress import operation,event
from experiments.focus_k.runner import exact
from experiments.focus_k.model import check_runtime,registered_profile,accounting_for,native_gate,ROOT
from .spec import validate_plan
from .runner import run_or_resume

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=json.loads(z.read('MANIFEST.json'))
        require(set(z.namelist())==set(mf['files'])|{'MANIFEST.json'},'INPUT_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'INPUT_MEMBER:'+n)
        plan=json.loads(z.read('PLAN.json'));auth=json.loads(z.read('AUTHORIZATION.json'));meta=json.loads(z.read('bundle.json'))
    validate_plan(plan)
    require(meta['default_enabled'] is True and meta['plan_sha256']==sha(raw_json(plan)),'ENABLED_PAIR_BINDING')
    return plan,auth,meta

class OwnerResources:
    def __init__(self,prepare,local,output):
        self.prepare=prepare;self.local=Path(local);self.output=Path(output)
        self.client=None;self.accounting=None;self.shutdown=None;self.capability=None
    def __call__(self,profile,runtime,k,arm_root,observation_root):
        check_runtime(runtime)
        if self.client is None:
            tick=time.perf_counter();self.client,digest,self.shutdown=self.prepare()
            require(digest==profile.digest,'PINNED_MODEL_DIGEST')
            observed=json.loads((self.output/'runtime.json').read_bytes())
            require(observed['runtime_repair_binding']==runtime and observed['binary_sha256']==runtime['artifact_sha256'] and observed['downstream_transport_patch'] is True,'ACTUAL_RUNTIME_BINDING')
            require(sha(Path(observed['binary']).read_bytes())==runtime['artifact_sha256'],'ACTUAL_RUNTIME_BINARY')
            from steerdec.graph_reference_delivery import setup_accounting
            target=self.output/'tokenizer';target.mkdir(parents=True,exist_ok=True)
            self.accounting=setup_accounting(self.client,self.local,target)
            exact(self.output/'SETUP_TIMING.json',raw_json(dict(seconds=time.perf_counter()-tick,scope='runtime/GPU/model empty readiness load and accounting; no proposal warmup')))
        exact(arm_root/'runtime.json',(self.output/'runtime.json').read_bytes())
        base=registered_profile();_,reference=base.validate_assets(ROOT)
        acc=accounting_for(profile,self.accounting.tokenizer,reference,
            {c['request_file']:(ROOT/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
        converter=ROOT/profile.value['native']['converter'];converter.chmod(0o755)
        if self.capability is None:
            receipt=ROOT/'native/SERVICE_COUNT_K6_CAPABILITY.json'
            if receipt.exists():self.capability=json.loads(receipt.read_bytes())
        gate=native_gate(profile,converter,acc.tokenizer,arm_root/'native',focus_k=k,recorded=self.capability)
        self.capability=gate.qualify_memory() # exact runtime identity checked by gate, never relabeled
        return self.client,acc,gate,lambda:None
    def close(self):
        try:
            if self.accounting:self.accounting.tokenizer.close()
        finally:
            if self.shutdown:self.shutdown()

def hosted_run(input_path,folder,output,*,prepare,local_runtime,progress,resource_factory=None):
    plan,authorization,meta=load_pair(input_path)
    root=Path(folder)/'service-count-ledger'/plan['spec']['study_id']
    resources=OwnerResources(prepare,local_runtime,output) if resource_factory is None else resource_factory
    try:
        return run_or_resume(plan,root,output,authorization=authorization,resources=resources,progress=progress)
    finally:
        if hasattr(resources,'close'):resources.close()
