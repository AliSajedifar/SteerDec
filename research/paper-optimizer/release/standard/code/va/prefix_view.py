"""Readable, reversible local prefix/metadata notation over the selected view.

This module never selects facts, assigns owners, or changes source availability.
Definitions contain literal text, not recursive references. Names remain visible.
"""
import re
from collections import Counter
from . import compact_view

VIEW = 'bounded-readable-prefix-v3'
REVISION = 'va-readable-prefix-metadata-v3'
OMISSION_COLUMNS = ('methods','fields','typed_in','typed_out','calls_in','calls_out','annotations','comments','bodies')
GUIDE = ('PREFIX_VIEW '+REVISION+': self-contained literal dictionaries. In text, '
         '~number; expands to that exact dictionary value, and ~~ means a literal ~. '
         'Expand once, never recursively. Package/path prefixes and metadata are shared; '
         'class/member names, all selected facts and order remain. '
         '~omitted[n,...] is Retained not shown: counts in columns '+','.join(OMISSION_COLUMNS)+
         '; zero means that column was absent. Preserve positive entries in column order. '
         '~typeN:Name:line; expands using type_metadata[N] columns '
         '[name_prefix,kind/nesting,module,file_prefix,file_suffix] to '
         'name_prefix+Name (kind/nesting; module; file_prefix+Name+file_suffix:line). '
         'Type names and exact coordinates remain visible. No retrieval.\n')
# Only metadata and directory/package prefixes qualify. Informative terminal
# class/member names and code bodies are never replaced by dictionary IDs.
METADATA = (' [RESOLVED_LOCAL]', ' [RESOLVED_EXTERNAL]', ' [UNRESOLVED]',
            ' [AMBIGUOUS]', ' (CLASS/TOP_LEVEL; ', ' (INTERFACE/TOP_LEVEL; ',
            ' (CLASS/MEMBER; ', ' (CLASS/ANONYMOUS; ', 'Retained not shown: ',
            'CONSTRUCTS_TYPE -> ', 'DECLARES_RETURN_TYPE -> ',
            'DECLARES_PARAMETER_TYPE -> ', 'DECLARES_FIELD_TYPE -> ')
PREFIX = re.compile(r'(?<![\w$./-])(?:[A-Za-z_$][\w$-]*[./]){2,}')
FACT_LINE = re.compile(r'^(methods|fields|typed_in|typed_out|calls_in|calls_out|annotations): (.*)$', re.M)
OMISSIONS = re.compile(r'^Retained not shown: ([a-z_]+=[1-9][0-9]*(?:,[a-z_]+=[1-9][0-9]*)*)$',re.M)
TYPE = re.compile(r'^(T[0-9]+ mass=[0-9]+ )([^\n]+?) \(([^;\n]+); ([^;\n]+); ([^\n]+):([1-9][0-9]*)\)$',re.M)
TOKEN = re.compile(r'~~|~([1-9][0-9]*);|~omitted\[([0-9,]+)\]|~type([1-9][0-9]*):([A-Za-z_$][\w$]*):([1-9][0-9]*);')

def type_parts(match):
    name,kind,module,path,line=match.group(2,3,4,5,6)
    prefix,sep,simple=name.rpartition('.')
    if not re.fullmatch(r'[A-Za-z_$][\w$]*',simple):return None
    directory,slash,filename=path.rpartition('/')
    if not filename.startswith(simple+'.'):return None
    return (prefix+sep,kind,module,directory+slash,filename[len(simple):]),simple,line

def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for x in value: yield from strings(x)
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from strings(v)

