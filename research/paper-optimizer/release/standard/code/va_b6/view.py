"""Bound complete C/N/D appendix and deterministic bounded body supplement."""
import copy,re
from collections import Counter,defaultdict
from pathlib import Path
from va.common import read,raw,sha,require
from va.full_evidence import EvidenceStore
from va.prefix_view import render_text,decode_text
from va.evidence import safe_text
from va.joint_view import assemble as selected

VIEW='named-boundary-evidence-v1'
POLICY=dict(version=VIEW,handles='max(3,digits(N)); original canonical card order; exact generated named-key lookup',
    cards='Same responsibility-behavior-cards-v2 selected content, with consistent padded handle renaming',
    C='Complete admitted nonself directed CALLSITE_TARGET_ENTITY adjacency; no Q graph or duplicate relation mirrors',
    N='Every direct enclosing admitted TYPE; evidence only, no ownership lock',
    D='Every explicit nonconstructor/nonaccessor executable signature and source locator; same get/set/is capital-or-underscore predicate',
    X='At most four TYPEs by distinct nonself admitted local targets, canonical ties; two eligible body-bearing operations per TYPE by distinct local targets, canonical ties; first512 UTF-8 bytes',
    no_retrieval=True,all_TYPEs=True,semantic_sufficiency='NOT_CERTIFIED')

