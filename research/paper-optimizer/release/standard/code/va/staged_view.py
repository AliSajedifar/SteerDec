"""VA-LARGE-STAGED-1: explicit evidence selection and readable R2 projection.

This is a new experimental presentation, not old-protocol-equivalent.
Original model-view objects and every omitted field are retained in audit.
"""
from copy import deepcopy
from .common import raw,sha,require

VIEW='staged-readable-v1'
CONDITION='VA-LARGE-STAGED-1'
REVISION='va-staged-overview-batches-r2-focus-reference-v2'

def tables(value):
    """One level of named leaf columns with exact common fields printed once."""
    def leaves(v,path=()):
        if type(v) is dict and v and all('.' not in k for k in v):
            return {p:z for k in sorted(v) for p,z in leaves(v[k],path+(k,)).items()}
        return {'.'.join(path):v}
    values=value if type(value) is list else list(value.values()) if type(value) is dict else []
    if len(values)>2 and all(type(v) is dict and v and 'types' not in v for v in values):
        rows=[leaves(v) for v in values];keys=list(rows[0])
        if '' not in keys and all(list(r)==keys for r in rows):
            shared={k:rows[0][k] for k in keys if all(raw(r[k])==raw(rows[0][k]) for r in rows)}
            columns=[k for k in keys if k not in shared]
            tab={'shared':shared,'columns':columns,'rows':[[r[k] for k in columns] for r in rows]}
            if type(value) is dict:tab['keys']=list(value)
            if len(raw(tab))<len(raw(value)):return {'named_table':tab}
    if isinstance(value,list):return [tables(v) for v in value]
    if isinstance(value,dict):return {k:tables(v) for k,v in value.items()}
    return value

def expand(value):
    """Independent reader for the published, single-level named-table syntax."""
    if type(value) is list:return [expand(v) for v in value]
    if type(value) is not dict:return value
    if set(value)=={'named_table'}:
        t=value['named_table'];require(set(t) in ({'columns','rows','shared'},{'columns','rows','shared','keys'}),'STAGED_TABLE_FIELDS')
        columns=t['columns'];shared=t['shared'];paths=[*shared,*columns]
        require(len(paths)==len(set(paths)) and all(type(p) is str and p and all(p.split('.')) for p in paths),'STAGED_TABLE_PATHS')
        require(not any(a!=b and b.startswith(a+'.') for a in paths for b in paths),'STAGED_TABLE_PATH_OVERLAP')
        result=[]
        for row in t['rows']:
            require(type(row) is list and len(row)==len(columns),'STAGED_TABLE_ROW')
            obj={}
            for path,x in {**shared,**dict(zip(columns,row))}.items():
                bits=path.split('.');parent=obj
                for k in bits[:-1]:parent=parent.setdefault(k,{})
                parent[bits[-1]]=deepcopy(x)
            result.append(obj)
        if 'keys' in t:
            require(len(t['keys'])==len(result) and len(set(t['keys']))==len(result),'STAGED_TABLE_KEYS')
            return dict(zip(t['keys'],result))
        return result
    return {k:expand(v) for k,v in value.items()}

