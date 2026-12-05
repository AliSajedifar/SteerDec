"""Saved SteerDec source-TYPE bridge to the unchanged shared external evaluator.

No model, optimizer, parser, candidate search or benchmark campaign is imported.
The full admitted population is fixed before either saved partition is read.
"""
from collections import Counter, defaultdict
from pathlib import Path
from .common import read, raw, sha, require, decode
from .full_evidence import EvidenceStore
from mono2micro_eval import source_entity as shared
from mono2micro_eval.contracts import outcome, InputError
from mono2micro_eval.publication_metrics import publication_structural, chm_e
from mono2micro_eval.metrics.cohesion import cohesion

PRODUCER='SteerDec_saved_hard_TYPE_v1'
BRIDGE='steerdec-parser-b-source-type-external-v2-formal-parameter-scope'
COMPOSITION='mono2micro_source_entity_dual_condition_v1'
COLS=shared.COLS
LABELS=['SM','Static ICP','IFN','NED-5-20','NED-R','CHD','CHM-E']
IDS=['SM_density_ordered_v1','ICP_static_logplus1_zero_observed_v1','IFN_entity_provider_v1',
     'NED_entity_5_20_v1','NED_relative_entity_mass_eps0p5_v1','CHD_service_v1','CHM_evidence_nonmatching_unknown_v1']

def code_closure():
    root=Path(__file__).parents[1]
    return {**{p.relative_to(root).as_posix():sha(p.read_bytes()) for p in (root/'mono2micro_eval').rglob('*.py')},
            'va/external_eval.py':sha(Path(__file__).read_bytes())}

def membership(rows, population):
    require(type(rows) is list,'RAW_MEMBERSHIP_LIST_REQUIRED')
    result={}
    for row in rows:
        require(type(row) is dict and set(row)=={'entity_id','service_id'},'MEMBERSHIP_FIELDS')
        e,s=row['entity_id'],row['service_id']
        require(type(e) is str and e in population and e not in result,'UNKNOWN_OR_DUPLICATE_MEMBERSHIP')
        require(type(s) is str and bool(s.strip()),'INVALID_SERVICE_ID')
        result[e]=s
    require(set(result)==set(population),'FULL_TYPE_PARTITION_REQUIRED')
    return result

def call_graph(sites, entities, population, snapshot):
    """One selected base site family; declaration mirrors cannot add occurrences."""
    seen_ids=set(); counted=set(); excluded=Counter(); audit=[]
    def owner(identity):
        visited=set()
        while identity and identity not in visited:
            if identity in population:return identity
            visited.add(identity);identity=entities.get(identity,{}).get('owner_id')
        return None
    for r in sites:
        require(r['id'] not in seen_ids,'DUPLICATE_INVOCATION_SITE');seen_ids.add(r['id'])
        if r.get('kind') in ('METHOD_REFERENCE','CONSTRUCTOR_REFERENCE'):
            excluded['REFERENCE_NOT_DECLARED_INVOCATION']+=1;continue
        a=owner(r.get('caller_id'));ref=r.get('declared_target',{});status=ref.get('status','MISSING')
        if status!='RESOLVED_LOCAL':excluded[status]+=1;continue
        target=ref.get('target',{}).get('stable_id');b=owner(target)
        require(target in entities or target in population,'LOCAL_TARGET_UNKNOWN_TO_INVENTORY')
        if a is None or b is None:
            excluded['OUTSIDE_ADMITTED_TYPE_POPULATION']+=1;continue
        span=r.get('span');require(type(span) is dict,'CALLSITE_SOURCE_COORDINATES_REQUIRED')
        site=(span['file_id'],span['start_utf8_byte'],span['end_utf8_byte'])
        key=(snapshot,*site,a,b)
        if key in counted:excluded['DECLARATION_MIRROR_SAME_SITE_TYPE_TARGET']+=1
        counted.add(key);audit.append(dict(site_id=r['id'],counted_key=list(key),caller=r['caller_id'],target=target))
    counts=Counter((k[-2],k[-1]) for k in counted)
    graph=dict(available=True,valid=True,complete=True,count_mode='CALLSITE_TARGET_ENTITY',
               positive_pairs=[[a,b,n] for (a,b),n in sorted(counts.items())])
    return graph,dict(selected_family='invocation_sites',site_count=len(sites),counted_objects=len(counted),
        dispositions=dict(excluded),same_type_count=sum(n for (a,b),n in counts.items() if a==b),observations=audit,
        completeness='Complete published observation artifact, not all possible runtime calls; declared targets only.')

