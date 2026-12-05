"""Cached typed observations only. No parser, outcomes, ownership or clustering."""
from collections import Counter
from copy import deepcopy
from . import VERSION
from experiments.count_first.contract import raw, sha, identity, require

# Fixed before any experiment request; headroom preserves the existing correction slot.
RULE = dict(version=VERSION, evidence_token_limit=20000, evidence_byte_limit=85000,
    owner_declaration_characters=480, optional_item_characters=960,
    packing='canonical-component round robin, next source-priority item; skip item if it does not fit; never remove mandatory coverage',
    priority=['annotated method signatures with arguments', 'other direct method signatures',
              'constructors', 'exact annotation text', 'cached field names (types unavailable)', 'cached lexical clues'],
    unavailable='No cached field types or method bodies are inferred. Names/signatures/annotations do not establish ownership, activation or deployability.',
    edge_rule='all complete frozen weighted edges once, or canonical-prefix edges if mandatory+full edge list exceeds evidence budget',
    method_names='all cached direct names; overloads retain original member index and signature span; no get/set filter')


def span(s):
    return [s['start_line'], s['end_line']]


def reconcile(plan, prepared, audit, source_root=None):
    """Authenticate IDs, cached records, owner hashes/spans; never re-extract."""
    require(set(audit['records']) == set(plan['evidence_ids']), 'AUDIT_PLAN_EVIDENCE_IDS')
    require(audit['mode'] == plan['evidence']['scope'], 'AUDIT_SCOPE')
    require(audit['extractor_binding'] == plan['evidence']['extractor_binding'], 'AUDIT_EXTRACTOR_BINDING')
    cards = prepared['snapshot']['input']['original']['source_cards']
    inventory = {r['entity']: r for r in audit['inventory']}
    require(set(inventory) == set(plan['configuration']['entity_ids']), 'AUDIT_ENTITY_UNIVERSE')
    coverage, bindings = {}, {}
    for key, component in plan['components'].items():
        observations = plan['dossier'][key]['observations']
        require([o['entity'] for o in observations] == component['entity_ids'], 'OWNER_ORDER')
        count = 0
        for o in observations:
            eid, entity = o['evidence_id'], o['entity']
            record, card = audit['records'][eid], cards[entity]
            require(record['entity'] == entity and 'e' + identity(record)[:16] == eid, 'AUDIT_RECORD_IDENTITY')
            require(record['source_sha256'] == card['source_sha256'] == inventory[entity]['sha256'] == inventory[entity]['observed_sha256'], 'OWNER_SOURCE_HASH')
            require(record['path'] == card['source_path'] == inventory[entity]['path'] and record['owner_span'] == card['owner_span'] == inventory[entity]['span'], 'OWNER_LOCATOR')
            if source_root is not None:
                p = (source_root / record['path']).resolve()
                require(p.is_relative_to(source_root.resolve()) and sha(p.read_bytes()) == record['source_sha256'], 'LOCAL_CACHED_OWNER_HASH')
            typed = record['typed']
            methods = [m for m in typed['members'] if m['kind'] == 'method']
            if typed['status'] == 'PARSED':
                require(len(methods) == typed['counts'].get('method', 0), 'ALL_DIRECT_METHOD_COUNT')
            require(all(m['name'] and m['signature'] and m['signature_span'] for m in methods), 'METHOD_SIGNATURE_LOCATOR')
            count += len(methods)
            bindings[eid] = dict(entity=entity, source_path=record['path'], source_sha256=record['source_sha256'],
                                 owner_span=record['owner_span'], record_identity=identity(record))
        coverage[key] = dict(entities=len(component['entity_ids']), direct_methods=count)
    return dict(audit_identity=identity(audit), evidence_sources=bindings, coverage=coverage,
                components=len(coverage), entities=len(inventory), direct_methods=sum(x['direct_methods'] for x in coverage.values()))


