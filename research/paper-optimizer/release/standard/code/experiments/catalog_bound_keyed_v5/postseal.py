"""Frozen evaluation-only detectors and deterministic blind export; no selection."""
from pathlib import Path
from collections import Counter
import re,zipfile
from .contract import require,index,identity,raw,sha,MAP_STAGES,STAGES,NORMAL_STAGES,base_stage

RUBRIC='''Two independent reviewers assess each delivered partition without seed, version, metrics, or model-review decisions.
Rate each item acceptable / concern / unacceptable / insufficient evidence, cite exact members and evidence, and give reasons:
1. Layer-only services.
2. Catch-all services.
3. Phantom responsibilities unsupported by members.
4. Responsibility/member consistency.
5. Handling of probes, variants, shared facades/bases, bootstrap and tooling.
6. Count/granularity plausibility.
Record an overall semantic acceptability judgment and whether it is non-layer/catch-all.
Preserve both independent forms before discussion. Record agreements and disagreements,
then a separate adjudication with reasons. Report agreement counts/proportions and do not
substitute model self-review for ground truth. Do not invent reference decompositions.
'''
DETECTOR_SPEC='''Evaluation only, after all four projects seal. Alias order is the unchanged stable card order.
Exact period: smallest p, 1 <= p < N, for which owner[i] == owner[i % p] for every position.
Approximate cycle: a lag l in 2..9 with agreement >= 0.80 and lag-1 agreement <= 0.20.
Agreement uses the N-l comparable pairs, without circular wraparound.
Default fill: one owner covers >=90% of positions after the first S positions (positions numbered 1..N).
Report maximal same-owner runs and the default-fill tail numerator/denominator.
At-cap: any service entity mass equals the unchanged hard maximum; warning only.
Also report largest entity-mass share, component share, singleton services, review vs hard validity,
hard errors removed/added (multiset exact error records) and changed component/entity owners.
These values cannot affect validity, ownership, export eligibility, model calls or scoring.
'''

def detect(owners,masses,cap,S):
    N=len(owners);require(N>0,'NONEMPTY_DELIVERED_MAP')
    period=next((p for p in range(1,N) if all(x==owners[i%p] for i,x in enumerate(owners))),None)
    def agreement(l):
        hits=sum(owners[i]==owners[i-l] for i in range(l,N));total=max(0,N-l)
        return dict(matches=hits,pairs=total,agreement=hits/total if total else None)
    lag1=agreement(1);lags={str(l):agreement(l) for l in range(2,10)}
    cycles=[int(l) for l,a in lags.items() if a['pairs'] and 5*a['matches']>=4*a['pairs'] and lag1['pairs'] and 5*lag1['matches']<=lag1['pairs']]
    tail=Counter(owners[S:]);owner,count=max(tail.items(),key=lambda kv:(kv[1],kv[0])) if tail else (None,0)
    runs=[];start=0
    for end in range(1,N+1):
        if end==N or owners[end]!=owners[start]:
            runs.append(dict(owner=owners[start],start_position=start+1,end_position=end,length=end-start));start=end
    counts=Counter(owners)
    return dict(exact_minimal_period=period,exact_cycle=period is not None,lag1=lag1,lags=lags,approximate_cycle_lags=cycles,
        default_fill=bool(tail and 10*count>=9*(N-S)),default_fill_tail=dict(owner=owner,count=count,positions=N-S),same_owner_runs=runs,
        at_cap_services=[s for s,m in masses.items() if m==cap],largest_service_share=max(masses.values())/sum(masses.values()),
        largest_component_share=max(counts.values())/N,singleton_services=sum(v==1 for v in counts.values()),singleton_entity_mass_services=sum(v==1 for v in masses.values()))

