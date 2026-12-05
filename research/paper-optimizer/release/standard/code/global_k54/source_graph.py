"""Unchanged source-only graph and formal-parameter helpers; no metric imports."""
from collections import Counter
from .common import sha,require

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