def candidates(plan, prepared, audit):
    mandatory, queues, counts = [], {}, {}
    for key, component in plan['components'].items():
        queue, owners = [], []
        for o in plan['dossier'][key]['observations']:
            eid = o['evidence_id']; record = audit['records'][eid]; t = record['typed']
            methods = [[m['name'], *span(m['signature_span']), i] for i, m in enumerate(t['members']) if m['kind'] == 'method']
            owner = dict(evidence_id=eid, typed_status=t['status'], owner_kind=t.get('owner_kind'),
                declaration=t.get('declaration') if len(t.get('declaration', '')) <= RULE['owner_declaration_characters'] else None,
                declaration_lines=span(t['declaration_span']) if t.get('declaration_span') else None,
                declaration_omitted_characters=len(t.get('declaration', '')) if len(t.get('declaration', '')) > RULE['owner_declaration_characters'] else 0,
                all_direct_methods=methods, cached_member_counts=t.get('counts'),
                methods_availability='NO_DIRECT_METHODS' if t['status'] == 'PARSED' and not methods else 'COMPLETE_CACHED_DIRECT_MEMBERS' if t['status'] == 'PARSED' else t['status'],
                cached_lexical_match_counts=record.get('lexical_matches', {}),
                cached_lexical_omissions={k:v for k,v in record.get('omitted',{}).items() if k in ('persistence_clue','selector_clue') and v},
                cached_oversize_omissions=record.get('oversize_omissions', {}))
            owners.append(owner)
            for i, m in enumerate(t['members']):
                if m['kind'] in ('method','constructor'):
                    annotated = any(a['span']['start_offset'] >= m['signature_span']['start_offset'] and
                        a['span']['end_offset'] <= m['signature_span']['end_offset'] and '(' in a['text'] for a in t['annotations'])
                    rank = (0 if annotated else 1) if m['kind']=='method' else 2
                    item = dict(category='operation_signature' if m['kind']=='method' else 'constructor_mechanism',
                                evidence_id=eid, cached_member_index=i, lines=span(m['signature_span']), exact_text=m['signature'])
                    queue.append((rank,m['signature_span']['start_offset'],item))
                elif m['kind']=='field':
                    queue.append((4,m['declaration_span']['start_offset'],dict(category='field_mechanism',evidence_id=eid,
                        cached_member_index=i,lines=span(m['declaration_span']),names=m['names'],type='UNAVAILABLE_IN_CACHED_TYPED_FIELD',has_initializer=m['has_initializer'])))
            for a in t['annotations']:
                # Deduplicate repeated exact annotation spellings per owner only in optional detail.
                if any(q[2].get('category')=='annotation_mechanism' and q[2].get('exact_text')==a['text'] for q in queue):
                    continue
                queue.append((3,a['span']['start_offset'],dict(category='annotation_mechanism',evidence_id=eid,
                    lines=span(a['span']),attached_to=a['attached_to'],exact_text=a['text'])))
            for line in record.get('lines', []):
                if set(line['tags']) & {'persistence_clue','selector_clue'}:
                    queue.append((5,line['line'],dict(category='lexical_mechanism_clue_not_proven_behavior',evidence_id=eid,
                        lines=[line['line'],line['end_line']],exact_text=line['text'],cached_tags=line['tags'])))
        queues[key] = [x[2] for x in sorted(queue, key=lambda x:(x[0],x[1],raw(x[2])))]
        counts[key] = dict(Counter(x['category'] for x in queues[key]))
        mandatory.append(dict(key=key,component_id=component['component_id'],entities=component['entity_ids'],
                              entity_mass=len(component['entity_ids']),owners=owners))
    entity_keys = {e:k for k,c in plan['components'].items() for e in c['entity_ids']}
    edges = [[entity_keys[e['a']],entity_keys[e['b']],e['weight']] for e in prepared['snapshot']['input']['weighted_graph']['edges']]
    return mandatory,queues,counts,edges


