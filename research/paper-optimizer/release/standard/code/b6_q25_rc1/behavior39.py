"""Bounded authenticated declarations for the initial count-first catalog only."""
from collections import Counter,defaultdict
from types import SimpleNamespace
import json,re,sys
from .binding import descriptor,raw,sha,require
from . import kfirst35 as base,role_aligned36 as aligned,occupied31 as occupied,paged_evidence as evidence
from .bounded_evidence import compact
from va.full_evidence import EvidenceStore
from va.external_eval import formal_parameters
from . import catalog_overflow40b as overflow

PROFILE='B6_Q25_K_BEHAVIOR_EVIDENCE_V1'
# Generic source annotation vocabulary; never a project/role/score lookup.
HANDLERS=frozenset(('GET POST PUT DELETE PATCH HEAD OPTIONS Path RequestMapping GetMapping PostMapping PutMapping '
    'DeleteMapping PatchMapping OnMessage OnOpen OnClose OnError WebMethod WebServiceProvider Incoming Outgoing '
    'Observes ObservesAsync EventListener KafkaListener RabbitListener JmsListener StreamListener Schedule Schedules Timeout').split())
BEHAVIOR=HANDLERS|frozenset(('WebServlet ServerEndpoint ClientEndpoint MessageDriven WebService Transactional '
    'TransactionAttribute TransactionManagement Asynchronous Scheduled Consumes Produces').split())
POLICY=dict(version='B6_CATALOG_DECLARATIONS_V1',methods=2,fields=2,annotations=2,
    method_order='Nonaccessor ordinary methods; direct or formal-parameter handler annotation first, then PUBLIC/PROTECTED, then other; exact name, signature and record ID. Accessors only when no nonaccessor ordinary method exists.',
    field_order='Resolved-local declared FIELD_TYPE only; exact field name, declared syntax, target identity and relation ID.',
    annotation_order='Selected method/formal parameter, then TYPE, then other owned declarations; descriptor, exact spelling, target identity and record ID.',
    accessor_pattern=r'^(?:get|set|is)[A-Z_]',handler_annotations=sorted(HANDLERS),behavior_annotations=sorted(BEHAVIOR))


