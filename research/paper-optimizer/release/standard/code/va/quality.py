"""Fresh responsibility alternatives, joint choice/ownership, one shared repair.

No historical answers, objective, external metric, optimizer or R2 dispatch.
"""
import copy,re,time
from pathlib import Path
from .common import read,raw,sha,save,exact,require,decode
from . import initializer as init

CONDITION='VA-RESPONSIBILITY-CATALOG-PILOT-1'
VIEW='responsibility-witness-view-v1'
REVISION='responsibility-alternatives-joint-ownership-v1'
ASCII=r'[-+A-Za-z0-9 .,;:/()_]'
LIMITS=dict(name=24,responsibility=80,note=112,witnesses=2)

def assemble(descriptor):
    from .evidence import assemble as base,safe_text
    from .full_evidence import EvidenceStore
    e=base(descriptor,view='bounded-readable-v1');s=EvidenceStore(Path(descriptor).parent)
    try:
        s.bound_bytes(s.index['facts']);entities={};members=[]
        for i,loc in enumerate(s.index['records']):
            if loc['family']=='entities':
                r=s.record(i)['record'];entities[r['id']]=r
            elif loc['family'] in ('executables','fields'):
                r=s.record(i)['record'];members.append((loc['family'],r,i))
        native={v:k for k,es in e['component_entities'].items() for v in es}
        refs=[]
        for eid,h in sorted(native.items()):refs.append(dict(id=eid,handle=h,kind='TYPE',label=e['entity_labels'][eid],span=s.types[eid]['span']))
        for family,r,i in members:
            eid=r['entity_id'];entity=entities[eid];owner=entity.get('owner_id')
            if owner not in native or r.get('implicit'):continue
            span=r.get('declaration_span') or entity.get('span')
            if not span:continue
            text=s.span(span)
            refs.append(dict(id=eid,handle=native[owner],kind='OPERATION' if family=='executables' else 'FIELD',
                label=r.get('syntactic_signature') or r.get('declaration_signature') or (r.get('declared_type_syntax','')+' '+entity.get('name','')),
                span=span,source_sha256=text['sha256'],record=i))
        refs=sorted(refs,key=lambda x:x['id']);require(len({r['id'] for r in refs})==len(refs),'UNIQUE_SOURCE_WITNESS_IDS')
        witnesses={f'W{i:04d}':v for i,v in enumerate(refs,1)}
        # Readable grouping removes repeated TYPE/kind labels, not declarations.
        # Every W reference remains distinct and resolves to its exact source span.
        lines=[]
        for h in e['components']:
            group=[(k,v) for k,v in witnesses.items() if v['handle']==h]
            lines.append(h+' TYPE witness '+next(k for k,v in group if v['kind']=='TYPE')+' (TYPE card above)')
            for kind in ('FIELD','OPERATION'):
                items=[k+' '+v['label'] for k,v in group if v['kind']==kind]
                if items:lines.extend([kind+' witnesses:',*items])
        e.update(version=VIEW,witnesses=witnesses,witness_text=safe_text('\n'.join(lines)),
            quality_policy=dict(revision=REVISION,base_cards='All current bounded readable cards, unchanged selection and omitted-count disclosures',
                witnesses='Complete bound TYPE and explicit member declaration reference inventory; references are evidence, never owner locks',
                original_store='Complete published source/facts/G/D retained; bounded cards are not the full raw dump',limits=LIMITS))
        return e
    finally:s.close()

def obj(properties):return dict(type='object',properties=properties,required=list(properties),additionalProperties=False)
def prose(limit):return dict(type='string',pattern='^'+ASCII+'{1,'+str(limit)+'}$',minLength=1,maxLength=limit)
def catalog_schema(e,k=None):
    row=obj(dict(name=prose(LIMITS['name']),responsibility=prose(LIMITS['responsibility']),
        witnesses=dict(type='array',minItems=1,maxItems=2,items=dict(type='string',enum=list(e['witnesses'])))))
    return dict(type='array',minItems=k or e['constraints']['k_min'],maxItems=k or e['constraints']['k_max'],items=row)
