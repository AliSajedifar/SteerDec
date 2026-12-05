"""Readable, lossless encoding of the existing model-visible semantic record."""
import collections,json,re
from .binding import raw,sha,require

REVISION='B6_BOUNDED_EVIDENCE_V1'
def compact(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)

def semantic_record(e):
    """Provenance hashes/paths stay in receipts; original visible labels stay here."""
    from va.graph_initializer import METRICS
    rows=[]
    for n in e['nodes']:
        h=n['handle'];label=n['display_label']
        require(h in e['components'] and n['entity_id']==e['components'][h] and n['mass']==e['masses'][h],'TYPE_IDENTITY_BINDING')
        rows.append([h,n['mass'],label])
    require(len(rows)==len(e['components']) and len({r[0] for r in rows})==len(rows),'TYPE_RECORD_COVERAGE')
    require('METRIC_DEFINITIONS: '+METRICS in e['text'],'METRIC_DEFINITION_CHANGED')
    edges=[list(x) for x in e['edges']]
    require(all(a!=b and a in e['components'] and b in e['components'] and type(c) is int and c>0 for a,b,c in edges),'EDGE_RECORD')
    reverse={v:h for h,v in e['components'].items()}
    require(edges==[[reverse[a],reverse[b],c] for a,b,c in e['graph']['positive_pairs'] if a!=b],'COMPLETE_NONSELF_RECORD')
    return dict(types=rows,edges=edges,constraints=e['constraints'],metrics=METRICS,source_support=e['source_support'],
        limitations=e['exposure']['limitations'],source_policy=e['exposure']['source_policy'],
        self_pairs_omitted=e['exposure']['self_pairs_omitted'],self_sites=e['exposure']['self_sites'])

def encode(e):
    record=semantic_record(e);parsed=[]
    for h,mass,label in record['types']:
        match=re.fullmatch(r'(.*) \(([^;]+); (.*)\)',label)
        require(match is not None,'READABLE_LABEL_STRUCTURE')
        parsed.append([h,match[1],match[2],match[3],mass])
    # Exact prefix factoring only, without classifying or summarizing TYPEs.
    candidates=collections.Counter()
    for row in parsed:
        for text in (row[1],row[3]):
            for match in re.finditer(r'[./]',text):candidates[text[:match.end()]]+=1
    selected=sorted((p for p,n in candidates.items() if n>=3 and len(p)>=12),key=lambda p:(-((len(p)-6)*(candidates[p]-1)),p))[:24]
    prefixes={f'P{i+1}':p for i,p in enumerate(selected)}
    def shorten(text):
        choices=[(len(v),k,v) for k,v in prefixes.items() if text.startswith(v)]
        if not choices:return text
        _,key,prefix=max(choices);return '@'+key+':'+text[len(prefix):]
    defaults=[collections.Counter(row[i] for row in parsed).most_common(1)[0][0] for i in (2,3,4)]
    types=[]
    for h,name,kind,module,mass in parsed:
        row=[h,shorten(name),kind,shorten(module),mass]
        tail=[defaults[0],shorten(defaults[1]),defaults[2]]
        while len(row)>2 and row[-1]==tail[len(row)-3]:row.pop()
        types.append(row)
    facts=collections.Counter(line for value in record['source_support'].values() for line in value.split('\n'))
    repeated=sorted(line for line,n in facts.items() if n>1 and len(line)>10)
    fact_legend={f'F{i+1}':line for i,line in enumerate(repeated)};reverse={v:k for k,v in fact_legend.items()}
    support=[[h,[('@'+reverse[line]) if line in reverse else line for line in value.split('\n')]] for h,value in record['source_support'].items()]
    adjacency=[]
    for caller,group in __import__('itertools').groupby(record['edges'],key=lambda x:x[0]):
        adjacency.append(caller+' '+','.join(target+':'+str(count) for _,target,count in group))
    document=dict(version=REVISION,legend='TYPE columns: handle,name,kind,module,mass. Missing trailing columns use type_defaults. @P<number>:suffix means exact prefix concatenated with suffix. @F<number> means the exact fact string. Call rows are caller then target:positive-site-count; direction is caller to target. Original TYPE handles never change.',
        prefixes=prefixes,type_defaults=defaults,types=types,facts=fact_legend,source_support=support,
        constraints=record['constraints'],metrics=record['metrics'],limitations=record['limitations'],source_policy=record['source_policy'],
        self_pairs_omitted=record['self_pairs_omitted'],self_sites=record['self_sites'])
    text=compact(document)+'\nCOMPLETE_NONSELF_ADJACENCY\n'+'\n'.join(adjacency)
    require(decode(text)==record,'SEMANTIC_ROUND_TRIP')
    return text

def decode(text):
    header,adjacency=text.split('\nCOMPLETE_NONSELF_ADJACENCY\n',1);d=json.loads(header)
    require(d['version']==REVISION,'EVIDENCE_VERSION')
    def expand(value):
        if value.startswith('@P'):
            key,suffix=value[1:].split(':',1);return d['prefixes'][key]+suffix
        return value
    types=[]
    for row in d['types']:
        full=list(row)+d['type_defaults'][len(row)-2:]
        h,name,kind,module,mass=full;types.append([h,mass,expand(name)+' ('+kind+'; '+expand(module)+')'])
    edges=[]
    for line in adjacency.splitlines():
        caller,targets=line.split(' ',1)
        for pair in targets.split(','):
            target,count=pair.split(':');edges.append([caller,target,int(count)])
    support={h:'\n'.join(d['facts'][x[1:]] if re.fullmatch(r'@F[0-9]+',x) else x for x in rows) for h,rows in d['source_support']}
    return dict(types=types,edges=edges,constraints=d['constraints'],metrics=d['metrics'],source_support=support,
        **{k:d[k] for k in ('limitations','source_policy','self_pairs_omitted','self_sites')})

def receipt(e,text):
    require(decode(text)==semantic_record(e),'ROUND_TRIP_RECEIPT')
    return dict(version=REVISION,semantic_sha256=sha(raw(semantic_record(e))),encoded_sha256=sha(text.encode()),
        original_evidence_sha256=sha(raw(e)),type_identity_map_sha256=sha(raw(e['components'])),
        original_omission_ledger_sha256=sha(raw(e['source_omissions'])),round_trip_equal=True,
        TYPEs=len(e['components']),nonself_pairs=len(e['edges']),source_facts=sum(len(v.split('\n')) for v in e['source_support'].values()),
        removed_semantic_records=0,host_ownership_choices=0)
