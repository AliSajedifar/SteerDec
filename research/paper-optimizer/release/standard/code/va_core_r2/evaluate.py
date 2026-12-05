"""Owner closure evaluation; exact cached structural P0, last confirmed endpoint."""
import copy
from pathlib import Path
from va.common import read,raw,sha,require,decode
from va.external_eval import COLS,code_closure,evidence,measure
from mono2micro_eval.contracts import outcome
from .contract import packet

def saved_states(path,descriptor):
    from va.report import archive_members
    body,audit=archive_members(path);spec=audit['state']['spec'];pack=packet(spec['subject'])
    require(spec['P0_origin']=='CPU_STRUCTURAL' and spec['descriptor_sha256']==sha(Path(descriptor).read_bytes()),'STRUCTURAL_EVALUATOR_BINDING')
    states=[decode(l) for l in body['STATES.jsonl'].splitlines()]
    p0s=[x['record'] for x in states if x['record_type']=='SEALED_NATIVE_STRUCTURAL_P0']
    require(len(p0s)<=1 and (not p0s or p0s[0]==pack['P0']),'EVALUATE_EXACT_P0')
    endpoints=[x['record']['state'] for x in states if x['record_type']=='R2_STATE' and x['record'].get('kind') in ('INITIAL_STATE','COMMITTED_STATE') and x['record'].get('retained_endpoint') and x['record'].get('endpoint_available')]
    require(len(endpoints)<=1,'ONE_LAST_CONFIRMED_ENDPOINT')
    p0=p0s[0]['validated_state'] if p0s else None;end=endpoints[0] if endpoints else None
    if end:require(p0 is not None and end['preparation_id']==p0['preparation_id'],'SAME_P0_PREPARATION')
    cached=pack['cached_external_evaluation'];binding=cached['binding'];closure=code_closure()
    compatible=(binding['code_closure']==closure and binding['descriptor_sha256']==spec['descriptor_sha256'] and
        binding['state_id']==pack['P0']['validated_state']['state_id'] and
        binding['raw_membership_sha256']==sha(raw(pack['P0']['validated_state']['assignments'])))
    inherited=pack['inherited_input_evaluation_binding']
    require(inherited['binding']['descriptor_sha256']==spec['descriptor_sha256'] and inherited['binding']['evidence_id']==binding['evidence_id'],'INHERITED_FULL_EVALUATION_INPUT')
    ev=None;rows=[]
    for label,state in [('CPU_STRUCTURAL exact P0',p0),('Last confirmed R2 endpoint',end)]:
        if state is None:
            rows.append(dict(label=label,evaluation_status='UNAVAILABLE',metrics={k:outcome('UNAVAILABLE','NO_ACCEPTED_P0_OR_CONFIRMED_ENDPOINT') for k in COLS}));continue
        if compatible and state==p0:
            result=copy.deepcopy(cached);status='REUSED_EXACT_SAVED_EVALUATION'
        else:
            if ev is None:ev=evidence(descriptor)
            result=measure(ev,state['assignments'],state_id=state['state_id'],condition=spec['condition'],parent=sha(Path(path).read_bytes()));status='EXECUTED_AT_OWNER_CLOSURE'
        owners={a['entity_id']:a['service_id'] for a in state['assignments']}
        boundary_pairs=[[a,b,n] for a,b,n in inherited['original_complete_call_graph']['positive_pairs'] if owners[a]!=owners[b]]
        boundary_sites={tuple(r['counted_key']):r for r in inherited['original_site_support']['observations'] if owners[r['counted_key'][-2]]!=owners[r['counted_key'][-1]]}
        rows.append(dict(label=label,evaluation_status=status,saved_state_sha256=sha(raw(state)),
            boundary_support=dict(pairs=boundary_pairs,sites=list(boundary_sites.values()),pair_count=len(boundary_pairs),site_count=len(boundary_sites),
                source='UNCHANGED_INHERITED_EVALUATOR_GRAPH_AND_CALLSITE_INVENTORY',new_scoring=False),**result))
    start_map={a['entity_id']:a['service_id'] for a in p0['assignments']} if p0 else {}
    end_map={a['entity_id']:a['service_id'] for a in end['assignments']} if end else {}
    moved=[dict(entity_id=e,before=s,after=end_map.get(e)) for e,s in start_map.items() if e in end_map and end_map[e]!=s]
    caveats=[]
    for issue in pack['source_caveats']:
        files={r['path'] for r in issue['sources']}
        types={e:w for e,w in inherited['source_TYPE_witnesses'].items() if w['source_path'] in files}
        changes=[dict(entity_id=e,label=w['label'],before=start_map.get(e),after=end_map.get(e)) for e,w in types.items() if e in end_map and start_map.get(e)!=end_map[e]]
        caveats.append(dict(issue,endpoint_observation=dict(witness_file_TYPEs=len(types),changed_owners=changes,
            status='ENDPOINT_UNAVAILABLE' if end is None else 'WITNESS_FILE_OWNERS_CHANGED' if changes else 'WITNESS_FILE_OWNERS_UNCHANGED',
            scope='All admitted TYPE declarations in cited files; semantic resolution is not inferred.')))
    return dict(version='structural-saved-p0-endpoint-external-v1',subject=spec['subject'],parent_sha256=sha(Path(path).read_bytes()),
        descriptor_sha256=spec['descriptor_sha256'],code_closure=closure,rows=rows,evidence=ev,
        producer_execution_class='CPU_STRUCTURAL',P0_evaluation_cache_compatible=compatible,
        source_caveats=caveats,source_change_observation=dict(endpoint_available=end is not None,moved_TYPEs=moved,
            conclusion='No ownership changes; saved caveats remain.' if end==p0 and end is not None else 'Ownership changes listed; semantic resolution is not inferred from Q or metrics.'),
        endpoint_rule='LAST_CONFIRMED_NO_METRIC_SELECTION',Q='R2_OBJECTIVE_ONLY')
