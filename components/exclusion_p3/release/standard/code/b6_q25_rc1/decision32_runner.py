"""Six fixed, fresh ownership constructions conditioned on authenticated Task31 catalogs."""
import json
import time
import traceback
import uuid
import zipfile
from pathlib import Path
from .binding import HERE,raw,sha,read,require,verify_code,authenticate_input
from . import decision32 as d, occupied31 as o, practical30 as p, paged_io as io
from . import adapter, stability as s, paged_evidence as old
from .occupied31_export import verify_archive

SUBJECTS=('jpetstore','daytrader','sismics-docs')
AUDIT_SHA='c40159fbc206a5d8fecac0a18226880e032813d58978f295121cbf65864a73c4'
AUDIT_BYTES=29929631

def source(path):
    path=Path(path)
    require(path.stat().st_size==AUDIT_BYTES and sha(path.read_bytes())==AUDIT_SHA,'TASK31_AUDIT_IDENTITY')
    verify_archive(path)
    return zipfile.ZipFile(path)

def get(z,n): return json.loads(z.read(n))

def recorded_pages(z,cid,e,oldview,seed):
    """Reconstruct Task31 recorded states, including commits whose original HTTP stayed in Task30."""
    prefix='candidates/'+cid+'/calls/'
    labels=sorted(n[:-len('/COMMIT.json')] for n in z.namelist() if n.startswith(prefix) and n.endswith('/COMMIT.json'))
    require(labels,'RECORDED_PAGES_REQUIRED')
    parent=o.initial(get(z,'candidates/'+cid+'/CATALOG.json')['catalog'],e);rows=[]
    for label in labels:
        commit=get(z,label+'/COMMIT.json');q=o.question(parent,e,len(commit['action']))
        require(commit['parent_sha256']==sha(raw(parent)),'RECORDED_PARENT_IDENTITY')
        payload,_=old.owner_request(oldview,parent,q,seed)
        require(sha(raw(payload))==commit['request_sha256'],'RECORDED_PROMPT_RECONSTRUCTION')
        live=label+'/RECEIVED.json' in z.namelist()
        literal=get(z,label+'/RECEIVED.json')['content'] if live else raw(commit['action']).decode().strip()
        rows.append(dict(label=label,parent=parent,question=q,payload=payload,literal=literal,
            literal_scope='CAPTURED_LITERAL' if live else 'CANONICAL_SERIALIZATION_OF_AUTHENTICATED_COMMITTED_DELTA',commit=commit))
        parent=o.apply(parent,e,q,commit['action'],commit['parent_sha256'])
        require(commit['child_sha256']==sha(raw(parent)),'RECORDED_CHILD_IDENTITY')
    return rows

def diagnostics(z,views,evidence,accounting,native,store):
    """Fixed first/largest recorded pages only; zero model calls or destination search."""
    rows=[]
    for name in SUBJECTS:
        oldview=old.prepare(evidence[name])
        for candidate,seed in p.SEEDS.items():
            cid=name+'__'+candidate
            recorded=recorded_pages(z,cid,evidence[name],oldview,seed)
            chosen={r['label']:r for r in [recorded[0],max(recorded,key=lambda r:len(raw(r['payload'])))]}
            for label,saved in chosen.items():
                parent=saved['parent'];q=saved['question'];oldpayload=saved['payload']
                newpayload,exposure=d.owner_request(views[name],parent,q,seed)
                d.check_page(views[name],parent,q,newpayload,exposure,seed)
                row=dict(cell_id=cid,source_label=label,parent_sha256=sha(raw(parent)),
                         old=io.measure(oldpayload,accounting),new=io.measure(newpayload,accounting),
                         recorded_literal_scope=saved['literal_scope'])
                # Same literal language, measured actual pinned tokens, never an estimated token ratio.
                grammar,_=native.compile_shape(newpayload['format'])
                require(native.accepts(grammar,saved['literal']),'RECORDED_NATIVE_LITERAL_LANGUAGE')
                rows.append(row)
                store.put('diagnostic-examples/'+cid+'/'+label.split('/')[-1]+'.json',
                    dict(parent=parent,question=q,old_request=oldpayload,new_request=newpayload,measurement=row),True)
    result=dict(status='PASS',new_model_starts=0,tokenizer_identity=accounting.identity,rows=rows,
                expansions=sum(r['new']['input_tokens']>r['old']['input_tokens'] for r in rows))
    store.put('PROMPT_DIAGNOSTICS.json',result,True)
    return result