def formal_parameters(store, executable, detail, candidates):
    """Bind formal declaration parameters, excluding body-local lambda parameters.

    The producer uses the enclosing executable owner for both. Source spans,
    not a guessed signature or a substituted empty list, disambiguate scope.
    """
    decl=executable.get('declaration_span');name=detail.get('name_span');body=executable.get('body_span')
    if not decl or not name:return candidates,[],False
    require(decl['file_id']==name['file_id'] and decl['start_utf8_byte']<=name['start_utf8_byte']<name['end_utf8_byte']<=decl['end_utf8_byte'],'FORMAL_HEADER_SPAN_BINDING')
    bound=store.span(decl);reference=executable.get('exact_source_slice_reference')
    require(reference and reference['span']==decl and sha(bound['text'].encode())==reference['sha256'],'FORMAL_EXECUTABLE_SOURCE_BINDING')
    end=decl['end_utf8_byte']
    if body:
        require(body['file_id']==decl['file_id'] and name['end_utf8_byte']<=body['start_utf8_byte']<body['end_utf8_byte']<=end,'FORMAL_BODY_SPAN_BINDING')
        require(store.span(body)['text'].startswith('{'),'FORMAL_BODY_SOURCE_BINDING');end=body['start_utf8_byte']
    formal=[];excluded=[];complete=True
    for p in candidates:
        span=p.get('declaration_span');ref=p.get('exact_source_slice_reference')
        if not span or not ref:complete=False;continue
        require(ref['span']==span and sha(store.span(span)['text'].encode())==ref['sha256'],'FORMAL_PARAMETER_SOURCE_BINDING')
        if span['file_id']==decl['file_id'] and name['end_utf8_byte']<=span['start_utf8_byte']<span['end_utf8_byte']<=end:
            formal.append(p)
        elif body and span['file_id']==body['file_id'] and body['start_utf8_byte']<=span['start_utf8_byte']<span['end_utf8_byte']<=body['end_utf8_byte']:
            excluded.append(dict(id=p['id'],reason='BODY_LOCAL_PARAMETER_NOT_FORMAL',span=span,source_sha256=ref['sha256']))
        else:complete=False
    return formal,excluded,complete