def dictionary(value):
    texts = list(strings(value)); counts = Counter()
    for text in texts:
        for match in PREFIX.finditer(text):
            part = match.group()
            # Count all directory/package prefixes, so a shared parent can win
            # across distinct subpackages. The terminal name is not a candidate.
            for i, c in enumerate(part):
                if c in './' and i >= 11: counts[part[:i+1]] += 1
        for term in METADATA: counts[term] += text.count(term)
        # Identical already-selected fact rows/fragments are written once in
        # the readable dictionary. Occurrence order and multiplicity remain in
        # the text. Bodies/comments are not candidates for this factoring.
        for match in FACT_LINE.finditer(text):
            counts[match.group()] += 1
            for term in match.group(2).split('; '):
                if len(term)>=12: counts[term] += 1
    terms = {s for s,n in counts.items() if n>=3 and (len(s)-5)*n>len(s)+16}
    # Prefer whole repeated fact rows over fragments contained inside them.
    # Remove definitions whose actual longest-match usage cannot pay for them.
    # This is deterministic byte-based presentation, never owner/score selection.
    while terms:
        pattern=re.compile('|'.join(re.escape(s) for s in sorted(terms,key=lambda s:(-len(s),s))))
        used=Counter(m.group() for text in texts for m in pattern.finditer(text))
        unused={s for s in terms if (len(s)-5)*used[s]<=len(s)+16}
        if not unused:break
        terms-=unused
    return {str(i):s for i,s in enumerate(sorted(terms),1)}

def transform(value, fn):
    if isinstance(value, str): return fn(value)
    if isinstance(value, list): return [transform(x, fn) for x in value]
    if isinstance(value, dict):
        result = {fn(k): transform(v, fn) for k, v in value.items()}
        if len(result) != len(value): raise ValueError('PREFIX_KEY_COLLISION')
        return result
    return value

def pack(value):
    definitions = dictionary(value)
    layouts=Counter(parts[0] for text in strings(value) for match in TYPE.finditer(text) if (parts:=type_parts(match)))
    metadata={str(i):list(parts) for i,parts in enumerate(sorted(p for p,n in layouts.items() if n>=2),1)}
    layout_ids={tuple(v):k for k,v in metadata.items()}
    terms = {s: '~'+k+';' for k, s in definitions.items()}
    pattern = re.compile('|'.join(re.escape(s) for s in sorted(terms,key=lambda s:(-len(s),s)))) if terms else None
    def replace(text):
        # Escape literals in unmatched spans, not in inserted notation.
        if pattern is None: return text.replace('~','~~')
        pieces=[];start=0
        for m in pattern.finditer(text):
            pieces.extend((text[start:m.start()].replace('~','~~'),terms[m.group()]))
            start=m.end()
        pieces.append(text[start:].replace('~','~~'))
        return ''.join(pieces)
    def replace_text(text):
        pieces=[];start=0
        candidates=[]
        for m in TYPE.finditer(text):
            parts=type_parts(m)
            if parts and parts[0] in layout_ids:
                candidates.append((m,replace(m.group(1))+'~type'+layout_ids[parts[0]]+':'+parts[1]+':'+parts[2]+';'))
        for m in OMISSIONS.finditer(text):
            entries=dict(x.split('=') for x in m.group(1).split(','))
            recovered=','.join(k+'='+entries[k] for k in OMISSION_COLUMNS if k in entries)
            if recovered==m.group(1):
                candidates.append((m,'~omitted['+','.join(entries.get(k,'0') for k in OMISSION_COLUMNS)+']'))
        for m,encoded in sorted(candidates,key=lambda x:x[0].start()):
            pieces.extend((replace(text[start:m.start()]),encoded))
            start=m.end()
        pieces.append(replace(text[start:]))
        return ''.join(pieces)
    result = dict(format=REVISION, prefixes=definitions, type_metadata=metadata, value=transform(value, replace_text))
    used={m.group(1) for text in strings(result['value']) for m in TOKEN.finditer(text) if m.group(1)}
    result['prefixes']={k:v for k,v in definitions.items() if k in used}
    if unpack(result) != value: raise ValueError('PREFIX_ROUNDTRIP')
    return result

