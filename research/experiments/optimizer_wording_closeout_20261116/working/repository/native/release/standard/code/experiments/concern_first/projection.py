"""Finite neutral sidecar projection. No Java parsing, labels or runtime fitting."""
from collections import Counter
from pathlib import Path
from experiments.semantic_feasible_hybrid.contract import raw,decode,identity,sha,require,index
from experiments.semantic_feasible_hybrid.profile import ROOT
ORDER=['AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader']
VERSION='CF-SOURCE-v1'
RULE=dict(body_chars_per_atom=3600,body_chars_per_span=1000,body_prefix_fraction=.75,
          selection='All linked body spans in ledger order; equal per-span character quota; prefix and suffix.',
          declarations='Every direct method name/signature, parent edge and derived member path; target TYPE relations complete.',
          brief='Every atom: identity/mass, all unique direct names with multiplicity, parents, derived names and unique typed objects.',
          provenance='Long locators/hashes stored once in NEUTRAL; short project-local fact IDs reversibly indexed.',
          exposed_source_selection=True)

def plans():return {n:decode((ROOT/'cf_data'/(n+'.plan.json')).read_bytes()) for n in ORDER}
def inputs():return {n:decode((ROOT/'cf_data'/(n+'.projection.json')).read_bytes()) for n in ORDER}

