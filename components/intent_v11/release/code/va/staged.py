"""One global model catalog, a frozen disjoint cover, one shared correction."""
import time
from .common import read,raw,sha,save,exact,decode,require
from . import initializer as init,catalog_anchor as anchor,oneway
from .staged_view import VIEW,CONDITION,REVISION

RECIPE='all-type-header-first-selected-method-first-selected-outgoing-type-v1'
POLICY=('Global overview selects each complete bounded-card header, first selected method and first selected '
        'outgoing typed relation, when present. All other previously bounded evidence is presented in its '
        'ownership batch only. Original evidence and bounded cards remain stored. No learned summaries or retrieval. '
        'Transport batches and canonical handle order carry no responsibility or service meaning.')

def overview(e):
    from . import full_tables,budgeted_history
    if e['version'] in (full_tables.VIEW,budgeted_history.VIEW):return full_tables.overview(e)
    import re
    groups={};ledger={}
    for h,card in e['cards'].items():
        lines=card.splitlines()
        m=re.fullmatch(re.escape(h)+r' mass=(\d+) (.+) \(([^;]+); ([^;]+); (.+)/([^/]+)\)',lines[0])
        require(m is not None and ' | ' not in lines[0],'STAGED_OVERVIEW_HEADER')
        mass,name,kind,module,directory,file_line=m.groups()
        selected=[h+' mass='+mass+' '+name+' ('+kind+'; '+file_line+')'];fields=[]
        for field in ('methods','typed_out'):
            line=next((x for x in lines if x.startswith(field+': ')),None)
            if line is not None:
                selected.append(line.split('; ',1)[0]);fields.append(field)
        groups.setdefault((module,directory),[]).append('\n'.join(selected))
        ledger[h]=dict(header='complete',synopsis_fields=fields,
            selected_record_indices={k:e['exposure'][h]['selected_records'][k][:1] for k in fields},
            remaining='Original detailed bounded card in the fixed ownership batch; all omitted source in original store.')
    text='\n\n'.join('MODULE '+m+'; SOURCE DIRECTORY '+d+' (each filename below is relative to this literal directory; not a service)\n'+'\n\n'.join(rows) for (m,d),rows in sorted(groups.items()))
    return text,ledger

