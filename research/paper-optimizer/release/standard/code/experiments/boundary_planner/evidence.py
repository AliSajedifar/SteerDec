"""Outcome-blind, local, bounded checklist. No parser, network or adaptive search."""
from pathlib import Path, PurePosixPath
import re
from .contract import identity, require, sha

CHECKLIST = dict(revision='source-checklist-v1', traversal='canonical component/entity/path/line order',
    source_excerpt_characters=160, declaration_lines=2, syntax_lines_per_category=1, line_characters=90,
    categories={
        'declaration':r'^\s*(?:public|protected|private)\s+.*(?:class\s|interface\s|\([^;]*\))',
        'persistence_transaction_write':r'(?i)(transaction|persist|\.save\(|\.put\(|\.remove\(|\.delete\(|\.update\(|commit\(|rollback\()',
        'configuration_selector':r'(?i)(getProperty|getenv|ServiceLocator|Class\.forName|@Profile|@Qualifier|@Named|morphia|wxs)',
        'entrypoint_tool_shared_variant':r'(?i)(static\s+void\s+main|@Path|@GET|@POST|@PUT|@DELETE|extends |implements |jmeter|report|loader)'},
    dependency_rule='all frozen weighted structural pairs with origin counts; not callgraph completeness',
    absence_rule='NO_MATCH_IN_BOUNDED_CHECKLIST is never absence; unauthenticated files excluded')

def safe_source(root, relative):
    p=PurePosixPath(relative)
    require(type(relative) is str and not p.is_absolute() and '..' not in p.parts and ':' not in relative and '\\' not in relative,'UNSAFE_SOURCE_PATH')
    dest=(Path(root)/relative).resolve();require(dest.is_relative_to(Path(root).resolve()),'SOURCE_ESCAPE')
    return dest

def build(prepared, root):
    original=prepared['snapshot']['input']['original'];cards=original['source_cards']
    from steerdec.pilot_contracts import PilotConfig
    config=PilotConfig.from_dict(original['context']['configuration'])
    aliases={f'c{i+1:03d}':dict(component_id=c.component_id,entities=list(c.entity_ids)) for i,c in enumerate(config.components)}
    owner={e:a for a,c in aliases.items() for e in c['entities']}
    inventory=[];files={}; exact=True
    for e in config.entity_ids:
        card=cards.get(e)
        if card is None:inventory.append(dict(entity=e,status='MISSING_PREPARED_CARD'));exact=False;continue
        try:
            path=safe_source(root,card['source_path']);data=path.read_bytes()
            status='EXACT_FILE' if sha(data)==card['source_sha256'] else 'SOURCE_HASH_MISMATCH'
        except (OSError,ValueError) as exc:status='UNAVAILABLE_SOURCE:'+type(exc).__name__;data=None
        inventory.append(dict(entity=e,path=card['source_path'],expected_sha256=card['source_sha256'],
            observed_sha256=sha(data) if data is not None else None,status=status,owner_span=card['owner_span']))
        if status!='EXACT_FILE':exact=False
        else:files[card['source_path']]=data
    mode='EXACT_AUTHENTICATED_OWNER_FILES' if exact else 'PREPARED_EVIDENCE_ONLY'
    records=[];scope=[]
    def add(v):records.append(dict(id='e'+identity(v)[:16],**v))
    for e in config.entity_ids:
        card=cards.get(e);a=owner[e]
        if card is None:add(dict(component=a,entity=e,kind='source',status='MISSING_CARD'));continue
        if exact:
            alltext=files[card['source_path']].decode('utf-8');span=card['owner_span']
            # Saved offsets are Unicode character offsets used by the old parser.
            full=alltext[span['start_offset']:span['end_offset']]
            require(full.startswith(card['excerpt'][:min(80,len(card['excerpt']))]),'OWNER_SPAN_MISMATCH')
            start=span['start_line']
        else:full=card['excerpt'];start=card['owner_span']['start_line']
        clues={};omissions={}
        for kind,pattern in CHECKLIST['categories'].items():
            matches=[dict(line=start+i,text=line.strip()[:CHECKLIST['line_characters']]) for i,line in enumerate(full.splitlines()) if re.search(pattern,line)]
            cap=CHECKLIST['declaration_lines'] if kind=='declaration' else CHECKLIST['syntax_lines_per_category']
            tag={'declaration':'decl','persistence_transaction_write':'tx','configuration_selector':'cfg','entrypoint_tool_shared_variant':'role'}[kind]
            clues[tag]=matches[:cap]
            omissions[tag]=max(0,len(matches)-cap)
        body=full[:CHECKLIST['source_excerpt_characters']]
        add(dict(component=a,kind='source',path=card['source_path'],source_sha256=card['source_sha256'],
            owner_lines=[card['owner_span']['start_line'],card['owner_span']['end_line']],
            excerpt=body,clues=clues,omitted_characters=max(0,len(full)-len(body)),omitted_matching_lines=omissions))
        scope.append(dict(entity=e,available_characters=len(full),saved_card_omitted_bytes=card['omitted_bytes'],
            examined='authenticated complete owner span' if exact else 'saved truncated card only'))
    graph=prepared['snapshot']['input']['weighted_graph']
    for edge in graph['edges']:
        # Pair records retain observed relationships; weights are evidence counts,
        # not any partition metric. Self calls and unresolved sites remain scoped.
        add(dict(kind='observed_dependency',components=[owner[edge['a']],owner[edge['b']]],
            structural=edge['original_structural_edge'],origin_counts={k:len(v) for k,v in edge['site_ids_by_origin'].items()}))
    limitations=[
        'Research purpose is supplied, not elicited stakeholder requirements. No independent deployment or exact data ownership certificate.',
        'Only the original component universe is assignable. No absent components invented; unsuitable atomic granularity stays explicit.',
        'Syntax checklist is bounded and does not establish transaction scope, write sets, runtime activation or necessity of a service boundary.',
        'Clue tags: decl=declaration, tx=persistence/transaction/write, cfg=configuration selector, role=entrypoint/tool/shared/variant. Empty clue array means NO_MATCH_IN_BOUNDED_CHECKLIST, never absence.',
        'Observed dependencies are frozen static source sites, not runtime frequency. Missing, external, ambiguous and unqualified calls are not certified absent.',
        'No authenticated non-Java configuration inventory is supplied. Selector clues are bounded owner-file syntax only; configuration outside this scope is unavailable.',
        'Full source files outside the original authenticated owner roster are excluded. Excerpt and matching-line omissions are explicit.',
        'Evidence citations establish lookup existence only. Factual support, purpose relevance and boundary necessity need separate human assessment.']
    if not exact:limitations.append('PREPARED_EVIDENCE_ONLY across all four jobs: exact full-source roster was unavailable or mismatched; saved cards may be truncated.')
    evidence=dict(revision=identity(dict(source_identity=prepared['source_identity'],inventory=inventory)),mode=mode,
        checklist=CHECKLIST,limitations=limitations,records=records)
    return aliases,evidence,dict(inventory=inventory,scope=scope,mode=mode,checklist=CHECKLIST,
        available_file_hashes={p:sha(b) for p,b in files.items()} if exact else {},
        immutable_prepared_identity=prepared['source_identity'],availability_policy='all jobs share one snapshot; no adaptive retrieval'),files if exact else {}