def unpack(envelope):
    if set(envelope) != {'format','prefixes','type_metadata','value'} or envelope['format'] != REVISION:
        raise ValueError('PREFIX_FORMAT')
    definitions = envelope['prefixes']
    if not isinstance(definitions,dict) or any(not re.fullmatch(r'[1-9][0-9]*', k) or not isinstance(v,str) for k,v in definitions.items()):
        raise ValueError('PREFIX_DICTIONARY')
    metadata=envelope['type_metadata']
    if not isinstance(metadata,dict) or any(not re.fullmatch(r'[1-9][0-9]*',k) or not isinstance(v,list) or len(v)!=5 or not all(isinstance(s,str) for s in v) for k,v in metadata.items()):
        raise ValueError('PREFIX_TYPE_METADATA')
    def expand(text):
        pieces=[];start=0
        for m in TOKEN.finditer(text):
            if '~' in text[start:m.start()]: raise ValueError('PREFIX_ESCAPE')
            pieces.append(text[start:m.start()])
            if m.group()=='~~': pieces.append('~')
            elif m.group(1):
                if m.group(1) not in definitions: raise ValueError('PREFIX_REFERENCE')
                pieces.append(definitions[m.group(1)])
            elif m.group(2):
                counts=m.group(2).split(',')
                if len(counts)!=len(OMISSION_COLUMNS) or any(str(int(x))!=x for x in counts) or not any(int(x) for x in counts):
                    raise ValueError('PREFIX_OMISSIONS')
                pieces.append('Retained not shown: '+','.join(k+'='+n for k,n in zip(OMISSION_COLUMNS,counts) if n!='0'))
            else:
                key,name,line=m.group(3,4,5)
                if key not in metadata:raise ValueError('PREFIX_TYPE_REFERENCE')
                prefix,kind,module,file_prefix,suffix=metadata[key]
                pieces.append(prefix+name+' ('+kind+'; '+module+'; '+file_prefix+name+suffix+':'+line+')')
            start=m.end()
        if '~' in text[start:]: raise ValueError('PREFIX_ESCAPE')
        return ''.join(pieces)+text[start:]
    return transform(envelope['value'],expand)

def render_text(text):
    p = pack(text)
    return GUIDE+'PREFIX_DICTIONARY\n'+compact_view.canonical({k:p[k] for k in ('prefixes','type_metadata')})+'\nEXPANDABLE_TEXT\n'+p['value']

def decode_text(text):
    if not text.startswith(GUIDE+'PREFIX_DICTIONARY\n'): raise ValueError('PREFIX_TEXT_FORMAT')
    from .common import decode as decode_json
    head, body = text[len(GUIDE+'PREFIX_DICTIONARY\n'):].split('\nEXPANDABLE_TEXT\n',1)
    return unpack(dict(format=REVISION,**decode_json(head),value=body))

def encode(value):
    p=pack(value)
    result={**p,'value':table_encode(compact_view.encode(p['value']))}
    if decode(result)!=value:raise ValueError('PREFIX_TABLE_ROUNDTRIP')
    return result

def decode(envelope):
    return unpack({**envelope,'value':compact_view.decode(table_decode(envelope['value']))})

def render(value):
    return GUIDE+TABLE_GUIDE+compact_view.GUIDE+compact_view.canonical(encode(value))

TABLE_GUIDE=('TABLE_METADATA: first expand $columns by transposing its expanded equal-length columns into rows; '
    '$repeat:[value,count] repeats an expanded value; $vector:{length,default,at:[[index,value],...]} '
    'fills every zero-based position with default except listed entries. '
    '$indices:[start,count] lists consecutive integers; $numbered:[prefix,width,indices] concatenates '
    'prefix with each zero-padded index. $table_literal escapes a literal object. Then expand COMPACT_VIEW, '
    'then PREFIX_VIEW. These are exact complete arrays, including all zeros, identities and coordinates.\n')
TABLE_KEYS={'$columns','$repeat','$vector','$indices','$numbered','$table_literal'}

