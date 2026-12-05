"""Deterministic cached-operation compression; no inferred domains or owners."""
from collections import Counter, defaultdict
from copy import deepcopy
import re
from . import VERSION
from experiments.count_first.contract import raw, identity, sha, require
from experiments.capability_evidence_v2.evidence import reconcile

RULE = dict(version=VERSION, evidence_token_limit=16000, evidence_byte_limit=70000,
    accessor_prefixes=['get','set','is','has'],
    lifecycle_names=['init','destroy','close','start','stop','run','main','toString','equals','hashCode',
                     'doGet','doPost','doPut','doDelete','service','contextInitialized','contextDestroyed'],
    concept_stop_words=['get','set','is','has'],
    route_type_annotations=['Path','GET','POST','PUT','DELETE','PATCH','HEAD','OPTIONS','Produces','Consumes',
        'RequestMapping','GetMapping','PostMapping','PutMapping','DeleteMapping','PatchMapping','PathVariable',
        'RequestParam','RequestBody','ResponseBody','WebServlet','WebFilter','ServerEndpoint'],
    ordering='ascending SHA256(version + canonical component ID); no package/FQN semantics',
    optional_item_characters=960, optional_selection='fixed hash-order fair round robin; skip oversize/unfitting item',
    mandatory='every atomic card and every frozen static weighted edge exactly once; never truncate',
    family='accessor prefix only when followed by uppercase; exact suffix and prefix multiplicities retained',
    provenance='every direct method occurrence maps to evidence_id, original member index, source hash and signature span',
    optional_allowed=['non_accessor_operation_signature','direct_route_type_annotation'])

def order(plan):
    return sorted(plan['components'],key=lambda k:sha((VERSION+'\0'+plan['components'][k]['component_id']).encode()))

def accessor(name):
    m=re.fullmatch(r'(get|set|is|has)([A-Z].*)',name)
    return m.groups() if m else None

def concepts(name):
    return [w.lower() for w in re.findall(r'[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+',name)
            if w.lower() not in RULE['concept_stop_words']]

def candidates(plan, prepared, audit):
    cards=[];provenance={};queues={};excluded=Counter()
    for key in order(plan):
        component=plan['components'][key];methods=Counter();locators=[];queue=[]
        for ob in plan['dossier'][key]['observations']:
            eid=ob['evidence_id'];record=audit['records'][eid];typed=record['typed']
            for i,m in enumerate(typed['members']):
                if m['kind']=='method':
                    methods[m['name']]+=1
                    locators.append(dict(name=m['name'],evidence_id=eid,member_index=i,source_sha256=record['source_sha256'],span=m['signature_span']))
                    if not accessor(m['name']):
                        queue.append(dict(category='non_accessor_operation_signature',evidence_id=eid,member_index=i,text=m['signature']))
                    else:excluded['accessor_signature']+=1
                else:excluded[m['kind']]+=1
            for i,a in enumerate(typed['annotations']):
                match=re.match(r'@(?:[\w]+\.)*([\w]+)',a['text'])
                attached=a.get('attached_to')
                if match and match[1] in RULE['route_type_annotations'] and attached:
                    queue.append(dict(category='direct_route_type_annotation',evidence_id=eid,annotation_index=i,text=a['text']))
                else:excluded['generic_or_unattached_annotation']+=1
            excluded['owner_declaration']+=bool(typed.get('declaration'))
            excluded['lexical_line']+=len(record.get('lines',[]))
        props=defaultdict(dict);operations=[];lifecycle=[]
        for name,count in sorted(methods.items()):
            family=accessor(name)
            if family:props[family[1]][family[0]]=count
            elif name in RULE['lifecycle_names']:lifecycle.append([name,count])
            else:operations.append([name,count])
        simple=[e.rsplit('.',1)[-1] for e in component['entity_ids']]
        cards.append(dict(key=key,mass=len(component['entity_ids']),simple_names=simple,
                          operations=operations,properties=dict(props),lifecycle=lifecycle))
        provenance[key]=dict(methods=locators,concept_vocabulary=sorted(set(w for n in methods for w in concepts(n))))
        queues[key]=queue
    entity_keys={e:k for k,c in plan['components'].items() for e in c['entity_ids']}
    edges=[[entity_keys[e['a']],entity_keys[e['b']],e['weight']] for e in prepared['snapshot']['input']['weighted_graph']['edges']]
    return cards,provenance,queues,edges,dict(excluded)

