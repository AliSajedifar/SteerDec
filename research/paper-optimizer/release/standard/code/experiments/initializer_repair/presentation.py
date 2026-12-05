"""One outcome-blind lossless wire view shared by A and all B policies.

Only repeated identities, default metadata, and repeated exact source strings
are factored. Selection, text, order, bounds, schemas and v1 task templates stay
unchanged. This is an explicitly versioned representation, not sampling parity.
"""
from collections import Counter
from copy import deepcopy
import random
import re

from experiments.count_first import contract as base
from experiments.count_first import presentation as prior

VERSION = 'selected-facts-lossless-registry-reference-v1'
_original_trusted = base.trusted
_original_compact = prior.compact
_original_verify = prior.verify
KINDS = {'d':'declaration', 'm':'method', 'c':'constructor', 'a':'annotation',
         'p':'persistence_clue', 's':'selector_clue', 'f':'field',
         'n':'nested_type', 'i':'initializer_block'}
CODES = {v:k for k,v in KINDS.items()}

def coded(value):
    return {CODES.get(k,k):v for k,v in value.items()}

def uncoded(value):
    return {KINDS.get(k,k):v for k,v in value.items()}

def registry(plan):
    identities = [s for c in plan['components'].values() for s in [c['component_id'], *c['entity_ids']]]
    prefixes = sorted({s.rpartition('.')[0]+'.' for s in identities if '.' in s})
    def pack(s):
        prefix, dot, suffix = s.rpartition('.')
        return [prefixes.index(prefix+'.'),suffix] if dot else s
    rows = []
    for key,c in plan['components'].items():
        cid=pack(c['component_id'])
        if isinstance(cid,list) and '__' in key and key.split('__',1)[1]==cid[1]:cid=cid[:1]
        row = [key,cid]
        if c['entity_ids'] != [c['component_id']]:
            row.append([pack(e) for e in c['entity_ids']])
        rows.append(row)
    return prefixes,rows

def trusted(plan):
    value = _original_trusted(plan)
    prefixes,rows = registry(plan)
    value['identity_registry'] = rows
    value['identity_prefixes'] = prefixes
    value['identity_registry_columns'] = ['key','component_id','entity_ids_if_not_singleton_component']
    value['identity_encoding'] = ('An ID [prefix_index,suffix] is identity_prefixes[prefix_index]+suffix; a string is literal. '
        'A component ID [prefix_index] uses the literal suffix after the first __ in its component key. '
        'An omitted entity_ids field means [component_id]. Entity mass is exactly the entity-list length. '
        'Registry positions are zero-based. Every component key is literal and unchanged. Observation lists follow each component entity-list order.')
    value['presentation_version'] = VERSION
    return value

def restore_trusted(view):
    value = deepcopy(view)
    prefixes = value.pop('identity_prefixes')
    value.pop('identity_registry_columns'); value.pop('identity_encoding'); value.pop('presentation_version')
    def unpack(s,key=None):
        return prefixes[s[0]]+(s[1] if len(s)>1 else key.split('__',1)[1]) if isinstance(s,list) else s
    rows = []
    for row in value['identity_registry']:
        key,cid = row[:2]; cid = unpack(cid,key)
        entities = [unpack(e) for e in row[2]] if len(row)>2 else [cid]
        rows.append(dict(key=key,component_id=cid,entities=entities,entity_mass=len(entities)))
    value['identity_registry'] = rows
    return value

