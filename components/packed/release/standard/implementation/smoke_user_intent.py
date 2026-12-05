"""One L4 mixed-intent smoke after the six host qualification groups pass."""
from pathlib import Path
import sys, subprocess, time, traceback
from global_k54.common import read,save,exact,sha,now

def run(root):
    root=Path(root);checks={}
    for p in sorted((root/'qualification').glob('*/CHECKS.json'),key=lambda p:p.stat().st_mtime):
        for c in read(p):checks[c['name']]=c
    assert len(checks)==6 and all(c['status']=='PASS' for c in checks.values()),'SIX_HOST_GROUPS_REQUIRED'
    gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],text=True).strip()
    assert gpu=='NVIDIA L4','ONE_L4_REQUIRED'
    reservation=root/'LIVE_SMOKE_RESERVATION.json'
    assert not reservation.exists(),'ONE_SMOKE_NO_REDISPATCH'
    exact(reservation,dict(started_UTC=now(),gpu=gpu,instruction_sha256=sha((root/'saved/SMOKE_INTENT.txt').read_bytes()),
        parent_sha256=sha((root/'saved/MAKER_PARENT.json').read_bytes()),translation_calls_max=1,native_arms_max=1,
        native_starts_max=45,quality_retry=False,host_checks=checks))
    start=time.perf_counter()
    try:
        from user_intent_adapter import run_feature
        result=run_feature(root/'saved/MAKER_PARENT.json',root/'saved/SMOKE_INTENT.txt',root/'smoke',root/'runtime_cache')
        save(root/'LIVE_SMOKE_STATUS.json',dict(status=result['status'],seconds=time.perf_counter()-start,completed_UTC=now()))
        return result
    except BaseException as exc:
        save(root/'LIVE_SMOKE_STATUS.json',dict(status=getattr(exc,'status','FAILED'),error=str(exc),traceback=traceback.format_exc(),
            provisioning=getattr(exc,'r2_provisioning_diagnostics',None),seconds=time.perf_counter()-start,retry=False,completed_UTC=now()))
        raise

if __name__=='__main__':run(Path(sys.argv[1]))
