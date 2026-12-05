"""Authenticated full-B input, unchanged validators/consumer, protected CPU witnesses."""
import copy
import os
import random
from collections import Counter
from pathlib import Path
from va.common import read, raw, sha, require
from va.full_evidence import EvidenceStore
from va.evidence import constraints
from va_k12.profile import effective
from . import CONDITION
from .core import PRIORITY


def publish(path, value, *, before_commit=None):
    """Create-once commit; an incomplete .part is never an accepted witness.

    Hard-link publication is atomic and cannot replace an existing name. Hash
    validation on every read also detects later corruption; retention is no bypass.
    """
    path=Path(path); path.parent.mkdir(parents=True, exist_ok=True); body=raw(value)
    if path.exists():
        require(path.read_bytes()==body, 'PROTECTED_OUTPUT_CHANGED:'+str(path)); return sha(body)
    part=path.with_name(path.name+'.part')
    with part.open('wb') as f: f.write(body); f.flush(); os.fsync(f.fileno())
    require(part.read_bytes()==body, 'PUBLISH_READBACK')
    if before_commit: before_commit()
    try: os.link(part, path)
    except FileExistsError: require(path.read_bytes()==body, 'PROTECTED_OUTPUT_RACE')
    part.unlink()
    require(path.read_bytes()==body, 'PUBLISH_FINAL_READBACK')
    return sha(body)


def load(descriptor, *, shuffled=False):
    """No owner/reference input. Consume full facts; bounded model cards are unused."""
    from va.external_eval import evidence
    descriptor=Path(descriptor); d=read(descriptor); store=EvidenceStore(descriptor.parent)
    try:
        for member in sorted(store.manifest): store.bound_bytes(member)
        config=read(descriptor.parent/d['roles']['context'])['configuration']
        atoms=read(descriptor.parent/d['roles']['components']); axis=sorted(config['entity_ids'])
        base=constraints(config, atoms, d['future_profile'])
        require(len(axis)==len(set(axis)) and len(atoms)==len(axis), 'UNSUPPORTED_NON_ATOMIC_PROFILE')
        require(all(a['entity_mass']==1 and len(a['entity_ids'])==1 for a in atoms), 'UNSUPPORTED_NON_UNIT_PROFILE')
        require(base['additional']==[] and base['min_mass']==1 and base['max_mass']==len(axis)//2
                and base['maximum_mass_denominator']==2, 'UNSUPPORTED_PROFILE')
        e=dict(input_id=d['preparation_id'], constraints=base,
               components={a['component_id']:a['component_id'] for a in atoms},
               component_entities={a['component_id']:a['entity_ids'] for a in atoms},
               masses={a['component_id']:a['entity_mass'] for a in atoms})
        e=effective(e, descriptor)
        require(set(x for es in e['component_entities'].values() for x in es)==set(axis), 'COMPONENT_AXIS')
        entities={}; declarations={}; typed=[]; order=list(range(len(store.index['records'])))
        if shuffled: random.Random(1730).shuffle(order)
        for i in order:
            family=store.index['records'][i]['family']
            if family not in ('entities','java.declarations','java.structural_relations'): continue
            r=store.record(i)['record']
            if family=='entities':
                require(r['id'] not in entities, 'DUPLICATE_ENTITY'); entities[r['id']]=r
            elif family=='java.declarations':
                require(r['id'] not in declarations, 'DUPLICATE_DECLARATION'); declarations[r['id']]=r
            else: typed.append((r,i))
        def owner(identity):
            seen=set()
            while identity and identity not in seen:
                if identity in axis: return identity
                seen.add(identity); r=entities.get(identity) or declarations.get(identity) or {}
                identity=r.get('owner_id') or r.get('owner_type_id') or r.get('declaring_type_id') or r.get('parent_id')
            return None
        links=[]; dispositions=Counter(); kinds=Counter()
        for r,i in typed:
            kinds[r['kind']]+=1
            if r['kind'] not in PRIORITY: dispositions['OUTSIDE_DECLARED_PLACEMENT_KINDS']+=1; continue
            if r.get('resolution_status')!='RESOLVED_LOCAL': dispositions['NOT_RESOLVED_LOCAL']+=1; continue
            a=owner(r.get('source_declaration_id')); b=owner(r.get('resolved_target'))
            if not a or not b: dispositions['OUTSIDE_TYPE_AXIS_OR_UNBOUND_OWNER']+=1; continue
            if a==b: dispositions['SAME_TYPE']+=1; continue
            ref=r.get('exact_source_slice_reference'); span=r.get('span')
            require(ref and span and ref['span']==span, 'TYPED_SOURCE_SPAN')
            bound=store.span(span); require(ref['sha256']==bound['sha256'], 'TYPED_SOURCE_SLICE')
            links.append(dict(id=r['id'],kind=r['kind'],source=a,target=b,
                              source_declaration_id=r['source_declaration_id'],resolved_target=r['resolved_target'],
                              span=span,source_path=bound['source_path'],source_sha256=bound['source_sha256'],
                              slice_sha256=bound['sha256'],record_index=i))
        links.sort(key=lambda r:r['id']); require(len(links)==len({r['id'] for r in links}), 'DUPLICATE_TYPED_ID')
        ev=evidence(descriptor); require(ev['graph']['available'] and ev['graph']['complete'] and ev['graph']['valid'], 'CALL_GRAPH_NOT_BOUND')
        pairs=[list(p) for p in ev['graph']['positive_pairs'] if p[0]!=p[1]]
        witnesses={u:dict(label=entities[u].get('qualified_name') or entities[u].get('name'),
                          **{k:v for k,v in store.span(store.types[u]['span']).items() if k!='text'}) for u in axis}
        if shuffled:
            random.Random(1730).shuffle(pairs); random.Random(1731).shuffle(links); axis.reverse()
            e['components']={f'DISPLAY_RENAMED_{i}':v for i,v in enumerate(reversed(list(e['components'].values())))}
            old={es[0]:k for k,es in e['component_entities'].items()}
            atoms_by_id={a['component_id']:a for a in atoms}
            e['component_entities']={h:atoms_by_id[c]['entity_ids'] for h,c in e['components'].items()}
            e['masses']={h:1 for h in e['components']}
            witnesses={u:dict(w,display_handle=f'DISPLAY_RENAMED_{i}') for i,(u,w) in enumerate(witnesses.items())}
        return dict(descriptor=str(descriptor.resolve()),descriptor_record=d,configuration=config,e=e,
                    nodes=axis,pairs=pairs,typed=links,ev=ev,witnesses=witnesses,
                    typed_audit=dict(family='java.structural_relations',complete_records=len(typed),kinds=dict(sorted(kinds.items())),
                                     dispositions=dict(sorted(dispositions.items())),admitted=len(links),direction='BOTH_INCIDENT_DIRECTIONS_RECORDED',
                                     facts_sha256=store.index['facts_identity']['sha256']),
                    manifest=store.manifest,manifest_sha256=sha((descriptor.parent/'manifest.json').read_bytes()))
    finally: store.close()