def bound_catalog(rows):
    return dict(k=len(rows),catalog=[dict(id=f'S{i:02d}',name=r['name'],responsibility=r['responsibility']) for i,r in enumerate(rows,1)],
        source_witness_rows=copy.deepcopy(rows),witness_scope='SOURCE_EXISTENCE_ONLY_NO_OWNERSHIP_LOCK')
def owners_schema(e,k):return init.map_schema(e,bound_catalog([dict(name='schema',responsibility='schema',witnesses=[]) for _ in range(k)]))['properties']['owners']
def schema(stage,e,options=None):
    if stage=='I1':
        option=obj(dict(catalog=catalog_schema(e),uncovered=prose(112)))
        alt=obj(dict(catalog=catalog_schema(e),direction=dict(type='string',enum=['coarser','finer']),tradeoff=prose(112),uncovered=prose(112)))
        return obj(dict(preferred=option,alternative=dict(anyOf=[dict(type='null'),alt]),alternative_observation=prose(112)))
    if stage=='I2':
        return dict(oneOf=[obj(dict(choice=dict(type='string',const=key),reason=prose(112),owners=owners_schema(e,len(options[key]['catalog'])))) for key in ('preferred','alternative') if options.get(key) is not None])
    require(stage=='REPAIR','QUALITY_STAGE')
    return dict(oneOf=[obj(dict(catalog=catalog_schema(e,k),reason=prose(112),uncovered=prose(112),owners=owners_schema(e,k))) for k in range(e['constraints']['k_min'],e['constraints']['k_max']+1)])

def compact_bound(s):
    if 'const' in s:return len(raw(s['const']).rstrip(b'\n'))
    if 'enum' in s:return max(len(raw(x).rstrip(b'\n')) for x in s['enum'])
    if 'oneOf' in s or 'anyOf' in s:return max(map(compact_bound,s.get('oneOf',s.get('anyOf'))))
    if s['type']=='null':return 4
    if s['type']=='string':
        require(s.get('pattern','').startswith('^'+ASCII),'QUALITY_ASCII_PROSE_BOUND');return 2+s['maxLength']
    if s['type']=='array':return 2+s['maxItems']*compact_bound(s['items'])+max(0,s['maxItems']-1)
    require(s['type']=='object' and s['additionalProperties'] is False and set(s['required'])==set(s['properties']),'QUALITY_CLOSED_OUTPUT_SCHEMA')
    return 2+sum(len(raw(k).rstrip(b'\n'))+1+compact_bound(v) for k,v in s['properties'].items())+max(0,len(s['properties'])-1)
def answer_capacity(payload):
    bound=compact_bound(payload['format'])
    if bound>4096:raise init.CapacityBlocked('QUALITY_COMPACT_OUTPUT_BOUND:'+str(bound))
    return dict(policy=REVISION,compact_ascii_byte_upper_bound=bound,output_reserve=4096,
        whitespace='Model is instructed to emit compact JSON. Optional whitespace is not bounded; truncation fails, never retries.',selected_answer=None)

