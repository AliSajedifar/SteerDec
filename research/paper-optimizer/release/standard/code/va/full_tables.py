"""Versioned readable full-population presentation; no scientific selection."""
from copy import deepcopy
from collections import defaultdict
from .common import raw,sha,require
from . import staged_view,prefix_view

VIEW='staged-readable-tables-v2'
CONDITION='VA-ROLLER-STAGED-1'
REVISION='va-staged-full-tables-focus-tree-v2'

def overview(e):
    """All type names/kinds/masses and first selected method; remaining bounded facts are in batches."""
    import re
    groups={};exposure={}
    for h,card in e['cards'].items():
        lines=card.splitlines()
        m=re.fullmatch(re.escape(h)+r' mass=(\d+) (.+) \(([^;]+); ([^;]+); (.+)/([^/]+)\)',lines[0])
        require(m is not None and ' | ' not in lines[0],'FULL_TABLES_HEADER')
        mass,name,kind,module,directory,fileline=m.groups();package,sep,tail=name.rpartition('.')
        fields=[];values=[]
        for field in ('methods',):
            line=next((x for x in lines if x.startswith(field+': ')),None)
            values.append(line.split(': ',1)[1].split('; ',1)[0] if line else None)
            if line:fields.append(field)
        groups.setdefault((package,kind),[]).append([h,tail if sep else name,int(mass),*values])
        exposure[h]=dict(header='qualified name/kind/mass; module/source coordinates in batch card and audit',synopsis_fields=fields,
            selected_record_indices={k:e['exposure'][h]['selected_records'][k][:1] for k in fields},remaining='Detailed bounded card in fixed batch; complete stored source unchanged.')
    sections=['GLOBAL TYPE TABLES. Each group declares literal package and kind/nesting. These are presentation groups, never services. Columns: handle, name tail, mass, first selected method. Source coordinates and other selected typed/call facts appear in each ownership batch card, not this overview. null means no such selected field. Qualified name = package + dot + name tail.']
    for meta,rows in sorted(groups.items()):
        sections.append('GROUP '+raw(dict(zip(('package','kind_nesting'),meta))).decode().strip()+'\n'+raw(rows).decode().strip())
    # Only one existing readable prefix layer; roundtrip checked by that module.
    return prefix_view.render_text('\n'.join(sections)),exposure

def project(view):
    v,audit=staged_view.project(view);p=v['parent'];services=p['services']
    for group in p['atoms']:
        rows=[]
        for atom in group['types']:
            require(atom['handle']=='T'+str(atom['index']+1).zfill(4),'FULL_TABLES_HANDLE_AXIS')
            require(set(atom)=={'index','handle','display_tail','owner'},'FULL_TABLES_UNIT_TYPE_AXIS')
            rows.append([atom['index'],atom['display_tail'],services.index(atom['owner'])])
        group['type_rows']=rows;del group['types']
    p['atom_columns']=['index','display_tail','owner_service_index']
    p['handle_rule']='T plus (index+1) zero-padded to four decimal digits; verified for every type. Names remain explicit. Service indices address parent.services.'
    edges=p.pop('weighted_edges_by_source');packed=[]
    for source,rows in sorted(edges.items(),key=lambda item:int(item[0])):
        previous=0;targets=[]
        for target,weight in rows:
            delta=target-previous;previous=target
            targets.append(delta if weight==1 else [delta,weight])
        packed.append([int(source),targets])
    p['weighted_delta_adjacency']=packed
    p['adjacency_columns']='[absolute source index, target entries]. First target entry is its absolute index; later entries are positive differences from the previous target in that row. An integer entry has weight 1; [entry,weight] has that exact weight. Sum the differences to recover every target; no implicit edge. Every original undirected edge once. Isolates remain in atoms.'
    aid=v['structural_aid'];require(aid['service_order']==services,'FULL_TABLES_SERVICE_AXIS');j=aid['columns'].index('boundary_weight_by_service')
    # This is exactly duplicated arithmetic, never audit-only classification.
    # Check all entries against complete G + owners before factoring the table.
    owners={i:s for g in p['atoms'] for i,name,s in g['type_rows']};vectors={i:[0]*len(services) for i in owners}
    for source,rows in edges.items():
        x=int(source)
        for y,w in rows:
            require(x!=y,'FULL_TABLES_SELF_EDGE')
            vectors[x][owners[y]]+=w;vectors[y][owners[x]]+=w
    for row in aid['rows']:require(row[j]==vectors[row[0]],'FULL_TABLES_DERIVED_BOUNDARY_DISAGREEMENT')
    require(aid['columns']==['component_id_index','boundary_weight_by_service'] and aid.get('shared_for_every_row')=={'within_component_weight':0},'FULL_TABLES_UNIT_BOUNDARY_SCHEMA')
    require([r[0] for r in aid['rows']]==list(range(len(owners))),'FULL_TABLES_COMPLETE_BOUNDARY_AXIS')
    del aid['rows']
    aid['exact_duplicate_rule']='For EVERY atom i in ascending index order, row=[i,boundary_vector]. boundary_vector[s]=sum of exact weights of all edges incident on i whose OTHER endpoint owner is service_order[s]. Full G and all owners are above; known absence contributes zero. Within-component weight is exactly zero for this verified unit-mass axis. The host checked every original entry equals this rule before factoring; this changes presentation, not the values.'
    # Service effect tables repeat the same nine named operand fields for every
    # affected service. A readable matrix shares those field names once.
    def effect_tables(x):
        if type(x) is list:return [effect_tables(z) for z in x]
        if type(x) is not dict:return x
        out={k:effect_tables(z) for k,z in x.items()}
        effects=x.get('affected_services')
        columns=[a+'.'+b for a in ('before','after','delta') for b in ('L','B','CF')]
        if type(effects) is dict and effects and all(type(t) is dict and set(t)=={'before','after','delta'} and all(type(t[a]) is dict and set(t[a])=={'L','B','CF'} for a in t) for t in effects.values()):
            table=dict(service_effect_columns=['service',*columns],rows=[[sid,*[t[a][b] for a in ('before','after','delta') for b in ('L','B','CF')]] for sid,t in effects.items()])
            if len(raw(table))<len(raw(effects)):out['affected_services']=table
        return out
    v=effect_tables(v)
    audit.update(full_tables_revision=REVISION,full_tables_field_map=dict(atoms='type_rows + atom_columns + handle_rule + parent.services',
        graph='weighted_delta_adjacency + adjacency_columns; positive differences and every exact weight',boundary='structural_aid exact_duplicate_rule verified against every complete original vector',
        history='All fields retained; affected_services.service_effect_columns names every matrix cell; named tables factor identical leaf fields'))
    return v,audit