def evidence(descriptor):
    descriptor=Path(descriptor);d=read(descriptor);store=EvidenceStore(descriptor.parent)
    try:
        # Validate the complete selected fact artifact, not only accessed spans.
        store.bound_bytes(store.index['facts'])
        config=read(descriptor.parent/d['roles']['context'])['configuration'];pop=config['entity_ids']
        require(len(pop)==len(set(pop)) and set(pop)==set(store.types),'FIXED_FULL_TYPE_POPULATION')
        families=defaultdict(list);locators=defaultdict(list)
        selected={'entities','executables','java.declarations','invocation_sites','relations','analysis','coverage'}
        for i,loc in enumerate(store.index['records']):
            if loc['family'] in selected:
                families[loc['family']].append(store.record(i)['record']);locators[loc['family']].append(i)
        def index(rows,key):
            out={}
            for row in rows:
                require(row[key] not in out,'DUPLICATE_EVIDENCE_ID:'+key);out[row[key]]=row
            return out
        entities=index(families['entities'],'id');executables=index(families['executables'],'entity_id')
        declarations=index(families['java.declarations'],'id');details={};params=defaultdict(list)
        for r in declarations.values():
            if r.get('kind')=='EXECUTABLE_DETAIL':
                require(r['base_entity_id'] not in details,'DUPLICATE_EXECUTABLE_DETAIL');details[r['base_entity_id']]=r
            if r.get('kind')=='PARAMETER':params[r['owner_id']].append(r)
        # Bind the selected complete observation family to its producer coverage
        # ledger. No structural relation is used as a call or extra occurrence.
        sites=index(families['invocation_sites'],'id')
        relations=index(families['relations'],'id')
        invocations={k:r for k,r in relations.items() if r['kind']=='INVOKES_DECLARED'}
        covered=[x for c in families['coverage'] for x in c.get('events',[]) if x['candidate']['kind']=='relation.invocation']
        coverage_ok=(len(families['coverage'])==1 and families['coverage'][0].get('conservation_checks',{}).get('relation.invocation') is True
            and len({x['candidate']['source_key'] for x in covered})==len(covered)
            and {x['candidate']['source_key'] for x in covered if x['terminal_state'] in ('EMITTED','EMITTED_PARTIAL','EMITTED_UNRESOLVED')}==set(invocations))
        references={k for k,r in sites.items() if r.get('kind') in ('METHOD_REFERENCE','CONSTRUCTOR_REFERENCE')}
        require({r['site_id'] for r in invocations.values()}==set(sites)-references,'SITE_RELATION_COVERAGE_CONTRADICTION')
        for r in invocations.values():
            site=sites[r['site_id']]
            require(r['source_id']==site['caller_id'],'SITE_CALLER_CONTRADICTION')
            require(r['declared_target']['status']==site['declared_target']['status'],'SITE_TARGET_STATUS_CONTRADICTION')
            if site['declared_target']['status']=='RESOLVED_LOCAL':
                require(r['target_reference']['stable_id']==site['declared_target']['target']['stable_id'],'SITE_TARGET_IDENTITY_CONTRADICTION')
        graph,ga=call_graph(list(sites.values()),entities,set(pop),d['scientific_binding']['canonical_sha256'])
        ga.update(producer_coverage_bound=coverage_ok,coverage_terminals=dict(Counter(x['terminal_state'] for x in covered)),
            relation_mirrors_checked_not_counted=len(invocations),excluded_reference_site_ids=sorted(references),
            selected_scope='Declared invocation sites; source method/constructor references remain audited, not calls.')
        if not coverage_ok:graph=dict(available=False,valid=False,complete=False,reason='COMPLETE_INVOCATION_SCOPE_NOT_BOUND')
        operations={};excluded=Counter();witnesses={};inventory_errors=[]
        for oid,r in executables.items():
            entity=entities[oid];detail=details.get(oid,{})
            if r.get('implicit') or r.get('origin') not in ('HANDWRITTEN','GENERATED'):
                excluded['IMPLICIT_OR_NON_SOURCE']+=1;continue
            kind=r.get('executable_kind')
            if kind not in ('METHOD','CONSTRUCTOR'):
                excluded[str(kind)]+=1;continue
            owner=r.get('owner_type_id');require(owner==entity.get('owner_id'),'EXECUTABLE_OWNER_CONTRADICTION')
            if owner not in pop:excluded['OUTSIDE_FIXED_POPULATION']+=1;continue
            name=detail.get('exact_name_slice');span=detail.get('name_span')
            op=dict(id=oid,owner_id=owner,inventory_known=True,name=name,signature_known=False)
            if not span or not name:
                op['name_error']=dict(status='UNAVAILABLE',reason_code='SOURCE_NAME_WITNESS_MISSING')
            else:
                require(store.span(span)['text']==name,'SOURCE_OPERATION_NAME_MISMATCH')
                if kind!='CONSTRUCTOR':require(name==entity['name'],'SOURCE_OPERATION_NAME_CONTRADICTION')
            all_params=sorted(params[oid],key=lambda p:p['source_order_ordinal'])
            ps,nonformal,scope_bound=formal_parameters(store,r,detail,all_params);types=r.get('source_parameter_types')
            # Base arity and complete detail rows prove [] rather than absence.
            inventory_bound=scope_bound and isinstance(types,list) and len(ps)==len(types)
            if not inventory_bound:
                op['signature_error']=dict(status='UNAVAILABLE',reason_code='PARAMETER_INVENTORY_NOT_BOUND')
            else:
                require(len({p['source_order_ordinal'] for p in ps})==len(ps),'DUPLICATE_PARAMETER_POSITION')
            pvalues=[]
            for p in ps:
                pname=p.get('exact_name_slice');typ=p.get('declared_type_syntax')
                if not pname or not p.get('name_span'):
                    op['signature_error']=dict(status='UNAVAILABLE',reason_code='REQUIRED_SOURCE_PARAMETER_NAME_NOT_BOUND')
                elif store.span(p['name_span'])['text']!=pname:
                    op['signature_error']=dict(status='INVALID',reason_code='SOURCE_PARAMETER_NAME_MISMATCH')
                pvalues.append(dict(name=pname,type=typ))
            ret=detail.get('return_type_syntax')
            if ret is not None and detail.get('return_type_span'):
                require(store.span(detail['return_type_span'])['text']==ret,'SOURCE_RETURN_TYPE_MISMATCH')
            outputs=[] if kind=='CONSTRUCTOR' or ret=='void' else [ret] if ret is not None else None
            op['signature_evidence']=dict(parameters=pvalues if inventory_bound else None,returns=outputs)
            operations[oid]=op;witnesses[oid]=dict(base=oid,detail=detail.get('id'),name_span=span,parameter_ids=[p['id'] for p in ps],return_span=detail.get('return_type_span'),
                parameter_scope=dict(policy='SOURCE_HEADER_FORMALS_V1',bound=scope_bound,base_arity=len(types) if isinstance(types,list) else None,
                    all_candidate_ids=[p['id'] for p in all_params],excluded_body_parameters=nonformal))
        inventory_complete=(set(executables)=={e for e,r in entities.items() if r['kind']=='EXECUTABLE'})
        ev=dict(bridge=BRIDGE,subject=d['subject_id'],descriptor_sha256=sha(descriptor.read_bytes()),
            manifest_sha256=sha((descriptor.parent/'manifest.json').read_bytes()),scientific_binding=d['scientific_binding'],
            population=pop,graph=graph,operations=operations,operation_inventory_complete=inventory_complete,
            support=dict(graph=ga,operation_scope='source_named_declared_v1',excluded_operations=dict(excluded),
                operation_witnesses=witnesses,selected_record_indices=dict(locators),
                complete_executable_inventory=inventory_complete,complete_detail_inventory=set(details)==set(executables),
                facts_identity=store.index['facts_identity'],source_files={k:v['sha256'] for k,v in store.files.items()},
                stored_D_reused=False,model_cards_used=False,parser_run=False))
        ev['evidence_id']=sha(raw(ev));return ev
    finally:store.close()