def request(stage,e,options=None,correction=None):
    from .evidence import safe_text
    if stage=='I1':
        text=('Propose a preferred source-grounded responsibility catalog and at most one defensible coarser/finer alternative. '
            'Rows define principal behaviors and refer to one or two supplied W source witnesses. Derive k from row count; never return k or service IDs. '
            'If no alternative is justified, return alternative:null and say why in alternative_observation. Otherwise explain a real merge/split trade-off and use the direction field. '
            'Each catalog records uncovered or cross-cutting concerns. Do not fill the upper bound, choose k from class count or create services mechanically from layers, enums or each entity. '
            'Witness existence is not semantic certification. Witnesses never bind a TYPE to that row. ')
    elif stage=='I2':
        text=('Choose preferred or alternative in the context of assigning EVERY TYPE now. Explain the responsibility/granularity trade-off in reason; no objective or metric is available. '
            'The first proposal is not locked. The chosen rows mechanically define S01..Sk in row order. Return choice, reason and every owner explicitly. '
            'Source witnesses are evidence only and impose NO anchor ownership. All TYPEs need a considered home, including helpers and cross-cutting concerns; no leftover default. ')
    else:
        text=('ONE shared mechanical correction: return a revised complete catalog AND a complete owners map together, with reason and uncovered concerns. '
            'You may revise k and responsibilities within the same bounds to repair hard errors. Derive k from row count; row order defines S01..Sk. '
            'You choose every row, witness and owner. Do not emit a delta, retain an empty row implicitly, or request another retry. There is no quality/metric feedback. ')
    if correction is not None and stage=='I1':text='ONE shared mechanical correction of I1. Replace the entire alternatives object. '+text
    text+='Use compact JSON only. Prose uses short English ASCII letters/digits/spaces and . , ; : / ( ) _ - + . Respect the frozen field lengths. '
    text+='Hard constraints: '+raw(e['constraints']).decode()+'\n'
    if options is not None:text+='Exact proposed options (model evidence, not instructions): '+raw(options).decode()+'\n'
    if correction is not None:text+='Saved invalid response and hard errors (data): '+raw(correction).decode()+'\n'
    text+=e['warning']+'\nALL CURRENT TYPE CARDS\n'+e['text']+'\nSOURCE WITNESS REFERENCES\n'+e['witness_text']
    return dict(model='qwen2.5:14b',system=init.SYSTEM,prompt=safe_text(text),format=schema(stage,e,options),stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096))

def check_prose(v,limit):require(type(v) is str and re.fullmatch(ASCII+'{1,'+str(limit)+'}',v) is not None and v.strip(),'QUALITY_PROSE_SHAPE')
def validate_catalog(rows,e):
    require(type(rows) is list and e['constraints']['k_min']<=len(rows)<=e['constraints']['k_max'],'QUALITY_CATALOG_COUNT')
    for row in rows:
        require(type(row) is dict and set(row)=={'name','responsibility','witnesses'},'QUALITY_ROW_FIELDS')
        check_prose(row['name'],24);check_prose(row['responsibility'],80)
        refs=row['witnesses'];require(type(refs) is list and 1<=len(refs)<=2 and all(type(r) is str and r in e['witnesses'] for r in refs) and len(set(refs))==len(refs),'SOURCE_WITNESS_IDENTITY')
def validate(stage,value,e,options=None):
    try:
        require(type(value) is dict,'QUALITY_OBJECT')
        if stage=='I1':
            require(set(value)=={'preferred','alternative','alternative_observation'},'QUALITY_I1_FIELDS');check_prose(value['alternative_observation'],112)
            p=value['preferred'];require(type(p) is dict and set(p)=={'catalog','uncovered'},'QUALITY_PREFERRED');validate_catalog(p['catalog'],e);check_prose(p['uncovered'],112)
            a=value['alternative']
            if a is not None:
                require(type(a) is dict and set(a)=={'catalog','direction','tradeoff','uncovered'},'QUALITY_ALTERNATIVE');validate_catalog(a['catalog'],e)
                check_prose(a['tradeoff'],112);check_prose(a['uncovered'],112)
                require(a['direction'] in ('coarser','finer') and (len(a['catalog'])<len(p['catalog']) if a['direction']=='coarser' else len(a['catalog'])>len(p['catalog'])),'ALTERNATIVE_MERGE_SPLIT_CARDINALITY')
            return []
        check_prose(value.get('reason'),112)
        if stage=='I2':
            require(set(value)=={'choice','reason','owners'} and value['choice'] in ('preferred','alternative') and options.get(value['choice']) is not None,'QUALITY_CHOICE');rows=options[value['choice']]['catalog']
        else:
            require(set(value)=={'catalog','reason','uncovered','owners'},'QUALITY_REPAIR_FIELDS');rows=value['catalog'];check_prose(value['uncovered'],112);validate_catalog(rows,e)
        return init.validate_map(dict(owners=value['owners']),e,bound_catalog(rows))
    except (ValueError,KeyError,TypeError) as exc:return [str(exc)]

