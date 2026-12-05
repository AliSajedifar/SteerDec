"""Inherited readable codec plus lossless omission-count factoring, no routing."""
from collections import Counter
from copy import deepcopy
import json
from .common import raw,sha,require
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)

VERSION='TASK54_LOSSLESS_SOURCE_OMISSIONS_V1'


LEGEND=(
    'Lossless catalog wire legend: META preserves the original JSON metadata and context; its null types/rows placeholders are filled by the T and M/F/A records below. '
    'PACKAGE_PREFIX is prepended once to every package_legend value. SYNTAX maps $number references to exact type-syntax strings, with no recursive expansion. '
    'Tab-separated T rows join the original inventory and declaration rows: TYPE, package_ID, name_suffix, optional JSON inventory tail, optional selection (O=ordinary default, A=accessor_fallback, N=none_recorded). '
    'Subsequent M/F/A rows belong to that T until the next T, in original order. M columns: exact method name, parameter count:types separated by | (0: is empty; ? is UNAVAILABLE), return type, optional visibility (PUBLIC default). '
    'F columns: exact field name, declared type syntax, target TYPE. A columns: declared target name or TYPE, exact annotation spelling. No M/F/A rows means the corresponding empty list. '
    'Cells use JSON string escapes without surrounding quotes; escaped characters are literal, not separators. A leading @ introduces a literal JSON value; a leading $number is a SYNTAX reference. '
    'Ordinary names remain literal. Original defaults and UNAVAILABLE markers retain their stated meaning. The wire hash binds the complete decoded selected payload. This is a representation of the same evidence, not added evidence or an ownership instruction.'
    ' O rows after M/F/A give three available counts: methods, fields, annotations. Selected counts equal the number of M/F/A rows for that TYPE. Without O, available counts equal selected counts. This exactly restores omissions.per_TYPE in original TYPE order; omitted count is available minus selected.'
)


SELECTION={'ordinary':'O','accessor_fallback':'A','none_recorded':'N'}


def _atom(value,syntax=None):
    if syntax is not None and isinstance(value,str) and value in syntax:return '$'+syntax[value]
    if not isinstance(value,str):return '@'+compact(value)
    encoded=json.dumps(value,ensure_ascii=False)[1:-1].replace('|','\\u007c')
    if encoded.startswith(('@','$')):encoded='\\u%04x'%ord(encoded[0])+encoded[1:]
    return encoded


def encode(body):
    """Factor only repeated representation; all selected semantic values survive."""
    meta=deepcopy(body);types=meta['inventory']['types'];rows=meta['catalog_behavior']['rows']
    meta['inventory']['types']=None;meta['catalog_behavior']['rows']=None
    omissions=meta['omissions']['per_TYPE'];meta['omissions']['per_TYPE']=None
    require([r[0] for r in omissions]==[r[0] for r in types] and all(len(r)==7 for r in omissions),'OMISSION_TYPE_ORDER')
    require([r[0] for r in types]==[r[0] for r in rows] and len({r[0] for r in types})==len(types),'WIRE_TYPE_ASSOCIATION')
    require(all(len(r)==5 for r in rows),'WIRE_BEHAVIOR_COLUMNS')
    syntax_counts=Counter()
    for _,selection,methods,fields,annotations in rows:
        require(selection in SELECTION,'WIRE_SELECTION')
        for m in methods:
            require(len(m)==4 and (isinstance(m[1],list) or m[1]=='UNAVAILABLE'),'WIRE_METHOD_COLUMNS')
            syntax_counts.update(m[1] if isinstance(m[1],list) else [])
            syntax_counts.update([m[2]])
        for f in fields:
            require(len(f)==3,'WIRE_FIELD_COLUMNS');syntax_counts.update([f[1]])
        require(all(len(a)==2 for a in annotations),'WIRE_ANNOTATION_COLUMNS')
    # A single level, exact repetition dictionary; no shortening of unique syntax.
    repeated=sorted(s for s,n in syntax_counts.items() if isinstance(s,str) and len(s)>=18 and n>=2)
    syntax={s:str(i+1) for i,s in enumerate(repeated)}
    packages=meta['inventory']['package_legend'];parts=[v.split('.') for v in packages.values()]
    common=[]
    for columns in zip(*parts):
        if len(set(columns))!=1:break
        common.append(columns[0])
    prefix='.'.join(common) if common else ''
    if prefix:meta['inventory']['package_legend']={k:v[len(prefix):] for k,v in packages.items()}
    lines=[VERSION+' '+sha(raw(body)), 'PACKAGE_PREFIX\t'+_atom(prefix),
           'SYNTAX\t'+compact({v:k for k,v in syntax.items()}),'META\t'+compact(meta)]
    for inventory,behavior,omission in zip(types,rows,omissions):
        h,selection,methods,fields,annotations=behavior
        require(len(inventory)>=3,'WIRE_INVENTORY_COLUMNS')
        cells=['T']+[_atom(v) for v in inventory[:3]]
        tail=inventory[3:];code=SELECTION[selection]
        if tail or code!='O':cells.append(compact(tail) if tail else '')
        if code!='O':cells.append(code)
        lines.append('\t'.join(cells))
        for name,params,ret,visibility in methods:
            values=['M',_atom(name),'?' if params=='UNAVAILABLE' else str(len(params))+':'+ '|'.join(_atom(p,syntax) for p in params),_atom(ret,syntax)]
            if visibility!='PUBLIC':values.append(_atom(visibility))
            lines.append('\t'.join(values))
        for name,typ,target in fields:lines.append('\t'.join(['F',_atom(name),_atom(typ,syntax),_atom(target)]))
        for target,spelling in annotations:lines.append('\t'.join(['A',_atom(target),_atom(spelling)]))
        selected=[len(methods),len(fields),len(annotations)];available=[omission[i] for i in (1,3,5)]
        require(selected==[omission[i] for i in (2,4,6)] and all(type(a) is int and a>=s for a,s in zip(available,selected)),'EXACT_OMISSION_COUNTS')
        if available!=selected:lines.append('\t'.join(['O']+[str(v) for v in available]))
    return '\n'.join(lines)