def render(value):
    """Readable headings and ordinary column-labelled tables, not category codes."""
    lines=['PRESENTATION '+VERSION, 'Audit: '+value['audit_identity'],
        'Owner locator: '+value['evidence_locator'],
        'Method table columns: exact_name, original_index_in_cached_typed_members. '+value['signature_locator'],
        value['interpretation'], 'Limits: '+raw(value['scope_and_limits']).decode().strip(),
        'Hard bounds: '+raw(dict(occupancy=value['occupancy'],service_count_range=[3,9],original_constraints=value['original_constraints'])).decode().strip(),
        'REGISTRY columns: readable_key, canonical_component_id, entity_mass, entity_ids (null means singleton canonical_component_id).']
    for row in value['component_registry_and_operation_coverage']:
        entities=None if row['entities']==[row['component_id']] else row['entities']
        lines.append(raw([row['key'],row['component_id'],row['entity_mass'],entities]).decode().strip())
    categories=['operation_signature','constructor_mechanism','annotation_mechanism','field_mechanism','lexical_mechanism_clue_not_proven_behavior']
    lines.append('OPTIONAL COUNT TABLE columns: '+', '.join(categories)+'. Selected and omitted arrays use these columns; selected none means all zeros. Both zero means none cached in that optional category.')
    lines.append('COMPONENT OPERATION COVERAGE AND OWNER MECHANISMS:')
    for row in value['component_registry_and_operation_coverage']:
        lines.append(row['key'])
        for owner in row['owners']:
            lines.append('Owner '+owner['evidence_id']+' '+owner['typed_status']+' '+str(owner['owner_kind'])+' declaration '+
                raw([owner['declaration_lines'],owner['declaration']]).decode().strip())
            if owner['declaration_omitted_characters']:
                lines.append('Declaration omitted characters: '+str(owner['declaration_omitted_characters']))
            lines.append('All direct methods: '+raw([[m[0],m[3]] for m in owner['all_direct_methods']]).decode().strip())
            if not owner['all_direct_methods']:
                lines.append('Method availability: '+owner['methods_availability'])
            limited={k:owner[k] for k in ('cached_lexical_omissions','cached_oversize_omissions') if owner[k]}
            if limited:lines.append('Cached limits: '+raw(limited).decode().strip())
        counts=value['optional_counts'][row['key']]
        selected=[counts['selected'].get(k,0) for k in categories]
        omitted=[counts['omitted'].get(k,0) for k in categories]
        lines.append('Optional selected '+(raw(selected).decode().strip() if any(selected) else 'none')+'; omitted '+raw(omitted).decode().strip())
        for detail in value['optional_details'][row['key']]:
            lines.append(raw(detail).decode().strip())
    lines.append('STATIC WEIGHTED EDGES columns: component_key_a, component_key_b, static_weight (not runtime frequency).')
    lines.extend(raw(edge).decode().strip() for edge in value['static_weighted_edges'])
    lines.append(f"Edges selected {len(value['static_weighted_edges'])}; omitted {value['static_weighted_edges_omitted']} of {value['static_weighted_edges_total']}; canonical-prefix omission only.")
    lines.append('Optional detail follows a fixed source-priority per-component round robin, with bounded size and capacity omissions. Field types and method bodies are unavailable; lexical hits are clues, not proven behavior.')
    return '\n'.join(lines)+'\n'