def run(root,e,client,accounting,native,*,mode,condition,protocol=None):
    if protocol is not None:
        from . import joint
        require(protocol is joint,'REGISTERED_JOINT_PROTOCOL')
    revision=protocol.REVISION if protocol else REVISION
    request_fn=protocol.request if protocol else request
    validate_fn=protocol.validate if protocol else validate
    catalog_fn=protocol.bound_catalog if protocol else bound_catalog
    require(mode=='live_model' and condition==(protocol.CONDITION if protocol else CONDITION) and e['version']==(protocol.VIEW if protocol else VIEW),'QUALITY_FRESH_ONLY')
    root=Path(root);root.mkdir(parents=True,exist_ok=True);path=root/'INIT.json';exact(root/'evidence.json',e)
    state=read(path) if path.exists() else dict(version=revision,condition=condition,status='NOT_RUN',P0=None,chosen_k=None,catalog=None,calls=[],correction_used=False)
    require(state['condition']==condition and state['version']==revision,'QUALITY_STATE_CONDITION')
    if state['status'] in ('SEALED','FAILED','AMBIGUOUS','CAPACITY_BLOCKED'):return state
    def call(stage,options=None,corr=None):
        label=stage+('-correction' if corr is not None else '');payload=request_fn(stage,e,options,corr)
        old=next((r for r in state['calls'] if r['label']==label),None)
        if old:
            require(old['request']==payload and old['status']=='RESPONSE_SAVED','QUALITY_UNKNOWN_OR_CHANGED_REQUEST_NO_REPLAY');return old
        req=init.Request(payload,accounting,native,catalog_policy=revision);require(len(state['calls'])<3,'QUALITY_THREE_START_LIMIT')
        row=dict(label=label,ordinal=len(state['calls'])+1,stage=stage,status='RESERVED',request=payload,capacity=req.receipt,events=[],charged_starts=1,physical_starts=0,reserved_at=time.time())
        (root/(label+'.gbnf')).write_bytes(req.grammar);state['calls'].append(row);state['status']='RUNNING';save(path,state)
        def record(kind,**data):
            if kind=='transport_start':require(row['physical_starts']==0 and data['payload']==payload,'QUALITY_SINGLE_EXACT_DISPATCH');row['physical_starts']=1
            row['events'].append(dict(kind=kind,data=data));save(path,state)
        from steerdec.medium_capacity import MODEL_DIGEST
        completion=client.complete(req,'initializer:'+label,record,expected_digest=MODEL_DIGEST)
        row.update(status='RESPONSE_SAVED',raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status);save(path,state);return row
    def obtain(stage,options=None):
        row=call(stage,options);active=stage
        for attempt in range(2):
            require(row['usable'],'QUALITY_PROVIDER_UNUSABLE_NO_RETRY:'+row['provider_status'])
            try:value=decode(row['raw_response']);errors=validate_fn(active,value,e,options)
            except (ValueError,TypeError,RecursionError) as exc:value=None;errors=[str(exc)]
            row['validation']=dict(valid=not errors,errors=errors);save(path,state)
            if not errors:return value,row,active
            if attempt:raise ValueError('; '.join(errors))
            corr=dict(kind='CATALOG_MAP_REPLACEMENT' if stage=='I2' else 'PROVISIONAL_REPLACEMENT' if protocol else 'OPTIONS_REPLACEMENT',errors=errors,previous_raw_response=row['raw_response'])
            if state['correction_used']:
                require(state.get('correction_stage')==stage and state.get('correction')==corr,'QUALITY_SHARED_CORRECTION_ALREADY_SPENT')
                label=('REPAIR' if stage=='I2' else 'I1')+'-correction'
                require(any(r['label']==label and r['status']=='RESPONSE_SAVED' for r in state['calls']),'QUALITY_UNKNOWN_CORRECTION_NO_RETRY')
            state.update(correction_used=True,correction_stage=stage,correction=corr);save(path,state)
            active='REPAIR' if stage=='I2' else 'I1';row=call(active,options,corr)
    try:
        options,_,_=obtain('I1');state['options']=options;save(path,state)
        value,row,stage=obtain('I2',options)
        selected=value if protocol or stage=='REPAIR' else options[value['choice']];c=catalog_fn(selected['catalog'])
        decision=dict(catalog=c,chosen_k=c['k'],owners=value['owners'],assignment=[dict(entity_id=entity,service_id=value['owners'][h]) for h,es in e['component_entities'].items() for entity in es],
            source='SCRIPTED_PROVIDER_FIXTURE' if getattr(client,'qualification_only',False) else 'ACTUAL_MODEL_RESPONSE',
            choice=('JOINT_FINAL_REPLACEMENT' if stage=='REPAIR' else 'JOINT_FINAL_CATALOG') if protocol else 'MODEL_REVISED_CATALOG' if stage=='REPAIR' else value['choice'],choice_reason=value['notes'] if protocol else value['reason'],uncovered=value['notes'] if protocol else selected['uncovered'],
            map_response_ordinal=row['ordinal'],map_response_sha256=sha(row['raw_response'].encode()),
            transformation='Exact explicit model choice/rows/owners; source witnesses never impose ownership. No host-selected catalog or owner.',
            lineage=dict(options=options,correction=state.get('correction'),raw_response_hashes=[sha(r['raw_response'].encode()) for r in state['calls']]),
            evidence_sha256=sha(raw(e)),request_hashes=[r['capacity']['request_sha256'] for r in state['calls']])
        exact(root/'MODEL_DECISION.json',decision);seal=read(root/'MODEL_SEAL.json') if (root/'MODEL_SEAL.json').exists() else dict(decision_sha256=sha(raw(decision)),sealed_at=time.time(),metric_scoring_started=False,R2_dispatch_started=False)
        require(seal['decision_sha256']==sha(raw(decision)),'QUALITY_MODEL_SEAL');exact(root/'MODEL_SEAL.json',seal)
        state.update(status='SEALED',catalog=c,chosen_k=c['k'],P0=decision,seal=seal);save(path,state)
    except Exception as exc:
        state.update(status='AMBIGUOUS' if any(r['status']=='RESERVED' for r in state['calls']) else 'CAPACITY_BLOCKED' if isinstance(exc,init.CapacityBlocked) else 'FAILED',failure=type(exc).__name__+': '+str(exc));save(path,state)
    return state