def run(work,durable,audit,mode='run',resume=False):
    code=verify_code();work=Path(work);durable=Path(durable)
    require(work.resolve()!=durable.resolve(),'DISTINCT_OUTPUT_ROOTS')
    require(mode in ('plan','run'),'TASK32_MODE')
    store=s.Store(work,durable)
    if resume:
        state=store.get('CAMPAIGN.json')
        require(state['source']==code and state['profile']==d.PROFILE,'RESUME_EDITION_OR_SCOPE')
        if state['status']=='COMPLETE':return inspect(work)
    else:
        require(not work.exists() and not (durable/'CAMPAIGN.json').exists(),'FRESH_OUTPUT_REQUIRED')
        state=dict(profile=d.PROFILE,source=code,status='PREPARING',candidates={},cells={},selections={},
                   reservations=[],binds=[],evaluations=[],endpoint_limit=6,generation_envelope=752,
                   started=time.time(),CPU_ownership_optimizer=0,R2_starts=0,catalog_starts=0,
                   historical_catalogs=6,historical_owner_pages_replayed=0,resources_released=False)
    save=lambda:store.put('CAMPAIGN.json',state)
    store.put('METHOD.json',read(HERE/'DECISION32_METHOD.json'),True)
    store.bytes('EDITION.json',(HERE/'EDITION.json').read_bytes(),True)
    store.put('SEMANTIC_CONTRACT.json',d.CONTRACT,True);save()
    resources=None
    try:
        with source(audit) as z:
            evidence={};views={};catalogs={}
            bindings=read(HERE/'DECISION32_INPUTS.json')
            for name in SUBJECTS:
                e,item=authenticate_input(name);s.supported(e);v,sidecar=d.prepare(e)
                require(len(e['components'])==dict(jpetstore=26,daytrader=118,**{'sismics-docs':232})[name],'POPULATION_CHANGED')
                evidence[name]=e;views[name]=v
                for n,value in [('AUTHENTICATED',item),('EVIDENCE',e),('VIEW',v),('SIDECAR',sidecar)]:
                    store.put('inputs/'+name+'/'+n+'.json',value,True)
                for candidate in p.SEEDS:
                    cid=name+'__'+candidate;member='candidates/'+cid+'/CATALOG.json'
                    cat=get(z,member)
                    require(sha(z.read(member))==bindings['catalog_sha256'][cid],'TASK31_CATALOG_BINDING')
                    require(cat==bindings['catalogs'][cid],'TASK31_CATALOG_VALUES')
                    catalogs[cid]=cat
                    store.put('catalogs/'+cid+'.json',dict(cat,source_archive_sha256=AUDIT_SHA,member=member),True)
            resources,model_guard,accounting,client,oldnative,identity=adapter.provider(
                work.parent/(work.name+'-runtime-cache'),work/'infrastructure'/uuid.uuid4().hex)
            require(client.settings.max_retries==0,'NO_HIDDEN_RETRY');state['resources_released']=False
            native=io.Native(accounting,oldnative.converter)
            store.put('runtime-starts/'+uuid.uuid4().hex+'.json',identity,True)
            store.put('TOKENIZER.json',dict(identity=accounting.identity,calibrations=accounting.calibrations),True)
            if not store.exists('PROMPT_DIAGNOSTICS.json'):
                diagnostics(z,views,evidence,accounting,native,store)
            else:require(store.get('PROMPT_DIAGNOSTICS.json')['tokenizer_identity']==accounting.identity,'DIAGNOSTIC_TOKENIZER_CHANGED')
        state['status']='PLAN_READY';save()
        if mode=='plan':return inspect(work)
        state['status']='RUNNING';save()
        def reserve(cell,kind,rid,population,unresolved):
            verify_code()
            require(kind=='owners' and 0<unresolved<=population,'NO_CATALOG_OR_NONPROGRESS_START')
            rows=[r for r in state['reservations'] if r['cell_id']==cell['cell_id']]
            require(rid not in {r['request_id'] for r in state['reservations']},'UNKNOWN_RESERVATION_NO_REPLAY')
            require(len(rows)<population and len(state['reservations'])<752,'TASK32_PROGRESS_ALLOWANCE')
            if rows: require(unresolved<rows[-1]['unresolved'],'TASK32_PROGRESS_REQUIRED')
            state['reservations'].append(dict(cell_id=cell['cell_id'],request_id=rid,kind=kind,unresolved=unresolved,
                 cell_limit=population,reserved_at=time.time()))
            save();store.put('reservations/%04d.json'%len(state['reservations']),state['reservations'][-1],True)
        for name in SUBJECTS:
            finals={}
            for candidate,seed in p.SEEDS.items():
                cid=name+'__'+candidate;cell=dict(cell_id=cid,subject=name,candidate=candidate,seed=seed)
                state['phase']=cid;save()
                child=s.Store(work/'candidates'/cid,durable/'candidates'/cid)
                result=p.construct(child,evidence[name],views[name],cell,resources,model_guard,accounting,client,native,
                                   reserve,policy=d.policy,catalog_input=catalogs[cid])
                state['candidates'][cid]={k:v for k,v in result.items() if k not in ('final','calls','batch_validity')}
                finals[candidate]=o.checked_final(result['final'],evidence[name]) if result.get('final_valid') else None
                save();print('CANDIDATE',cid,result['status'],flush=True)
                if finals[candidate] is not None and not state['cells'].get(cid,{}).get('delivered'):
                    final=finals[candidate]
                    state['cells'].setdefault(cid,dict(cell=cell,status='SELECTED',delivered=False))
                    store.put('cells/'+cid+'/SELECTED.json',final,True);save()
                    try:
                        adapter.evaluate_once(store,cell,final,state)
                        support=o.metric_support(store.get('cells/'+cid+'/evaluation/RAW.json'),final['score'],
                             final['independent_arithmetic'],len(evidence[name]['components']))
                        store.put('cells/'+cid+'/evaluation/SUPPORT.json',support,True)
                        state['cells'][cid].update(delivered=True,new_bind=True,new_evaluation=True)
                    except Exception as exc:
                        state['cells'][cid].update(status='DELIVERY_INCOMPLETE',failure=repr(exc),traceback=traceback.format_exc())
                        if any(k in str(exc) for k in ('CONSUMER_EXACT_OWNERSHIP','RAW_FULL_METRIC_EQUALITY','METRIC_SUPPORT')):
                            raise p.SharedIntegrity(str(exc)) from exc
                    save();adapter.sync_extra(store)
                    print('DELIVERY',cid,state['cells'][cid]['status'],flush=True)
            selection=o.choose(finals['A'],finals['B'])
            selection.update(subject=name,agreement=p.agreement(finals['A'],finals['B']))
            selected=selection['selected'];selection['endpoint']=name+'__'+selected if selected else None
            selection['endpoint_delivered']=bool(selected and state['cells'].get(name+'__'+selected,{}).get('delivered'))
            state['selections'][name]=selection;store.put('selections/'+name+'.json',selection,True);save()
        state['status']='COMPLETE'
    except KeyboardInterrupt:
        state.update(status='INTERRUPTED',failure='Only authenticate captured returns; never repeat an unknown dispatch')
    except Exception as exc:
        state.update(status='SHARED_OR_SETUP_FAILURE',failure=repr(exc),traceback=traceback.format_exc())
    finally:
        state['ended']=time.time();save();adapter.sync_extra(store)
        if resources is not None:
            resources.close();state['resources_released']=True
        save()
    return inspect(work)

def inspect(work):
    root=Path(work);state=read(root/'CAMPAIGN.json')
    starts=sum(read(f)['kind']=='transport_start' for f in root.glob('candidates/*/calls/*/events/*.json'))
    return dict(status=state['status'],phase=state.get('phase'),failure=state.get('failure'),
        complete_candidates=sum(v.get('final_valid',False) for v in state['candidates'].values()),
        delivered=sum(v.get('delivered',False) for v in state['cells'].values()),actual_new_model_starts=starts,
        historical_catalogs=6,historical_owner_pages_replayed=0,binds=len(state['binds']),evaluations=len(state['evaluations']),
        generation_envelope=752,resources_released=state['resources_released'])
