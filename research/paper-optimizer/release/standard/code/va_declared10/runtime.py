"""Create-once accounting, raw capture and verified artifacts for Task10."""
import json
import os
import stat
import subprocess
import sys
import traceback
import zipfile
from pathlib import Path
from va.common import raw,sha,read,require
from va_struct_core import storage,metric_contract
from va_qks06.artifacts import verify_zip
from va_struct_core.baseline import safe_member

LIMITS=dict(placement=20,consumer=20,external=5,overlays=30,real_contract_policy=10,hierarchies=0)

class Ledger:
    def __init__(self,root,limits=None):self.root=Path(root);self.limits=limits or LIMITS
    def events(self):
        p=self.root/'EVENTS.jsonl'
        return [json.loads(l) for l in p.read_bytes().splitlines()] if p.exists() else []
    def event(self,kind,occurrence,status,**details):
        self.root.mkdir(parents=True,exist_ok=True)
        row=dict(kind=kind,occurrence=occurrence,status=status,**details)
        with (self.root/'EVENTS.jsonl').open('ab') as f:f.write(raw(row));f.flush();os.fsync(f.fileno())
    def reserve(self,kind,occurrence):
        events=self.events(); prior=[r for r in events if r['kind']==kind and r['status']=='RESERVED']
        require(not any(r['occurrence']==occurrence for r in prior),'DUPLICATE_OCCURRENCE')
        require(len(prior)<self.limits[kind],'ACTUAL_WORK_CEILING:'+kind)
        require(not any(r['status']=='FAILED' for r in events),'STOP_AFTER_FAILURE')
        require(all(any(e['kind']==r['kind'] and e['occurrence']==r['occurrence'] and e['status'] in ('ACCEPTED','NOOP') for e in events)
            for r in prior),'UNKNOWN_RESERVED_WORK')
        self.event(kind,occurrence,'RESERVED')

def guard(output,allowed_command=None):
    output=Path(output).resolve(); allowed=subprocess.list2cmdline(allowed_command) if allowed_command else None
    def audit(event,args):
        if event.startswith('socket.') or event in ('os.system','os.posix_spawn','os.spawn','os.exec'):raise PermissionError('TASK10_NO_NETWORK_OR_SHELL')
        if event=='subprocess.Popen':
            require(allowed is not None and args[1] in (allowed,allowed_command),'TASK10_ONLY_BOUND_CONSUMER')
        if event=='open' and isinstance(args[0],(str,bytes)):
            mode,flags=args[1:3]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&0x603)
            if writing:require(Path(args[0]).resolve().is_relative_to(output),'TASK10_WRITE_OUTSIDE_ROOT')
    sys.addaudithook(audit)

def capture(folder,context,invoke):
    """A returned JSON value is durably captured before any acceptance logic."""
    folder=Path(folder);require(not folder.exists(),'FRESH_CAPTURE_REQUIRED');folder.mkdir(parents=True)
    storage.publish(folder/'REQUEST.json',context)
    state=dict(entered=False,returned=False,raw_preserved=False,accepted=False)
    try:
        state['entered']=True;payload=invoke();state['returned']=True
        storage.publish(folder/'RAW.json',payload);state['raw_preserved']=True
        acceptance=metric_contract.validate(payload,context)
        storage.publish(folder/'ACCEPTED.json',acceptance);state['accepted']=True
    except BaseException as exc:state['primary_exception']=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())
    try:storage.publish(folder/'RESULT.json',state)
    except BaseException as exc:
        state['secondary_exception']=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())
        raise RuntimeError(raw(state).decode()) from exc
    return state

def saved_capture(folder,successor=None):
    folder=Path(folder);r=metric_contract.validate(read(folder/'RAW.json'),read(folder/'REQUEST.json'));live=read(folder/'RESULT.json')
    require(live['returned'] and live['raw_preserved'],'DURABLE_RETURN_REQUIRED')
    if live['accepted']:require(r==read(folder/'ACCEPTED.json'),'ACCEPTANCE_CHANGED')
    else:
        require(successor is not None,'SAVED_RECOVERY_SEPARATE_REQUIRED')
        storage.publish(Path(successor)/'RECOVERY.json',dict(original_live=live,acceptance=r,new_external_calls=0))
    return r

def write_zip(path,files,origins=None):
    """Use the proven Task06 verifier, adding review metadata to its manifest."""
    path=Path(path);require('MANIFEST.json' not in files,'MANIFEST_RESERVED')
    for name in files:safe_member(name)
    require(len(files)==len({n.casefold() for n in files}),'DUPLICATE_ZIP_NAME')
    origins=origins or {};manifest=dict(files=[dict(path=n,bytes=len(b),sha256=sha(b),
        evidence_class=origins.get(n,{}).get('evidence_class','TASK10'),origin=origins.get(n,{}).get('origin','Task10 authored output'),
        purpose=origins.get(n,{}).get('purpose','Review and reproduce the bounded placement experiment')) for n,b in sorted(files.items())])
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:
        with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for n,b in sorted(dict(files,**{'MANIFEST.json':raw(manifest)}).items()):z.writestr(n,b)
        f.flush();os.fsync(f.fileno())
    first=path.read_bytes();checked=verify_zip(path);require(checked==files,'ZIP_PAYLOAD_READBACK')
    require(path.read_bytes()==first,'CLOSED_ZIP_CHANGED')
    return dict(status='VERIFIED',path=str(path.resolve()),bytes=len(first),sha256=sha(first),members=len(files)+1)

def verify_bound(root,method):
    from consumer_runtime.steerdec.pilot_contracts import PilotConfig,PilotState
    root=Path(root);p=read(root/'selected/P0.jsonl');s=read(root/'selected/SEAL.json');b=read(root/'consumer/bind.json')
    receipt=read(root/'consumer/bind-receipt.json');cfg=read(root/'consumer/configuration.json');rows=read(root/'consumer/assignment.json')
    require(sha((root/'selected/P0.jsonl').read_bytes())==s['P0_sha256'],'P0_SEAL_HASH')
    require(p['record_hash']==sha(raw({k:v for k,v in p.items() if k!='record_hash'}))==s['record_hash'],'P0_RECORD_HASH')
    require(b['snapshot']['input']['original']['parent']==p['validated_state'] and rows==p['validated_state']['assignments'],'BOUND_STATE')
    require(receipt==s['consumer_receipt'] and receipt['returncode']==0 and receipt['data_only'] and receipt['output_sha256']==sha((root/'consumer/bind.json').read_bytes()),'ORIGINAL_BIND_PROOF')
    require(p['lineage']['method_sha256']==sha(raw(method)) and p['lineage']['occurrence_id']==method['occurrence'],'P0_METHOD_OCCURRENCE')
    require(cfg==p['validated_configuration']==b['metric_view']['configuration'],'BOUND_CONFIGURATION')
    verified=PilotState.from_candidate(method['input_id'],rows,PilotConfig.from_dict(cfg))
    require(verified.state_id==p['validated_state']['state_id']==s['state_id'],'STATE_IDENTITY')
    require(receipt['command']==method['consumer_command'],'BOUND_CONSUMER_COMMAND')
    return dict(state_id=s['state_id'],P0_sha256=s['P0_sha256'],SEAL_sha256=sha((root/'selected/SEAL.json').read_bytes()),
        consumer_output_sha256=receipt['output_sha256'],assignment_sha256=sha(raw(rows)),status='VERIFIED')
