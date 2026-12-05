"""One declared, source-bound behavior-card selection across fresh joint pilots."""
from collections import Counter,defaultdict
from pathlib import Path
import re
from .common import read,raw,sha,require
from .full_evidence import EvidenceStore

VIEW='responsibility-behavior-cards-v2'
POLICY=dict(version=VIEW,operations=2,fields=1,calls_out=2,calls_in=1,typed_out=2,typed_in=1,
    body_utf8=144,signature_utf8=128,comments_utf8=80,annotations=1,
    order='all TYPEs ascending canonical component ID; nonconstructor/nonaccessor operations first, then local outgoing call count, body length, canonical ID',
    relationships='resolved local first, unique readable fact text then original record index; counts disclose all unshown occurrences',
    no_retrieval=True,all_TYPEs=True,representation='readable prefix factoring of selected cards; exact reverse identity and source locators in evidence.json')

def assemble(descriptor):
    from .evidence import assemble as base,clip,safe_text
    from .prefix_view import render_text,OMISSION_COLUMNS
    e=base(descriptor,view='bounded-readable-v1');s=EvidenceStore(Path(descriptor).parent)
    # Short readable transport handles do not change atoms, identity or ordering.
    rename={old:'T'+str(i) for i,old in enumerate(e['components'],1)}
    for field in ('components','component_entities','masses'):e[field]={rename[h]:v for h,v in e[field].items()}
    axis={eid:h for h,ids in e['component_entities'].items() for eid in ids}
    try:
        s.bound_bytes(s.index['facts']);entities={};declarations={};methods=[];fields=[];calls=[];typed=[];annotations=[];comments=[]
        for n,loc in enumerate(s.index['records']):
            family=loc['family']
            if family not in {'entities','java.declarations','executables','fields','invocation_sites','java.structural_relations','annotation_facts','comment_facts'}:continue
            r=s.record(n)['record']
            if family=='entities':entities[r['id']]=r
            elif family=='java.declarations':declarations[r['id']]=r
            else:{'executables':methods,'fields':fields,'invocation_sites':calls,'java.structural_relations':typed,'annotation_facts':annotations,'comment_facts':comments}[family].append((r,n))
        def owner(eid):
            seen=set()
            while eid and eid not in seen:
                if eid in axis:return axis[eid]
                seen.add(eid);r=entities.get(eid) or declarations.get(eid) or {};eid=r.get('owner_id') or r.get('owner_type_id') or r.get('declaring_type_id') or r.get('parent_id')
        bins={h:defaultdict(list) for h in e['components']};names={h:' / '.join(s.types[eid].get('display_name') or s.types[eid].get('FQN') or entities[eid]['name'] for eid in ids) for h,ids in e['component_entities'].items()}
        def add(h,kind,text,n,local=False):
            if h in bins:bins[h][kind].append((not local,text,n))
        call_count=Counter(r.get('caller_id') for r,n in calls if r.get('declared_target',{}).get('status')=='RESOLVED_LOCAL')
        for r,n in calls:
            h=owner(r.get('caller_id'));ref=r.get('declared_target',{});target=ref.get('target',{}).get('stable_id');dest=owner(target)
            name=entities.get(target,{}).get('signature') or r.get('lexical_name','?');status=ref.get('status','UNAVAILABLE')
            display=(dest+' '+names[dest].rsplit('.',1)[-1]) if dest else clip(ref.get('descriptor') or r.get('lexical_descriptor') or 'unknown',64)
            add(h,'calls_out',display+'.'+clip(name,88)+' ['+status+']',n,bool(dest))
            if dest:add(dest,'calls_in',(h or 'outside')+'.'+clip(entities.get(r.get('caller_id'),{}).get('signature','?'),88)+' ['+status+']',n,bool(h))
        for r,n in typed:
            h=owner(r.get('source_declaration_id'));target=str(r.get('resolved_target') or '');dest=owner(target)
            display=(dest+' '+names[dest].rsplit('.',1)[-1]) if dest else clip(r.get('requested_target') or target or 'unknown',64)
            text=r.get('kind','typed')+' -> '+display+' ['+r.get('resolution_status','UNAVAILABLE')+']';add(h,'typed_out',text,n,bool(dest))
            if dest:add(dest,'typed_in',r.get('kind','typed')+' <- '+(h or 'outside'),n,bool(h))
        for r,n in fields:add(owner(r['entity_id']),'fields',clip(r.get('declared_type_syntax','?')+' '+entities[r['entity_id']].get('name','?'),128),n)
        for r,n in annotations:
            span=r.get('span');label=s.span(span)['text'] if span else r.get('annotation_type',{}).get('descriptor','?');add(owner(r.get('target_id')),'annotations',clip(label,80),n)
        for r,n in comments:add(owner(r.get('doc_target_id')),'comments',clip(r.get('raw_text',''),80),n)
        member_bins=defaultdict(list)
        for r,n in methods:
            h=owner(r['entity_id'])
            if h and not r.get('implicit'):
                name=entities[r['entity_id']].get('name','');accessor=bool(re.match(r'^(?:get|set|is)[A-Z_]',name));constructor=r.get('executable_kind')=='CONSTRUCTOR'
                body=r.get('body_span');length=body['end_utf8_byte']-body['start_utf8_byte'] if body else 0
                member_bins[h].append(((constructor,accessor,-call_count[r['entity_id']],-length,r['entity_id']),r,n))
        cards={};witnesses={};exposure={};relations={}
        for h,ids in e['component_entities'].items():
            require(len(ids)==1,'JOINT_FULL_TYPE_ATOM');eid=ids[0];t=s.types[eid];span=t['span'];file=s.files[span['file_id']];line=span.get('start_position',{}).get('line','?')
            label=names[h];header=h+' mass='+str(e['masses'][h])+' '+label+' ('+t.get('declaration_kind','TYPE')+'/'+t.get('nesting_kind','UNKNOWN')+'; '+file['path'].split('/src/')[0]+'; '+file['path']+':'+str(line)+')'
            lines=[header];selected=sorted(member_bins[h])[:POLICY['operations']];ledger=dict(selected_records={},omitted_counts={},bodies=[],types=[t])
            witnesses[h]=dict(id=eid,handle=h,kind='TYPE',label=label,span=span,source_path='source/'+file['path'],source_sha256=file['sha256'])
            optexts=[]
            for i,(_,r,n) in enumerate(selected,1):
                key=h+'.m'+str(i);signature=r.get('syntactic_signature') or r.get('declaration_signature') or entities[r['entity_id']].get('name','?');rs=r.get('declaration_span') or entities[r['entity_id']].get('span');bound=s.span(rs)
                witnesses[key]=dict(id=r['entity_id'],handle=h,kind='OPERATION',label=signature,span=rs,record=n,source_path=bound['source_path'],source_sha256=bound['source_sha256'],slice_sha256=bound['sha256'])
                optexts.append(key+' '+clip(signature,POLICY['signature_utf8']))
            if optexts:lines.append('operations: '+'; '.join(optexts))
            ledger['selected_records']['methods']=[r[2] for r in selected];ledger['omitted_counts']['methods']=len(member_bins[h])-len(selected)
            for kind in ('fields','calls_out','calls_in','typed_out','typed_in','annotations','comments'):
                values=sorted(bins[h][kind]);unique={}
                for local,text,n in values:unique.setdefault(text,(local,text,n))
                chosen=list(unique.values())[:POLICY.get(kind,1)];ledger['selected_records'][kind]=[x[2] for x in chosen];ledger['omitted_counts'][kind]=len(values)-len(chosen)
                if chosen:lines.append(kind+': '+'; '.join(x[1] for x in chosen))
            body=next(((r,n) for _,r,n in selected if r.get('body_span')),None)
            if body:
                r,n=body;b=s.span(r['body_span']);excerpt=clip(b['text'],POLICY['body_utf8']);lines.append('body '+next(k for k,v in witnesses.items() if v['id']==r['entity_id'])+': '+excerpt)
                ledger['bodies'].append(dict(member_id=r['entity_id'],record=n,span=r['body_span'],shown_utf8=len(excerpt.encode()),total_utf8=b['utf8_bytes'],sha256=b['sha256']))
            ledger['omitted_counts']['bodies']=sum(bool(r.get('body_span')) for _,r,n in member_bins[h])-bool(body)
            omitted=ledger['omitted_counts'];lines.append('Retained not shown: '+','.join(k+'='+str(omitted[k]) for k in OMISSION_COLUMNS if omitted[k]))
            cards[h]=safe_text('\n'.join(lines));exposure[h]=ledger
        uncompressed='\n\n'.join(cards.values());shown=render_text(uncompressed)
        e.update(version=VIEW,policy=POLICY,cards=cards,text=shown,witnesses=witnesses,witness_text='',exposure=exposure,
            representation=dict(unfactored_sha256=sha(uncompressed.encode()),shown_sha256=sha(shown.encode()),prefix_policy='va-readable-prefix-metadata-v3',handle_map=rename),
            quality_policy=dict(revision=VIEW,source_witnesses='All TYPE identities plus selected behavior operations shown beside names; evidence only, never locks',semantic_sufficiency='NOT_CERTIFIED',original_store='Complete unchanged raw stores; selected view is explicitly bounded'))
        return e
    finally:s.close()
