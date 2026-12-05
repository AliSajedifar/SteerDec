"""Declared path-free projection and exact reversible scientific prompt rendering."""
from copy import deepcopy
from collections import Counter
import math,json
from global_k54.protocol import bounds
from .common import digest,require
from . import wire

LEGEND=wire.LEGEND+' Compact row legend: a row starting with a TYPE handle is a T row with the redundant T marker omitted. L rows define a numbered exact M/F/A/O row. R followed by that number expands once at that position, preserving its owning TYPE. Definitions before BEGIN_SOURCE are not extra declarations. After GRAPH_ROWS, each row has four tab-separated fields: caller package, callee package, integer admitted sites, integer positive TYPE pairs; @null is an unpublished package. The COMPLETE_INVENTORY is source evidence, never services. Declaration identity in every view is handle, exact name, kind and package only.'

def project(source,model):
 inv=model['inventory'];types=[]
 for row in inv['types']:
  kind=row[3] if len(row)>3 else inv['type_defaults'][0]
  types.append(row[:3]+[kind])
 default_kind=Counter(r[3] for r in types).most_common(1)[0][0]
 types=[r[:3] if r[3]==default_kind else r for r in types]
 inventory=dict(types=types,type_default_kind=default_kind,package_legend=inv['package_legend'],legend='TYPE: handle,package_ID,exact name suffix,optional declaration/nesting kind. Missing kind uses type_default_kind. Exact name=package+dot+suffix; literal objects preserve exact names. Null package means unpublished. Complete admitted TYPE population, not a partition.')
 body=dict(domain={k:v for k,v in bounds(source['N']).items() if k!='fallback_k'},inventory=inventory,catalog_behavior=deepcopy(model['catalog_behavior']),omissions=deepcopy(model['omissions']),lossy_directed_package_overview=deepcopy(model['lossy_directed_package_overview']))
 body['lossy_directed_package_overview']['rows'].sort(key=lambda r:(str(r[0]),str(r[1])))
 # Exact values and explicit omissions survive; declaration identity is intentionally projected.
 require(len(types)==source['N'] and body['catalog_behavior']==model['catalog_behavior'],'PROJECTION_FACT_PRESERVATION')
 return json.loads(json.dumps(body,sort_keys=True,ensure_ascii=False))

def encode(body):
 inner=deepcopy(body);g=inner.get('lossy_directed_package_overview');rows=[]
 if g is not None:rows=g['rows'];g['rows']=None
 original=wire.encode(inner).splitlines();counts=Counter(line for line in original if line.split('\t')[0] in ('M','F','A','O'))
 repeated=sorted(line for line,count in counts.items() if count>=3);lookup={line:str(i+1) for i,line in enumerate(repeated)}
 definitions=['L\t'+lookup[line]+'\t'+line for line in repeated]
 encoded=['R\t'+lookup[line] if line in lookup else line[2:] if line.startswith('T\t') else line for line in original]
 require(all(len(r)==4 and all(type(v) is int for v in r[2:]) for r in rows),'INTEGER_GRAPH_COLUMNS')
 text='\n'.join(definitions+['BEGIN_SOURCE']+encoded)+'\nGRAPH_ROWS\n'+'\n'.join('\t'.join([wire._atom(v) for v in r[:2]]+[str(v) for v in r[2:]]) for r in rows)
 return 'PROJECTED_SOURCE '+digest(body)+'\n'+text