def expand(v):
    v=deepcopy(v);p=v['parent'];services=p['services']
    for group in p['atoms']:
        group['types']=[dict(index=i,handle='T'+str(i+1).zfill(4),display_tail=name,owner=services[s]) for i,name,s in group.pop('type_rows')]
    p.pop('atom_columns');p.pop('handle_rule');edges={}
    for source,entries in p.pop('weighted_delta_adjacency'):
        rows=[];target=0
        for entry in entries:
            delta,w=(entry,1) if type(entry) is int else entry
            target+=delta;rows.append([target,w])
        edges[str(source)]=rows
    p['weighted_edges_by_source']=edges;p.pop('adjacency_columns')
    aid=v['structural_aid'];owners={a['index']:aid['service_order'].index(a['owner']) for g in p['atoms'] for a in g['types']}
    vectors={i:[0]*len(aid['service_order']) for i in owners}
    for source,rows in edges.items():
        x=int(source)
        for y,w in rows:vectors[x][owners[y]]+=w;vectors[y][owners[x]]+=w
    aid['rows']=[[i,vectors[i]] for i in sorted(owners)];aid.pop('exact_duplicate_rule')
    def effects_back(x):
        if type(x) is list:return [effects_back(z) for z in x]
        if type(x) is not dict:return x
        out={k:effects_back(z) for k,z in x.items()}
        table=x.get('affected_services')
        if type(table) is dict and set(table)=={'service_effect_columns','rows'}:
            effects={}
            for row in table['rows']:
                sid=row[0];terms={}
                for field,value in zip(table['service_effect_columns'][1:],row[1:]):
                    a,b=field.split('.');terms.setdefault(a,{})[b]=value
                effects[sid]=terms
            out['affected_services']=effects
        return out
    return effects_back(v)

def render(view):
    v,_=project(view);previous,_=staged_view.project(view)
    require(raw(expand(v))==raw(previous),'FULL_TABLES_SCIENTIFIC_ROUNDTRIP')
    wire=staged_view.tables(v)
    require(raw(staged_view.expand(wire))==raw(v),'FULL_TABLES_NAMED_ROUNDTRIP')
    return ('FULL_TABLES '+REVISION+'. Named-table dot-path columns and shared values are literal fields. '
        'All identities/readable names, owners, graph weights, constraints, operands, history and whole-set exclusions remain. '
        'Numeric target differences decode by cumulative addition; boundary totals factor exact arithmetic duplicated by graph and owners. '
        'Service effect matrices name each before/after/delta L/B/CF field once for all services; every cell is explicit. Transport/type grouping never implies a service.\n'+raw(wire).decode().strip())
