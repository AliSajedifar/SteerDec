"""Generic arithmetic; no historical U, singleton, blank-list or destination assertions."""
from collections import Counter
from experiments.semantic_feasible_hybrid.contract import identity,require,index
from experiments.semantic_feasible_hybrid.solver import immutable

def report_witness(plan,candidate,derivation):
    immutable(candidate);mapping=candidate['mapping']
    if mapping is None:return dict(status='NO_WITNESS',atoms=[],services=[])
    before=identity(mapping);aliases={k:a for a,k in index(plan)['aliases'].items()};atoms=[]
    ids=[s['service_id'] for s in candidate['catalog']['response']['services']]
    for key,dest in mapping.items():
        choices=candidate['preferences'][key];rank=choices.index(dest) if dest in choices else None
        o=derivation['origins'][key];trace=[x for x in o['ordered_home_trace'] if x['included'] and x['owner']==dest]
        policy=bool(rank is not None and trace and trace[0]['origin']=='POLICY_DERIVED')
        origin='UNSUPPORTED_FEASIBILITY_CHOICE' if rank is None else 'POLICY_DERIVED' if policy else 'PRIMARY_PREFERENCE' if rank==0 else 'ALTERNATIVE_PREFERENCE'
        atoms.append(dict(component=key,alias=aliases[key],entity_mass=len(plan['components'][key]['entity_ids']),
            destination=dest,listed_owners=choices,chosen_rank=rank,origin=origin,listed_by_model_composition=rank is not None,
            source_supported=None,source_support_status='NOT_ESTABLISHED',principal=o['principal'],used=o['used'],
            source_uncertainty_raw=o['source_uncertainty'],policy_uncertainty_raw=o['policy_uncertainty'],
            source_commentary_present=bool(o['source_uncertainty']),policy_commentary_present=bool(o['policy_uncertainty']),
            unresolved_principal=o['unresolved_principal'],undefined_policy_home=o['policy_home_undefined'],
            uncertainty_measurement_status='UNAVAILABLE_NO_TYPED_FIELD',all_service_list=set(choices)==set(ids),
            ordered_home_trace=o['ordered_home_trace']))
    services=[]
    predicates=dict(primary=lambda a:a['origin']=='PRIMARY_PREFERENCE',alternative=lambda a:a['origin']=='ALTERNATIVE_PREFERENCE',
        policy=lambda a:a['origin']=='POLICY_DERIVED',unlisted=lambda a:a['chosen_rank'] is None,
        unresolved_principal=lambda a:a['unresolved_principal'],undefined_policy_home=lambda a:a['undefined_policy_home'],
        source_commentary_present=lambda a:a['source_commentary_present'],policy_commentary_present=lambda a:a['policy_commentary_present'])
    for sid in ids:
        members=[a for a in atoms if a['destination']==sid];mass=sum(a['entity_mass'] for a in members)
        counts={k:sum(f(a) for a in members) for k,f in predicates.items()}
        masses={k:sum(a['entity_mass'] for a in members if f(a)) for k,f in predicates.items()}
        services.append(dict(service_id=sid,components=len(members),entity_mass=mass,counts=counts,masses=masses,
            component_fractions={k:v/len(members) if members else 0 for k,v in counts.items()},mass_fractions={k:v/mass if mass else 0 for k,v in masses.items()}))
    residual=[a for a in atoms if a['chosen_rank'] is None];blanks=[a for a in atoms if not a['listed_owners']]
    U=len(residual);UE=sum(a['entity_mass'] for a in residual);R=sum(a['chosen_rank'] or 0 for a in atoms)
    require((U,UE,R)==tuple(candidate['support'][k] for k in ('U','U_E','R')),'REPORT_OBJECTIVE_RECONCILIATION')
    require(identity(mapping)==before,'REPORT_MUTATED_MAPPING')
    return dict(status='REPORTED_NOT_SEMANTICALLY_VALIDATED',mapping_identity=before,U=U,U_E=UE,R=R,
        blank_list_count=len(blanks),nonblank_offlist_count=sum(bool(a['listed_owners']) for a in residual),
        blank_destinations=dict(Counter(a['destination'] for a in blanks)),residual_destinations=dict(Counter(a['destination'] for a in residual)),
        origin_counts=dict(Counter(a['origin'] for a in atoms)),all_service_lists=sum(a['all_service_list'] for a in atoms),
        source_uncertainty_measurement=dict(status='UNAVAILABLE_NO_TYPED_FIELD',count=None,entity_mass=None),
        policy_uncertainty_measurement=dict(status='UNAVAILABLE_NO_TYPED_FIELD',count=None,entity_mass=None),
        unresolved_principal_count=sum(a['unresolved_principal'] for a in atoms),
        unresolved_principal_mass=sum(a['entity_mass'] for a in atoms if a['unresolved_principal']),
        undefined_policy_home_count=sum(a['undefined_policy_home'] for a in atoms),
        undefined_policy_home_mass=sum(a['entity_mass'] for a in atoms if a['undefined_policy_home']),atoms=atoms,services=services,
        architectural_accuracy='NOT_ASSESSED',concrete_source_owner_contradictions='NOT_INDEPENDENTLY_ASSESSED; raw source and model claims retained')