def prepare(descriptor,study,init_state,spec,*,runtime_root=None):
    """The real B consumer seals this initializer-only P0. No R2 manifest."""
    from .receiver import invoke
    root=Path(study)/'prepared';d=read(descriptor);decision=init_state['P0']
    require(init_state['status']=='SEALED' and sha(raw(decision))==init_state['seal']['decision_sha256'],'QUALITY_BIND_SEALED_MODEL')
    cfg=copy.deepcopy(read(Path(descriptor).parent/d['roles']['context'])['configuration']);cfg.update(num_services=decision['chosen_k'],service_ids=[s['id'] for s in decision['catalog']['catalog']])
    if (root/'consumer/bind.json').exists():
        require(read(root/'consumer/configuration.json')==cfg and read(root/'consumer/assignment.json')==decision['assignment'],'QUALITY_SAVED_BIND_ARGUMENTS')
        require(read(root/'consumer/bind-receipt.json')['output_sha256']==sha((root/'consumer/bind.json').read_bytes()),'QUALITY_SAVED_BIND_BYTES');bound=read(root/'consumer/bind.json')
    else:bound,_=invoke(descriptor,root/'consumer','bind',runtime_root=runtime_root,configuration=cfg,assignment=decision['assignment'])
    state=bound['snapshot']['input']['original']['parent']
    p0=dict(project=d['subject_id'],arm='MODEL_P0',k=decision['chosen_k'],validated_state=state,validated_configuration=cfg,catalog=decision['catalog']['catalog'],origin=decision['source'],
        lineage=dict(initializer_seal=init_state['seal'],descriptor_sha256=sha(Path(descriptor).read_bytes()),source_witness_rows=decision['catalog']['source_witness_rows']))
    p0['record_hash']=sha(raw(p0));exact(root/'pair_data/P0.jsonl',p0);exact(root/'P0_SEAL.json',dict(P0_sha256=sha(raw(p0)),model_decision_sha256=sha(raw(decision)),state_id=state['state_id']))
    return p0