def measure(ev, rows, *, state_id, condition, parent):
    m=membership(rows,ev['population']);ops=ev['operations'];active=sorted(set(m.values()));named=shared.lift_named(ops,m)
    require(set(named)==set(ops),'OPERATION_OWNER_OUTSIDE_POPULATION')
    graph=ev.get('graph');results={}
    try:
        if ev.get('operation_inventory_complete'):
            results=shared.hard_measure(ops,m,graph,named)
        else:raise InputError('OPERATION_INVENTORY_NOT_AVAILABLE',status='UNAVAILABLE')
    except InputError:
        # Missing evidence is local: the real structural/size kernels still run.
        struct=publication_structural(m,graph,set(m));sizes=Counter(m.values())
        results={**shared.size_metrics([sizes[s] for s in active]),'SM':struct['SM'],'Static_ICP':struct['ICP'],'IFN':struct['IFN']}
        if ev.get('operation_inventory_complete'):
            results.update(CHD=cohesion(ops,named,active),CHM_E=chm_e(ops,named,active))
        else:results.update({k:outcome('UNAVAILABLE','OPERATION_INVENTORY_NOT_AVAILABLE') for k in ('CHD','CHM_E')})
    # Missing mandatory bridge evidence is not the kernel's complete-signature
    # domain. Preserve its explicit status locally instead of imputing atoms.
    signature_issue=next((op['signature_error'] for op in ops.values() if op.get('signature_error')),None)
    if signature_issue:results['CHM_E']=outcome(signature_issue['status'],signature_issue['reason_code'])
    closure=code_closure()
    binding=dict(producer=PRODUCER,bridge=BRIDGE,composition=COMPOSITION,base_profile='mono2micro_static_candidate_v1.3',
        publication_profile='mono2micro_publication_operation_core_v1',documentation_edition='42.0 (documentation only)',
        evidence_id=ev['evidence_id'],descriptor_sha256=ev['descriptor_sha256'],state_id=state_id,condition=condition,parent=parent,
        raw_membership_sha256=sha(raw(rows)),unit='CLASS_TYPE',scope='FULL',code_closure=closure)
    for col,mid in zip(COLS,IDS):
        r=results[col];r['metric_id']=mid;r['primary_result_id']=r['display_result_id']=sha(raw(dict(binding,metric_id=mid,result=r)))
        r['scope']='FULL';r['execution_status']='EXECUTED'
        if col in ('CHD','CHM_E'):
            s=r['support'];s['F']=(s['services_with_zero_operations']+s['services_with_one_operation'])/len(active) if 'services_with_zero_operations' in s else None
            if col=='CHM_E':s['U']=s['unknown_operation_count']/s['operation_count'] if s.get('operation_count') else None
    return dict(binding=binding,metrics={k:results[k] for k in COLS},K=len(active),
        coverage=dict(U_source=len(ev['population']),U_base=len(ev['population']),U_assigned=len(m),U_scored=len(m),native_axis=len(rows),ratio=1.0),
        evaluation_id=sha(raw(dict(binding,metrics=results))))