def compact(plan,permuted=False):
    # Repeated whole strings only. No substring editing of selected source text.
    texts = []
    for row in plan['dossier'].values():
        for o in row['observations']:
            for line in o['lines']:
                kind = next(k for k in line if k not in ('line','through','implicit_public'))
                texts.append(line[kind])
    counts = Counter(texts)
    repeated = list(dict.fromkeys(s for s in texts if counts[s]>1 and len(s)>=4))
    text_index = {s:i for i,s in enumerate(repeated)}
    keys = list(plan['components']); key_index = {k:i for i,k in enumerate(keys)}
    rows = [];metadata=[];metadata_index={};missing_patterns=[];missing_index={}
    for key,row in plan['dossier'].items():
        observations = []
        for o in row['observations']:
            lines = []
            for line in o['lines']:
                kind = next(k for k in line if k not in ('line','through','implicit_public'))
                text = line[kind]
                packed = [CODES.get(kind,kind),line['line'],text_index[text] if text in text_index else text]
                if 'through' in line or 'implicit_public' in line:
                    packed.append(line.get('through'))
                if 'implicit_public' in line:
                    packed.append(line['implicit_public'])
                lines.append(packed)
            missing=[CODES.get(k,k) for k in o['no_lexical_match']]
            missing_key=base.raw(missing)
            if missing_key not in missing_index:missing_index[missing_key]=len(missing_patterns);missing_patterns.append(missing)
            item=[coded(o['member_counts']) if o['member_counts'] is not None else None,missing_index[missing_key]]
            if o['omitted'] or o['oversize_omissions'] or o['typed_status']!='PARSED':item.append(coded(o['omitted']))
            if o['oversize_omissions'] or o['typed_status']!='PARSED':item.append(coded(o['oversize_omissions']))
            if o['typed_status']!='PARSED':item.append(o['typed_status'])
            encoded=base.raw(item)
            if encoded not in metadata_index:
                metadata_index[encoded]=len(metadata);metadata.append(item)
            observations.append([metadata_index[encoded],lines])
        item = [key_index[key],observations,[[key_index[k],sites,structural] for k,sites,structural in row['observed_undirected_relations']]]
        if row['omitted_relations']:item.append(row['omitted_relations'])
        rows.append(item)
    line_counts=Counter(base.raw(line) for row in rows for observation in row[1] for line in observation[1])
    repeated_lines=[];line_index={}
    for row in rows:
        for observation in row[1]:
            encoded_lines=[]
            for line in observation[1]:
                encoded=base.raw(line)
                if line_counts[encoded]>1:
                    if encoded not in line_index:line_index[encoded]=len(repeated_lines);repeated_lines.append(line)
                    encoded_lines.append(line_index[encoded])
                else:encoded_lines.append(line)
            observation[1]=encoded_lines
    relation_counts=Counter(base.raw(r) for row in rows for r in row[2]);repeated_relations=[];relation_index={}
    for row in rows:
        encoded_relations=[]
        for relation in row[2]:
            encoded=base.raw(relation)
            if relation_counts[encoded]>1:
                if encoded not in relation_index:relation_index[encoded]=len(repeated_relations);repeated_relations.append(relation)
                encoded_relations.append(relation_index[encoded])
            else:encoded_relations.append(relation)
        row[2]=encoded_relations
    def line_pair(packed):
        kind,line,text=packed[:3]
        base.require(kind in KINDS,'WIRE_SUPPORTED_SELECTED_LINE_KIND')
        tag=kind+str(line)
        if len(packed)>3 and packed[3] is not None:tag+=':'+str(packed[3])
        if len(packed)>4:tag+='+' if packed[4] else '-'
        return [tag,text]
    for row in rows:
        for observation in row[1]:
            flat=[]
            for line in observation[1]:
                if type(line) is int:flat.append(line)
                else:flat.extend(line_pair(line))
            observation[1]=flat
    repeated_lines=[line_pair(line) for line in repeated_lines]
    if permuted:random.Random(314159).shuffle(rows)
    return dict(presentation_version=VERSION,kind_codes=KINDS,repeated_exact_text=repeated,repeated_lines=repeated_lines,
        observation_metadata=metadata,no_lexical_match_patterns=missing_patterns,repeated_relations=repeated_relations,
        columns=['zero_based_identity_registry_position','observations_in_registry_entity_order','relations','omitted_relations_default_0'],
        observation_columns=['observation_metadata_index','selected_lines'],
        metadata_columns=['member_counts_null_if_unavailable','no_lexical_match_patterns_index','omitted_default_empty_object','oversize_default_empty_object','typed_status_default_PARSED'],
        selected_line_encoding='Flat sequence: tag,text pairs; an integer at record start means repeated_lines[index]. Tag is kind code plus start line, optional :through line, optional + (implicit_public true) or - (explicit false). Text is exact string or repeated_exact_text index. Example m152:153+ is a method at lines152..153 with implicit_public=true.',
        relation_columns=['zero_based_identity_registry_position','static_sites','structural'],
        encoding_notice='All indexes are zero-based. An integer relation record means repeated_relations[index]. Kind codes also apply to counts/lexical categories. No source text, observation, relation, order or omission was dropped.',
        components=rows)

