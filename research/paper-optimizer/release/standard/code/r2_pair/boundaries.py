"""Detached comparisons of authenticated assignments; annotations are optional."""
def compare(annotations,components,start,end,commits):
    def owners(state):
        e={a['entity_id']:a['service_id'] for a in state['assignments']};result={}
        if not components:raise ValueError('Component membership unavailable')
        for key,c in components.items():
            s={e[i] for i in c['entity_ids']}
            if len(s)!=1:raise ValueError('Missing or split whole component '+key)
            result[key]=next(iter(s))
        return result
    try:
        a,b=owners(start),owners(end);events=[];distinct=set();occurrences=0
        for commit in commits:
            before,after=owners(commit['parent']),owners(commit['child']);moved=[]
            for key in sorted(before):
                if before[key]==after[key]:continue
                moved.append(dict(component_key=key,component_id=components[key].get('component_id',key),
                    entity_mass=len(components[key]['entity_ids']),previous_owner=before[key],new_owner=after[key],
                    documented_convention=None,initial_parent_relation_endpoint=None))
            distinct.update(x['component_key'] for x in moved);occurrences+=len(moved)
            events.append(dict(commit_id=commit['commit_id'],parent_state_id=commit['parent']['state_id'],
                child_state_id=commit['child']['state_id'],moved=moved,relations=None,
                cumulative_movement_occurrences=occurrences,cumulative_distinct_moved_components=len(distinct)))
        summary=dict(status='UNAVAILABLE',movement_status='AVAILABLE',annotation_status='UNAVAILABLE',
            movement_occurrences=occurrences,distinct_moved_components=len(distinct),relation_counts=None,
            movement_occurrence_flags=None,distinct_moved_flags=None,annotation_population=None)
    except (KeyError,TypeError,ValueError) as exc:
        return dict(summary=dict(status='UNAVAILABLE',movement_status='UNAVAILABLE',
            annotation_status='UNAVAILABLE',reason=type(exc).__name__+': '+str(exc),
            movement_occurrences=None,relation_counts=None),events=None)
    if isinstance(annotations,dict) and annotations.get('status')=='NOT_APPLICABLE':
        summary.update(status='AVAILABLE',annotation_status='NOT_APPLICABLE',reason=annotations.get('reason'))
        return dict(summary=summary,events=events)
    try:
        conventions=set(annotations['convention_components'])
        classes={k:annotations[k] for k in ('initially_colocated_parent_relations','initially_crossing_parent_relations')}
        if set(annotations['component_keys'])!=set(components):raise ValueError('Annotation component coverage')
        endpoints={r[x] for r in classes['initially_colocated_parent_relations'] for x in ('child','parent')}
        if not (conventions|endpoints)<=set(components):raise ValueError('Annotation component identity')
        def split(m,rel):return m[rel['child']]!=m[rel['parent']]
        counts={'convention':0,'parent_endpoint':0,'overlap':0,'either':0}
        import copy
        annotated=copy.deepcopy(events)
        for commit,event in zip(commits,annotated):
            before,after=owners(commit['parent']),owners(commit['child'])
            for moved in event['moved']:
                key=moved['component_key']
                moved.update(documented_convention=key in conventions,initial_parent_relation_endpoint=key in endpoints)
                counts['convention']+=key in conventions;counts['parent_endpoint']+=key in endpoints
                counts['overlap']+=key in conventions & endpoints;counts['either']+=key in conventions | endpoints
            event['relations']={k:dict(newly_split=[r['relation_id'] for r in rels if not split(before,r) and split(after,r)],
                rejoined=[r['relation_id'] for r in rels if split(before,r) and not split(after,r)]) for k,rels in classes.items()}
        relations={k:dict(denominator=len(rels),initial_split=sum(split(a,r) for r in rels),
            endpoint_split=sum(split(b,r) for r in rels),endpoint_minus_initial=sum(split(b,r)-split(a,r) for r in rels)) for k,rels in classes.items()}
        summary.update(relations)
        summary.update(status='AVAILABLE',annotation_status='AVAILABLE',movement_occurrence_flags=counts,
            distinct_moved_flags=dict(convention=len(distinct & conventions),parent_endpoint=len(distinct & endpoints),
                overlap=len(distinct & conventions & endpoints),either=len(distinct & (conventions|endpoints))),
            annotation_population=dict(convention=len(conventions),parent_endpoint=len(endpoints),overlap=len(conventions & endpoints)),
            annotation_dependence='Colocated relation subset selected in ASSISTED P0; unblinded, descriptive, not gold.')
        events=annotated
    except (KeyError,TypeError,ValueError) as exc:
        summary['reason']=type(exc).__name__+': '+str(exc)
    return dict(summary=summary,events=events)
