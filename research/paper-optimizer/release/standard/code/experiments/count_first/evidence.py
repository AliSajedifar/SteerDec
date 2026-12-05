"""Typed direct-declaration dossiers. Existing Java parser/spans; no resolution."""
from pathlib import Path
from collections import Counter
import re
from .contract import raw,sha,identity,require
from experiments.boundary_planner.evidence import safe_source
from steerdec.pilot_contracts import PilotConfig
from steerdec import pilot_java,java_text_blocks

RULE=dict(version='adjacent-typed-owner-dossier-v2',order='canonical component, entity, declaration source offset',
    line_format='one category key holds the text; line is start, through is inclusive end when multiline; implicit_public marks interface visibility',
    relation_columns=['component_key','static_sites','structural'],
    method_slots=4,constructor_slots=1,annotation_slots=2,signature_characters=480,syntax_lines_per_category=2,line_characters=120,neighbors_per_component=8,
    selection='direct typed methods in source order, separate constructor slot; complete signatures or explicit oversize omission; fields never consume method slots',
    member_scope='direct members of exact bound top-level owner; inherited/nested member behavior unavailable',
    annotation_rule='exact parsed names and spans, not substring HTTP classification or behavioral inference',
    parser='javalang-0.13.0 via unchanged pilot_java._parser_class/_Source and java_text_blocks.tokenize',
    patterns=dict(persistence_clue=r'(?i)(transaction|persist|\.save\(|\.put\(|\.delete\(|\.remove\(|commit\(|rollback\()',
        selector_clue=r'(?i)(getProperty|getenv|ServiceLocator|Class\.forName)'))

def extractor_binding():
    return dict(parser=pilot_java.PARSER_VERSION,source_policy=pilot_java.POLICY_VERSION,tokenizer=java_text_blocks.VERSION,
        files={Path(m.__file__).name:sha(Path(m.__file__).read_bytes()) for m in (pilot_java,java_text_blocks)},
        count_first_evidence_sha256=sha(Path(__file__).read_bytes()))

def typed_owner(text,entity,owner_span):
    """Exact file parse and original owner boundary; no regex member fallback.

    Spans: zero-based Unicode character offsets, one-based inclusive line ranges.
    Unsupported or unknown scope yields an unavailable inventory, not zero methods.
    """
    import javalang
    require(javalang.__version__=='0.13.0','PINNED_DECLARATION_PARSER')
    def unavailable(status,**kw):return dict(status=status,members=[],annotations=[],counts=None,**kw)
    if re.search(r'\\u+[0-9a-fA-F]{4}',text):return unavailable('UNSUPPORTED_UNICODE_ESCAPE_OFFSETS')
    try:
        parser=pilot_java._parser_class(javalang);original=parser.parse_annotation
        # Same parser, with its existing span-recording technique for annotations.
        def annotation(self):
            first=self.tokens.marker;value=original(self);value._pilot_tokens=(first,self.tokens.marker);return value
        parser.parse_annotation=annotation
        tokens=list(java_text_blocks.tokenize(text));tree=parser(tokens).parse();source=pilot_java._Source(text,tokens)
        package=tree.package.name if tree.package else ''
        candidates=[n for n in tree.types if n is not None and (package+'.' if package else '')+n.name==entity]
        if len(candidates)!=1:return unavailable('UNKNOWN_OWNER_SCOPE')
        owner=candidates[0]
        if source.span(owner,documentation=True)!=owner_span:return unavailable('OWNER_SPAN_MISMATCH')
        if not isinstance(owner,(javalang.tree.ClassDeclaration,javalang.tree.InterfaceDeclaration)):return unavailable('UNSUPPORTED_OWNER_KIND')
        def signature(node):
            s=source.signature(node);start=source.offset(tokens[node._pilot_tokens[0]])
            require(text[start:start+len(s)]==s,'EXACT_SIGNATURE_SLICE');return s,source.offset_span(start,start+len(s))
        decl,declspan=signature(owner);members=[];annotations=[];direct=list(owner.body or [])
        for node in [owner]+[n for n in direct if isinstance(n,javalang.ast.Node)]:
            for a in getattr(node,'annotations',[]) or []:
                sp=source.span(a);annotations.append(dict(name=a.name,span=sp,text=source.excerpt(sp),attached_to='owner' if node is owner else type(node).__name__))
        for node in direct:
            if isinstance(node,(javalang.tree.MethodDeclaration,javalang.tree.ConstructorDeclaration)):
                kind='constructor' if isinstance(node,javalang.tree.ConstructorDeclaration) else 'method';s,sp=signature(node);modifiers=sorted(node.modifiers or [])
                members.append(dict(kind=kind,name=node.name,signature=s,signature_span=sp,declaration_span=source.span(node,documentation=True),modifiers=modifiers,
                    implicit_public=isinstance(owner,javalang.tree.InterfaceDeclaration) and not any(m in modifiers for m in ('public','private','protected')),body_present=node.body is not None))
            elif isinstance(node,javalang.tree.FieldDeclaration):
                members.append(dict(kind='field',names=[d.name for d in node.declarators],declaration_span=source.span(node,documentation=True),has_initializer=any(d.initializer is not None for d in node.declarators)))
            elif isinstance(node,javalang.tree.TypeDeclaration):members.append(dict(kind='nested_type',name=node.name,declaration_span=source.span(node,documentation=True),status='NESTED_MEMBERS_NOT_SELECTED'))
            elif isinstance(node,list):members.append(dict(kind='initializer_block',status='NOT_A_METHOD; no declaration span from inherited parser'))
        return dict(status='PARSED',owner_kind=type(owner).__name__,owner_span=owner_span,declaration=decl,declaration_span=declspan,members=members,annotations=annotations,counts=dict(Counter(m['kind'] for m in members)))
    except (javalang.parser.JavaSyntaxError,javalang.tokenizer.LexerError,TypeError,ValueError,IndexError,AttributeError) as exc:
        return unavailable('PARSE_OR_SPAN_ERROR',error=type(exc).__name__+': '+str(exc)[:160])

