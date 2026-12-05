"""Focused native qualification, with zero target generation probes."""
import itertools,time
from .binding import HERE,BASE,read,raw,sha,require
from . import stability as s
from va.initializer import template

def language_cases(native,store):
    choices=[{'owners':{'T0001':a,'T0002':b}} for a,b in itertools.product([f'S{i:02d}' for i in range(1,13)],repeat=2)]
    releases=[{'release':f'T{i:04d}'} for i in range(1,537)]
    one=[{'owners':{'T0001':'S01'}}]
    results=[]
    for name,values in [('assignment144',choices),('departure536',releases),('singleton',one)]:
        start=time.perf_counter();grammar,receipt=native.compile(values)
        from steerdec.negative_native import NativeGrammar
        gate=NativeGrammar(native.accounting.tokenizer,grammar)
        valid=[]
        try:
            for value in values:
                text=s.compact(value)
                for pieces in (False,True):
                    require(gate.accepts(text,byte_pieces=pieces)[0],'ALLOWED_ACTION_NATIVE_REJECTED')
                valid.append(sha(text.encode()))
            sample=s.compact(values[0])
            bad=['{}','[]','null',sample[:-1],sample+' prose',sample+sample,
                 '{"owners":{}}','{"owners":{"T0001":"S99"}}','{"owners":{"T9999":"S01"}}',
                 '{"owners":{"T0001":"S01","T0001":"S02","T0002":"S01"}}',
                 '{"owners":{"T0001":"S01","T0002":"S01","T0003":"S01"}}',
                 '{"owners":{"T0001":"S01","T0002":"S01"},"extra":true}',
                 '{"release":"T0000"}','{"release":"T0001","release":"T0002"}','{"release":"T0001","extra":0}']
            bad=[x for x in bad if x not in {s.compact(v) for v in values}]
            for text in bad:
                for pieces in (False,True):
                    require(not gate.accepts(text,byte_pieces=pieces)[0],'INVALID_ACTION_NATIVE_ACCEPTED:'+text)
            gate.lib.llama_sampler_reset(gate.sampler);require(not gate.allowed(gate.eos),'EMPTY_RESPONSE_ACCEPTED')
        finally:gate.close()
        store.bytes('native/'+name+'.gbnf',grammar,True)
        store.put('native/'+name+'.choices.json',values,True)
        results.append(dict(name=name,**receipt,total_seconds=time.perf_counter()-start,
            valid_choices_checked=len(valid),rejected_cases=len(bad)+1,token_and_character_piece_checks=True))
    return results