def build(ledger,plan):
    """Whitelist COMPONENT, span facts and raw read-span links, never read questions."""
    name=plan['project'];rows=[r for r in ledger if r['project']==name]
    components={r['component_id']:r for r in rows if r['kind']=='COMPONENT'}
    spans={r['evidence_id']:r for r in rows if r['kind'] in ('SOURCE_SPAN','EXISTING_SPAN')}
    aliases=index(plan)['aliases'];require(set(components)==set(plan['components']),'NEUTRAL_ATOM_BINDING')
    fact_map={};reverse={}
    def fid(original):
        if original not in reverse:
            short='f'+str(len(reverse)).zfill(4);reverse[original]=short;fact_map[short]=original
        return reverse[original]
    cards={};manifests={}
    for alias,key in aliases.items():
        c=components[key];mass=len(plan['components'][key]['entity_ids'])
        require(c['alias']==alias and c['entity_mass']==mass,'NEUTRAL_ID_MASS_BINDING')
        require([c['fqn']]==plan['components'][key]['entity_ids'],'PINNED_SINGLETON_SOURCE_BINDING')
        require(c['provenance']['prepared_sha256']==plan['prepared_sha256'],'NEUTRAL_PREPARED_BINDING')
        own=c['fqn'];local=lambda s:s.removeprefix(own)
        declarations=[]
        for d in c['declarations']:
            declarations.append([fid(d['source_span']),d['kind'],local(d['subject']),d.get('type',d.get('return_type','')),
                                 d.get('parameters',[]),d.get('modifiers',[])])
        relations=[]
        for r in c['relations']:
            res=r.get('resolution',{})
            relations.append([fid(r['evidence_id']),local(r['subject']),r['predicate'],r['object'],
                res.get('status','NO_TYPE_RESOLUTION'),res.get('fqn'),res.get('component_id'),fid(r['source_span'])])
        inherited=[];parent_facts={}
        for d in c['inherited_members']:
            inherited.append(['DERIVED',d['object'],d['parent_component_id'],fid(d['parent_source_span']),
                              [fid(x) for x in d['derivation']]])
            parent_facts[fid(d['parent_source_span'])]=spans[d['parent_source_span']]['excerpt']
        linked=[];read_links=[]
        for r in rows:
            if r['component_id']==key and r['kind'] in ('TARGET_READ','EXISTING_SPAN_FOLLOWUP'):
                refs=r.get('body_spans',[])+r.get('nested_body_spans',[])
                linked.extend(refs)
                read_links.append(dict(id=r['evidence_id'],status=r['read_status'],spans=refs))
        linked += [s['evidence_id'] for s in spans.values() if s['component_id']==key and s['kind']=='EXISTING_SPAN']
        linked=list(dict.fromkeys(linked));quota=min(RULE['body_chars_per_span'],RULE['body_chars_per_atom']//max(1,len(linked)))
        excerpts=[];omitted=[]
        for ref in linked:
            s=spans[ref];text=s['excerpt'];short=fid(ref)
            if len(text)<=quota:ranges=[[0,len(text)]]
            else:
                start=int(quota*RULE['body_prefix_fraction']);end=quota-start
                ranges=[[0,start],[len(text)-end,len(text)]]
                omitted.append(dict(fact=short,original_id=ref,field='excerpt',range=[start,len(text)-end],chars=len(text)-quota))
            excerpts.append([short,s.get('span_kind','EXISTING_SPAN'),[[a,b,text[a:b]] for a,b in ranges]])
        names=Counter(d['name'] for d in c['declarations'] if d['kind'] in ('method','constructor'))
        # Prior literal name evidence can include nested names; retain its origin separately.
        prior=[[k,v['name'],v.get('multiplicity',1),v['origin']] for k,v in c['prior_source_view_facts'].items() if 'name' in v]
        parents=[r for r in relations if r[2] in ('extends','implements')]
        types=list(dict.fromkeys(r[3] for r in relations if r[2] in ('field_type','parameter_type','return_type','type_argument','type_parameter','type_parameter_bound')))
        short=fid(c['evidence_id'])
        cards[alias]=dict(alias=alias,key=key,component_id=plan['components'][key]['component_id'],fqn=own,mass=mass,
            source_status=c['source_status'],fact=short,direct_names=dict(names),prior_names=prior,
            declarations=declarations,TYPE=relations,DERIVED=inherited,parent_declarations=parent_facts,CODE=excerpts,parents=parents,type_view=types,
            empty_declaration=not names,nested_type_declarations=c.get('nested_type_declarations',[]))
        represented_spans={d[0] for d in declarations}|{r[-1] for r in relations}|{d[3] for d in inherited}|{e[0] for e in excerpts}
        all_spans=[s for s in spans.values() if s['component_id']==key]
        # Declaration excerpts are replaced by their complete structured facts, never silently lost.
        omissions=omitted+[dict(original_id=s['evidence_id'],field='excerpt',range=[0,len(s['excerpt'])],
                         reason='STRUCTURED_DECLARATION_REPLACES_DUPLICATE_TEXT' if fid(s['evidence_id']) in represented_spans else 'NOT_A_LINKED_BODY_SPAN')
                         for s in all_spans if s['evidence_id'] not in linked]
        field_omissions=[]
        def omit(record,path,reason):field_omissions.append(dict(record=record,path=path,reason=reason))
        represented={'kind','evidence_id','project','component_id','alias','entity_mass','fqn','source_status','declarations','relations','inherited_members','prior_source_view_facts','nested_type_declarations'}
        for field in c:
            if field not in represented:omit(c['evidence_id'],'/'+field,'LEDGER_METADATA_NOT_PROMPT; provenance also retained in projection manifest')
        for i,d in enumerate(c['declarations']):
            for field in set(d)-{'kind','subject','type','return_type','parameters','modifiers','source_span'}:
                omit(c['evidence_id'],f'/declarations/{i}/{field}','REDUNDANT_NAME_IN_SUBJECT' if field=='name' else 'DECLARATION_METADATA_NOT_PROMPT')
        for i,rel in enumerate(c['relations']):
            for field in set(rel)-{'evidence_id','subject','predicate','object','resolution','source_span'}:
                omit(c['evidence_id'],f'/relations/{i}/{field}','ALL_TYPE_ROWS_ARE_SOURCE_DECLARED' if field=='origin' else 'RELATION_METADATA_NOT_PROMPT')
            for field in set(rel.get('resolution',{}))-{'status','fqn','component_id'}:
                omit(c['evidence_id'],f'/relations/{i}/resolution/{field}','RESOLUTION_STATUS_TARGET_RETAINED; no alternate target inferred')
        for i,d in enumerate(c['inherited_members']):
            for field in set(d)-{'origin','object','parent_component_id','parent_source_span','derivation'}:
                omit(c['evidence_id'],f'/inherited_members/{i}/{field}','DERIVED_LINK_METADATA; generic scope explicitly stated in policy')
        for k,v in c['prior_source_view_facts'].items():
            if 'name' not in v:omit(c['evidence_id'],'/prior_source_view_facts/'+k,'DUPLICATE_REGISTRY_OR_PRIOR_DETAIL; new declaration/TYPE/CODE facts are authoritative source view')
            else:
                for field in set(v)-{'name','multiplicity','origin'}:omit(c['evidence_id'],'/prior_source_view_facts/'+k+'/'+field,'PRIOR_NAME_PROVENANCE_IN_LEDGER')
        for s in all_spans:
            for field in set(s)-{'evidence_id','excerpt','span_kind'}:
                omit(s['evidence_id'],'/'+field,'SPAN_METADATA_IN_DURABLE_LEDGER')
        manifests[alias]=dict(key=key,mass=mass,source_binding=c['provenance'],read_links=read_links,
            visible_fact_ids=sorted(represented_spans|{r[0] for r in relations}|{f for d in inherited for f in d[4]}|{short}),
            omitted_details=omissions,field_omissions=sorted(field_omissions,key=lambda x:(x['record'],x['path'])),
            declarations=len(declarations),relations=len(relations),parents=len(parents),derived=len(inherited),linked_body_spans=len(linked))
    result=dict(project=name,version=VERSION,rule=RULE,plan_identity=identity(plan),prepared_sha256=plan['prepared_sha256'],
        alias_map=aliases,cards=cards,fact_map=fact_map,manifest=manifests,edges=plan['joint_evidence']['view']['edges'],
        source_ledger_sha256=sha(b''.join(raw(x) for x in ledger)),source_ledger_hash_scope='canonical rows; byte identity recorded separately')
    result['identity']=identity(result);return result

def brief(r):
    out=['SOURCE_TYPE_BRIEF [alias, component key, FQN, mass, component fact, direct method names/counts, parents [fact,predicate,type,status,resolved FQN,span], DERIVED ancestor member names/counts, type objects]. Exact derived declaration paths are in target cards; names here are not local declarations. Empty methods means no methods in supplied declaration, not no accounting need.']
    for a,c in r['cards'].items():
        out.append(raw([a,c['key'],c['fqn'],c['mass'],c['fact'],c['direct_names'],
                        [[row[i] for i in (0,2,3,4,5,7)] for row in c['parents']],
                        dict(Counter(row[1].split('#')[-1].split('(')[0] for row in c['DERIVED'])),c['type_view']]).decode().strip())
    return '\n'.join(out)

def target_cards(r,targets):
    # parents/direct_names/type_view are exact duplicates of TYPE/declarations here.
    return 'DECLARED declaration rows: span,kind,subject,return/field type,parameters,modifiers. DECLARED TYPE rows: fact,subject,predicate,type,status,resolved FQN,component,span. DERIVED rows: origin,parent member,parent component,span,relation path; parent_declarations contains exact parent signatures. CODE ranges are relative to the ledger excerpt.\n'+'\n'.join(raw({k:v for k,v in r['cards'][a].items() if k not in ('parents','direct_names','type_view')}).decode().strip() for a in targets)

def batch_list(r):return r['batches']