def decode(text):
 header,body=text.split('\n',1);version,h=header.split(' ');require(version=='PROJECTED_SOURCE','PROJECTION_WIRE_VERSION')
 encoded,g=body.split('\nGRAPH_ROWS\n',1);definitions,inner=encoded.split('BEGIN_SOURCE\n',1);lookup={}
 for line in definitions.splitlines():
  cells=line.split('\t',2);require(len(cells)==3 and cells[0]=='L' and cells[1] not in lookup and cells[2].split('\t')[0] in ('M','F','A','O'),'REPEATED_ROW_DEFINITION');lookup[cells[1]]=cells[2]
 expanded=[]
 for line in inner.splitlines():
  if line.startswith('R\t'):
   key=line.split('\t',1)[1];require(key in lookup,'REPEATED_ROW_REFERENCE');line=lookup[key]
  elif line.startswith('T') and line.split('\t',1)[0][1:].isdigit():line='T\t'+line
  expanded.append(line)
 x=wire.decode('\n'.join(expanded));rows=[]
 for line in g.splitlines():
  r=line.split('\t');require(len(r)==4 and all(v.isdigit() for v in r[2:]),'PACKAGE_GRAPH_WIRE')
  def atom(v):return json.loads(v[1:]) if v.startswith('@') else json.loads('"'+v+'"')
  rows.append([atom(v) for v in r[:2]]+[int(v) for v in r[2:]])
 if 'lossy_directed_package_overview' in x:x['lossy_directed_package_overview']['rows']=rows
 else:require(not rows,'UNEXPECTED_GRAPH_ROWS')
 require(digest(x)==h,'PROJECTION_ROUND_TRIP_HASH');return x

def names(profile):
 return {r[0]:r[2]['literal'] if type(r[2]) is dict else (profile['inventory']['package_legend'][r[1]]+'.' if r[1] is not None else '')+r[2] for r in profile['inventory']['types']}

def neighbors(source,profile,catalog,targets):
 ids=source['type_ids'];idx={t:i for i,t in enumerate(ids)};handles=[r[0] for r in profile['inventory']['types']];hi={h:i for i,h in enumerate(handles)};nm=names(profile)
 counts={(idx[u],idx[v]):c for u,v,c in source['graph']['positive_pairs'] if u!=v};anchor={s['anchor']:i+1 for i,s in enumerate(catalog)};out={}
 weight=lambda n:1+math.log(n) if n>0 else 0.0
 for h in targets:
  i=hi[h];rows=[]
  for j,q in enumerate(handles):
   if j==i:continue
   a=counts.get((i,j),0);b=counts.get((j,i),0);wa=weight(a);wb=weight(b)
   if a or b:
    row=dict(TYPE=q,name=nm[q],outgoing_sites=a,incoming_sites=b,outgoing_D=wa,incoming_D=wb,incident_W=wa+wb)
    if q in anchor:row['fixed_anchor_service']=anchor[q]
    rows.append((-(wa+wb),j,row))
  rows.sort(key=lambda r:(r[0],r[1]));selected=[r[2] for r in rows[:4]]
  out[h]=dict(neighbors=selected,total_nonself_neighbors=len(rows),selected_nonself_neighbors=len(selected),omitted_nonself_neighbors=max(0,len(rows)-4),total_nonself_incident_W=math.fsum(-r[0] for r in rows),selected_nonself_incident_W=math.fsum(r['incident_W'] for r in selected),omitted_nonself_incident_W=math.fsum(-r[0] for r in rows[4:]))
 return out

def ownership_view(source,profile,services,targets):
 anchors=[s['anchor'] for s in services];selected=set(anchors+targets);p=deepcopy(profile)
 p.pop('lossy_directed_package_overview')
 p['complete_inventory']=deepcopy(profile['inventory'])
 p['inventory']['types']=[r for r in p['inventory']['types'] if r[0] in selected]
 p['catalog_behavior']['rows']=[r for r in p['catalog_behavior']['rows'] if r[0] in selected]
 p['omissions']['per_TYPE']=[r for r in p['omissions']['per_TYPE'] if r[0] in selected]
 p['omissions']['totals']={kind:dict(available=sum(r[1+2*i] for r in p['omissions']['per_TYPE']),selected=sum(r[2+2*i] for r in p['omissions']['per_TYPE']),omitted=sum(r[1+2*i]-r[2+2*i] for r in p['omissions']['per_TYPE'])) for i,kind in enumerate(('methods','fields','annotations'))}
 p['omissions']['totals_scope']='Selected anchors and page targets; global graph dispositions remain unchanged.'
 p['fixed_catalog']=[dict(service_index=i+1,service_id=f'S{i+1:02d}',**s) for i,s in enumerate(services)]
 p['K']=len(services);p['ordered_targets']=targets;p['fixed_anchor_ownership']={h:i+1 for i,h in enumerate(anchors)}
 p['target_neighbors']=neighbors(source,profile,services,targets)
 return p
