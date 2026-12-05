"""Concern identities, explicit coverage adapter and mechanical preference derivation."""
from copy import deepcopy
from experiments.semantic_feasible_hybrid import contract as c
from experiments.semantic_feasible_hybrid.solver import immutable
from .requests import coverage

def augment(project,inventory,tags,source):
    registry=[dict(**deepcopy(x),status='DECLARED',namespace='MODEL_INVENTORY',origin='A') for x in inventory]
    canonical={};identities=[]
    # Ledger serialization sorts JSON keys. Traverse frozen source order so a
    # resume cannot change augmented registry order or derived service IDs.
    for alias in source['alias_map']:
        raw_tag=tags[alias]
        tag=deepcopy(raw_tag);new=tag.pop('new_concern',{});newid=project+'/new/'+alias
        if 'NEW' in [tag['primary']]+tag['used']+[x['concern'] for x in tag['alternatives']]:
            registry.append(dict(id=newid,status='DECLARED',namespace='MODEL_LOCAL_NEW',origin='B',atom=alias,
                role=tag['role'],**new))
            identities.append(dict(atom=alias,raw='NEW',canonical=newid,rule='project + /new/ + exact alias; no semantic merge'))
            if tag['primary']=='NEW':tag['primary']=newid
            tag['used']=[newid if x=='NEW' else x for x in tag['used']]
            for x in tag['alternatives']:
                if x['concern']=='NEW':x['concern']=newid
        if tag['primary']=='UNRESOLVED':
            uid=project+'/unknown/'+alias
            registry.append(dict(id=uid,label='Unresolved home of '+alias,responsibility=tag['rationale'],role=tag['role'],
                refs=tag['refs'],uncertainty=tag['source_uncertainty']+' '+tag['policy_uncertainty'],status='UNRESOLVED',
                namespace='MODEL_UNKNOWN_OBLIGATION',origin='B',atom=alias))
            identities.append(dict(atom=alias,raw='UNRESOLVED',canonical=uid,rule='unique obligation per atom'))
            tag['primary']=uid
        tag['primary_claim_status']='UNRESOLVED' if raw_tag['primary']=='UNRESOLVED' else 'MODEL_INTERPRETATION'
        canonical[alias]=tag
    for q in registry:
        q['support']={kind:[] for kind in ('primary','alternative','used')}
        for a,t in canonical.items():
            row=[a,source['cards'][a]['mass'],t['role']]
            if t['primary']==q['id']:q['support']['primary'].append(row)
            if q['id'] in [x['concern'] for x in t['alternatives']]:q['support']['alternative'].append(row)
            if q['id'] in t['used']:q['support']['used'].append(row)
        q['primary_atom_mass']=sum(x[1] for x in q['support']['primary'])
    classes={qid:[a for a,t in canonical.items() if t['primary']==qid] for qid in dict.fromkeys(t['primary'] for t in canonical.values())}
    return dict(registry=registry,tags=canonical,identity_mappings=identities,primary_equivalence_classes=classes,
        unused_concerns=[q['id'] for q in registry if not any(q['support'].values())],
        identity=c.identity(dict(registry=registry,tags=canonical)))

def catalog_adapter(plan,composition,registry,ordinal,author):
    """Only IDs, memberships and recorded claims are derived; no semantic summary."""
    checked=coverage(registry,composition);labels=checked['active'];services=[]
    for label in labels:
        rows=[q for q in registry if composition['concern_homes'][q['id']]==label]
        claims=[dict(concern_id=q['id'],label=q['label'],responsibility=q['responsibility'],claim_status=q['status']) for q in rows]
        # Always use a pointer: scalar size cannot reject/truncate primary decisions.
        services.append(dict(name=label,responsibility='DERIVED METADATA: see this service responsibility_claims list; no host semantic summary.',
            boundary_rationale='Derived membership in the authoritative concern_homes map.',
            concern_ids=[q['id'] for q in rows],responsibility_claims=claims,
            responsibility_authority='ORDERED_RECORDED_CLAIMS_NOT_PROOF'))
    authored=dict(services=services,count_rationale=composition.get('boundary_rationale','') or 'Derived distinct-label count; no model rationale supplied.',
        limitations='Concern-first model hypothesis; no independent assessment.')
    cat=c.bind_catalog(authored,plan,ordinal,author)
    labels_to_ids={label:s['service_id'] for label,s in zip(labels,cat['response']['services'])}
    ghosts=[label for label in labels if not any(any(q.get('support',{}).values()) for q in registry if composition['concern_homes'][q['id']]==label)]
    adapter=dict(label_to_constructor=labels_to_ids,constructor_to_label={v:k for k,v in labels_to_ids.items()},coverage=checked,
        ghost_service_labels=ghosts,services=cat['response']['services'],policy_reasons=composition.get('policy_reasons',{}))
    adapter['identity']=c.identity(adapter)
    return cat,adapter

