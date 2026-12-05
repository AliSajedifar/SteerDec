"""One pre-dispatch correction choice; no model retry and no selected owners."""
from pathlib import Path
from time import perf_counter
import subprocess
from .common import read,raw,sha,save,require
from . import initializer as init,oneway_tree

REVISION='roller-large-correction-reserves-and-fallback-v1'
CONVERSION_SECONDS=300
class CacheIntegrityError(ValueError):pass

def payload(e,c,base,correction):
    clean={k:v for k,v in correction.items() if not k.startswith('_')}
    if clean['kind']==oneway_tree.KIND:
        p=oneway_tree.request(e,c,base,clean['proof'])
    else:
        require(clean['kind']=='MODEL_DELTA','SUPPORTED_ADAPTIVE_CORRECTION')
        from .staged import overview
        text,_=overview(e)
        prompt=('ONE MECHANICAL CORRECTION. Return only {base_sha256,changes}, a model-chosen subset of explicit new owners applied atomically to the complete saved base. '
            'You choose every changed owner from responsibilities and displayed evidence. Known equal-owner entries are idempotent and retained. '
            'Unknown/duplicate keys, unknown services, stale base hash and an empty changes object are invalid. All model anchors retain their saved owners. '
            'The final whole map must obey the original hard bounds and constraints. No full-map response is requested. '
            'This general delta replaces an unsupported preferred one-way representation BEFORE dispatch; it is the same single correction opportunity. '
            'No second correction follows a failed answer. Compact JSON only. No metric or quality feedback.\n'
            +'Policy: '+REVISION+'\nBase hash: '+sha(raw(base))+'\nHard errors: '+raw(clean['errors']).decode()
            +'\nAccepted model catalog: '+raw(c).decode()+'\nComplete saved base membership and exact loads: '+raw(init.loads(base,e,c)).decode()
            +'\nHard constraints: '+raw(e['constraints']).decode()+'\n'+e['warning']+'\n'+text)
        from .evidence import safe_text
        p=dict(model='qwen2.5:14b',system=init.SYSTEM,prompt=safe_text(prompt),format=init.delta_schema(e,c,sha(raw(base))),
            stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096))
    p['options']['num_predict']=correction.get('_resource',{}).get('output_reserve',4096)
    return p

def compiler(native,accounting,cache):
    from steerdec.grammar_bytes import grammar_identity,require_grammar_identity
    from steerdec.negative_native import NativeGrammar
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    identity=dict(policy=REVISION,converter_sha256=sha(Path(native.converter).read_bytes()),native=accounting.identity,
        compiler_code_sha256=sha(Path(__file__).read_bytes()),conversion_limit_seconds=CONVERSION_SECONDS)
    def compile_(converter,schema):
        binding=dict(runtime=identity,schema_sha256=sha(raw(schema)));key=sha(raw(binding));path=cache/key;receipt=path/'receipt.json'
        if receipt.exists():
            try:
                old=read(receipt);require(old['binding']==binding and old['status'] in ('PASS','UNAVAILABLE'),'CORRECTION_CACHE_BINDING')
                if old['status']=='PASS':
                    grammar=(path/'compiled.gbnf').read_bytes();require(sha(grammar)==old['grammar_sha256'],'CORRECTION_CACHE_GRAMMAR_CHANGED')
                    require_grammar_identity(old['grammar'],old['grammar'],grammar)
            except Exception as exc:raise CacheIntegrityError('CORRECTION_CACHE_INTEGRITY:'+str(exc)) from exc
            if old['status']!='PASS':raise init.CapacityBlocked('CACHED_CORRECTION_NATIVE_UNAVAILABLE:'+old['reason'])
            sampler=NativeGrammar(accounting.tokenizer,grammar);sampler.close()
            return grammar,0.,dict(old['grammar'],cache_hit=True,cache_binding=key)
        path.mkdir(parents=True,exist_ok=True);began=perf_counter()
        try:
            require(Path(converter)==Path(native.converter),'CORRECTION_CONVERTER_IDENTITY')
            result=subprocess.run([str(converter)],input=raw(schema).rstrip(b'\n'),capture_output=True,timeout=CONVERSION_SECONDS)
            if result.returncode or result.stderr:raise init.CapacityBlocked('CORRECTION_CONVERTER_FAILURE:'+result.stderr.decode(errors='replace'))
            grammar,info=grammar_identity(result.stdout);sampler=NativeGrammar(accounting.tokenizer,grammar);sampler.close()
            (path/'compiled.gbnf').write_bytes(grammar)
            save(receipt,dict(status='PASS',binding=binding,grammar_sha256=sha(grammar),grammar=info,seconds=perf_counter()-began))
            return grammar,perf_counter()-began,dict(info,cache_hit=False,cache_binding=key)
        except Exception as exc:
            save(receipt,dict(status='UNAVAILABLE',binding=binding,reason=type(exc).__name__+': '+str(exc),seconds=perf_counter()-began))
            raise init.CapacityBlocked('CORRECTION_NATIVE_UNAVAILABLE:'+str(exc)) from exc
    return compile_

def prepare(e,c,base,correction,accounting,native,cache):
    """Returns a qualified Request and durable route BEFORE paid reservation."""
    require(init.complete_base(base,e,c),'ADAPTIVE_REPAIR_COMPLETE_BASE')
    cached_compile=compiler(native,accounting,cache);attempts=[]
    saved=correction.get('_resource')
    kinds=[correction['kind']] if saved or correction['kind']=='MODEL_DELTA' else [oneway_tree.KIND,'MODEL_DELTA']
    for kind in kinds:
        candidate={k:v for k,v in correction.items() if not k.startswith('_')};candidate['kind']=kind
        if kind=='MODEL_DELTA':candidate.pop('proof',None)
        proof=candidate.get('proof')
        reserve=saved['output_reserve'] if saved else 4096
        p=payload(e,c,base,candidate)
        if not saved:
            try:init.answer_capacity(p,accounting,repair_proof=proof)
            except init.CapacityBlocked:reserve=8192
        candidate['_resource']=dict(policy=REVISION,output_reserve=reserve,input_limit=32768-reserve,selected_kind=kind)
        p=payload(e,c,base,candidate)
        try:
            tokens=len(accounting.tokenizer.encode(init.template(p)))
            if tokens>32768-reserve:raise init.CapacityBlocked('CORRECTION_INPUT_CAPACITY:'+str(tokens))
            req=init.Request(p,accounting,native,repair_proof=proof,output_reserve=reserve,correction_policy=REVISION,compiler=cached_compile)
            candidate['_resource']['attempts']=attempts+[dict(kind=kind,status='QUALIFIED',input_tokens=tokens,output_reserve=reserve,request_sha256=req.binding)]
            # Metadata never enters the model prompt; pin the exact preselected wire.
            require(payload(e,c,base,candidate)==req.payload,'CORRECTION_SELECTION_CHANGED_PAYLOAD')
            return candidate,req
        except init.CapacityBlocked as exc:
            attempts.append(dict(kind=kind,status='PRE_DISPATCH_UNAVAILABLE',output_reserve=reserve,reason=str(exc)))
            if saved:break
    raise init.CapacityBlocked('ALL_CORRECTION_BRANCHES_UNAVAILABLE:'+raw(attempts).decode())
