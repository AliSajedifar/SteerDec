"""Saved-response diagnostics only; order and patterns never change validity."""
from collections import Counter
from va.common import decode
from va_total3.protocol import validate

def diagnose(body,e,k,row=None):
    row=row or {};details=row.get('completion') or {};details=decode(details) if isinstance(details,str) else details;provider=details.get('provider_object') or {}
    out=dict(response_present=type(body) is str,provider_status=row.get('provider_status'),usable=row.get('usable'),done_reason=provider.get('done_reason'),
        unknown_work=row.get('status')=='RESERVED' or any(x.get('ambiguous_generation',False) for x in details.get('physical_requests',[])),
        http_status=details.get('http_status'),requested_settings=details.get('requested_settings'),effective_settings_observed=details.get('effective_settings_observed'),
        strict_JSON=False,coverage_unique_known_keys=None,known_owner_values=None,occupied_K=None,mass_valid=None,host_valid=False,
        top_level_emission_order=None,owner_emission_order=None,parse_error=None,validation_errors=[],patterns=None,
        scope='Response audit only; no extraction/repair/order gate or numerical architectural accuracy')
    if type(body) is not str:return out
    try:value=decode(body)
    except (ValueError,TypeError,RecursionError) as exc:
        out['parse_error']=str(exc);out['duplicate_key_rejected']='Duplicate key:' in str(exc)
        if out['duplicate_key_rejected']:out['coverage_unique_known_keys']=False
        return out
    out['strict_JSON']=True;out['top_level_emission_order']=list(value) if type(value) is dict else None
    try:errors=validate(value,e,k)
    except (TypeError,ValueError,KeyError,RecursionError) as exc:errors=[str(exc)]
    out['validation_errors']=errors;out['host_valid']=not errors
    owners=value.get('owners') if type(value) is dict else None
    if type(owners) is not dict:return out
    axis=list(e['owner_aliases']);services=[f'S{i:02d}' for i in range(1,k+1)];known={t:s for t,s in owners.items() if t in e['owner_aliases'] and type(s) is str and s in services}
    out.update(owner_emission_order=list(owners),coverage_unique_known_keys=set(owners)==set(axis),known_owner_values=all(type(s) is str and s in services for s in owners.values()),
        missing_keys=[t for t in axis if t not in owners],unknown_keys=[t for t in owners if t not in e['owner_aliases']],
        owner_order_matches_cards=list(owners)==axis,top_level_order_matches_native=out['top_level_emission_order']==['owners','responsibilities'])
    sizes={s:sum(v==s for v in known.values()) for s in services};masses={s:sum(e['masses'][e['owner_aliases'][t]] for t,v in known.items() if v==s) for s in services}
    complete=out['coverage_unique_known_keys'] and out['known_owner_values']
    out.update(service_component_sizes=sizes,service_masses=masses,occupied_K=sum(n>0 for n in sizes.values()),
        mass_valid=all(e['constraints']['min_mass']<=n<=e['constraints']['max_mass'] for n in masses.values()) if complete else None)
    seq=[known.get(t) for t in axis];runs=[]
    for i,s in enumerate(seq):
        if runs and s is not None and runs[-1]['service']==s:runs[-1].update(end=axis[i],length=runs[-1]['length']+1)
        else:runs.append(dict(start=axis[i],end=axis[i],service=s,length=1))
    tail=0
    for s in reversed(seq):
        if s!=services[-1]:break
        tail+=1
    largest=max(sizes.values(),default=0)
    descriptions=value.get('responsibilities');descriptions=descriptions if type(descriptions) is list else []
    alias=e['owner_aliases'];by_handle={alias[t]:s for t,s in known.items()}
    interactions=[dict(caller=a,callee=b,declared_call_sites=n,caller_owner=by_handle.get(a),callee_owner=by_handle.get(b),
        same_owner=(by_handle[a]==by_handle[b]) if a in by_handle and b in by_handle else None,caller_source=e['witnesses'][a],callee_source=e['witnesses'][b]) for a,b,n in e['appendix']['C']['pairs']]
    out['patterns']=dict(first_K_ordinal_matches=[dict(TYPE=t,actual=known.get(t),ordinal_service=services[i],matches=known.get(t)==services[i]) for i,t in enumerate(axis[:k])],
        last_group_tail_components=tail,last_group_tail_start=axis[-tail] if tail else None,largest_group_components=largest,largest_group_share=largest/len(axis),
        component_axis_complete=complete,adjacent_equal_owner_pairs=sum(a is not None and a==b for a,b in zip(seq,seq[1:])),
        longest_identical_run=max((r['length'] for r in runs if r['service'] is not None),default=0),runs=runs,
        descriptions_and_actual_members=[dict(service=s,description=descriptions[i] if i<len(descriptions) else None,members=[t for t in axis if known.get(t)==s],mass=masses[s]) for i,s in enumerate(services)],
        source_visible_declared_interactions=interactions,
        interpretation='Observed positional and source-dependency facts only. No causal attribution, dedicated-family lock, inferred semantic gold or correctness percentage.')
    return out