def prepare(e,view):
    """Read existing records and spans; no parser, inference or ownership decisions."""
    s=EvidenceStore(descriptor(e['subject']).parent)
    try:
        s.bound_bytes(s.index['facts'])
        require(s.index['facts_identity']==view['provenance']['facts_identity'],'BEHAVIOR_FACTS_BINDING')
        require(set(e['components'].values())==set(s.types),'BEHAVIOR_FULL_TYPE_POPULATION')
        require([r[0] for r in view['inventory']['types']]==list(e['components']),'BEHAVIOR_TYPE_ORDER')
        binding=s.descriptor['scientific_binding']
        require(sha(s.bound_bytes(s.index['source_index']))==binding['source_index_sha256'],'BEHAVIOR_SOURCE_VERSION')
        families=defaultdict(dict);records={};details={};parameters=defaultdict(list)
        wanted={'entities','executables','fields','java.declarations','java.structural_relations','annotation_facts'}
        for n,loc in enumerate(s.index['records']):
            if loc['family'] not in wanted:continue
            wrapper=s.record(n);r=wrapper['record'];family=loc['family']
            key=r.get('entity_id') if family in ('executables','fields') else r['id']
            require(key not in families[family],'BEHAVIOR_DUPLICATE_RECORD')
            families[family][key]=(r,n);records[n]=wrapper
            if family=='java.declarations':
                if r.get('kind') in ('EXECUTABLE_DETAIL','FIELD_DETAIL'):
                    require(r['base_entity_id'] not in details,'BEHAVIOR_DUPLICATE_DETAIL')
                    details[r['base_entity_id']]=(r,n)
                elif r.get('kind')=='PARAMETER':parameters[r['owner_id']].append((r,n))
        entities=families['entities'];decls=families['java.declarations'];methods=families['executables'];fields=families['fields']
        axis={eid:h for h,eid in e['components'].items()}
        def owner(identity):
            seen=set()
            while identity and identity not in seen:
                if identity in axis:return axis[identity]
                seen.add(identity);r=(entities.get(identity) or decls.get(identity) or ({},None))[0]
                identity=r.get('owner_id') or r.get('owner_type_id') or r.get('declaring_type_id') or r.get('parent_id')
        def method_target(identity):
            if identity in methods:return identity
            r=(decls.get(identity) or ({},None))[0]
            parent=r.get('owner_id')
            if r.get('kind')!='PARAMETER' or parent not in methods:return None
            executable=methods[parent][0];detail=details.get(parent,({},None))[0]
            formal,_,bound=formal_parameters(s,executable,detail,[p for p,pn in parameters[parent]])
            return parent if bound and r in formal else None
        witnesses={};selected_records={}
        def retain(n):
            selected_records[str(n)]=dict(locator=s.index['records'][n],**records[n])
        def witness(r,n):
            retain(n);ref=r.get('exact_source_slice_reference')
            if not ref:return None
            b=s.span(ref['span']);require(b['sha256']==ref['sha256'],'BEHAVIOR_SOURCE_SLICE_CHANGED')
            key=str(n);witnesses[key]={k:b[k] for k in ('sha256','source_path','source_sha256','native_span','utf8_bytes')}
            return b
        annotations=defaultdict(list);handler_methods=set()
        for r,n in families['annotation_facts'].values():
            h=owner(r.get('target_id'))
            if h is None:continue
            descriptor_name=r.get('annotation_type',{}).get('descriptor') or ''
            simple=descriptor_name.rsplit('.',1)[-1]
            record=dict(record=r,index=n,descriptor=descriptor_name,relevant=simple in BEHAVIOR,method=method_target(r.get('target_id')))
            annotations[h].append(record)
            if simple in HANDLERS and record['method']:handler_methods.add(record['method'])
        method_bins=defaultdict(list);excluded=defaultdict(Counter)
        for identity,(r,n) in methods.items():
            h=owner(identity)
            if h is None:continue
            entity,en=entities[identity]
            require(r.get('owner_type_id')==entity.get('owner_id')==e['components'][h],'BEHAVIOR_METHOD_OWNER')
            if r.get('implicit') or r.get('executable_kind')!='METHOD':
                excluded[h]['implicit_or_nonordinary']+=1;continue
            detail,dn=details.get(identity,({},None));name=detail.get('exact_name_slice') or entity.get('name')
            require(type(name) is str and name,'BEHAVIOR_METHOD_NAME_MISSING')
            sig=r.get('syntactic_signature') or r.get('declaration_signature') or name
            visibility=detail.get('visibility') or 'UNAVAILABLE'
            rank=0 if identity in handler_methods else 1 if visibility in ('PUBLIC','PROTECTED') else 2
            accessor=bool(re.match(POLICY['accessor_pattern'],name))
            method_bins[h].append(dict(identity=identity,record=r,index=n,entity_index=en,detail=detail,detail_index=dn,
                name=name,signature=sig,visibility=visibility,accessor=accessor,sort=(rank,name,sig,identity)))
        local_fields=defaultdict(list)
        for r,n in families['java.structural_relations'].values():
            if r.get('kind')!='FIELD_TYPE' or r.get('resolution_status')!='RESOLVED_LOCAL':continue
            fid=r.get('source_declaration_id');target=r.get('resolved_target')
            if fid not in fields or target not in axis:continue
            fr,fn=fields[fid];entity,en=entities[fid];h=owner(fid)
            require(h is not None and fr.get('owner_type_id')==entity.get('owner_id')==e['components'][h],'BEHAVIOR_FIELD_OWNER')
            detail,dn=details.get(fid,({},None));name=detail.get('exact_name_slice') or entity.get('name','UNAVAILABLE')
            syntax=fr.get('declared_type_syntax') or 'UNAVAILABLE'
            local_fields[h].append(dict(record=r,index=n,field=fr,field_index=fn,entity_index=en,detail=detail,detail_index=dn,
                name=name,syntax=syntax,target=target,sort=(name,syntax,target,r['id'])))
        rows=[];ledger={}
        for h,eid in e['components'].items():
            require(e['source_omissions'][h]['original']['types']==[s.types[eid]],'BEHAVIOR_TYPE_BINDING')
            type_span=s.span(s.types[eid]['span'])
            require(type_span['source_sha256']==s.types[eid]['source_sha256'],'BEHAVIOR_TYPE_SOURCE_VERSION')
            ordinary=method_bins[h];regular=[m for m in ordinary if not m['accessor']]
            choices=sorted(regular or ordinary,key=lambda x:x['sort'])[:2]
            shown_methods=[];method_refs=[]
            for m in choices:
                r=m['record'];detail=m['detail'];n=m['index'];identity=m['identity']
                witness(r,n);retain(m['entity_index'])
                if m['detail_index'] is not None:witness(detail,m['detail_index'])
                if detail.get('name_span'):
                    require(s.span(detail['name_span'])['text']==m['name'],'BEHAVIOR_METHOD_NAME_SOURCE')
                ps=sorted(parameters[identity],key=lambda x:x[0]['source_order_ordinal'])
                formal,body_params,bound=formal_parameters(s,r,detail,[p for p,pn in ps])
                types=r.get('source_parameter_types');complete=bound and isinstance(types,list) and len(formal)==len(types)
                param_types=[p.get('declared_type_syntax') or 'UNAVAILABLE' for p in formal] if complete else 'UNAVAILABLE'
                refs=[pn for p,pn in ps if p in formal]
                for pn in refs:witness(records[pn]['record'],pn)
                ret=detail.get('return_type_syntax') or 'UNAVAILABLE'
                if detail.get('return_type_span'):require(s.span(detail['return_type_span'])['text']==ret,'BEHAVIOR_RETURN_SOURCE')
                shown_methods.append([m['name'],param_types,ret,m['visibility']])
                method_refs.append(dict(executable=n,entity=m['entity_index'],detail=m['detail_index'],parameters=refs,
                    parameter_scope_bound=complete,excluded_body_parameter_ids=[p['id'] for p in body_params],selection_key=list(m['sort'])))
            selected_ids={m['identity'] for m in choices};field_choices=sorted(local_fields[h],key=lambda x:x['sort'])[:2]
            shown_fields=[];field_refs=[]
            for f in field_choices:
                for key in ('index','field_index','entity_index','detail_index'):
                    if f[key] is not None:witness(records[f[key]]['record'],f[key])
                detail=f['detail']
                if detail.get('name_span'):require(s.span(detail['name_span'])['text']==f['name'],'BEHAVIOR_FIELD_NAME_SOURCE')
                shown_fields.append([f['name'],f['syntax'],axis[f['target']]])
                field_refs.append({k:f[k] for k in ('index','field_index','entity_index','detail_index')})
            relevant=[]
            for a in annotations[h]:
                if not a['relevant']:continue
                r=a['record'];ref=r.get('exact_source_slice_reference')
                require(ref is not None and r.get('span')==ref['span'],'BEHAVIOR_ANNOTATION_SOURCE_REQUIRED')
                spelling=s.span(ref['span'])['text'];require(sha(spelling.encode())==ref['sha256'],'BEHAVIOR_ANNOTATION_SOURCE')
                target=r['target_id'];target_name='TYPE' if target==eid else (entities.get(target) or decls.get(target) or ({},None))[0].get('name','UNAVAILABLE')
                rank=0 if a['method'] in selected_ids else 1 if target==eid else 2
                relevant.append((rank,a['descriptor'],spelling,target,r['id'],a,target_name))
            annotation_choices=sorted(relevant,key=lambda x:x[:5])[:2];shown_annotations=[]
            for _,_,spelling,_,_,a,target_name in annotation_choices:
                witness(a['record'],a['index']);shown_annotations.append([target_name,spelling])
            rows.append([h,'ordinary' if regular else 'accessor_fallback' if choices else 'none_recorded',shown_methods,shown_fields,shown_annotations])
            ledger[h]=dict(type_id=eid,source_path=type_span['source_path'],source_sha256=type_span['source_sha256'],type_span=s.types[eid]['span'],
                methods=dict(available=len(ordinary),nonaccessor=len(regular),selected=len(choices),omitted=len(ordinary)-len(choices),excluded=dict(excluded[h]),references=method_refs),
                fields=dict(available=len(local_fields[h]),declared_fields_total=sum(owner(fid)==h for fid in fields),
                    eligible_field_declarations=len({f['field_index'] for f in local_fields[h]}),selected=len(field_choices),omitted=len(local_fields[h])-len(field_choices),references=field_refs),
                annotations=dict(available=len(annotations[h]),behavior_relevant=len(relevant),selected=len(annotation_choices),omitted=len(annotations[h])-len(annotation_choices),references=[a[5]['index'] for a in annotation_choices]))
        section=dict(scope='Bounded declaration evidence, not complete source or runtime behavior. Empty lists mean no eligible recorded declaration, not proof of no behavior. Supporting facts are evidence only, never ownership or co-location rules.',
            columns=['TYPE','method_selection','methods','resolved_local_field_types','behavior_annotations'],
            method_columns=['name','declared_parameter_types','declared_return_type','visibility'],
            field_columns=['field_name','declared_type_syntax','target_TYPE'],annotation_columns=['declared_target_name_or_TYPE','exact_source_spelling'],
            missing='UNAVAILABLE means the field was not source-recorded/bound. A TYPE with no ordinary callable can still support a capability.',rows=rows)
        proof=dict(policy=POLICY,source_binding=binding,facts_identity=s.index['facts_identity'],input_id=e['input_id'],
            evidence_sha256=sha(raw(e)),behavior_sha256=sha(raw(section)),type_order=list(e['components']),types=ledger,
            selected_records=selected_records,source_witnesses=witnesses,all_TYPES_retained=True,parser_runs=0,host_owner_choices=0)
        return dict(view,catalog_behavior=section,catalog_behavior_provenance=proof)
    finally:s.close()