def preferences(source,registry,tags,composition,adapter):
    statuses={x['id']:x['status'] for x in registry};out={};origins={};policies=composition.get('policy_reasons',{})
    for a,tag in tags.items():
        key=source['alias_map'][a];choices=[];trace=[]
        ordered=[tag['primary']]+[x['concern'] for x in tag['alternatives']]
        undefined=statuses[tag['primary']]=='UNRESOLVED' and tag['primary'] not in policies
        for rank,qid in enumerate(ordered):
            label=composition['concern_homes'][qid];policy=statuses[qid]=='UNRESOLVED'
            defined=not policy or qid in policies;sid=adapter['label_to_constructor'][label]
            included=defined and not undefined
            trace.append(dict(concern=qid,concern_rank=rank,group=label,owner=sid,
                origin='POLICY_DERIVED' if policy and defined else 'MODEL_INTERPRETATION' if defined else 'POLICY_HOME_UNDEFINED',
                included=included,collapsed=included and sid in choices,policy_reason=policies.get(qid)))
            if included and sid not in choices:choices.append(sid)
        out[key]=choices;origins[key]=dict(alias=a,principal=tag['primary'],used=tag['used'],ordered_home_trace=trace,
            source_uncertainty=tag['source_uncertainty'],policy_uncertainty=tag['policy_uncertainty'],
            unresolved_principal=statuses[tag['primary']]=='UNRESOLVED',policy_home_undefined=undefined,source_fact_refs=tag['refs'])
    c.require(set(out)==set(source['alias_map'].values()),'DERIVED_LIST_COVERAGE')
    return dict(preferences=out,origins=origins,identity=c.identity(dict(preferences=out,origins=origins)))

def grouping_identity(composition):
    # Same partition and policy adoption aliases after pure service-label changes.
    # Reasons are retained in both attempts; labels are never fuzzy-merged.
    groups={};policies=composition.get('policy_reasons',{})
    for q,label in composition['concern_homes'].items():groups.setdefault(label,[]).append([q,q in policies])
    return c.identity(sorted(sorted(rows) for rows in groups.values()))

def selector_view(candidate,composition,derivation,report,adapter):
    immutable(candidate)
    inv=adapter['constructor_to_label'];aliases={r['component']:r['alias'] for r in report['atoms']}
    return dict(candidate_id=candidate['candidate_id'],immutable_identity=candidate['immutable_identity'],S=candidate['catalog']['service_count'],
        concern_homes=composition['concern_homes'],policy_reasons=composition.get('policy_reasons',{}),
        boundary_rationale=composition.get('boundary_rationale'),services=candidate['catalog']['response']['services'],
        ghost_service_labels=adapter['ghost_service_labels'],
        memberships_columns=['alias','mass','service_label','origin','unresolved_principal','undefined_policy_home','source_uncertainty_raw','policy_uncertainty_raw'],
        memberships=[[r['alias'],r['entity_mass'],inv[r['destination']],r['origin'],r['unresolved_principal'],r['undefined_policy_home'],
                      r['source_uncertainty_raw'],r['policy_uncertainty_raw']] for r in report['atoms']],
        service_loads=report['services'],U=report['U'],U_E=report['U_E'],R=report['R'],
        source_uncertainty_measurement=report['source_uncertainty_measurement'],policy_uncertainty_measurement=report['policy_uncertainty_measurement'],
        hard_valid=candidate['hard_valid'],source_supported='NOT_ESTABLISHED',
        unknown_policy_atoms=[aliases[k] for k,v in derivation['origins'].items() if v['policy_home_undefined']])

def select_fixed(candidates,validation=None,failure=None):
    legal=[x for x in candidates if x['hard_valid']]
    for x in candidates:immutable(x)
    ids=[x['candidate_id'] for x in legal]
    result=dict(retained_candidate_ids=ids,candidate_id=None,selected_by_model=False,
                selection_status='NO_FEASIBLE_CANDIDATE',count_status='COUNT_NOT_COMPARED',failure=failure)
    if len(ids)==1:result.update(candidate_id=ids[0],selection_status='SOLE_FEASIBLE_RETAINED')
    elif len(ids)>1:
        result.update(selection_status='SELECTION_UNRESOLVED',count_status='COUNT_UNRESOLVED')
        if validation and validation['status']=='VALID':
            answer=validation['response'];result['model_response']=answer
            if answer['candidate_id'] in ids:
                result.update(candidate_id=answer['candidate_id'],selected_by_model=True,selection_status='SELECTED_FIXED',count_status='CONDITIONAL_ON_EXPLORED_SET')
    return result