def host_validate(data, cut):
    from va.initializer import validate_map
    from va.external_eval import membership
    from va_k12.profile import check
    e=data['e']; check(e,cut['K']); m=membership(cut['assignments'],data['nodes'])
    services=[dict(id=f'S{i:02d}') for i in range(1,cut['K']+1)]
    owners={h:m[es[0]] for h,es in e['component_entities'].items()}
    errors=validate_map(dict(owners=owners),e,dict(k=cut['K'],catalog=services))
    require(not errors, 'ORIGINAL_HOST_INVALID:'+str(errors))
    require(set(m.values())=={s['id'] for s in services}, 'EXACT_K_NONEMPTY')
    return services


def seal(data, cut, folder, method_sha256, *, condition=CONDITION):
    from va.receiver import invoke
    folder=Path(folder); services=host_validate(data,cut)
    cfg=copy.deepcopy(data['configuration']); cfg.update(num_services=cut['K'],service_ids=[s['id'] for s in services])
    bound,receipt=invoke(data['descriptor'],folder/'consumer','bind',configuration=cfg,assignment=cut['assignments'])
    state=bound['snapshot']['input']['original']['parent']
    require({r['entity_id']:r['service_id'] for r in state['assignments']}=={r['entity_id']:r['service_id'] for r in cut['assignments']}, 'CONSUMER_CHANGED_OWNERS')
    p0=dict(project=data['descriptor_record']['subject_id'],arm='CPU_STRUCTURAL',k=cut['K'],
            validated_state=state,validated_configuration=cfg,catalog=services,origin='CPU_STRUCTURAL',
            lineage=dict(condition=condition,method_sha256=method_sha256,
                         descriptor_sha256=sha(Path(data['descriptor']).read_bytes()),
                         consumption_profile=data['e']['consumption_profile'],
                         assignment_sha256=sha(raw(cut['assignments'])),model_starts=0,R2_starts=0))
    p0['record_hash']=sha(raw(p0))
    digest=publish(folder/'P0.jsonl',p0)
    binding=dict(P0_sha256=digest,record_hash=p0['record_hash'],state_id=state['state_id'],
                 assignment_sha256=sha(raw(cut['assignments'])),consumer_receipt=receipt,
                 origin='CPU_STRUCTURAL',downstream_R2_qualified=False)
    publish(folder/'SEAL.json',binding)
    return p0,binding


def retained(folder, *, advice=None):
    """Disabled extension boundary: ignore no advice by silently modifying a map.

    Malformed/unavailable advice is explicitly NOT_USED. No provider exists here.
    """
    folder=Path(folder); binding=read(folder/'SEAL.json'); data=(folder/'P0.jsonl').read_bytes()
    require(sha(data)==binding['P0_sha256'], 'CORRUPT_RETAINED_P0')
    p0=read(folder/'P0.jsonl')
    require(p0['record_hash']==sha(raw({k:v for k,v in p0.items() if k!='record_hash'})), 'CORRUPT_RECORD_HASH')
    require(p0['record_hash']==binding['record_hash'] and p0['validated_state']['state_id']==binding['state_id'], 'RETAINED_IDENTITY')
    return p0,dict(advice='NOT_IMPLEMENTED_NOT_USED',received=advice is not None,provider_calls=0)
