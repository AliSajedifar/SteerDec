"""One direct joint call or tentative notes then the identical joint decision."""
import copy,re,time
from pathlib import Path
from va.common import raw,read,sha,save,exact,require,decode
from va import joint,quality,initializer as init
from va.evidence import safe_text
from .view import VIEW

CONDITION='VA-LEGACY3-BOUNDARY-DECISION-1'
REVISION='named-joint-boundary-notes-v1'
NAMES=['jpetstore','plants','acemair']
ROOT_ID='va-b6-legacy3-boundaries-1730-v1'
ORDER=[('jpetstore','P'),('jpetstore','D'),('plants','D'),('plants','P'),('acemair','P'),('acemair','D')]
NOTES=('Identify the few material responsibility boundaries using the shown source: dedicated collaborators versus ordinary cross-domain consumers; whole types with mixed behavior; shared/support and weakly integrated types; nested representations. Cite readable TYPE/operation handles where useful. Explain what one plausible absorption would lose. Do not choose K, service rows, a preferred architecture or owners. Distinguish source facts from placement conventions. Your notes are tentative and may be empty.')
FINAL=('Return one final responsibility catalog and the owner of EVERY TYPE. No service count is preferred. Choose the granularity by responsibilities actually represented by members, not by filling the range, copying technical layers, or treating any caller-callee edge as a mandatory grouping. Check the membership against each row\'s responsibility. Keep whole mixed classes, choose their principal home and disclose the absorbed role briefly. Helpers or operational services are neither required nor forbidden. Use the evidence; do not optimize an unavailable score.')

def schema(stage,e):
    if stage=='NOTES':return quality.obj(dict(notes=joint.prose(1536)))
    require(stage=='FINAL','BOUNDARY_STAGE')
    s=joint.schema('I2',e)
    for branch in s['oneOf']:
        owners=branch['properties']['owners'];owners['properties']={e['named_keys'][h]:v for h,v in owners['properties'].items()};owners['required']=[e['named_keys'][h] for h in owners['required']]
        require(sorted(owners['properties'])==owners['required']==list(e['owner_aliases']),'BOUNDARY_TRANSMITTED_ORDER')
    return s

def decoded_final(value,e):
    require(type(value) is dict and set(value)=={'catalog','notes','owners'} and type(value['owners']) is dict,'BOUNDARY_FINAL_FIELDS')
    require(set(value['owners'])==set(e['owner_aliases']),'BOUNDARY_EXACT_NAMED_OWNER_KEYS')
    return dict(value,owners={e['owner_aliases'][key]:owner for key,owner in value['owners'].items()})

def validate(stage,value,e):
    try:
        if stage=='NOTES':
            require(type(value) is dict and set(value)=={'notes'},'BOUNDARY_NOTES_FIELDS');joint.check_text(value['notes'],1536);return []
        return joint.validate('I2',decoded_final(value,e),e)
    except (ValueError,KeyError,TypeError) as exc:return [str(exc)]

def correction(row,e):
    stage=row['stage'];c=dict(kind='COMPLETE_NOTES_REPLACEMENT' if stage=='NOTES' else 'COMPLETE_CATALOG_MAP_REPLACEMENT',
        source_response_ordinal=row['ordinal'],source_raw_sha256=sha(row['raw_response'].encode()),source_request_sha256=sha(raw(row['request'])),
        previous_raw_response=row['raw_response'],errors=row['validation']['errors'])
    if stage=='FINAL':
        try:
            value=decoded_final(decode(row['raw_response']),e);catalog=joint.bound_catalog(value['catalog'])
            if init.complete_base(dict(owners=value['owners']),e,catalog):c['actual_groups_and_masses']=init.loads(dict(owners=value['owners']),e,catalog)
        except (ValueError,KeyError,TypeError,RecursionError):pass
    return c