def catalog_request(view,seed=1730):
    original=base.catalog_request(view,seed);prefix,encoded=original['prompt'].rsplit('\n',1);body=json.loads(encoded)
    require('catalog_behavior' not in body and 'catalog_behavior' in view,'BEHAVIOR_VIEW_REQUIRED')
    body['catalog_behavior']=view['catalog_behavior']
    return dict(original,prompt=prefix+'\n'+compact(body))


def decode_catalog(value,e,req,received,cell):
    require(cell['profile']==PROFILE,'BEHAVIOR_PROFILE')
    cat,support=base.decode_catalog(value,e,req,received,dict(cell,profile=aligned.PROFILE),profile=aligned.PROFILE)
    body,wire=overflow.selected_payload(req.payload)
    support.update(profile=PROFILE,cell=cell,catalog_behavior_sha256=sha(raw(body['catalog_behavior'])))
    if wire is not None:
        require(req.catalog_wire_identity['revision']==wire['revision'] and req.catalog_wire_identity['decoded_selected_payload_sha256']==wire['decoded_selected_payload_sha256'],'BEHAVIOR_WIRE_IDENTITY')
        support['catalog_wire']=req.catalog_wire_identity
    return cat,support


def catalog_records(support):
    records=base.catalog_records(support)
    records['CATALOG_BEHAVIOR_IDENTITY.json']=dict(profile=PROFILE,request_sha256=support['request_sha256'],
        catalog_behavior_sha256=support['catalog_behavior_sha256'])
    if 'catalog_wire' in support:
        records['CATALOG_WIRE_IDENTITY.json']=dict(profile=PROFILE,request_sha256=support['request_sha256'],**support['catalog_wire'])
    return records