def table_encode(value):
    """Factor identical table columns/cells; preserve order and full dimensions."""
    import json
    canonical=compact_view.canonical
    def visit(v):
        if isinstance(v,dict):
            out={k:visit(x) for k,x in v.items()}
            return {'$table_literal':out} if set(v)&TABLE_KEYS else out
        if not isinstance(v,list):return v
        best=[visit(x) for x in v]
        if len(v)>=4:
            counts=Counter(canonical(x) for x in v);key,n=counts.most_common(1)[0]
            if n>=3:
                default=json.loads(key)
                sparse={'$repeat':[visit(default),len(v)]} if n==len(v) else {'$vector':dict(length=len(v),default=visit(default),at=[[i,visit(x)] for i,x in enumerate(v) if canonical(x)!=key])}
                if len(canonical(sparse))+16<len(canonical(best)):best=sparse
            if all(type(x) is int for x in v) and v==list(range(v[0],v[0]+len(v))):
                sequence={'$indices':[v[0],len(v)]}
                if len(canonical(sequence))+16<len(canonical(best)):best=sequence
            if all(isinstance(x,str) for x in v):
                matches=[re.fullmatch(r'(.*?)([0-9]+)',x) for x in v]
                if all(matches) and len({(m.group(1),len(m.group(2))) for m in matches})==1:
                    pref=matches[0].group(1);width=len(matches[0].group(2))
                    numbered={'$numbered':[pref,width,visit([int(m.group(2)) for m in matches])]}
                    if len(canonical(numbered))+16<len(canonical(best)):best=numbered
            if all(isinstance(x,list) and len(x)==len(v[0]) for x in v) and len(v[0])>=2:
                columns={'$columns':[visit(list(col)) for col in zip(*v)]}
                if len(canonical(columns))+16<len(canonical(best)):best=columns
        return best
    return visit(value)

def table_decode(value):
    def pair(value):
        if not isinstance(value,list) or len(value)!=2:raise ValueError('TABLE_PAIR')
        return value
    def count(value):
        if type(value) is not int or value<0:raise ValueError('TABLE_COUNT')
        return value
    def visit(v):
        if isinstance(v,list):return [visit(x) for x in v]
        if not isinstance(v,dict):return v
        if set(v)=={'$table_literal'}:
            if not isinstance(v['$table_literal'],dict):raise ValueError('TABLE_LITERAL')
            return {k:visit(x) for k,x in v['$table_literal'].items()}
        if set(v)=={'$repeat'}:
            val,n=pair(v['$repeat']);return [visit(val) for _ in range(count(n))]
        if set(v)=={'$indices'}:
            start,n=pair(v['$indices'])
            if type(start) is not int:raise ValueError('TABLE_START')
            return list(range(start,start+count(n)))
        if set(v)=={'$numbered'}:
            args=v['$numbered']
            if not isinstance(args,list) or len(args)!=3:raise ValueError('TABLE_NUMBERED')
            prefix,width,indices=args;indices=visit(indices)
            if not isinstance(prefix,str) or type(width) is not int or width<1 or not isinstance(indices,list) or any(type(x) is not int or x<0 or len(str(x))>width for x in indices):raise ValueError('TABLE_NUMBERED')
            return [prefix+str(x).zfill(width) for x in indices]
        if set(v)=={'$vector'}:
            table=v['$vector']
            if not isinstance(table,dict) or set(table)!={'length','default','at'} or not isinstance(table['at'],list):raise ValueError('TABLE_VECTOR')
            n=count(table['length']);out=[visit(table['default']) for _ in range(n)];previous=-1
            for row in table['at']:
                i,x=pair(row)
                if type(i) is not int or not previous<i<n:raise ValueError('TABLE_COORDINATE')
                out[i]=visit(x);previous=i
            return out
        if set(v)=={'$columns'}:
            columns=v['$columns']
            if not isinstance(columns,list) or not columns:raise ValueError('TABLE_COLUMNS')
            columns=[visit(x) for x in columns]
            if not all(isinstance(x,list) and len(x)==len(columns[0]) for x in columns):raise ValueError('TABLE_DIMENSIONS')
            return [list(row) for row in zip(*columns)]
        if set(v)&TABLE_KEYS:raise ValueError('TABLE_LITERAL_ESCAPE')
        return {k:visit(x) for k,x in v.items()}
    return visit(value)
