"""Lossless, self-contained JSON presentation; no evidence or search selection."""
import json
from collections import Counter
VIEW='bounded-readable-dedup-v2'
REVISION='va-inline-context-and-row-tables-v2'
GUIDE=('COMPACT_VIEW '+REVISION+': self-contained lossless JSON. '
    'Expand {"$ref":name} from definitions recursively, including columns/paths. '
    '{"$rows":{"columns":[...],"values":[...]}} zips each row with field names into an ordered object list. '
    '{"$record":[name,[...]]} zips one row with definitions[name]. '
    '{"$table":{"paths":[["field","nested"],...],"values":[...]}} assigns each row to named nested leaf paths; '
    'optional "keys":[...] makes a keyed object instead of a list. '
    '{"$literal":object} escapes reserved keys. All facts/history remain; no external retrieval or new constraints.\n')
RESERVED={'$ref','$rows','$record','$table','$literal'}
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)

def encode(value):
    counts=Counter();shapes=Counter()
    def count(v):
        key=canonical(v)
        if isinstance(v,(dict,list,str)) and len(key)>=64:counts[key]+=1
        if isinstance(v,dict):
            if not set(v)&RESERVED:shapes[tuple(sorted(v))]+=1
            for x in v.values():count(x)
        elif isinstance(v,list):
            for x in v:count(x)
    count(value);definitions={};names={};columns={};path_names={}
    for keys,n in sorted(shapes.items()):
        if len(keys)>=3 and n>=3 and (n-1)*len(canonical(keys))>n*30+32:
            name='K'+str(len(columns)+1).zfill(4);columns[keys]=name;definitions[name]=list(keys)
    def leaves(v,path=()):
        if isinstance(v,dict) and v and not set(v)&RESERVED:
            return [entry for k in sorted(v) for entry in leaves(v[k],path+(k,))]
        return [(path,v)]
    def table(values,keys=None):
        if len(values)<3 or not all(isinstance(v,dict) and v and not set(v)&RESERVED for v in values):return None
        rows=[leaves(v) for v in values];paths=[p for p,x in rows[0]]
        if not all([p for p,x in row]==paths for row in rows):return None
        path_value=[list(p) for p in paths];path_key=canonical(path_value)
        if len(path_key)>=64:
            if path_key not in path_names:
                name='P'+str(len(path_names)+1).zfill(4);path_names[path_key]=name;definitions[name]=path_value
            path_value={'$ref':path_names[path_key]}
        result=dict(paths=path_value,values=[[visit(x) for p,x in row] for row in rows])
        if keys is not None:result['keys']=keys
        return {'$table':result}
    def body(v):
        if isinstance(v,dict):
            result={k:visit(x) for k,x in v.items()}
            if set(result)&RESERVED:return {'$literal':result}
            keys=tuple(sorted(v));name=columns.get(keys)
            if name:
                record={'$record':[name,[result[k] for k in keys]]}
                if len(canonical(record))<len(canonical(result)):result=record
            tab=table([v[k] for k in sorted(v)],list(sorted(v)))
            if tab and len(canonical(tab))<len(canonical(result)):return tab
            return result
        if isinstance(v,list):
            result=[visit(x) for x in v]
            if len(v)>=3 and all(isinstance(x,dict) and not set(x)&RESERVED and set(x)==set(v[0]) for x in v):
                keys=tuple(sorted(v[0]));name=columns.get(keys)
                rows={'$rows':dict(columns={'$ref':name} if name else list(keys),values=[[visit(x[k]) for k in keys] for x in v])}
                if len(canonical(rows))<len(canonical(result)):result=rows
            tab=table(v)
            if tab and len(canonical(tab))<len(canonical(result)):return tab
            return result
        return v
    def visit(v):
        key=canonical(v);n=counts.get(key,0)
        if n>=2 and (n-1)*len(key)>n*24+32:
            if key not in names:
                name='D'+str(len(names)+1).zfill(4);names[key]=name;definitions[name]=body(v)
            return {'$ref':names[key]}
        return body(v)
    root=visit(value)
    # Row-table alternatives may have constructed definitions that are no longer used.
    used=set()
    def referenced(v):
        if isinstance(v,dict):
            if set(v)=={'$literal'}:
                for x in v['$literal'].values():referenced(x)
                return
            if set(v)=={'$ref'}:
                name=v['$ref']
                if name not in used:used.add(name);referenced(definitions[name])
            elif set(v)=={'$record'}:
                name,values=v['$record']
                if name not in used:used.add(name);referenced(definitions[name])
                referenced(values)
            else:
                for x in v.values():referenced(x)
        elif isinstance(v,list):
            for x in v:referenced(x)
    referenced(root)
    result=dict(format=REVISION,definitions={k:v for k,v in definitions.items() if k in used},decision=root)
    if decode(result)!=value:raise ValueError('COMPACT_VIEW_ROUNDTRIP')
    return result