def saved_states(path,descriptor):
    from .report import archive_members
    body,audit=archive_members(path);spec=audit['state']['spec']
    require(spec['descriptor_sha256']==sha(Path(descriptor).read_bytes()),'SAVED_STATE_DESCRIPTOR_BINDING')
    states=[decode(l) for l in body['STATES.jsonl'].splitlines()]
    p0=next((x for x in states if x['record_type']=='SEALED_NATIVE_MODEL_P0'),None)
    native=[x['record'] for x in states if x['record_type']=='R2_STATE' and x['record'].get('kind') in ('INITIAL_STATE','COMMITTED_STATE')]
    endpoints=[x for x in native if x.get('retained_endpoint') and x.get('endpoint_available')]
    require(len(endpoints)<=1,'CONTRADICTORY_RETAINED_ENDPOINTS')
    endpoint=endpoints[0] if endpoints else None
    if endpoint:
        require(p0 is not None and audit['accepted_P0'] and endpoint['state']['preparation_id']==p0['record']['validated_state']['preparation_id'],'ENDPOINT_P0_PREPARATION_BINDING')
    selected=[('SteerDec P0',p0['record']['validated_state'] if p0 else None),('SteerDec last confirmed endpoint',endpoint['state'] if endpoint else None)]
    if spec.get('pilot_scope')=='INITIALIZER_ONLY':
        require(endpoint is None and not native,'INITIALIZER_ONLY_NO_R2_STATES')
        selected=[('SteerDec pilot P0',p0['record']['validated_state'] if p0 else None)]
    ev=evidence(descriptor) if p0 or endpoint else None;out=[]
    for label,state in selected:
        if state is None:
            out.append(dict(label=label,method_status=audit['state']['status'],evaluation_status='UNAVAILABLE',
                metrics={k:outcome('UNAVAILABLE','NO_ACCEPTED_P0_OR_CONFIRMED_ENDPOINT') for k in COLS}));continue
        out.append(dict(label=label,method_status=audit['state']['status'],evaluation_status='EXECUTED',
            saved_state_sha256=sha(raw(state)),
            **measure(ev,state['assignments'],state_id=state['state_id'],condition=spec['condition'],parent=sha(Path(path).read_bytes()))))
    init=next((x['record'] for x in states if x['record_type']=='INITIALIZER_STATE'),{})
    return dict(version=BRIDGE,subject=spec['subject'],parent_sha256=sha(Path(path).read_bytes()),rows=out,evidence=ev,
        descriptor_sha256=sha(Path(descriptor).read_bytes()),code_closure=code_closure(),
        producer_execution_class=(init.get('P0') or {}).get('source','NO_ACCEPTED_MODEL_DECISION'))

def table(ledger):
    lines=['| State | K | '+' | '.join(LABELS)+' |','|---|---|'+'---|'*len(COLS)]
    for r in ledger['rows']:
        cells=[str(r['metrics'][k]['value']) if r['metrics'][k]['status']=='VALUE' else r['metrics'][k]['status']+': '+str(r['metrics'][k]['reason_code']) for k in COLS]
        lines.append('| '+r['label']+' | '+str(r.get('K','UNAVAILABLE'))+' | '+' | '.join(cells)+' |')
    return '\n'.join(lines)+'\n'
