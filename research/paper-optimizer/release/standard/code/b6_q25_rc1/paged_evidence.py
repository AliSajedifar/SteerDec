"""Paged inherited evidence with exact local/union proofs and explicit omissions."""
import collections,json,re
from .binding import raw,sha,require,descriptor
from . import bounded_evidence as codec,paged_io as io
from va.graph_initializer import METRICS
from va.full_evidence import EvidenceStore

LIMITATION=('The catalog package overview is lossy and is not a proposed architecture or the full graph. '
 'Each owner page contains the complete inventory/state, all inherited selected facts for its TYPEs and every incident nonself D_eval edge. '
 'Typed supporting facts retain the inherited first-per-category selection; other records remain stored but are not shown. '
 'Local pages and their union are not simultaneous full-project exposure and do not prove model reasoning over all facts.')

def prepare(e):
    semantic=codec.semantic_record(e);store=EvidenceStore(descriptor(e['subject']).parent)
    try:
        packages={};local={};provenance={};records={}
        def record(n):
            if n not in records:records[n]=store.record(n)
            return records[n]
        for h,eid in e['components'].items():
            entry=store.index['atoms'][eid];original=e['source_omissions'][h]['original']
            require(original['types']==[store.types[eid]],'TYPE_PROVENANCE_CHANGED')
            package_records=[n for n in entry['file_context'] if store.index['records'][n]['family']=='java.declarations' and record(n)['record'].get('kind')=='PACKAGE']
            values=sorted(set(record(n)['record'].get('name') for n in package_records if type(record(n)['record'].get('name')) is str))
            require(len(values)<=1,'AMBIGUOUS_PUBLISHED_PACKAGE');packages[h]=values[0] if values else None
            retained={k:ns[:1] for k,ns in original['selected_records'].items() if k in ('methods','fields','typed_in','typed_out','annotations')}
            selected=sorted(set(n for k in ('typed_in','typed_out') for n in retained.get(k,[])))
            local[h]=dict(source_facts=e['source_support'][h],type_declarations=original['types'],
                inherited_typed_records=[dict(record_index=n,**record(n)) for n in selected])
            provenance[h]=dict(type_id=eid,type_index='native/source-index.json',package_records=package_records,
                retained_fact_records=retained,typed_records=selected,
                locators={str(n):store.index['records'][n] for n in sorted(set(package_records+sum(retained.values(),[])))},
                inherited_omission_sha256=sha(raw(e['source_omissions'][h])))
        # Existing encoder supplies reversible FQN/kind/module prefix factoring.
        header=json.loads(codec.encode(e).split('\nCOMPLETE_NONSELF_ADJACENCY\n',1)[0])
        package_names=sorted(set(v for v in packages.values() if v is not None));ids={v:f'P{i+1:03d}' for i,v in enumerate(package_names)}
        def expand(value):
            if value.startswith('@P'):
                key,suffix=value[1:].split(':',1);return header['prefixes'][key]+suffix
            return value
        types=[]
        for oldrow in header['types']:
            h,name,kind,module,mass=list(oldrow)+header['type_defaults'][len(oldrow)-2:]
            name=expand(name);package=packages[h]
            short=name[len(package)+1:] if package is not None and name.startswith(package+'.') else {'literal':name}
            row=[h,ids.get(package),short,kind,expand(module),mass]
            while len(row)>3 and row[-1]==header['type_defaults'][len(row)-4]:row.pop()
            types.append(row)
        inventory=dict(type_defaults=header['type_defaults'],types=types,package_legend={v:k for k,v in ids.items()},
            legend='TYPE columns: handle,package_ID,name_suffix,kind,inherited_module_label,mass. Omitted trailing columns use type_defaults [kind,module,mass]. Full name is package_legend[package_ID]+dot+name_suffix; a literal object instead gives the exact full name. Null package is unpublished and is never inferred. All masses are 1.')
        decoded=[]
        for row in types:
            h,pkg,name,kind,module,mass=list(row)+inventory['type_defaults'][len(row)-3:]
            full=name['literal'] if type(name) is dict else inventory['package_legend'][pkg]+'.'+name
            decoded.append([h,mass,full+' ('+kind+'; '+module+')'])
        require(decoded==semantic['types'],'INVENTORY_EXACT_ROUND_TRIP')
        totals=collections.Counter();sources=collections.defaultdict(list)
        for i,(a,b,c) in enumerate(e['edges']):
            pair=(ids.get(packages[a]),ids.get(packages[b]));totals[pair]+=c;sources[pair].append(i)
        overview=dict(columns=['caller_package','callee_package','admitted_sites','positive_pairs'],rows=[
            [a,b,totals[a,b],len(sources[a,b])] for a,b in sorted(totals,key=lambda p:(str(p[0]),str(p[1])))])
        proof=dict(evidence_sha256=sha(raw(e)),input_id=e['input_id'],facts_identity=store.index['facts_identity'],
            index_sha256=sha(raw(store.index)),types=provenance,aggregate_sources=[dict(row=i,edge_indices=sources[p]) for i,p in enumerate(sorted(totals,key=lambda p:(str(p[0]),str(p[1]))))],
            complete_nondeleted_population=True,host_owner_choices=0,inherited_omissions=e['source_omissions'],limitations=LIMITATION)
        return dict(inventory=inventory,local=local,overview=overview,provenance=proof,
            constraints=e['constraints'],metrics=METRICS,limitations=LIMITATION,source_policy=e['exposure']['source_policy'],edges=e['edges'])
    finally:store.close()