def assemble(descriptor):
    from va.external_eval import evidence
    descriptor=Path(descriptor);old=selected(descriptor);ev=evidence(descriptor);s=EvidenceStore(descriptor.parent)
    try:
        require(ev['graph']['available'] and ev['graph']['complete'] and ev['graph']['valid'],'BOUNDARY_COMPLETE_CALL_SCOPE')
        e=copy.deepcopy(old);width=max(3,len(str(len(e['components']))));rename={h:'T'+str(i).zfill(width) for i,h in enumerate(e['components'],1)}
        def replace(text):return re.sub(r'(?<![A-Za-z0-9_])T[0-9]+(?![0-9])',lambda m:rename.get(m[0],m[0]),text)
        for field in ('components','component_entities','masses','exposure'):e[field]={rename[h]:v for h,v in e[field].items()}
        e['cards']={rename[h]:replace(v) for h,v in old['cards'].items()}
        e['witnesses']={replace(h):dict(v,handle=rename[v['handle']]) for h,v in old['witnesses'].items()}
        axis={eid:h for h,ids in e['component_entities'].items() for eid in ids};entities={};methods=[];locations={}
        for n,loc in enumerate(s.index['records']):
            if loc['family']=='entities':
                r=s.record(n)['record'];entities[r['id']]=r;locations[r['id']]=n
            elif loc['family']=='executables':methods.append((s.record(n)['record'],n))
        require(set(axis)==set(ev['population']),'BOUNDARY_FULL_AXIS')
        def binding(n,span):
            b=s.span(span);rec=s.record(n)
            return dict(record_index=n,record_family=rec['family'],record_sha256=sha(raw(rec)),span=span,source_path=b['source_path'],
                source_sha256=b['source_sha256'],slice_sha256=b['sha256'])
        def type_name(eid):
            r=entities[eid];parent=r.get('owner_id')
            # Use actual declared simple names and actual enclosing TYPE chain.
            return (type_name(parent)+'.' if parent in axis else '')+r['name']
        simple={h:type_name(eid) for eid,h in axis.items()};duplicates=Counter(simple.values());aliases={};named={}
        for h,ids in e['component_entities'].items():
            eid=ids[0];name=simple[h]
            if duplicates[name]>1:
                t=s.types[eid];file=s.files[t['span']['file_id']]
                module=file['path'].split('/src/')[0] if '/src/' in file['path'] else '.'
                name=(t.get('display_name') or t.get('FQN') or e['witnesses'][h]['label'])+' ['+module+'; '+t.get('nesting_kind','UNKNOWN')+']'
                if t.get('nesting_kind') in ('ANONYMOUS','LOCAL'):name+=' @'+str(t['span']['start_utf8_byte'])
            key=h+' '+name;require(key not in aliases,'BOUNDARY_ALIAS_DUPLICATE');aliases[key]=h;named[h]=key
        require(sorted(aliases)==list(aliases),'BOUNDARY_PADDED_SORTED_CARD_ORDER')
        # Keep every selected fact; only transport handles change. The named key is a source-derived reminder.
        for h in e['cards']:e['cards'][h]+='\nOwner key: '+named[h]
        cards_text=render_text('\n\n'.join(e['cards'].values()));require(decode_text(cards_text)=='\n\n'.join(e['cards'].values()),'BOUNDARY_CARD_ROUNDTRIP')
        pairs=[(axis[a],axis[b],n) for a,b,n in ev['graph']['positive_pairs'] if a!=b and n>0]
        outgoing=defaultdict(list);incoming=defaultdict(list)
        for a,b,n in pairs:outgoing[a].append((b,n));incoming[b].append((a,n))
        c_lines=['C: Complete declared nonself TYPE calls. Each target:count is one admitted directed pair; count is distinct callsite-target-TYPE observations. in/out are distinct partner counts. Static observations are not merge commands.']
        for h in e['components']:
            c_lines.append(h+' in='+str(len(incoming[h]))+' out='+str(len(outgoing[h]))+' -> '+(','.join(b+':'+str(n) for b,n in sorted(outgoing[h])) or 'none'))
        ga=ev['support']['graph'];c_lines.append('Separate context: same-TYPE observations='+str(ga['same_type_count'])+'; excluded dispositions='+raw(ga['dispositions']).decode().strip()+'. Complete published observations, not complete runtime dispatch.')
        cb=[]
        site_records={r['id']:i for i,loc in enumerate(s.index['records']) if loc['family']=='invocation_sites' for r in [s.record(i)['record']]}
        seen=set()
        for obs in ga['observations']:
            key=tuple(obs['counted_key'])
            if key in seen:continue
            seen.add(key);n=site_records[obs['site_id']];rec=s.record(n)['record']
            cb.append(dict(**obs,source=binding(n,rec['span'])))
        n_lines=['N: Direct nested TYPE declarations, not co-location rules.'];nested=[]
        for eid,h in axis.items():
            parent=entities[eid].get('owner_id');chain=[];seen_owners=set()
            while parent and parent not in axis and parent not in seen_owners:
                seen_owners.add(parent);chain.append(parent);parent=entities.get(parent,{}).get('owner_id')
            if s.types[eid].get('nesting_kind')!='TOP_LEVEL':require(parent in axis,'BOUNDARY_NESTED_ENCLOSING_TYPE_BINDING')
            if parent in axis:
                n_lines.append(h+' '+e['witnesses'][h]['label']+' nested in '+axis[parent]+' '+e['witnesses'][axis[parent]]['label'])
                nested.append(dict(child=h,parent=axis[parent],source=binding(locations[eid],entities[eid]['span']),intermediate_lexical_owners=[dict(id=x,record_index=locations[x],record_sha256=sha(raw(s.record(locations[x])))) for x in chain]))
        if not nested:n_lines.append('No direct nested TYPE declarations in the admitted axis.')
        eligible=defaultdict(list);omitted=defaultdict(Counter);all_operations={};body_candidates=defaultdict(list)
        known_ids={r['entity_id'] for r,n in methods};inventory_complete=known_ids=={k for k,r in entities.items() if r['kind']=='EXECUTABLE'}
        operation_targets=defaultdict(set)
        for obs in ga['observations']:
            a,b=obs['counted_key'][-2:]
            if a!=b:operation_targets[obs['caller']].add(b)
        by_id={v['id']:k for k,v in e['witnesses'].items() if v['kind']=='OPERATION'}
        for r,n in sorted(methods,key=lambda x:x[0]['entity_id']):
            eid=r['entity_id'];owner=entities[eid].get('owner_id');h=axis.get(owner)
            if not h:continue
            require(r.get('owner_type_id')==owner,'BOUNDARY_EXECUTABLE_OWNER')
            reason='implicit' if r.get('implicit') else 'constructor' if r.get('executable_kind')=='CONSTRUCTOR' else 'accessor' if re.match(r'^(?:get|set|is)[A-Z_]',entities[eid].get('name','')) else None
            if reason:omitted[h][reason]+=1;continue
            span=r.get('declaration_span') or entities[eid].get('span');require(span is not None,'BOUNDARY_EXPLICIT_DECLARATION_SPAN')
            sig=r.get('syntactic_signature') or r.get('declaration_signature');require(type(sig) is str and sig,'BOUNDARY_DECLARATION_SIGNATURE')
            handle=by_id.get(eid) or h+'.d'+str(len(eligible[h])+1).zfill(3);bound=binding(n,span)
            require(handle not in e['witnesses'] or e['witnesses'][handle]['id']==eid,'BOUNDARY_OPERATION_HANDLE')
            e['witnesses'][handle]=dict(id=eid,handle=h,kind='OPERATION',label=sig,record=n,**{k:v for k,v in bound.items() if k not in ('record_index','record_family','record_sha256')})
            row=dict(handle=handle,TYPE=h,id=eid,signature=sig,kind=r.get('executable_kind'),source=bound)
            eligible[h].append(row);all_operations[eid]=row
            if r.get('body_span'):body_candidates[h].append((r,n,row))
        d_lines=['D: Complete explicit nonconstructor/nonaccessor declarations. Entries are METHOD unless another kind is written. Signature @start:end uses UTF-8 bytes in that TYPE card source file. Accessor predicate is get/set/is followed by capital or underscore; implicit and constructor declarations are excluded here, while existing cards are retained. Inventory status for every row: '+('KNOWN' if inventory_complete else 'INCOMPLETE_UNKNOWN_ABSENCE')+'.']
        for h in e['components']:
            d_lines.append(h+' declarations='+str(len(eligible[h]))+' excluded='+raw(dict(omitted[h])).decode().strip())
            for row in eligible[h]:
                span=row['source']['span'];d_lines.append(row['handle']+' '+('' if row['kind']=='METHOD' else row['kind']+' ')+row['signature']+' @'+str(span['start_utf8_byte'])+':'+str(span['end_utf8_byte']))
        chosen=sorted(e['components'],key=lambda h:(-len(outgoing[h]),e['component_entities'][h][0]))[:4]
        x_lines=['X: Generic mixed-behavior supplement. First512 UTF-8 bytes per selected body; prefixes do not expose the entire method. Static fan-out is selection evidence, not an ownership instruction.'];xb=[]
        for h in chosen:
            members=sorted(body_candidates[h],key=lambda x:(-len(operation_targets[x[0]['entity_id']]),x[0]['entity_id']))[:2]
            for r,n,row in members:
                b=s.span(r['body_span']);data=b['text'].encode();part=data[:512].decode('utf8',errors='ignore');span=r['body_span'];x_lines.append(row['handle']+' body @'+str(span['start_utf8_byte'])+':'+str(span['end_utf8_byte'])+' shown='+str(len(part.encode()))+'/'+str(len(data))+' bytes\n'+part)
                xb.append(dict(TYPE=h,operation=row['handle'],source=binding(n,span),excerpt=part,excerpt_sha256=sha(part.encode()),shown_bytes=len(part.encode()),full_bytes=len(data),omitted_bytes=len(data)-len(part.encode()),distinct_local_targets=len(operation_targets[r['entity_id']])))
        appendix='\n\n'.join('\n'.join(x) for x in (c_lines,n_lines,d_lines,x_lines));text=cards_text+'\n\n'+safe_text(appendix)
        e.update(version=VIEW,policy=POLICY,text=text,owner_aliases=aliases,named_keys=named,handle_rename=rename,
            representation=dict(version=VIEW,selected_old_view=old['version'],selected_old_sha256=sha(raw(old)),cards_sha256=sha(cards_text.encode()),envelope_sha256=sha(text.encode()),handle_map=rename,alias_rule='Exact source simple/enclosing names; duplicate display names use qualification, source-derived module and nesting kind; anonymous/local declarations also carry source byte offset'),
            appendix=dict(C=dict(pairs=[list(x) for x in pairs],observations=cb,dispositions=ga,external_evidence_id=ev['evidence_id']),N=nested,D=dict(inventory_complete=inventory_complete,operations=list(all_operations.values()),excluded={h:dict(omitted[h]) for h in e['components']}),X=dict(selected_TYPEs=chosen,bodies=xb,eligible_bodies=sum(len(v) for v in body_candidates.values()),unshown_eligible_bodies=sum(len(v) for v in body_candidates.values())-len(xb))),
            exposure_summary=dict(full_TYPEs=len(axis),cards=len(e['cards']),call_pairs=len(pairs),nonself_call_sites=sum(n for a,b,n in pairs),nested_types=len(nested),explicit_nonaccessor_operations=len(all_operations),selected_X_bodies=len(xb),all_C_N_D=True),
            quality_policy=dict(revision=VIEW,source_witnesses='Known TYPE and displayed operation source identities only; never locks',semantic_sufficiency='NOT_CERTIFIED'))
        return e
    finally:s.close()