def select(typed):
    lines=[];omitted={};oversize={}
    if typed['status']!='PARSED':return lines,omitted,oversize
    def emit(tag,text,span,extra=()):
        if len(text)>RULE['signature_characters']:oversize[tag]=oversize.get(tag,0)+1;return
        lines.append(dict(line=span['start_line'],end_line=span['end_line'],text=text,tags=[tag,*extra]))
    emit('declaration',typed['declaration'],typed['declaration_span'])
    for kind,limit in (('method',RULE['method_slots']),('constructor',RULE['constructor_slots'])):
        rows=[m for m in typed['members'] if m['kind']==kind];omitted[kind]=max(0,len(rows)-limit)
        for m in rows[:limit]:emit(kind,m['signature'],m['signature_span'],('implicit_public',) if m['implicit_public'] else ())
    rows=typed['annotations'];omitted['annotation']=max(0,len(rows)-RULE['annotation_slots'])
    for a in rows[:RULE['annotation_slots']]:emit('annotation',a['text'],a['span'])
    return sorted(lines,key=lambda x:(x['line'],x['tags'])),omitted,oversize

def build(prepared,source_root):
    original=prepared['snapshot']['input']['original'];config=PilotConfig.from_dict(original['context']['configuration']);cards=original['source_cards']
    components={f'c{i+1:03d}__'+c.component_id.rsplit('.',1)[-1]:dict(component_id=c.component_id,entity_ids=list(c.entity_ids)) for i,c in enumerate(config.components)}
    entity_keys={e:k for k,c in components.items() for e in c['entity_ids']};inventory=[];files={};exact=True
    for e in config.entity_ids:
        card=cards.get(e)
        if not card:inventory.append(dict(entity=e,status='MISSING_PREPARED_CARD'));exact=False;continue
        p=safe_source(source_root,card['source_path'])
        try:data=p.read_bytes();status='EXACT_OWNER_FILE' if sha(data)==card['source_sha256'] else 'HASH_MISMATCH'
        except OSError:data=None;status='UNAVAILABLE_OWNER_FILE'
        inventory.append(dict(entity=e,path=card['source_path'],sha256=card['source_sha256'],observed_sha256=sha(data) if data else None,span=card['owner_span'],status=status))
        if status!='EXACT_OWNER_FILE':exact=False
        else:files[card['source_path']]=data
    mode='BOUND_OWNER_FILES' if exact else 'PREPARED_EVIDENCE_ONLY';dossier={};audit={};eids=[]
    graph=prepared['snapshot']['input']['weighted_graph'];neighbors={k:[] for k in components}
    for edge in graph['edges']:
        a,b=entity_keys[edge['a']],entity_keys[edge['b']]
        if a==b:continue
        for left,right in ((a,b),(b,a)):neighbors[left].append(dict(component=right,static_sites=sum(len(v) for v in edge['site_ids_by_origin'].values()),structural=edge['original_structural_edge']))
    for key,component in components.items():
        observations=[]
        for e in component['entity_ids']:
            card=cards.get(e)
            if not card:observations.append(dict(entity=e,status='MISSING_CARD'));continue
            span=card['owner_span'];text=files[card['source_path']].decode('utf-8') if exact else None
            body=text[span['start_offset']:span['end_offset']] if exact else card['excerpt']
            require(not exact or body.startswith(card['excerpt'][:min(80,len(card['excerpt']))]),'BOUND_OWNER_SPAN')
            typed=typed_owner(text,e,span) if exact else dict(status='UNAVAILABLE_EXACT_OWNER_FILE',members=[],annotations=[],counts=None)
            selected,omitted,oversize=select(typed);total={}
            for tag,pattern in RULE['patterns'].items():
                matches=[(i,line) for i,line in enumerate(body.splitlines()) if re.search(pattern,line)];total[tag]=len(matches);omitted[tag]=max(0,len(matches)-RULE['syntax_lines_per_category'])
                selected.extend(dict(line=span['start_line']+i,end_line=span['start_line']+i,text=line.strip()[:RULE['line_characters']],tags=[tag]) for i,line in matches[:RULE['syntax_lines_per_category']])
            fact=dict(entity=e,path=card['source_path'],source_sha256=card['source_sha256'],owner_span=span,typed=typed,lines=selected,lexical_matches=total,omitted=omitted,oversize_omissions=oversize,availability=mode,saved_card_omitted_bytes=card['omitted_bytes'])
            eid='e'+identity(fact)[:16];eids.append(eid);audit[eid]=fact
            # Lossless selected-fact presentation: remove repeated field names,
            # never source text or selected members. Full spans stay in the audit.
            visible=[{l['tags'][0]:l['text'],'line':l['line'],**({'through':l['end_line']} if l['end_line']!=l['line'] else {}),**({'implicit_public':True} if 'implicit_public' in l['tags'] else {})} for l in selected]
            observations.append(dict(evidence_id=eid,entity=e,typed_status=typed['status'],member_counts=typed['counts'],lines=visible,no_lexical_match=[k for k,n in total.items() if n==0],omitted={k:n for k,n in omitted.items() if n},oversize_omissions=oversize))
        relations=sorted(neighbors[key],key=lambda r:(r['component'],r['static_sites']))
        dossier[key]=dict(key=key,component_id=component['component_id'],entities=component['entity_ids'],observations=observations,observed_undirected_relations=[[r['component'],r['static_sites'],r['structural']] for r in relations[:RULE['neighbors_per_component']]],omitted_relations=max(0,len(relations)-RULE['neighbors_per_component']))
    limitations=['Direct declarations are parsed Java syntax, not full method behavior, transactions, runtime activation or exact data ownership.',
        'No lexical match is not absence. Omitted/oversize declarations and relations are explicit; inherited and nested-member behavior is not summarized.',
        'Only original owner-file inventory is authenticated. Other configuration and deployment requirements remain unavailable. Labeled source-supported responsibility hypotheses are allowed.',
        'Persistence/configuration lines remain lexical clues, including possible comments or strings, not proven facts. Exact annotation names alone do not prove endpoint behavior.',
        'Observed dependencies retain the registered bounded structural/site view, not runtime frequency. All tools/shared/alternative implementations remain assignable; no grouping or historical outcome is used.']
    evidence=dict(revision=identity(inventory),scope=mode,selection_rule=RULE,extractor_binding=extractor_binding(),limitations=limitations)
    return components,dossier,evidence,eids,dict(inventory=inventory,records=audit,selection_rule=RULE,extractor_binding=evidence['extractor_binding'],mode=mode)