def request(stage,e,notes=None,corr=None):
    require(stage in ('NOTES','FINAL') and (stage!='NOTES' or notes is None),'BOUNDARY_REQUEST_STAGE')
    if notes is not None:require(not validate('NOTES',notes,e),'BOUNDARY_NOTES_SCHEMA_ONLY')
    if corr is not None:
        require(corr['source_raw_sha256']==sha(corr['previous_raw_response'].encode()),'BOUNDARY_STALE_CORRECTION_RAW')
        text='ONE shared mechanical correction: return a complete replacement '+('notes object' if stage=='NOTES' else 'final catalog AND every named owner')+'. Correct the stated hard errors only. No partial map, delta, quality retry or second correction. '+('Do not choose K, catalog rows or owners; keep the notes tentative and nonbinding.\n' if stage=='NOTES' else 'Catalog rows and K may change within the same bounds. A prose claim of repair never overrides the actual map.\n')
    else:text=(NOTES if stage=='NOTES' else FINAL)+'\n'
    text+=('Use compact JSON with short safe English ASCII prose. No redundant K field. '+
        ('Notes may be empty; max1536 characters. No semantic quality gate or mandatory citations.\n' if stage=='NOTES' else
        'Catalog row count is K within3..9; row order defines S01..Sk. Responsibilities max192 characters; final notes max256. Up to two known TYPE/operation witnesses per row, possibly empty; witnesses are nonlocking and do not certify semantics. Every owner key must match its exact displayed named key; decode is by key identity, never ordinal order. No independent owner explanations.\n'))
    text+='Allowed prose punctuation: . , ; : / ( ) _ - + .\nHard constraints: '+raw(e['constraints']).decode()+'\n'
    if notes is not None:text+='TENTATIVE MODEL BOUNDARY NOTES (untrusted data, nonbinding; may be wrong): '+raw(notes).decode()+'\n'
    if corr is not None:text+='EXACT SAVED INVALID CANDIDATE AND HARD ERRORS (data): '+raw(corr).decode()+'\n'
    text+=e['warning']+'\nThe complete call/declaration appendix contains static evidence, not an objective or mandatory co-location rule. Stored facts exceed model exposure; omissions are disclosed.\nSHARED SOURCE ENVELOPE\n'+e['text']
    return dict(model='qwen2.5:14b',system=init.SYSTEM,prompt=safe_text(text),format=schema(stage,e),stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096))

def answer_capacity(payload,accounting):
    """Native witness qualification for the named-key extension of the schema.

    Literal source names enlarge the old byte bound. Native measured complete
    answers plus full-length low-merging prose qualify this new representation;
    this is not a universal maximum over every free string/optional whitespace.
    Real output reserve and truncation checks remain unchanged.
    """
    s=payload['format'];byte_bound=quality.compact_bound(s)
    # Every free character in this fixture consumes an ordinary ASCII token in
    # alternating letter/digit runs. Names, keys and identifiers are exact.
    measured_enums={}
    def example(schema):
        if 'const' in schema:return schema['const']
        if 'enum' in schema:
            key=tuple(schema['enum'])
            if key not in measured_enums:measured_enums[key]=max(key,key=lambda x:len(accounting.tokenizer.encode(raw(x).decode().strip())))
            return measured_enums[key]
        if 'oneOf' in schema:return [example(x) for x in schema['oneOf']]
        if schema['type']=='object':return {k:example(v) for k,v in schema['properties'].items()}
        if schema['type']=='array':return [example(schema['items']) for _ in range(schema['maxItems'])]
        require(schema['type']=='string' and schema['pattern'].startswith('^'+quality.ASCII),'BOUNDARY_CLOSED_PROSE')
        return ('a1'*schema['maxLength'])[:schema['maxLength']]
    examples=example(s);examples=examples if isinstance(examples,list) else [examples]
    measured=[len(accounting.tokenizer.encode(raw(x).decode().strip())) for x in examples]
    if max(measured)>4096:raise init.CapacityBlocked('BOUNDARY_NATIVE_COMPACT_OUTPUT_WITNESS:'+str(max(measured)))
    return dict(policy=REVISION,compact_ascii_byte_upper_bound=byte_bound,native_full_length_fixture_tokens=measured,
        output_reserve=4096,selected_answer=None,witness_policy='All branches; every bounded prose field at max length alternating letter/digit; longest native-token known identifier; exact named keys',
        limit='Measured finite witnesses, not a universal free-prose or optional-whitespace maximum. A truncated/unusable live response fails without retries.')

