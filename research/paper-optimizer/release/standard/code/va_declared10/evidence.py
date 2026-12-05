"""Authenticated saved input reads, adapted from Task09 common.py; no classifier."""
import json
import math
import zipfile
from pathlib import Path
from va.common import raw,sha,read,require
from va_struct_core import metric_contract
from .policy import affinity,CHANNELS

def checked(body,expected,name):
    require(sha(body)==expected['sha256'],'HASH_MISMATCH:'+name)
    if 'bytes' in expected:require(len(body)==expected['bytes'],'SIZE_MISMATCH:'+name)
    return body

class Inputs:
    def __init__(self,root):
        self.root=Path(root);self.ws=self.root.parent
        self.anchors=read(self.root/'packet/reference/INPUT_ANCHORS.json')
        self.deps=read(self.root/'packet/reference/DEPENDENCY_ANCHORS.json')
        self.reads=[];self.zips={};self.refs={};self.source_cache={}
        for task in ('Task06','Task06B','Task09'):
            a=self.deps['archives'][task];p=Path(a['owner_local_path'])
            checked(p.read_bytes(),a,task);self.zips[task]=zipfile.ZipFile(p)
            self.refs[task]={r['path']:r for r in json.loads(self.zips[task].read('MANIFEST.json'))['files']}
        body=self.member('Task09','CONTEXTUAL_EVIDENCE.jsonl')
        checked(body,self.deps['Task09_complete_contextual_member'],'COMPLETE_CONTEXT')
        self.evidence=[json.loads(l) for l in body.splitlines()]
        extracted=b''.join(raw({k:v for k,v in e.items() if k!='returned_excerpt_id'}) for e in self.evidence)
        self.extraction=self.json('Task09','extraction/final/EXTRACTION_RECEIPT.json')
        require(sha(extracted)==self.extraction['output_sha256']['CONTEXTUAL_EVIDENCE.jsonl'],'ENRICHED_EXTRACTION_CHAIN')
        require(self.extraction['status']=='COMPLETE' and len(self.evidence)==11762,'CONTEXT_COVERAGE')
        require(len({e['evidence_id'] for e in self.evidence})==len(self.evidence),'DUPLICATE_CONTEXT_ID')
        self.catalog=self.json('Task09','TYPE_CATALOG.json')
        self.recovery=self.json('Task06B','RECOVERY_PLAN.json')
        self.recovery_rows=[json.loads(l) for l in self.member('Task06B','RECOVERY_RESULTS.jsonl').splitlines()]

    def close(self):
        for z in self.zips.values():z.close()

    def member(self,task,name):
        b=checked(self.zips[task].read(name),self.refs[task][name],task+':'+name)
        self.reads.append(dict(archive=task,member=name,bytes=len(b),sha256=sha(b)))
        return b

    def json(self,task,name):return json.loads(self.member(task,name))

    def anchor(self,s):return next(a for a in self.anchors['subjects'] if a['subject']==s)

    def local(self,s,name):
        a=self.anchor(s);p=Path(a['input']['descriptor']).parent/name
        b=checked(p.read_bytes(),a['input']['members'][name],str(p))
        self.reads.append(dict(subject=s,path=str(p),bytes=len(b),sha256=sha(b)))
        return b

    def source(self,s,name):
        if (s,name) not in self.source_cache:self.source_cache[s,name]=self.local(s,name)
        return self.source_cache[s,name]

    def subject(self,s):
        a=self.anchor(s); graph=self.json('Task06',a['graph_member']); bank=self.json('Task06',f'primary/{s}/RAW_BANK.json')
        selection=self.json('Task06',f'endpoints/{s}/A_CURRENT/SELECTION.json')
        p0=self.json('Task06',f'endpoints/{s}/A_CURRENT/selected/P0.jsonl')
        seal=self.json('Task06',f'endpoints/{s}/A_CURRENT/selected/SEAL.json')
        method=self.json('Task06',a['A_method_member']);data=self.json('Task06',f'primary/{s}/DATA_CONTEXT.json')
        require(sha(raw(graph))==a['graph_sha256'] and sha(raw(method))==a['method_sha256'],'ORIGINAL_GRAPH_METHOD')
        require(selection['K']==a['A_selected_K']==p0['k'],'ORIGINAL_K')
        cut=next(c for c in bank['cuts'] if c['K']==selection['K'])
        require(cut['assignments']==p0['validated_state']['assignments'],'BANK_SELECTED_MEMBERSHIP')
        require(sha(raw(p0))==seal['P0_sha256'] and p0['record_hash']==sha(raw({k:v for k,v in p0.items() if k!='record_hash'})),'ORIGINAL_P0_HASH')
        require(seal['consumer_receipt']['returncode']==0 and seal['consumer_receipt']['data_only'],'ORIGINAL_BIND_RETURN')
        require(p0['lineage']['method_sha256']==sha(raw(method)) and p0['lineage']['descriptor_sha256']==a['input']['descriptor_sha256'],'ORIGINAL_LINEAGE')
        require(set(graph['nodes'])==set(data['nodes']) and graph['cap']==a['input']['cap'],'ORIGINAL_GRAPH_AXIS')
        require(data['e']['constraints']['min_mass']==1 and data['e']['constraints']['max_mass']==len(graph['nodes'])//2,'MASS_CONTRACT')
        facts=[json.loads(l) for l in self.local(s,'facts.jsonl').splitlines()]
        idx={(r['family'],r['record'].get('id')):r['record'] for r in facts if r['record'].get('id')}
        entities={r['record']['id']:r['record'] for r in facts if r['family']=='entities'}
        decls={r['record']['id']:r['record'] for r in facts if r['family']=='java.declarations'}
        details={r.get('base_entity_id',r['id']):r for r in decls.values()}
        metadata={r['record']['entity_id']:r['record'] for r in facts if r['family']=='java_types'}
        nodes=set(graph['nodes']); require(nodes<=metadata.keys() and nodes<=entities.keys(),'COMPLETE_TYPE_METADATA')
        nested_parents={m['enclosing_type_id'] for m in metadata.values() if m.get('enclosing_type_id')}
        types={u:dict(annotation=metadata[u]['declaration_kind']=='ANNOTATION',nested=metadata[u]['nesting_kind']!='TOP_LEVEL',
            owns_nested=u in nested_parents,label=entities[u].get('qualified_name') or entities[u]['name'],metadata=metadata[u],entity=entities[u]) for u in nodes}
        def owner(u):
            seen=set()
            while u and u not in seen:
                if u in nodes:return u
                seen.add(u);r=entities.get(u) or details.get(u) or {}
                u=r.get('owner_id') or r.get('owner_type_id')
            return None
        selected=[];fact_checks=0
        def published_owner(target):
            if isinstance(target,dict):target=target.get('stable_id') or target.get('target',{}).get('stable_id')
            return owner(target) if isinstance(target,str) else None
        for original in self.evidence:
            if original['subject']!=s:continue
            e=dict(original)
            require(e['source_type_id'] in nodes,'CONTEXT_SOURCE_ADMISSION')
            require(all(owner(f['source_declaration_id'])==e['source_type_id'] for f in e['original_facts']),'PUBLISHED_SOURCE_OWNER')
            for f in e['original_facts']:
                r=idx[f['family'],f['id']];require(sha(raw(r))==f['record_sha256'],'CONTEXT_FACT_IDENTITY');fact_checks+=1
            b=self.source(s,e['source_path']);require(sha(b)==e['source_sha256'],'CONTEXT_SOURCE_IDENTITY')
            span=e['span'];lo,hi=span['start_utf8_byte'],span['end_utf8_byte']
            require(0<=lo<=hi<=len(b),'CONTEXT_SPAN');b[lo:hi].decode('utf-8')
            if e.get('target_type_id'):
                require(e['target_type_id'] in nodes and e['target_identity']==e['target_type_id'],'CANONICAL_LOCAL_TARGET')
                require(any(published_owner(f.get('published_target'))==e['target_type_id'] for f in e['original_facts']),'ORIGINAL_TARGET_IDENTITY')
            elif e['category']=='UNKNOWN':
                bound={published_owner(f.get('published_target')) for f in e['original_facts']} - {None}
                require(len(bound)<=1,'AMBIGUOUS_CANONICAL_UNKNOWN')
                if bound:e['bound_unknown_target']=next(iter(bound))
            if e['category'] in CHANNELS:
                context=e['context'];require(context['declaration_record_id'] in decls,'PUBLISHED_DECLARATION_REGION')
                region=context['type_region'];require(0<=region['start_utf8_byte']<=lo<=hi<=region['end_utf8_byte']<=len(b),'COMPLETE_SUPPORTED_REGION')
            selected.append(e)
        _,degree=affinity(graph['nodes'],graph['pairs'])
        require(set(degree)=={r['entity_id'] for r in self.catalog[s]},'SAVED_DEGREE_POPULATION')
        for r in self.catalog[s]:require(math.isclose(degree[r['entity_id']],r['call_degree'],abs_tol=1e-12,rel_tol=0),'SAVED_DEGREE_MISMATCH')
        payload=self.json('Task06',f'metrics/{s}-A_CURRENT/RAW.json')
        plan=next(r for r in self.recovery['occurrences'] if r['occurrence_id']==s+'-A_CURRENT')
        context=plan['expected_context'];accepted=metric_contract.validate(payload,context)
        require(context['binding']['raw_membership_sha256']==sha(raw(cut['assignments'])) and context['binding']['parent']==a['method_sha256'],'CONTROL_METRIC_ENDPOINT')
        return dict(subject=s,anchor=a,graph=graph,bank=bank,cut=cut,p0=p0,seal=seal,data=data,types=types,
            evidence=selected,degree=degree,parent_metric=payload,parent_metric_acceptance=accepted,
            authentication=dict(context_records=len(selected),fact_checks=fact_checks,source_files=len([k for k in self.source_cache if k[0]==s]),
                enriched_sha256=self.deps['Task09_complete_contextual_member']['sha256'],raw_extraction_sha256=self.extraction['output_sha256']['CONTEXTUAL_EVIDENCE.jsonl']))

    def probe(self,case,graph):
        plan=next(r for r in self.json('Task06','PERTURBATION_PLAN.json')['checks'] if r['occurrence_id']==case['occurrence_id'])
        saved=next(r for r in self.json('Task06','ROBUSTNESS.json')['cases'] if r['occurrence_id']==case['occurrence_id'])
        require(plan['pair']==case['pair']==saved['pair'],'PROBE_PLAN_PAIR')
        profile=saved['profiles']['A_CURRENT']
        require(profile['fixed_K_membership_object']==case['fixed_K_membership_object'] and profile['original_K']==case['fixed_original_K'],'PROBE_FIXED_ORIGINAL_K')
        for key in ('membership_member','result_member'):
            r=case[key];checked(self.member('Task06',r['path']),r,r['path'])
        membership=self.json('Task06',case['membership_member']['path'])
        compact=self.json('Task06','analysis/objects/'+saved['compact_original_all_K_object']+'.json')
        require(next(c for c in compact if c['K']==case['fixed_original_K'])['assignments']==membership,'ORIGINAL_A_CUT_OBJECT')
        require(len(membership)==len({r['entity_id'] for r in membership})==len(graph['nodes']) and
            {r['entity_id'] for r in membership}==set(graph['nodes']) and len({r['service_id'] for r in membership})==case['fixed_original_K'],'PROBE_EXACT_COVER_K')
        result=self.json('Task06',case['result_member']['path'])
        pairs=[list(p) for p in graph['pairs']];a,b=case['pair'][:2]
        require(result['pair']==[a,b] and result['old_count']==case['pair'][2] and result['new_count']==result['old_count']-1,'ONE_SITE_DECREMENT')
        require(result['original_graph_sha256']==sha(raw(graph))==case['original_graph_sha256'],'PROBE_GRAPH_PARENT')
        found=next(p for p in pairs if p[:2]==[a,b]);require(found[2]==result['old_count'],'PROBE_OLD_COUNT')
        if result['new_count']:found[2]=result['new_count']
        else:pairs.remove(found)
        diagnostic=dict(graph,pairs=pairs)
        require(sha(raw(diagnostic))==result['perturbed_graph_sha256'],'PROBE_DIAGNOSTIC_HASH')
        return membership,diagnostic,result