def history_diagnostics(steps,plan):
    maps=[];reviews=[];previous=None
    for st in sorted(steps,key=lambda s:STAGES.index(s['stage'])):
        v=st.get('validation') or {}
        if st['stage'] in MAP_STAGES or base_stage(st['stage'])==NORMAL_STAGES[2] and v.get('atomic_published'):
            errors=Counter(raw(e).decode() for e in v.get('errors',[]));owners=v.get('derived_assignment',{})
            item=dict(stage=st['stage'],hard_valid=v.get('mechanically_valid',False),errors=v.get('errors',[]))
            available=bool(v.get('available') and set(owners)==set(plan['components']))
            item['map_available']=available
            if previous is not None and available:
                olde,oldo=previous;changed=[k for k in set(oldo)|set(owners) if oldo.get(k)!=owners.get(k)]
                item['revision_effectiveness']=dict(errors_removed=list((olde-errors).elements()),errors_added=list((errors-olde).elements()),
                    ownership_changes=len(changed),entity_ownership_changes=sum(len(plan['components'][k]['entity_ids']) for k in changed))
            maps.append(item)
            if available:previous=(errors,owners)
        if base_stage(st['stage'])==NORMAL_STAGES[2]:
            reviews.append(dict(stage=st['stage'],decision=(v.get('review_response') or v.get('response') or {}).get('decision'),hard_valid=maps[-1]['hard_valid'] if maps else None,
                contract_available=v.get('available',False),invalid_accepted=(v.get('review_response') or v.get('response') or {}).get('decision')=='ACCEPT' and bool(maps) and not maps[-1]['hard_valid']))
    return dict(map_history=maps,review_vs_hard_validation=reviews)

def blind_packet(plan,validation,catalog):
    require(validation.get('mechanically_valid') is True,'BLIND_VALID_ONLY')
    mapping=validation['derived_assignment'];ix=index(plan)['aliases'];cards={c['key']:c for c in plan['joint_evidence']['view']['cards']}
    services=catalog['response']['services']
    ordered=sorted(services,key=lambda s:identity(dict(rule='frozen-blind-shuffle-v1',project=plan['project'],service=s['service_id'])))
    labels={s['service_id']:'Service '+chr(65+i) for i,s in enumerate(ordered)}
    groups=[]
    for s in ordered:
        responsibility=s['responsibility']
        for old,new in sorted(labels.items(),key=lambda x:-len(x[0])):responsibility=re.sub(r'(?<!\w)'+re.escape(old)+r'(?!\w)',new,responsibility)
        # No generated metadata can leak outcome labels; only authored responsibility
        # prose and a strict allowlist of original evidence enter this packet.
        members=[dict(alias=a,component_key=k,original_entities=plan['components'][k]['entity_ids'],evidence=cards[k],
            original_provenance=plan['joint_evidence']['provenance'][k],original_details=plan['joint_evidence']['view']['optional_details'].get(k,[])) for a,k in ix.items() if mapping[k]==s['service_id']]
        groups.append(dict(label=labels[s['service_id']],responsibility=responsibility,members=members,component_count=len(members),
            entity_mass=sum(len(m['original_entities']) for m in members)))
    return dict(project=plan['project'],services=groups,rubric=RUBRIC)

def evaluate(study,record,output):
    require(record['status']=='CLOSED' and all(p['sealed'] for p in record['projects'].values()),'DETECTORS_AFTER_GLOBAL_SEAL')
    diagnostics={};packets={}
    for name in study['project_order']:
        p=record['projects'][name];plan=study['projects'][name]
        result=history_diagnostics([s for s in record['steps'] if s['project']==name],plan)
        if p['initializer'] is not None:
            v=p['initializer'];cat=p['catalog'];owners=[v['derived_assignment'][k] for k in index(plan)['aliases'].values()]
            masses={s['service_id']:sum(len(plan['components'][k]['entity_ids']) for k,o in v['derived_assignment'].items() if o==s['service_id']) for s in cat['response']['services']}
            result['delivered_map']=detect(owners,masses,plan['occupancy']['max'],cat['service_count'])
            packets[name+'.json']=raw(blind_packet(plan,v,cat))
        else:result['delivered_map']=None
        diagnostics[name]=result
    packets['RUBRIC.txt']=RUBRIC.encode()
    packets['REVIEWER_FORM.csv']=b'project,reviewer,item,rating,evidence_members,rationale,overall_semantic_acceptability,non_layer_catch_all\n'
    packets['INSTRUCTIONS.txt']=b'Complete independently before discussion. Preserve disagreements; use a separate adjudication form. The sender keeps the private outcome key. No reference decomposition is supplied.\n'
    target=Path(output)/'v5_fix_blind.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted(packets.items()):
            info=zipfile.ZipInfo(n,(2026,10,3,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,b)
    return diagnostics,dict(path=str(target),sha256=sha(target.read_bytes()),note='Send only v5_fix_blind.zip to reviewers; retain the owner report and parent directory privately.')