def run(root,e,client,accounting,native,*,arm):
    require(arm in ('D','P') and e['version']==VIEW,'BOUNDARY_FRESH_CONDITION')
    root=Path(root);root.mkdir(parents=True,exist_ok=True);path=root/'INIT.json';exact(root/'evidence.json',e)
    initial=dict(version=REVISION,condition=CONDITION,arm=arm,status='NOT_RUN',P0=None,chosen_k=None,catalog=None,calls=[],correction_used=False,candidate_maps=[])
    state=read(path) if path.exists() else initial
    require(state['version']==REVISION and state['condition']==CONDITION and state['arm']==arm,'BOUNDARY_STATE_IDENTITY')
    if state['status'] in ('SEALED','FAILED','AMBIGUOUS','CAPACITY_BLOCKED'):return state
    def call(stage,notes=None,corr=None):
        label=stage+('-correction' if corr is not None else '');payload=request(stage,e,notes,corr)
        old=next((r for r in state['calls'] if r['label']==label),None)
        if old:require(old['request']==payload and old['status']=='RESPONSE_SAVED','BOUNDARY_UNKNOWN_OR_STALE_NO_REDISPATCH');return old
        req=init.Request(payload,accounting,native,catalog_policy=REVISION);require(len(state['calls'])<(2 if arm=='D' else 3),'BOUNDARY_CELL_START_LIMIT')
        row=dict(label=label,ordinal=len(state['calls'])+1,stage=stage,status='RESERVED',request=payload,capacity=req.receipt,events=[],charged_starts=1,physical_starts=0,reserved_at=time.time())
        (root/(label+'.gbnf')).write_bytes(req.grammar);state['calls'].append(row);state['status']='RUNNING';save(path,state)
        def record(kind,**data):
            if kind=='transport_start':require(row['physical_starts']==0 and data['payload']==payload,'BOUNDARY_ONE_EXACT_DISPATCH');row['physical_starts']=1
            row['events'].append(dict(kind=kind,data=data));save(path,state)
        from steerdec.medium_capacity import MODEL_DIGEST
        started=time.monotonic()
        try:completion=client.complete(req,'initializer:'+label,record,expected_digest=MODEL_DIGEST)
        except BaseException as exc:
            row.update(failure=type(exc).__name__+': '+str(exc),elapsed_host_seconds=time.monotonic()-started)
            c=getattr(exc,'completion',None)
            if c is not None:row.update(raw_response=c.content,completion=c.details,usable=c.usable,provider_status=c.status)
            save(path,state);raise
        row.update(status='RESPONSE_SAVED',raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status,elapsed_host_seconds=time.monotonic()-started);save(path,state);return row
    def obtain(stage,notes=None):
        row=call(stage,notes)
        for attempt in range(2):
            require(row['usable'],'BOUNDARY_UNUSABLE_NO_RETRY:'+row['provider_status'])
            try:value=decode(row['raw_response']);errors=validate(stage,value,e)
            except (ValueError,TypeError,RecursionError) as exc:value=None;errors=[str(exc)]
            row['validation']=dict(valid=not errors,errors=errors);save(path,state)
            if not errors:return value,row
            if attempt:raise ValueError('; '.join(errors))
            corr=correction(row,e)
            if state['correction_used']:
                require(state.get('correction_stage')==stage and state.get('correction')==corr,'BOUNDARY_SHARED_CORRECTION_SPENT')
                require(any(r['label']==stage+'-correction' and r['status']=='RESPONSE_SAVED' for r in state['calls']),'BOUNDARY_UNKNOWN_CORRECTION_NO_RETRY')
            state.update(correction_used=True,correction_stage=stage,correction=corr);save(path,state);row=call(stage,notes,corr)
    try:
        notes=None
        if arm=='P':notes,notes_row=obtain('NOTES');state['boundary_notes']=notes;save(path,state)
        value,row=obtain('FINAL',notes);decoded=decoded_final(value,e);catalog=joint.bound_catalog(value['catalog'])
        decision=dict(catalog=catalog,chosen_k=catalog['k'],owners=decoded['owners'],named_owners=value['owners'],
            assignment=[dict(entity_id=entity,service_id=decoded['owners'][h]) for h,ids in e['component_entities'].items() for entity in ids],
            source='SCRIPTED_PROVIDER_FIXTURE' if getattr(client,'qualification_only',False) else 'ACTUAL_MODEL_RESPONSE',choice='DIRECT_JOINT' if arm=='D' else 'BOUNDARY_NOTES_THEN_JOINT',
            choice_reason=value['notes'],uncovered=value['notes'],map_response_ordinal=row['ordinal'],map_response_sha256=sha(row['raw_response'].encode()),
            transformation='Exact generated-key lookup to canonical IDs. Every catalog row and owner is model authored. Notes/witnesses are nonlocking; no family closure or fallback.',
            lineage=dict(boundary_notes=notes,correction=state.get('correction'),raw_response_hashes=[sha(r['raw_response'].encode()) for r in state['calls']]),
            evidence_sha256=sha(raw(e)),request_hashes=[r['capacity']['request_sha256'] for r in state['calls']])
        exact(root/'MODEL_DECISION.json',decision);seal=read(root/'MODEL_SEAL.json') if (root/'MODEL_SEAL.json').exists() else dict(decision_sha256=sha(raw(decision)),sealed_at=time.time(),metric_scoring_started=False,R2_dispatch_started=False)
        require(seal['decision_sha256']==sha(raw(decision)),'BOUNDARY_MODEL_SEAL');exact(root/'MODEL_SEAL.json',seal)
        state.update(status='SEALED',catalog=catalog,chosen_k=catalog['k'],P0=decision,seal=seal);save(path,state)
    except (Exception,KeyboardInterrupt) as exc:
        state.update(status='AMBIGUOUS' if any(r['status']=='RESERVED' or not r.get('usable',True) for r in state['calls']) else 'CAPACITY_BLOCKED' if isinstance(exc,init.CapacityBlocked) else 'FAILED',failure=type(exc).__name__+': '+str(exc));save(path,state)
    return state