def base(view):
    return {k:view[k] for k in ('inventory','constraints','metrics','limitations','source_policy')}

def catalog_request(view,seed=1730):
    body=dict(base(view),lossy_directed_package_overview=view['overview'])
    prompt=('Choose a fresh ordered catalog of 3..12 short English service names and responsibilities. K is your actual list length. '
        'Use 1..32 characters for names and 1..96 for responsibilities as allowed by the schema. '
        'Return only services with name and responsibility, without members, anchors, IDs or prior plans. '
        'This call sees the complete TYPE inventory and a lossy package-call overview, not local source details or the complete graph.\n'+codec.compact(body))
    return io.payload(prompt,io.catalog_schema(),'catalog',seed)

def page(view,p,q):
    hs=q['handles'];edges=[row for row in view['edges'] if row[0] in hs or row[1] in hs]
    body=dict(base(view),catalog=p['catalog'],owner_columns=['TYPE','owner_or_UNASSIGNED'],
        current_owners=[[h,p['owners'].get(h,'UNASSIGNED')] for h in sorted(set(p['owners'])|set(p['unresolved']))],loads=q['loads'],
        selected_handles=hs,legal_destinations=q['destinations'],local={h:view['local'][h] for h in hs},
        incident_directed_edges=edges,edge_columns=['caller_TYPE','callee_TYPE','admitted_site_count'])
    return body

def owner_request(view,p,q,seed=1730):
    body=page(view,p,q)
    prompt=('Return one JSON object whose required literal TYPE keys are selected_handles and whose values are legal service IDs. '
        'Choose every destination yourself using this page and the fixed catalog. Preserve all other owners. '
        'Each incident edge is directed caller to callee; look up both readable names in the complete inventory. '
        'No metric estimates, extra fields, prose or omitted keys.\n'+codec.compact(body))
    payload=io.payload(prompt,io.owner_schema(q),'owners',seed)
    exposure=dict(handles=q['handles'],local_sha256={h:sha(raw(view['local'][h])) for h in q['handles']},
        edge_indices=[i for i,r in enumerate(view['edges']) if r[0] in q['handles'] or r[1] in q['handles']],
        incident_edges_sha256=sha(raw(body['incident_directed_edges'])),inventory_sha256=sha(raw(view['inventory'])),
        state_sha256=sha(raw(p)),request_sha256=sha(raw(payload)),local_complete=True,simultaneous_project_exposure=False,
        inherited_policy=view['source_policy'],limitations=LIMITATION)
    return payload,exposure

def check_page(view,p,q,payload,exposure,seed=1730):
    expected,manifest=owner_request(view,p,q,seed)
    require(payload==expected and exposure==manifest,'PAGE_EXPOSURE_MISMATCH')
    return True

def union(view,manifests,require_complete=True):
    hs=set();edges=set()
    for m in manifests:
        require(m['inventory_sha256']==sha(raw(view['inventory'])),'UNION_INVENTORY')
        require(m['edge_indices']==[i for i,r in enumerate(view['edges']) if r[0] in m['handles'] or r[1] in m['handles']],'UNION_INCIDENT_EDGES')
        for h in m['handles']:require(m['local_sha256'][h]==sha(raw(view['local'][h])),'UNION_LOCAL_FACTS')
        hs.update(m['handles']);edges.update(m['edge_indices'])
    result=dict(types_exposed=len(hs),types_total=len(view['local']),pairs_exposed=len(edges),pairs_total=len(view['edges']),
        exact_type_coverage=hs==set(view['local']),exact_pair_coverage=edges==set(range(len(view['edges']))),
        simultaneous_project_exposure=False,limitations=LIMITATION)
    if require_complete:require(result['exact_type_coverage'] and result['exact_pair_coverage'],'INCOMPLETE_EXPOSURE_UNION')
    return result

def fitted(view,p,e,accounting,native,seed=1730):
    reductions=[]
    maximum=io.question(p,e)['batch_size']
    for b in range(maximum,0,-1):
        q=io.question(p,e,b);payload,manifest=owner_request(view,p,q,seed);row=io.measure(payload,accounting)
        reductions.append(dict(batch_size=q['batch_size'],**row))
        if row['fits']:
            check_page(view,p,q,payload,manifest,seed)
            return io.Request(payload,'owners',accounting,native,seed),q,manifest,reductions
    raise io.CapacityBlocked('PAGE_CAPACITY_BLOCKED:'+codec.compact(reductions))