def reconstruct(view,trusted_view,provenance):
    full_registry = restore_trusted(trusted_view)['identity_registry']
    by_key = {r['key']:r for r in full_registry}; keys = [r['key'] for r in full_registry]
    result = {}
    for row in view['components']:
        registry_index,observations,relations = row[:3];key=keys[registry_index]; r = by_key[key]; restored = []
        base.require(len(observations)==len(r['entities']),'LOSSLESS_ENTITY_OBSERVATION_ALIGNMENT')
        for entity,observation in zip(r['entities'],observations):
            metadata_index,selected_lines=observation;o=view['observation_metadata'][metadata_index]
            lines = []
            position=0
            while position<len(selected_lines):
                if type(selected_lines[position]) is int:
                    tag,text=view['repeated_lines'][selected_lines[position]];position+=1
                else:
                    tag,text=selected_lines[position:position+2];position+=2
                match=re.fullmatch(r'([a-z])([0-9]+)(?::([0-9]+))?([+-])?',tag)
                base.require(match is not None,'WIRE_SELECTED_LINE_TAG')
                kind,line,through,implicit=match.groups();line=int(line)
                text = view['repeated_exact_text'][text] if type(text) is int else text
                item = {KINDS.get(kind,kind):text,'line':line}
                if through is not None:item['through']=int(through)
                if implicit is not None:item['implicit_public']=implicit=='+'
                lines.append(item)
            restored.append(dict(evidence_id=provenance[key][entity],entity=entity,typed_status=o[4] if len(o)>4 else 'PARSED',
                member_counts=uncoded(o[0]) if o[0] is not None else None,lines=lines,
                no_lexical_match=[KINDS.get(k,k) for k in view['no_lexical_match_patterns'][o[1]]],
                omitted=uncoded(o[2]) if len(o)>2 else {},oversize_omissions=uncoded(o[3]) if len(o)>3 else {}))
        base.require(key not in result,'LOSSLESS_DUPLICATE_COMPONENT')
        relations=[view['repeated_relations'][r] if type(r) is int else r for r in relations]
        result[key]=dict(key=key,component_id=r['component_id'],entities=r['entities'],observations=restored,
            observed_undirected_relations=[[keys[k],sites,structural] for k,sites,structural in relations],
            omitted_relations=row[3] if len(row)>3 else 0)
    return result

def verify(plan):
    tv=trusted(plan)
    base.require(restore_trusted(tv)==_original_trusted(plan),'LOSSLESS_TRUSTED_REGISTRY')
    provenance=prior.sidecar(plan)
    for permuted in (False,True):
        base.require(reconstruct(compact(plan,permuted),tv,provenance)==plan['dossier'],'LOSSLESS_SELECTED_FACTS')
    return dict(status='PASS',presentation_version=VERSION,components=len(plan['components']),
        selected_dossier_identity=base.identity(plan['dossier']),sidecar=provenance,
        scope='Exact selected facts/registry/omissions, changed common wire encoding; no selection or source edits')

def activate():
    """Activate only in the new study process; inherited files stay untouched."""
    base.trusted=trusted
    prior.compact=compact
    prior.verify=verify
    base.allocation_pattern=allocation_pattern
    return VERSION

def allocation_pattern(plan,mapping,permuted=False):
    """Preserve v1's display-only pattern projection despite wire index rows.

    This uses the original key order, not the encoded integer row identifiers;
    it has the same outputs and no acceptance or ownership effect.
    """
    order=[r[0] for r in _original_compact(plan,permuted)['components']]
    values=[mapping[k] for k in order]
    periods=[p for p in range(2,min(10,len(values)//2+1)) if all(values[i]==values[i%p] for i in range(len(values)))]
    return dict(cyclic=bool(periods),smallest_period=min(periods) if periods else None,component_counts=dict(Counter(values)),hard_gate=False)