def decode(envelope):
    if set(envelope)!={'format','definitions','decision'} or envelope['format']!=REVISION:raise ValueError('COMPACT_VIEW_FORMAT')
    definitions=envelope['definitions'];active=set();cache={}
    def valid_columns(columns):
        if not isinstance(columns,list) or not all(isinstance(k,str) for k in columns) or len(columns)!=len(set(columns)):
            raise ValueError('COMPACT_VIEW_COLUMNS')
        return columns
    def record(columns,values):
        if not isinstance(values,list) or len(values)!=len(columns):raise ValueError('COMPACT_VIEW_ROW')
        return dict(zip(columns,[visit(x) for x in values]))
    def visit(v):
        if isinstance(v,list):return [visit(x) for x in v]
        if not isinstance(v,dict):return v
        if set(v)=={'$ref'}:
            key=v['$ref']
            if key not in definitions or key in active:raise ValueError('COMPACT_VIEW_REFERENCE')
            if key not in cache:
                active.add(key);cache[key]=visit(definitions[key]);active.remove(key)
            return cache[key]
        if set(v)=={'$literal'}:return {k:visit(x) for k,x in v['$literal'].items()}
        if set(v)=={'$record'}:
            entry=v['$record']
            if not isinstance(entry,list) or len(entry)!=2 or not isinstance(entry[0],str):raise ValueError('COMPACT_VIEW_RECORD')
            columns=valid_columns(visit({'$ref':entry[0]}))
            return record(columns,entry[1])
        if set(v)=={'$rows'}:
            table=v['$rows']
            if set(table)!={'columns','values'} or not isinstance(table['values'],list):raise ValueError('COMPACT_VIEW_COLUMNS')
            columns=valid_columns(visit(table['columns']))
            return [record(columns,row) for row in table['values']]
        if set(v)=={'$table'}:
            table=v['$table']
            if set(table) not in ({'paths','values'},{'paths','values','keys'}):raise ValueError('COMPACT_VIEW_TABLE')
            paths=visit(table['paths']);values=table['values']
            if not isinstance(paths,list) or not paths or not isinstance(values,list):raise ValueError('COMPACT_VIEW_PATHS')
            known=set()
            for path in paths:
                if not isinstance(path,list) or not path or not all(isinstance(k,str) for k in path):raise ValueError('COMPACT_VIEW_PATHS')
                path=tuple(path)
                if path in known or any(path[:len(p)]==p or p[:len(path)]==path for p in known):raise ValueError('COMPACT_VIEW_PATHS')
                known.add(path)
            result=[]
            for row in values:
                if not isinstance(row,list) or len(row)!=len(paths):raise ValueError('COMPACT_VIEW_ROW')
                obj={}
                for path,x in zip(paths,row):
                    parent=obj
                    for key in path[:-1]:parent=parent.setdefault(key,{})
                    parent[path[-1]]=visit(x)
                result.append(obj)
            if 'keys' in table:
                keys=valid_columns(table['keys'])
                if len(keys)!=len(result):raise ValueError('COMPACT_VIEW_ROW')
                return dict(zip(keys,result))
            return result
        if set(v)&RESERVED:raise ValueError('COMPACT_VIEW_LITERAL_ESCAPE')
        return {k:visit(x) for k,x in v.items()}
    return visit(envelope['decision'])

def render(value):return GUIDE+canonical(encode(value))
