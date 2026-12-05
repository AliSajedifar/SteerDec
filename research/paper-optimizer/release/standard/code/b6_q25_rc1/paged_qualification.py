"""Actual pinned native language checks; no model context or generation."""
import itertools,json
from .binding import raw,sha,require
from . import paged_io as io
from steerdec.negative_native import NativeGrammar

def language_cases(native,store):
    receipts=[]
    def check(name,shape,cases):
        grammar,compiled=native.compile_shape(shape);gate=NativeGrammar(native.accounting.tokenizer,grammar);checks=[]
        try:
            for label,text,expected in cases:
                for byte_pieces in (False,True):
                    accepted,trace=gate.accepts(text,byte_pieces=byte_pieces)
                    require(accepted==expected,'PAGED_NATIVE:'+name+':'+label+':'+str(byte_pieces))
                    checks.append(dict(case=label,accepted=accepted,expected=expected,byte_pieces=byte_pieces,trace=trace,text_sha256=sha(text.encode())))
        finally:gate.close()
        receipt=dict(name=name,compiled=compiled,checks=checks)
        store.bytes('native/'+name+'.gbnf',grammar,True);store.put('native/'+name+'.json',receipt,True);receipts.append(receipt)
    row=dict(name='Example',responsibility='Synthetic native fixture')
    dump=lambda x:json.dumps(x,separators=(',',':'))
    val=dict(services=[row]*3)
    cases=[('legal_minimum',dump(val),True),('legal_maximum',dump(dict(services=[row]*12)),True),
        ('K2',dump(dict(services=[row]*2)),False),('K13',dump(dict(services=[row]*13)),False),
        ('missing_field',dump(dict(services=[dict(name='Example')]*3)),False),
        ('members_forbidden',dump(dict(services=[dict(row,members=[])]*3)),False),
        ('long_name',dump(dict(services=[dict(row,name='A'*33)]*3)),False),
        ('long_role',dump(dict(services=[dict(row,responsibility='A'*97)]*3)),False),
        ('empty_name',dump(dict(services=[dict(row,name='')]*3)),False),
        ('truncated',dump(val)[:-2],False),('prose',dump(val)+' prose',False),
        ('duplicate_services',dump(val)[:-1]+',"services":[]}',False)]
    check('catalog',io.catalog_schema(),cases)
    ordering=[]
    for size,destinations in [(1,['S03']),(2,['S01','S03']),(8,[f'S{i:02d}' for i in range(1,13)])]:
        hs=[f'T{i:04d}' for i in range(1,size+1)];q=dict(handles=hs,destinations=destinations)
        value={h:destinations[-1] for h in hs};text=dump(value)
        bad=dict(value);bad[hs[0]]='S99';full=dict(value);full[hs[0]]='S02' if 'S02' not in destinations else 'S13'
        cases=[('legal',text,True),('missing',dump({h:v for h,v in value.items() if h!=hs[0]}),False),
            ('extra',dump(dict(value,T9999=destinations[0])),False),('unknown_destination',dump(bad),False),('full_destination',dump(full),False),
            ('duplicate',text[:-1]+',"'+hs[0]+'":"'+destinations[0]+'"}',False),('prose',text+' prose',False),
            ('truncation',text[:-1],False),('prefix','prose '+text,False)]
        check('owners'+str(size),io.owner_schema(q),cases)
        grammar,_=native.compile_shape(io.owner_schema(q));gate=NativeGrammar(native.accounting.tokenizer,grammar)
        try:
            for order in (hs,list(reversed(hs))):
                ordered=dump({h:value[h] for h in order});accept,trace=gate.accepts(ordered)
                ordering.append(dict(size=size,order=order,accepted=accept,trace=trace))
        finally:gate.close()
    store.put('native/PROPERTY_ORDER.json',dict(observed=ordering,note='The native compiler may constrain property order. Strict host parsing accepts either order but never duplicate keys.'),True)
    result=dict(status='PASS',compilations=len(receipts),max_grammar_bytes=max(r['compiled']['grammar_bytes'] for r in receipts),
        max_compile_seconds=max(r['compiled']['converter_seconds'] for r in receipts),checks=sum(len(r['checks']) for r in receipts),target_starts=0)
    store.put('native/QUALIFICATION.json',result,True);return result