def build(plan, prepared, audit, vocab, source_root=None):
    binding = reconcile(plan, prepared, audit, source_root)
    mandatory, queues, counts, edges = candidates(plan, prepared, audit)
    view = dict(presentation_version=VERSION, observations_are_not_roles=True,
        evidence_locator=f"EVIDENCE_SCOPE_{plan['project']}.json#/records/<evidence_id>",
        audit_identity=binding['audit_identity'],
        method_columns=['exact_name','signature_start_line','signature_end_line','index_in_cached_typed_members'],
        signature_locator='Owner evidence locator + /typed/members/<index>/signature and /signature_span; indices are original and unique, overloads remain separate.',
        interpretation='Operations/domain-reference observations are complete method names plus optional exact signatures; signatures include observed types and attached annotation text. Mechanisms are declarations, annotations, constructors, fields and lexical clues. Neither section asserts business roles, data ownership or alternative deployment.',
        scope_and_limits=plan['evidence']['limitations'],
        original_constraints=plan['configuration']['constraints'],occupancy=plan['occupancy'],service_count_range=[3,9],
        component_registry_and_operation_coverage=mandatory,
        static_weighted_edges_columns=['component_key_a','component_key_b','static_weight'],
        static_weighted_edges=[],static_weighted_edges_total=len(edges),static_weighted_edges_omitted=len(edges),
        optional_details={k:[] for k in plan['components']},
        optional_counts={k:dict(available=v,selected={},omitted=v) for k,v in counts.items()},
        fixed_rule=RULE)
    def fits(candidate):
        text=render(candidate)
        return len(text.encode()) <= RULE['evidence_byte_limit'] and len(vocab.encode(text)) <= RULE['evidence_token_limit']
    require(fits(view), 'MANDATORY_COVERAGE_EXCEEDS_FIXED_EVIDENCE_BUDGET')
    view['static_weighted_edges']=edges;view['static_weighted_edges_omitted']=0
    if not fits(view):
        view['static_weighted_edges']=[]
        for e in edges:
            trial=deepcopy(view);trial['static_weighted_edges'].append(e)
            trial['static_weighted_edges_omitted']=len(edges)-len(trial['static_weighted_edges'])
            if not fits(trial):break
            view=trial
        view['static_weighted_edges_omitted']=len(edges)-len(view['static_weighted_edges'])
    positions={k:0 for k in queues};rejected=Counter()
    while any(positions[k]<len(q) for k,q in queues.items()):
        for key,q in queues.items():
            i=positions[key]
            if i>=len(q):continue
            positions[key]+=1;item=q[i]
            if len(item.get('exact_text',''))>RULE['optional_item_characters']:
                rejected['oversize']+=1;continue
            trial=deepcopy(view);trial['optional_details'][key].append(item)
            selected=dict(Counter(x['category'] for x in trial['optional_details'][key]))
            trial['optional_counts'][key]=dict(available=counts[key],selected=selected,
                omitted={kind:n-selected.get(kind,0) for kind,n in counts[key].items() if n-selected.get(kind,0)})
            if fits(trial):view=trial
            else:rejected['capacity']+=1
    value=dict(version=VERSION,rule=RULE,view=view,view_identity=identity(view),binding=binding,
        input_identity=identity(dict(prepared_sha256=plan['prepared_sha256'],components=plan['components'],
                                    audit=identity(audit),graph=prepared['snapshot']['input']['weighted_graph'])),
        fitting=dict(evidence_tokens=len(vocab.encode(render(view))),evidence_bytes=len(render(view).encode()),
                     optional_rejected=dict(rejected),selection_uses_outcomes=False))
    value['identity']=identity(value);return value


def verify(plan):
    value=plan['capability_evidence'];require(value['version']==VERSION and value['rule']==RULE,'V2_PRESENTATION_VERSION')
    require(value['identity']==identity({k:v for k,v in value.items() if k!='identity'}),'V2_EVIDENCE_BINDING')
    require(value['view_identity']==identity(value['view']),'V2_RENDERED_EVIDENCE_IDENTITY')
    require([r['key'] for r in value['view']['component_registry_and_operation_coverage']]==list(plan['components']),'V2_COVERAGE_UNIVERSE')
    for row in value['view']['component_registry_and_operation_coverage']:
        c=plan['components'][row['key']]
        require(row['entities']==c['entity_ids'] and row['component_id']==c['component_id'] and row['entity_mass']==len(c['entity_ids']),'V2_IDENTITY_MASS')
        require(sum(len(o['all_direct_methods']) for o in row['owners'])==value['binding']['coverage'][row['key']]['direct_methods'],'V2_METHOD_COVERAGE')
    return value
