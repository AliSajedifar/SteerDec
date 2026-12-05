"""Saved/synthetic request-form qualification without generation or ownership selection."""
import copy,itertools,time
from .binding import HERE,raw,sha,read,require
from . import bounded_io as io,bounded_evidence as codec,completion,stability as s
from .intake import intake
from va.initializer import template

def measure(payload,accounting,kind):
    cap=8192 if kind in completion.FULL else 256;limit=24576 if cap==8192 else 28672
    ids=accounting.tokenizer.encode(template(payload));size=len((payload['system']+payload['prompt']).encode())
    return dict(input_tokens=len(ids),input_bytes=size,input_limit=limit,input_byte_limit=131072,output_reserve=cap,
        token_deficit=max(0,len(ids)-limit),byte_deficit=max(0,size-131072),fits=0<len(ids)<=limit and size<=131072,
        request_sha256=sha(raw(payload)),format_sha256=sha(raw(payload['format'])) if 'format' in payload else None)

def micro_fixtures(e):
    """Envelope stress records only; never interpreted as replacement partitions."""
    hs=list(e['components']);catalog=[dict(id=f'S{i:02d}',name='A'*32,responsibility='B'*96) for i in range(1,13)]
    owners={h:catalog[i%12]['id'] for i,h in enumerate(hs[:-2])}
    p=dict(catalog=catalog,owners=owners,unresolved=hs[-2:],original_occurrences={h:[dict(service=owners[h],position=i)] if h in owners else [] for i,h in enumerate(hs)},released=[],version=0)
    choices=[dict(owners=dict(zip(hs[-2:],dest))) for dest in itertools.product([x['id'] for x in catalog],repeat=2)]
    yield 'largest_assignment144',p,dict(kind='assignment',handles=hs[-2:],choices=choices)
    yield 'largest_release'+str(len(hs)),p,dict(kind='empty_release',handles=[],choices=[dict(release=h) for h in hs])

def recovery_fixture(e,cell):
    refs=read(HERE/'BOUNDED_REFERENCE_DRAFTS.json')
    if cell['subject'] in refs:
        received=refs[cell['subject']]['received'];origin='AUTHENTICATED_SAVED_TASK26_DRAFT'
    else:
        # Deliberately globally invalid repeated handle, not a proposed partition.
        count=max(1,len(e['components'])//12);h=next(iter(e['components']))
        draft=dict(services=[dict(name='A'*32,responsibility='B'*96,members=[h]*count) for _ in range(12)])
        received=dict(source_id='SYNTHETIC_ENVELOPE_ONLY',content=codec.compact(draft),usable=True)
        origin='SYNTHETIC_DUPLICATE_AND_MISSING_DRAFT_NO_BASELINE'
    value,receipt,_=intake(received['content'],complete=received['usable']);require(receipt['accepted'],'PREFLIGHT_DRAFT_PARSE')
    diagnostic,_=completion.diagnose(value,e)
    return received,diagnostic,origin

def subject(e,cell,accounting,native,store,resources=None):
    encoded=codec.encode(e);proof=codec.receipt(e,encoded)
    prefix='preflight/'+cell['subject'];store.put(prefix+'/SEMANTIC_ROUND_TRIP.json',proof,True)
    stages=[];initial=io.initial_payload(e,cell);old=s.initial_payload(e,cell)
    grammar,native_receipt=native.compile_shape(initial['format'])
    store.bytes(prefix+'/initial.gbnf',grammar,True);store.put(prefix+'/INITIAL_NATIVE.json',native_receipt,True)
    forms=[('initial',initial,old,'initial','FRESH_EVIDENCE_ONLY')]
    r,d,origin=recovery_fixture(e,cell)
    recovery=io.recovery_payload(e,cell,r,d,'PREFLIGHT_ONLY')
    old_recovery=completion.recovery_payload(e,cell,r,d,'PREFLIGHT_ONLY')
    grammar,recovery_native=native.compile_shape(recovery['format'])
    store.bytes(prefix+'/recovery.gbnf',grammar,True);store.put(prefix+'/RECOVERY_NATIVE.json',recovery_native,True)
    store.put(prefix+'/RECOVERY_BINDING.json',io.recovery_receipt(r,d,e,'PREFLIGHT_ONLY'),True)
    forms.append(('full_recovery',recovery,old_recovery,'validity_recovery',origin))
    for name,p,q in micro_fixtures(e):forms.append((name,io.repair_payload(e,cell,p,q),s.repair_payload(e,cell,p,q),q['kind'],'UNEXECUTED_MAXIMUM_CHOICE_ENVELOPE'))
    for name,new,old,kind,scope in forms:
        current=measure(new,accounting,kind);previous=measure(old,accounting,kind)
        row=dict(stage=name,kind=kind,scope=scope,new=current,old=previous)
        store.put(prefix+'/'+name+'/REQUEST.json',new,True)
        if resources is not None and current['fits']:
            debug=resources.client.post('/api/generate',dict(new,_debug_render_only=True))
            require(debug.get('_debug_info',{}).get('rendered_template')==template(new) and not debug.get('response'),'BOUNDED_SERVING_TEMPLATE')
            store.put(prefix+'/'+name+'/RENDER_ONLY.json',debug,True);row['actual_serving_render_equal']=True
        stages.append(row)
    # A short full serialization is feasibility evidence, never a completion guarantee.
    witness=codec.compact(dict(services=[dict(name='Toy',responsibility='Serialization only',members=[next(iter(e['components']))])]*3))
    return dict(subject=cell['subject'],N=len(e['components']),stages=stages,semantic=proof,
        status='ELIGIBLE' if all(x['new']['fits'] for x in stages) else 'CAPACITY_BLOCKED',
        native_initial= {k:v for k,v in native_receipt.items() if k not in ('tokenizer','checks')},
        native_recovery={k:v for k,v in recovery_native.items() if k not in ('tokenizer','checks')},
        fixture_output_tokens=len(accounting.tokenizer.encode(witness)),
        output_completion_guaranteed=False,recovery_scope='Saved failure or declared synthetic representative; actual future drafts remeasured before dispatch',
        micro_scope='Maximum choice counts and full stable-owner/occurrence tables; future repeated occurrences may add bytes and are remeasured',
        target_generation_probes=0)