def authenticate_catalog(store,e,view,cell,accounting,native,required=False):
    if not store.exists('CATALOG_SUPPORT.json'):
        require(not required,'SAVED_CATALOG_SUPPORT_MISSING');return
    from .practical30 import authenticated_return
    req=Request(catalog_request(view,cell['seed']),'catalog',accounting,native,cell['seed'])
    received=authenticated_return(store,'calls/000',req,None,e,cell)
    require(native.accepts(req.grammar,received['content']),'SAVED_CATALOG_NATIVE')
    cat,support=decode_catalog(base.parse(received['content']),e,req,received,cell)
    require(store.get('CATALOG_SUPPORT.json')==support,'SAVED_CATALOG_SUPPORT_CHANGED')
    for n,v in catalog_records(support).items():require(store.get(n)==v,'SAVED_CATALOG_BEHAVIOR_CHANGED')
    require(store.get('CATALOG.json')==dict(catalog=cat,source_id=received['source_id'],raw_sha256=sha(received['content'].encode())),'SAVED_CATALOG_PROJECTION_CHANGED')


class Request(base.Request):
    catalog_measure=staticmethod(base.io.measure_catalog_budget)

    def __init__(self,payload,kind,accounting,native,seed=1730):
        self.catalog_wire_identity=None
        if kind=='catalog':payload,self.catalog_wire_identity=overflow.route(payload,accounting)
        super().__init__(payload,kind,accounting,native,seed)

    def verify(self,model):
        receipt=super().verify(model)
        if self.kind=='catalog':
            measured=self.catalog_measure(self.payload,self.accounting)
            require(measured['fits'] and {k:v for k,v in receipt.items() if k!='native'}==measured,'BEHAVIOR_CATALOG_BUDGET_CHANGED')
        if self.catalog_wire_identity is not None:
            body,wire=overflow.selected_payload(self.payload)
            require(wire['revision']==self.catalog_wire_identity['revision'] and sha(raw(body))==self.catalog_wire_identity['decoded_selected_payload_sha256'],'BEHAVIOR_WIRE_CHANGED')
        return receipt


def __getattr__(name):
    return getattr(base,name)


policy=SimpleNamespace(io=sys.modules[__name__],ev=SimpleNamespace(catalog_request=catalog_request,check_page=aligned.check_page,
    fitted=aligned.fitted,union=evidence.union),checked_final=occupied.checked_final,finalize=occupied.finalize,
    decode_catalog=decode_catalog,catalog_records=catalog_records,authenticate_catalog=authenticate_catalog)