def project(view):
    v=deepcopy(view);omitted=[]
    def drop(obj,key,path,reason):
        if key in obj:
            omitted.append(dict(path=path+'.'+key,reason=reason,value=obj.pop(key)))
    for key in ('context_id','contract_hash','parent_state_id','preparation_id'):
        drop(v['parent'],key,'parent','Operational identity; full unprojected view retained in projection audit.')
    # One complete atom table replaces three separately rendered identity axes.
    # Source coordinates/modules are operational provenance; directly readable
    # names and declaration kinds remain beside every explicit owner.
    import re
    labels=v['model_channel']['labels'];parent=v['parent'];ids=parent['canonical_ids']
    atoms=[]
    for i,members,owner in parent['components']:
        h=ids[i];label=labels[h]
        match=re.fullmatch(re.escape(h)+r' mass=(\d+) (.+) \(([^;]+); ([^;]+); (.+)\)',label)
        require(match is not None and ' | ' not in label,'STAGED_READABLE_ATOM_HEADER')
        mass,name,kind,module,source=match.groups()
        atoms.append([i,h,name,kind,module,int(mass),members,owner])
    groups={}
    unit_axis=all(members==[i] and mass==1 for i,h,name,kind,module,mass,members,owner in atoms)
    for i,h,name,kind,module,mass,members,owner in atoms:
        package,sep,tail=name.rpartition('.')
        if not sep:package='';tail=name
        row=dict(index=i,handle=h,display_tail=tail,owner=owner)
        if not unit_axis:row.update(mass=mass,entity_indices=members)
        groups.setdefault((package,kind),[]).append(row)
    parent['atoms']=[dict(package_prefix=p,declaration_nesting=k,types=rows) for (p,k),rows in sorted(groups.items())]
    v['working_memory']['focus_encoding']=(
        'Integers in F references are zero-based TYPE indices in parent.atoms; '
        'index i maps to handle T plus (i+1) zero-padded to four digits (0 -> T0001). '
        'Each F reference is a complete six-component set; an exclusion forbids that whole set, '
        'not its individual members or other overlapping sets.')
    parent['atom_membership_rule']='Every atom has exactly mass 1 and entity_indices=[its index], verified over the entire axis.' if unit_axis else 'Explicit mass and entity_indices on each row.'
    for key in ('canonical_ids','components'):
        drop(parent,key,'parent','Exact identity/ownership axis retained once in parent.atoms.')
    drop(v['model_channel'],'labels','model_channel','Names/kind/mass retained in parent.atoms; module/source coordinates retained in bounded cards and unprojected audit.')
    parent['table_schema']['components']='See parent.atoms type groups. Qualified display name is package_prefix + dot + display_tail (empty prefix: tail). Every type carries its original index; graph/focus indices refer to it. Groups are presentation only, never services.'
    edges={}
    for a,b,w in parent.pop('weighted_edges'):edges.setdefault(str(a),[]).append([b,w])
    parent['weighted_edges_by_source']=edges
    parent['table_schema']['weighted_edges']='Complete adjacency rows: source index -> [[target index, exact weight],...]; each original undirected edge once, no filtering.'
    # Canonical aliases already identify every component in parent. These labels
    # are index:canonical-hash, not source names or scientific operands.
    aid=v['structural_aid'];columns=aid['columns']
    if 'label' in columns:
        j=columns.index('label')
        from .channel import CURRENT
        ctx=CURRENT.get()
        for row in aid['rows']:
            require(re.fullmatch(str(row[0])+r':type:[0-9a-f]{64}',row[j]) is not None,'STAGED_AUDIT_LABEL_FORMAT')
            if ctx is not None:require(row[j]==str(row[0])+':'+ctx['forward'][ids[row[0]]],'STAGED_DUPLICATE_IDENTITY')
        omitted.append(dict(path='structural_aid.rows[*].label',reason='Duplicate canonical component identity.',value=[r[j] for r in aid['rows']]))
        aid['columns']=[c for i,c in enumerate(columns) if i!=j]
        aid['rows']=[[x for i,x in enumerate(r) if i!=j] for r in aid['rows']]
    # Owner and entity count are exact duplicates of the atom table, not
    # new aggregated boundary facts. Require equality before factoring them.
    for key in ('owner_service_index','member_count'):
        j=aid['columns'].index(key)
        for row in aid['rows']:
            a=atoms[row[0]]
            require(row[j]==(aid['service_order'].index(a[-1]) if key=='owner_service_index' else len(a[-2])),'STAGED_DUPLICATE_FACT_DISAGREEMENT')
        omitted.append(dict(path='structural_aid.rows[*].'+key,reason='Exact duplicate of parent.atoms owner/entity_indices.',value=[r[j] for r in aid['rows']]))
        aid['columns'].pop(j);aid['rows']=[r[:j]+r[j+1:] for r in aid['rows']]
    j=aid['columns'].index('within_component_weight')
    if aid['rows'] and all(r[j]==aid['rows'][0][j] for r in aid['rows']):
        aid['shared_for_every_row']={'within_component_weight':aid['rows'][0][j]}
        aid['columns'].pop(j);aid['rows']=[r[:j]+r[j+1:] for r in aid['rows']]
    # Identical participation counts are one fact with an explicit list of
    # components. Every original row index is present; null stays null. This
    # never assigns zero to a missing/unavailable observation.
    participation=v['working_memory']['known_coverage_now']['component_participation']
    rows=participation['rows'];groups={}
    for row in rows:
        key=raw(row[1:]).decode();groups.setdefault(key,dict(counts=row[1:],component_indices=[]))['component_indices'].append(row[0])
    grouped=list(groups.values())
    for group in grouped:
        indices=group['component_indices'];runs=[]
        for i in indices:
            if runs and i==runs[-1][1]+1:runs[-1][1]=i
            else:runs.append([i,i])
        if len(raw(runs))+24<len(raw(indices)):
            group.pop('component_indices');group['inclusive_component_index_ranges']=runs
    if len(raw(grouped))<len(raw(rows)):
        participation.pop('rows');participation['identical_count_groups']=grouped
        participation['group_rule']='Each explicitly listed component has exactly the shown counts in columns[1:] order. Every original row is represented once; absent or unknown is never zero.'
    # Keep equality links between assessments, examples and coverage without
    # repeating opaque SHA digests. All alias bindings are in the full audit.
    identities={}
    audit_keys={'table_hash','operation_id','evaluation_context_id','identity','complete_table_hashes'}
    def alias(x):
        if isinstance(x,str) and len(x)==64 and all(c in '0123456789abcdef' for c in x):
            if x not in identities:identities[x]='audit'+str(len(identities)+1)
            return identities[x]
        if isinstance(x,list):return [alias(z) for z in x]
        return x
    def walk(x):
        if isinstance(x,dict):return {k:alias(z) if k in audit_keys else walk(z) for k,z in x.items()}
        if isinstance(x,list):return [walk(z) for z in x]
        return x
    v=walk(v)
    return v,dict(version=REVISION,omitted=omitted,audit_identity_aliases={v:k for k,v in identities.items()},
                  field_map=dict(atom_identity='parent.atoms; package_prefix + display_tail; every explicit index, handle and owner',
                    entity_membership='parent.atom_membership_rule only when verified over every atom, otherwise explicit per type',
                    weighted_graph='parent.weighted_edges_by_source; exact edge multiset and weights',
                    semantic_history='All original non-audit fields retained; named table shared fields are literal repeated facts',
                    omitted_fields='staged_readable_projection.omitted[].value and unprojected_view in each request projection audit'),
                  unprojected_view=view,unprojected_sha256=sha(raw(view)),
                  rule='Only explicit audit identities and duplicate canonical labels. All other fields retained, including unknown/null and all history.')

def render(view):
    v,_=project(view)
    wire=tables(v)
    require(raw(expand(wire))==raw(v),'STAGED_READABLE_ROUNDTRIP')
    return ('VA-LARGE-STAGED-1 readable R2 presentation. Named columns specify every row field; null remains unknown, never zero. '
            'A named_table has dot-path columns, exact shared fields for every row, and optional object keys. No missing field is inferred. '
            'auditN denotes an equality-preserving record reference whose digest is retained in audit. '
            'All graph edges, owners, operands, exclusions and semantic history are present.\n'+raw(wire).decode().strip())
