"""Unchanged global evidence and readable, strictly local ownership context."""
from copy import deepcopy
import json,re
from global_k55.projection import project,encode,decode,LEGEND,names,neighbors
from .common import require

LIMITATIONS='Declared static call evidence only. Unresolved and outside-population calls are not represented as owned TYPEs. Top-four nonself neighbors are bounded evidence, not the full graph; absence is not proof of no dependency. Only anchors have known ownership.'

def identities(profile):
 inventory=profile['inventory'];nm=names(profile);out={}
 for row in inventory['types']:
  package=inventory['package_legend'].get(row[1]) if row[1] is not None else None
  kind=row[3] if len(row)>3 else inventory['type_default_kind']
  out[row[0]]=dict(TYPE=row[0],exact_name=nm[row[0]],package=package,declaration_kind=kind)
 return out

def catalog_profile(profile,k):
 out=deepcopy(profile);out['domain']=dict(N=profile['domain']['N'],chosen_K=k)
 return out

def local_view(source,profile,services,targets):
 ids=identities(profile);order={h:i for i,h in enumerate(ids)};known={s['anchor']:f'S{i+1:02d}' for i,s in enumerate(services)}
 catalog=[dict(service_id=f'S{i+1:02d}',name=s['name'],scope=s['scope'],anchor=s['anchor'],anchor_exact_name=ids[s['anchor']]['exact_name'],anchor_declaration_kind=ids[s['anchor']]['declaration_kind']) for i,s in enumerate(services)]
 facts={r[0]:r for r in profile['catalog_behavior']['rows']};omissions={r[0]:r for r in profile['omissions']['per_TYPE']}
 nbs=neighbors(source,profile,services,targets);needed=set(known);blocks=[]
 for h in targets:
  row=facts[h];om=omissions[h]
  methods=[dict(name=m[0],parameters=deepcopy(m[1]),returns=m[2],visibility=m[3]) for m in row[2]]
  fields=[dict(name=f[0],declared_type=f[1],target_TYPE=f[2]) for f in row[3]]
  annotations=[dict(declared_target=a[0],source_spelling=a[1]) for a in row[4]]
  original=dict(methods=methods,fields=fields,annotations=annotations)
  def collect(value):
   if isinstance(value,str):
    for token in re.findall(r'(?<![A-Za-z0-9_])T\d+(?![A-Za-z0-9_])',value):
     if token in ids:needed.add(token)
   elif isinstance(value,list):
    for v in value:collect(v)
   elif isinstance(value,dict):
    for v in value.values():collect(v)
  collect(original)
  graph=deepcopy(nbs[h])
  for neighbor in graph['neighbors']:
   needed.add(neighbor['TYPE'])
   number=neighbor.pop('fixed_anchor_service',None)
   if number is not None:neighbor['fixed_service_id']=f'S{number:02d}'
  omits={label:dict(available=om[1+2*i],selected=om[2+2*i],omitted=om[1+2*i]-om[2+2*i]) for i,label in enumerate(('methods','fields','annotations'))}
  blocks.append(dict(**ids[h],method_selection=row[1],**original,source_omissions=omits,declared_neighbors=graph))
 references=[]
 for h in sorted(needed,key=order.__getitem__):
  item=dict(ids[h]);item['fixed_service_id']=known[h] if h in known else None;references.append(item)
 view=dict(N=source['N'],chosen_K=len(services),fixed_service_catalog=catalog,local_source_reference_identities=references,target_TYPE_source_blocks=blocks,declared_dependency_limitations=LIMITATIONS)
 require([b['TYPE'] for b in blocks]==targets and not set(targets)&set(known),'LOCAL_TARGET_ORDER')
 require(set(needed)=={r['TYPE'] for r in references},'EXACT_LOCAL_REFERENCES')
 return view

def render_local(view):
 pretty=lambda x:json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
 return 'CURRENT FIXED COUNT:\n'+pretty({k:view[k] for k in ('N','chosen_K')})+'\nFIXED SERVICE CATALOG:\n'+pretty(view['fixed_service_catalog'])+'\nLOCAL SOURCE REFERENCE IDENTITIES:\n'+pretty(view['local_source_reference_identities'])+'\nTARGET TYPE SOURCE BLOCKS:\n'+pretty(view['target_TYPE_source_blocks'])+'\nDECLARED DEPENDENCY LIMITATIONS:\n'+view['declared_dependency_limitations']+'\n'