def decode(wire):
    """Independent parser; no encoder or default-normalization round trip is used."""
    lines=wire.split('\n');require(len(lines)>=4,'WIRE_HEADER')
    revision,digest=lines[0].split(' ',1);require(revision==VERSION and len(digest)==64,'WIRE_REVISION')
    require(lines[1].startswith('PACKAGE_PREFIX\t') and lines[2].startswith('SYNTAX\t') and lines[3].startswith('META\t'),'WIRE_METADATA_ORDER')
    syntax=json.loads(lines[2].split('\t',1)[1]);require(type(syntax) is dict and all(type(v) is str for v in syntax.values()),'WIRE_SYNTAX_LEGEND')
    def atom(cell):
        if cell.startswith('$'):
            require(cell[1:] in syntax,'WIRE_SYNTAX_REFERENCE');return syntax[cell[1:]]
        if cell.startswith('@'):return json.loads(cell[1:])
        return json.loads('"'+cell+'"')
    prefix=atom(lines[1].split('\t',1)[1]);require(type(prefix) is str,'WIRE_PACKAGE_PREFIX')
    body=json.loads(lines[3].split('\t',1)[1]);require(body['inventory']['types'] is None and body['catalog_behavior']['rows'] is None,'WIRE_DUPLICATE_ROWS')
    body['inventory']['package_legend']={k:prefix+v for k,v in body['inventory']['package_legend'].items()}
    require(body['omissions']['per_TYPE'] is None,'OMISSION_PLACEHOLDER')
    types=[];rows=[];current=None;phase=0;seen=set();available_counts={};selections={'O':'ordinary','A':'accessor_fallback','N':'none_recorded'}
    for line in lines[4:]:
        cells=line.split('\t');kind=cells[0]
        if kind=='T':
            require(4<=len(cells)<=6,'WIRE_TYPE_COLUMNS')
            inventory=[atom(c) for c in cells[1:4]]
            tail=json.loads(cells[4]) if len(cells)>4 and cells[4] else []
            require(type(tail) is list,'WIRE_INVENTORY_TAIL');inventory.extend(tail)
            code=cells[5] if len(cells)==6 else 'O';require(code in selections,'WIRE_SELECTION_CODE')
            h=inventory[0];require(type(h) is str and h not in seen,'WIRE_DUPLICATE_TYPE');seen.add(h)
            types.append(inventory);current=[h,selections[code],[],[],[]];rows.append(current);phase=0
        elif kind=='M':
            require(current is not None and phase<=0 and len(cells) in (4,5),'WIRE_METHOD_ORDER')
            if cells[2]=='?':params='UNAVAILABLE'
            else:
                count,encoded=cells[2].split(':',1);require(count.isdigit(),'WIRE_PARAMETER_COUNT');count=int(count)
                require(count>0 or encoded=='','WIRE_EMPTY_PARAMETERS')
                params=[atom(p) for p in encoded.split('|')] if count else []
                require(len(params)==count,'WIRE_PARAMETER_COUNT')
            current[2].append([atom(cells[1]),params,atom(cells[3]),atom(cells[4]) if len(cells)==5 else 'PUBLIC'])
        elif kind=='F':
            require(current is not None and phase<=1 and len(cells)==4,'WIRE_FIELD_ORDER');phase=1
            current[3].append([atom(c) for c in cells[1:]])
        elif kind=='A':
            require(current is not None and phase<=2 and len(cells)==3,'WIRE_ANNOTATION_ORDER');phase=2
            current[4].append([atom(c) for c in cells[1:]])
        elif kind=='O':
            require(current is not None and phase<=2 and len(cells)==4 and all(x.isdigit() for x in cells[1:]),'OMISSION_ROW')
            require(current[0] not in available_counts,'DUPLICATE_OMISSION_ROW');phase=3
            available_counts[current[0]]=[int(x) for x in cells[1:]]
        else:require(False,'WIRE_ROW_KIND')
    body['inventory']['types']=types;body['catalog_behavior']['rows']=rows
    body['omissions']['per_TYPE']=[]
    for h,selection,methods,fields,annotations in rows:
        selected=[len(methods),len(fields),len(annotations)];available=available_counts.get(h,selected)
        require(all(a>=s for a,s in zip(available,selected)),'DECODED_OMISSION_COUNTS')
        body['omissions']['per_TYPE'].append([h]+[v for a,s in zip(available,selected) for v in (a,s)])
    require(sha(raw(body))==digest,'WIRE_DECODED_PAYLOAD_HASH')
    return body