def render(view):
    lines=['CAPABILITY EVIDENCE '+VERSION,
        'Card order uses a stable hash, with no package/FQN ordering semantics. Static edges are not runtime frequencies.',
        'Card columns: component key, positive entity mass, simple names, exact operations [name,multiplicity], accessor properties {exact suffix:{prefix:multiplicity}}, lifecycle/framework [name,multiplicity].',
        'Accessor families reconstruct exact names by prefix+suffix. Every occurrence/overload has a full cached source/member locator in the packaged audit. Neither names nor annotations prove ownership or runtime activation.',
        'Bounds '+raw(dict(occupancy=view['occupancy'],service_count=[3,9],original_constraints=view['constraints'])).decode().strip(),
        'Audit '+view['audit_identity'], 'CARDS']
    for c in view['cards']:
        lines.append(raw([c['key'],c['mass'],c['simple_names'],c['operations'],c['properties'],c['lifecycle']]).decode().strip())
    lines.append('ALL FROZEN STATIC EDGES: component key A, component key B, exact static weight')
    lines.extend(raw(e).decode().strip() for e in view['edges'])
    lines.append('OPTIONAL DETAILS: component key, category, exact text; full locators retained in package')
    for key in view['optional_details']:
        for item in view['optional_details'][key]:lines.append(raw([key,item['category'],item['text']]).decode().strip())
    lines.append('Optional selected/omitted counts '+raw(view['optional_totals']).decode().strip())
    return '\n'.join(lines)+'\n'

def build(plan,prepared,audit,vocab,source_root=None):
    binding=reconcile(plan,prepared,audit,source_root)
    cards,provenance,queues,edges,excluded=candidates(plan,prepared,audit)
    available={k:dict(Counter(x['category'] for x in q)) for k,q in queues.items()}
    view=dict(cards=cards,edges=edges,occupancy=plan['occupancy'],constraints=plan['configuration']['constraints'],
        audit_identity=binding['audit_identity'],optional_details={k:[] for k in queues},optional_counts={},optional_totals={})
    def counts(v):
        selected=Counter();omitted=Counter()
        for k,q in queues.items():
            s=Counter(x['category'] for x in v['optional_details'][k]);a=Counter(available[k]);o=a-s
            v['optional_counts'][k]=dict(available=dict(a),selected=dict(s),omitted=dict(o));selected.update(s);omitted.update(o)
        v['optional_totals']=dict(selected=dict(selected),omitted=dict(omitted),audit_only=excluded)
    def measure(v):
        text=render(v);return dict(evidence_tokens=len(vocab.encode(text)),evidence_bytes=len(text.encode()))
    def fits(v):
        m=measure(v);return m['evidence_tokens']<=16000 and m['evidence_bytes']<=70000
    counts(view);mandatory_fit=measure(view)
    require(fits(view),'MANDATORY_CAPACITY_BLOCKER:'+str(mandatory_fit))
    positions={k:0 for k in queues};rejected=Counter()
    while any(positions[k]<len(q) for k,q in queues.items()):
        for key,q in queues.items():
            i=positions[key]
            if i==len(q):continue
            positions[key]+=1;item=q[i]
            if len(item['text'])>RULE['optional_item_characters']:rejected['oversize']+=1;continue
            trial=deepcopy(view);trial['optional_details'][key].append(item);counts(trial)
            if fits(trial):view=trial
            else:rejected['capacity']+=1
    value=dict(version=VERSION,rule=RULE,view=view,view_identity=identity(view),binding=binding,
        provenance=provenance,prepared_sha256=plan['prepared_sha256'],edges_identity=identity(edges),
        fitting=dict(**measure(view),mandatory=mandatory_fit,optional_rejected=dict(rejected),selection_uses_outcomes=False))
    value['identity']=identity(value);return value

def verify(plan):
    v=plan['joint_evidence'];require(v['version']==VERSION and v['rule']==RULE,'V3_RULE')
    require(v['identity']==identity({k:x for k,x in v.items() if k!='identity'}) and v['view_identity']==identity(v['view']),'V3_EVIDENCE_IDENTITY')
    require(v['prepared_sha256']==plan['prepared_sha256'],'V3_PREPARED_BINDING')
    view=v['view'];require([c['key'] for c in view['cards']]==order(plan),'V3_CARD_UNIVERSE_ORDER')
    require(identity(view['edges'])==v['edges_identity'],'V3_EDGES_IDENTITY')
    for c in view['cards']:
        key=c['key'];require(c['mass']==len(plan['components'][key]['entity_ids'])>0,'V3_MASS')
        reconstructed=Counter(dict(c['operations']))+Counter(dict(c['lifecycle']))
        for suffix,prefixes in c['properties'].items():
            reconstructed.update({prefix+suffix:count for prefix,count in prefixes.items()})
        locators=v['provenance'][key]['methods']
        require(reconstructed==Counter(x['name'] for x in locators),'V3_ALL_METHOD_OCCURRENCES')
        require(len(locators)==v['binding']['coverage'][key]['direct_methods'],'V3_METHOD_COUNT')
        require(len({(x['evidence_id'],x['member_index']) for x in locators})==len(locators),'V3_UNIQUE_METHOD_PROVENANCE')
    require(view['occupancy']==plan['occupancy'] and view['constraints']==plan['configuration']['constraints'],'V3_HARD_BOUNDS')
    require(v['fitting']['evidence_tokens']<=16000 and len(render(view).encode())<=70000,'V3_EVIDENCE_FIT')
    return v