def plan(e,batches):
    from . import full_tables,budgeted_history
    modern=e['version'] in (full_tables.VIEW,budgeted_history.VIEW)
    revision,view,condition=(budgeted_history.REVISION,budgeted_history.VIEW,budgeted_history.CONDITION) if e['version']==budgeted_history.VIEW else (full_tables.REVISION,full_tables.VIEW,full_tables.CONDITION) if modern else (REVISION,VIEW,CONDITION)
    require(type(batches) is int and 1<=batches<=(24 if modern else 8),'STAGED_BATCH_LIMIT')
    keys=list(e['components']);require(len(keys)>=batches,'EMPTY_BATCH')
    # Contiguous deterministic slices of the exact canonical axis. No source,
    # ownership, metric or architecture labels participate in this partition.
    groups=[keys[i*len(keys)//batches:(i+1)*len(keys)//batches] for i in range(batches)]
    text,exposure=overview(e)
    result=dict(version=revision,view=view,condition=condition,descriptor_sha256=e['descriptor_sha256'],
        component_axis_sha256=sha(raw(e['components'])),cards_sha256=sha(raw(e['cards'])),overview_sha256=sha(text.encode()),
        recipe=RECIPE,policy=POLICY,batches=groups,B=batches,initializer_starts=batches+2,R2_starts=45,total_starts=batches+47,
        ordering='Ascending canonical component ID; balanced contiguous transport slices, never service boundaries.',
        stage_exposure=dict(I1='Same complete global overview',ownership='Same global overview and model catalog/anchors; all explicit assigned/UNASSIGNED ledger rows and exact partial loads; entire selected batch bounded cards',
            correction='Same global overview and saved complete map loads, or same failed stage evidence for replacement; one shared allowance'),
        overview_exposure=exposure)
    if modern:
        result.update(recipe='all-type-qualified-header-first-selected-method-v2',policy='All type identities/names/kinds/masses plus first selected method in global overview; other bounded selected facts and source coordinates in the exact ownership batch. Complete original store retained. Explicit changed selection and presentation; not identical sampling.')
    validate_plan(result,e);return result

def validate_plan(p,e):
    keys=list(e['components']);groups=p['batches'];flat=[x for g in groups for x in g]
    from . import full_tables,budgeted_history
    modern=e['version'] in (full_tables.VIEW,budgeted_history.VIEW)
    revision,view,condition=(budgeted_history.REVISION,budgeted_history.VIEW,budgeted_history.CONDITION) if e['version']==budgeted_history.VIEW else (full_tables.REVISION,full_tables.VIEW,full_tables.CONDITION) if modern else (REVISION,VIEW,CONDITION)
    require(p['version']==revision and p['view']==view and p['condition']==condition,'STAGED_PLAN_VERSION')
    require(type(p['B']) is int and 1<=p['B']<=(24 if modern else 8) and len(groups)==p['B'] and all(groups),'STAGED_PLAN_BATCHES')
    require(flat==keys and len(flat)==len(set(flat)),'EXACT_DISJOINT_ORDERED_COVER')
    require(p['descriptor_sha256']==e['descriptor_sha256'] and p['component_axis_sha256']==sha(raw(e['components']))
        and p['cards_sha256']==sha(raw(e['cards'])) and p['overview_sha256']==sha(overview(e)[0].encode()),'STAGED_PLAN_EVIDENCE_BINDING')
    require((p['initializer_starts'],p['R2_starts'],p['total_starts'])==(p['B']+2,45,p['B']+47),'STAGED_BUDGET')

def partial_errors(value,e,c,keys):
    if type(value) is not dict or set(value)!={'owners'} or type(value['owners']) is not dict:return ['Expected one explicit owners object for this batch']
    m=value['owners'];errors=[]
    if set(m)!=set(keys):errors.append('Batch ownership keys must equal the exact requested set; missing/foreign keys are invalid')
    services={r['id'] for r in c['catalog']}
    if any(type(s) is not str or s not in services for s in m.values()):errors.append('Unknown owner service')
    for h,s in c['initialization_anchors'].items():
        if h in m and m[h]!=s:errors.append('Model anchor mismatch: '+h)
    return errors

def request(e,p,stage,catalog=None,ledger=None,correction=None):
    """Only this stage's requested owner keys occur in its output language."""
    validate_plan(p,e);ledger={} if ledger is None else ledger
    require(set(ledger)<=set(e['components']),'FOREIGN_PARTIAL_LEDGER')
    text,_=overview(e);selected=[]
    from . import full_tables,budgeted_history,oneway_tree
    modern=e['version'] in (full_tables.VIEW,budgeted_history.VIEW)
    if stage=='I1':
        schema=anchor.schema(e)
        instructions='I1: Choose one global responsibility catalog with '+str(e['constraints']['k_min'])+'..'+str(e['constraints']['k_max'])+' rows. Return only {catalog:[{anchor,responsibility,name?},...]}; no k or service IDs. '+anchor.INSTRUCTIONS
    elif stage=='COMPLETE':
        require(correction is not None,'COMPLETE_STAGE_IS_CORRECTION_ONLY')
        if p['condition']==budgeted_history.CONDITION:
            from .large_repair import payload
            return payload(e,catalog,{'owners':ledger},correction)
        # Reuse exactly the maintained exclusive delta/one-way instruction and
        # native language, but expose the explicitly selected global overview.
        if modern and correction['kind']==oneway_tree.KIND:
            return oneway_tree.request(e,catalog,{'owners':ledger},correction['proof'])
        payload=init.request('I2',dict(e,version='bounded-readable-v1',text=text),catalog,correction,condition=oneway.CONDITION)
        payload['prompt']=p['condition']+' complete-map correction. '+p['policy']+'\n'+payload['prompt']
        return payload
    else:
        require(stage.startswith('B') and stage[1:].isdigit(),'STAGED_STAGE')
        i=int(stage[1:])-1;require(0<=i<p['B'],'STAGED_BATCH_INDEX');selected=p['batches'][i]
        schema=init.map_schema(dict(e,components={h:e['components'][h] for h in selected}),catalog)
        instructions=('Ownership batch '+str(i+1)+'/'+str(p['B'])+': explicitly assign exactly the requested keys to ANY global catalog service. '
            'Use responsibilities and detailed evidence, not key proximity, batch boundaries, source families or a final-service catch-all. '
            'All anchors in this batch must be explicitly returned with their model-chosen owner; the host never inserts or overwrites an owner. '
            'All other owners are your choice. Return only {owners:{handle:service,...}}. Partial ledgers are not P0s.\n'
            'Requested keys: '+raw(selected).decode())
    if correction is not None:
        require(correction['kind']=='FULL_REPLACEMENT','STAGED_REPLACEMENT_KIND')
        instructions=('ONE MECHANICAL CORRECTION ONLY: replace the failed '+stage+' reply with the exact requested '
            +('catalog-only object with distinct model-chosen anchors.' if stage=='I1' else 'owners object for exactly these batch keys: '+raw(selected).decode())
            +' No metric or quality feedback. Do not output a delta or change previously accepted batches. The unusable prior raw reply stays in audit; validation errors follow.\n'+raw(correction['errors']).decode())
    if catalog is not None:
        instructions+='\nGlobal accepted model catalog: '+raw({k:catalog[k] for k in ('k','catalog')}).decode()
        instructions+='\nModel anchor owners (initialization only, provenance after P0): '+raw(catalog['initialization_anchors']).decode()
        owners={h:ledger.get(h,'UNASSIGNED') for h in e['components']}
        sizes={s['id']:sum(e['masses'][h] for h,v in ledger.items() if v==s['id']) for s in catalog['catalog']}
        if modern:
            groups={s:[] for s in [*sizes,'UNASSIGNED']}
            for h,s in owners.items():groups[s].append(int(h[1:])-1)
            instructions+='\nComplete current owner ledger by service (numbers are handle index: T plus index+1 padded4; every type occurs once; UNASSIGNED has no owner): '+raw(groups).decode()
        else:instructions+='\nCurrent model ledger (UNASSIGNED has no owner): '+raw(owners).decode()
        instructions+='\nExact assigned partial loads; not final validity: '+raw(sizes).decode()
    prompt=(instructions+'\n'+p['policy']+'\nHard constraints: '+raw(e['constraints']).decode()
        +'\nCompact JSON only. Catalog name <=48 and responsibility <=192 characters (prose guidance).\n'
        +e['warning']+'\nGLOBAL OVERVIEW (all types)\n'+text)
    if selected:
        prompt+='\nDETAILED BOUNDED CARDS FOR THIS BATCH\n'+(__import__('va.prefix_view',fromlist=['render_text']).render_text('\n\n'.join(e['cards'][h] for h in selected)) if modern else '\n\n'.join(e['cards'][h] for h in selected))
    from .evidence import safe_text
    return dict(model='qwen2.5:14b',system=init.SYSTEM,prompt=safe_text(prompt),format=schema,stream=False,truncate=False,shift=False,
        keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096))

def run(root,e,client,accounting,native,*,mode,condition,stage_plan):
    from . import full_tables,budgeted_history,oneway_tree
    require(mode=='live_model' and condition in (CONDITION,full_tables.CONDITION,budgeted_history.CONDITION) and condition==stage_plan['condition'],'STAGED_FRESH_MODEL_ONLY');validate_plan(stage_plan,e)
    modern=condition in (full_tables.CONDITION,budgeted_history.CONDITION)
    root.mkdir(parents=True,exist_ok=True);path=root/'INIT.json';exact(root/'evidence.json',e);exact(root/'STAGED_PLAN.json',stage_plan)
    state=read(path) if path.exists() else dict(version=stage_plan['version'],condition=condition,mode=mode,status='NOT_RUN',chosen_k=None,
        P0=None,catalog=None,candidate_k=None,candidate_maps=[],correction_used=False,calls=[],accepted_batches=[],partial_owners={},stage_plan=stage_plan)
    require(state['stage_plan']==stage_plan,'STAGED_PLAN_CHANGED')
    if state['status'] in ('SEALED','FAILED','AMBIGUOUS','CAPACITY_BLOCKED'):return state
    def call(stage,c=None,ledger=None,corr=None,prepared=None):
        label=stage+('-correction' if corr else '')
        old=next((r for r in state['calls'] if r['label']==label),None)
        payload=request(e,stage_plan,stage,c,ledger,corr)
        if old:
            require(old['request']==payload,'STAGED_REOPEN_REQUEST_CHANGED')
            require(old['status']=='RESPONSE_SAVED','AMBIGUOUS_RESERVED_INITIALIZER_NO_REPLAY');return old
        req=prepared or init.Request(payload,accounting,native,repair_proof=corr.get('proof') if corr and corr['kind'] in (oneway.KIND,oneway_tree.KIND) else None)
        require(req.payload==payload,'STAGED_PREPARED_REQUEST_BINDING')
        require(len(state['calls'])<stage_plan['initializer_starts'],'STAGED_START_LIMIT')
        row=dict(label=label,ordinal=len(state['calls'])+1,stage=stage,status='RESERVED',request=payload,capacity=req.receipt,
            events=[],charged_starts=1,reserved_at=time.time(),physical_starts=0)
        (root/(label+'.gbnf')).write_bytes(req.grammar)
        state['calls'].append(row);state['status']='RUNNING';save(path,state)
        def record(kind,**data):
            if kind=='transport_start':
                require(row['physical_starts']==0 and data['payload']==payload,'ONE_EXACT_INITIALIZER_DISPATCH');row['physical_starts']=1
            row['events'].append(dict(kind=kind,data=data));save(path,state)
        from steerdec.medium_capacity import MODEL_DIGEST
        completion=client.complete(req,'initializer:'+label,record,expected_digest=MODEL_DIGEST)
        row.update(status='RESPONSE_SAVED',raw_response=completion.content,completion=completion.details,usable=completion.usable,provider_status=completion.status)
        save(path,state);return row
    def obtain(stage,c,ledger,validate):
        corr=None
        for attempt in range(2):
            row=call(stage,c,ledger,corr);value=None
            if not row['usable']:raise ValueError('Provider unusable: '+row['provider_status'])
            try:value=decode(row['raw_response']);errors=validate(value)
            except (ValueError,TypeError,KeyError,RecursionError) as exc:errors=[type(exc).__name__+': '+str(exc)]
            row['validation']=dict(valid=not errors,errors=errors);save(path,state)
            if not errors:return value,row
            if attempt or (state['correction_used'] and state.get('correction_stage')!=stage):raise ValueError('; '.join(errors))
            state.update(correction_used=True,correction_stage=stage)
            corr=dict(kind='FULL_REPLACEMENT',errors=errors,previous_raw_response=row['raw_response'])
            state['correction']=corr;save(path,state)
        raise AssertionError('unreachable')
    try:
        # Deterministic replay of saved responses only; reserved work is never
        # redispatched and a partial map never crosses the consumer boundary.
        value,row=obtain('I1',None,{},lambda v:anchor.validate(v,e));c=anchor.bind(value,e)
        state.update(catalog=c,candidate_k=c['k']);save(path,state)
        ledger={};state['accepted_batches']=[]
        for i,keys in enumerate(stage_plan['batches'],1):
            value,row=obtain('B'+str(i),c,ledger,lambda v:partial_errors(v,e,c,keys))
            require(not set(ledger)&set(value['owners']),'BATCH_OWNER_OVERWRITE')
            ledger.update(value['owners'])
            state['accepted_batches'].append(dict(batch=i,keys=keys,response_ordinal=row['ordinal'],response_sha256=sha(row['raw_response'].encode())))
            state['partial_owners']=dict(ledger);save(path,state)
        value=dict(owners=ledger);base=None;corr=None;errors=init.validate_map(value,e,c)
        state['candidate_maps'].append(dict(complete_map=value,valid=not errors,errors=errors,origin='EXACT_MODEL_BATCH_UNION'))
        save(path,state)
        if errors:
            if state['correction_used'] and state.get('correction_stage')!='COMPLETE':raise ValueError('; '.join(errors))
            base=value;corr=init.map_correction(base,e,c,errors,condition=oneway.CONDITION)
            if modern and corr['kind']==oneway.KIND:corr['kind']=oneway_tree.KIND
            prepared=None
            if condition==budgeted_history.CONDITION:
                from .large_repair import prepare
                saved=state.get('correction',{})
                if state.get('correction_stage')=='COMPLETE' and saved.get('_resource'):
                    require(saved['base_sha256']==sha(raw(base)),'STAGED_CORRECTION_BASE_CHANGED');corr=saved
                corr,prepared=prepare(e,c,base,corr,accounting,native,root/'native-correction')
            state.update(correction_used=True,correction_stage='COMPLETE',correction=corr);save(path,state)
            row=call('COMPLETE',c,ledger,corr,prepared)
            if not row['usable']:raise ValueError('Provider unusable: '+row['provider_status'])
            delta=decode(row['raw_response'])
            value=oneway_tree.apply(delta,base,e,c,corr['proof']) if corr['kind']==oneway_tree.KIND else oneway.apply(delta,base,e,c,corr['proof']) if corr['kind']==oneway.KIND else init.apply_delta(delta,base,e,c)
            errors=init.validate_map(value,e,c)
            row['validation']=dict(valid=not errors,errors=errors)
            row['applied_model_correction']=dict(raw_selection=delta,base_sha256=sha(raw(base)),overlay_sha256=sha(raw(value)),
                idempotent_entries=[h for h,s in delta.get('changes',{}).items() if base['owners'][h]==s])
            state['candidate_maps'].append(dict(complete_map=value,valid=not errors,errors=errors,origin='ATOMIC_MODEL_CORRECTION_ON_BATCH_UNION'))
            save(path,state)
            if errors:raise ValueError('; '.join(errors))
        require(init.complete_base(value,e,c),'COMPLETE_GLOBAL_MODEL_MAP_REQUIRED')
        assignment=[dict(entity_id=entity,service_id=value['owners'][h]) for h,entities in e['component_entities'].items() for entity in entities]
        decision=dict(catalog=c,assignment=assignment,chosen_k=c['k'],owners=value['owners'],
            source='SCRIPTED_PROVIDER_FIXTURE' if getattr(client,'qualification_only',False) else 'ACTUAL_MODEL_RESPONSE',
            map_response_ordinal=row['ordinal'],map_response_sha256=sha(row['raw_response'].encode()),
            transformation='Exact disjoint union of explicit model batch owners, then every explicit model correction atomically. No host-selected owner.',
            lineage=dict(stage_plan=stage_plan,accepted_batches=state['accepted_batches'],base=base,correction=corr,
                raw_response_hashes=[sha(r['raw_response'].encode()) for r in state['calls']]),
            evidence_sha256=sha(raw(e)),request_hashes=[r['capacity']['request_sha256'] for r in state['calls']])
        exact(root/'MODEL_DECISION.json',decision)
        seal=read(root/'MODEL_SEAL.json') if (root/'MODEL_SEAL.json').exists() else dict(decision_sha256=sha(raw(decision)),sealed_at=time.time(),metric_scoring_started=False,R2_dispatch_started=False)
        require(seal['decision_sha256']==sha(raw(decision)),'MODEL_DECISION_SEAL_CHANGED');exact(root/'MODEL_SEAL.json',seal)
        state.update(status='SEALED',chosen_k=c['k'],P0=decision,seal=seal);save(path,state)
    except Exception as exc:
        state.update(status='AMBIGUOUS' if any(r['status']=='RESERVED' for r in state['calls']) else 'CAPACITY_BLOCKED' if isinstance(exc,init.CapacityBlocked) else 'FAILED',failure=type(exc).__name__+': '+str(exc));save(path,state)
    return state
