"""Task24 one-shot campaign, qualification gate, original consumer and saved export."""
import copy,json,os,sys,time,traceback,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from .binding import HERE,BASE,read,raw,sha,require,verify_code
from . import stability as s
from . import guard as guard24

def charge(rows,cid,limit=20):
    require(limit in (1,2,4,5,6,10,11,20) and len(rows)<limit and cid not in rows,'ENDPOINT_CEILING_OR_REPEAT');rows.append(cid)

def provider(local,output):
    from r2_pair.runtime_support import runtime
    from r2_pair.runtime_support.profile import PROFILE
    from r2_pair.runtime_support.admission import admit_gpu
    from steerdec.medium_capacity import Accounting
    from steerdec.pilot_model_replay_provider import ReplayOllamaClient
    from steerdec.pilot_runtime import PilotRuntime
    guard24.profile(PROFILE);guard24.historical()
    original=runtime.install_exact_model
    def install(models,diagnostics):
        guard24.profile(PROFILE)
        path=runtime.acquire_exact_manifest(models,diagnostics)
        m=read(path);L=guard24.lock()
        weight=[x for x in m['layers'] if x.get('mediaType')=='application/vnd.ollama.image.model']
        guard24.check(len(weight)==1 and weight[0]['digest']=='sha256:'+L['model_weight_sha256'] and weight[0]['size']==L['model_weight_bytes'],'DOWNLOAD_MANIFEST_WEIGHT')
        return original(models,diagnostics)
    runtime.install_exact_model=install
    resources=None
    try:
        resources=runtime.Resources(local,output)
        guard=guard24.Guard(resources)
        admission=admit_gpu(resources.diagnostics)
        require(admission['selected'][0].strip()=='NVIDIA L4','PINNED_L4_REQUIRED')
        guard24.profile(PROFILE);resources.prepare_cuda(admission=admission)
        resources.ensure();guard.disk(full=True)
        guard24.profile(PROFILE);resources.load_and_verify()
        actual=guard.live(full=True)
        reference=read(BASE/'tokenizer/TOKENIZER_REFERENCE.json')
        accounting=Accounting(resources.gate.vocab,reference,{c['request_file']:(BASE/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
        client=ReplayOllamaClient(PilotRuntime(max_retries=0).to_dict(),'qwen2.5:14b',
            base_url=resources.client.base,allow_live=True,transport_timeout_seconds=900)
        native=s.NativeChoices(accounting,BASE/'native/schema-converter-linux')
        native.converter.chmod(0o755)
        return resources,guard,accounting,client,native,actual
    except BaseException as exc:
        if resources is not None:
            try:resources.close()
            except BaseException as cleanup:
                exc.add_note('Owned provider cleanup failed: '+repr(cleanup))
        raise
    finally:runtime.install_exact_model=original

def evaluate_once(store,cell,final,state):
    cid=cell['cell_id'];assignment=final['assignment'];K=final['score']['K'];prefix='cells/'+cid
    from .binding import descriptor as input_descriptor
    descriptor=input_descriptor(cell['subject'])
    cfg=copy.deepcopy(read(descriptor.parent/read(descriptor)['roles']['context'])['configuration'])
    cfg.update(num_services=K,service_ids=[r['id'] for r in final['catalog']])
    from va.receiver import invoke
    store.put(prefix+'/consumer/REQUEST.json',dict(configuration=cfg,assignment=assignment),True)
    if cid in state['binds']:
        require(store.exists(prefix+'/consumer/RAW_RETURN.json'),'UNKNOWN_BIND_DISPATCH_NO_RETRY')
        captured=store.get(prefix+'/consumer/RAW_RETURN.json');bound=captured['bound'];receipt=captured['receipt']
    else:
        charge(state['binds'],cid,state.get('endpoint_limit',20));state['cells'][cid]['status']='BIND_ENTERED';store.put('CAMPAIGN.json',state)
        bound,receipt=invoke(descriptor,store.root/prefix/'consumer','bind',configuration=cfg,assignment=assignment)
        store.put(prefix+'/consumer/RAW_RETURN.json',dict(bound=bound,receipt=receipt),True)
    root=bound['snapshot']['input']['original']['parent'];actual=root.get('assignment',root.get('assignments'))
    expected={r['entity_id']:r['service_id'] for r in assignment}
    got=actual if type(actual) is dict else {r['entity_id']:r['service_id'] for r in actual}
    require((type(actual) is dict or len(actual)==len(got)) and got==expected,'CONSUMER_EXACT_OWNERSHIP')
    store.put(prefix+'/P0.json',dict(cell=cell,catalog=final['catalog'],assignments=assignment,validated_state=root,
        origin=final['origin'],partition_sha256=final['partition_sha256']),True)
    seal=dict(ownership_equality=True,raw_response_sha256=final['raw_response_sha256'],consumer_receipt=receipt)
    store.put(prefix+'/SEAL.json',seal,True)
    state['cells'][cid]['status']='BOUND';store.put('CAMPAIGN.json',state)
    from va import external_eval
    from va_struct_core import metric_contract
    ev=external_eval.evidence(descriptor);assignment=root['assignments']
    context=metric_contract.from_membership(ev,assignment,state_id=root['state_id'],parent=sha(raw(seal)),
        condition=state.get('profile','B6_Q25_RC1')+':'+cid,code_closure=external_eval.code_closure(),K=K)
    store.put(prefix+'/evaluation/REQUEST.json',dict(context=context,assignments=assignment),True)
    if cid in state['evaluations']:
        require(store.exists(prefix+'/evaluation/RAW.json'),'UNKNOWN_EVALUATION_DISPATCH_NO_RETRY')
        payload=store.get(prefix+'/evaluation/RAW.json')
    else:
        charge(state['evaluations'],cid,state.get('endpoint_limit',20));state['cells'][cid]['status']='EVALUATION_ENTERED';store.put('CAMPAIGN.json',state)
        payload=external_eval.measure(ev,assignment,state_id=root['state_id'],parent=context['binding']['parent'],condition=context['binding']['condition'])
        store.put(prefix+'/evaluation/RAW.json',payload,True)
    store.put(prefix+'/evaluation/CAPTURE.json',dict(raw_sha256=sha(raw(payload)),request_sha256=sha(raw(dict(context=context,assignments=assignment))),returned=True),True)
    accepted=metric_contract.validate(payload,context)
    store.put(prefix+'/evaluation/ACCEPTED.json',accepted,True)
    require(all(abs(payload['metrics'][k]['value']-final['score'][k])<=1e-12 for k in metric_contract.PRIMARY),'RAW_FULL_METRIC_EQUALITY')
    state['cells'][cid]['status']='EVALUATED';store.put('CAMPAIGN.json',state)
    state['cells'][cid].update(status='DELIVERED',K=K,metrics=final['score'])

def sync_extra(store):
    if store.durable:
        for p in list(store.root.rglob('*')):
            if p.is_file() and p.suffix not in ('.part','.zip'):
                rel=p.relative_to(store.root).as_posix();dest=store.durable/rel
                if not dest.exists() or dest.read_bytes()!=p.read_bytes():store.bytes(rel,p.read_bytes())
def export_saved(work,durable):
    store=s.Store(work,durable);sync_extra(store)
    files={p.relative_to(store.root).as_posix():p.read_bytes() for p in store.root.rglob('*') if p.is_file() and p.suffix not in ('.zip','.part') and p.name!='MANIFEST.json'}
    files['MANIFEST.json']=raw(dict(files={n:dict(bytes=len(b),sha256=sha(b)) for n,b in files.items()}))
    profile=store.get('CAMPAIGN.json').get('profile')
    name='task27b_saved_results.zip' if profile=='B6_Q25_NUMERICAL_RECOVERY_27B' else 'task27_saved_results.zip' if profile=='B6_Q25_PAGED_OWNERS_V1' else 'task26b_saved_results.zip' if profile=='B6_Q25_BOUNDED_IO_V1' else 'task26_saved_results.zip'
    path=Path(durable)/name
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted(files.items()):z.writestr(n,b)
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None,'EXPORT_CRC')
        for n,b in files.items():require(z.read(n)==b,'EXPORT_BYTES')
    return dict(path=str(path),bytes=path.stat().st_size,sha256=sha(path.read_bytes()))
