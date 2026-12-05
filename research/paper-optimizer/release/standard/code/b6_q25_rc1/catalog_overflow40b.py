"""Readable, exactly reversible catalog serialization, used only after measured overflow."""
from collections import Counter
from copy import deepcopy
import json
from .binding import raw,sha,require
from .bounded_evidence import compact
from .paged_io import measure

VERSION='B6_CATALOG_LOSSLESS_OVERFLOW_V1'
LEGEND=(
    'Lossless catalog wire legend: META preserves the original JSON metadata and context; its null types/rows placeholders are filled by the T and M/F/A records below. '
    'PACKAGE_PREFIX is prepended once to every package_legend value. SYNTAX maps $number references to exact type-syntax strings, with no recursive expansion. '
    'Tab-separated T rows join the original inventory and declaration rows: TYPE, package_ID, name_suffix, optional JSON inventory tail, optional selection (O=ordinary default, A=accessor_fallback, N=none_recorded). '
    'Subsequent M/F/A rows belong to that T until the next T, in original order. M columns: exact method name, parameter count:types separated by | (0: is empty; ? is UNAVAILABLE), return type, optional visibility (PUBLIC default). '
    'F columns: exact field name, declared type syntax, target TYPE. A columns: declared target name or TYPE, exact annotation spelling. No M/F/A rows means the corresponding empty list. '
    'Cells use JSON string escapes without surrounding quotes; escaped characters are literal, not separators. A leading @ introduces a literal JSON value; a leading $number is a SYNTAX reference. '
    'Ordinary names remain literal. Original defaults and UNAVAILABLE markers retain their stated meaning. The wire hash binds the complete decoded selected payload. This is a representation of the same evidence, not added evidence or an ownership instruction.'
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
    for inventory,behavior in zip(types,rows):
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
    types=[];rows=[];current=None;phase=0;seen=set();selections={'O':'ordinary','A':'accessor_fallback','N':'none_recorded'}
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
            require(current is not None and len(cells)==3,'WIRE_ANNOTATION_ORDER');phase=2
            current[4].append([atom(c) for c in cells[1:]])
        else:require(False,'WIRE_ROW_KIND')
    body['inventory']['types']=types;body['catalog_behavior']['rows']=rows
    require(sha(raw(body))==digest,'WIRE_DECODED_PAYLOAD_HASH')
    return body


def selected_payload(payload):
    marker='\n'+LEGEND+'\n'
    if marker in payload['prompt']:
        prefix,wire=payload['prompt'].split(marker)
        body=decode(wire)
        return body,dict(revision=VERSION,decoded_selected_payload_sha256=sha(raw(body)))
    body=json.loads(payload['prompt'].rsplit('\n',1)[1])
    return body,None


def route(original,accounting):
    require(accounting.verified,'PINNED_TOKENIZER_REQUIRED')
    measurement=measure(original,accounting)
    if measurement['fits']:return original,None
    prefix,encoded=original['prompt'].rsplit('\n',1);body=json.loads(encoded);wire=encode(body)
    require(compact(decode(wire))==compact(body),'WIRE_EXACT_ROUND_TRIP')
    payload=dict(original,prompt=prefix+'\n'+LEGEND+'\n'+wire)
    identity=dict(revision=VERSION,original_request_sha256=sha(raw(original)),
        decoded_selected_payload_sha256=sha(raw(body)),wire_request_sha256=sha(raw(payload)),
        original_input_tokens=measurement['input_tokens'],original_input_bytes=measurement['input_bytes'])
    return payload,identity
