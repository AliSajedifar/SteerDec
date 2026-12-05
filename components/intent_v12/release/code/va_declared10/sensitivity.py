"""Exactly one overlay per exposed saved fixed-K probe, after the source gate."""
import itertools
import math
from pathlib import Path
from va.common import raw,read,sha,require
from va_struct_core.storage import publish
from .cli import check_code,ORDER
from .evidence import Inputs
from .policy import place,affinity
from .runtime import Ledger,guard

def disagreement(a,b,scope):
    a={r['entity_id']:r['service_id'] for r in a};b={r['entity_id']:r['service_id'] for r in b}
    pairs=list(itertools.combinations(sorted(scope),2));n=sum((a[x]==a[y])!=(b[x]==b[y]) for x,y in pairs)
    return dict(numerator=n,denominator=len(pairs),fraction=n/len(pairs) if pairs else 0.0,TYPE_count=len(scope))

def execute(task):
    task=Path(task).resolve();check_code(task);require(read(task/'STAGE1_GATE.json')['passed'],'SOURCE_GATE_REQUIRED')
    require(not (task/'ROBUSTNESS.json').exists(),'NO_PROBE_REENTRY');guard(task)
    inp=Inputs(task);ledger=Ledger(task/'activity');cases=read(task/'packet/reference/SAVED_PROBE_ANCHORS.json')['cases']
    require(len(cases)==30,'THIRTY_SAVED_PROBES_REQUIRED');rows=[]
    for s in ORDER:
        d=inp.subject(s);primary=read(task/'requests'/('r1-'+s)/'DECISIONS.json');active={u for u,v in d['degree'].items() if v>0}
        subject_cases=[c for c in cases if c['subject']==s];require(len(subject_cases)==6,'SIX_PROBES_PER_SUBJECT')
        for case in subject_cases:
            occurrence=case['occurrence_id'];membership,graph,result=inp.probe(case,d['graph'])
            ledger.reserve('overlays',occurrence);ledger.event('overlays',occurrence,'ENTERED')
            candidate=place(d['types'],graph['pairs'],membership,d['evidence'],graph['cap'])
            ledger.event('overlays',occurrence,'RETURNED')
            _,degrees=affinity(graph['nodes'],graph['pairs'])
            row=dict(subject=s,occurrence=occurrence,kind='DIAGNOSTIC_NOT_PUBLISHED_INPUT_P0',K=case['fixed_original_K'],
                original_probe=case,diagnostic_graph_sha256=sha(raw(graph)),old_count=result['old_count'],new_count=result['new_count'],
                A_all=disagreement(d['cut']['assignments'],membership,graph['nodes']),candidate_all=disagreement(primary['assignments'],candidate['assignments'],graph['nodes']),
                A_positive=disagreement(d['cut']['assignments'],membership,active),candidate_positive=disagreement(primary['assignments'],candidate['assignments'],active),
                eligibility_changes=sorted(u for u in graph['nodes'] if (d['degree'][u]==0)!=(degrees[u]==0)),
                decisions=[r for r in candidate['decisions'] if r['degree']==0],membership_sha256=candidate['membership_sha256'],
                moved_anchors=[dict(entity_id=r['entity_id'],original_service_members=sorted(x['entity_id'] for x in membership if x['service_id']==r['original_owner']),
                    destination_anchor_members=sorted(x['entity_id'] for x in membership if x['service_id']==r['final_owner'])) for r in candidate['decisions'] if r['moved']])
            require(row['A_positive']==row['candidate_positive'],'PROBE_POSITIVE_OWNER_INVARIANT')
            if candidate['changed']:
                member='diagnostics/memberships/'+sha(raw(candidate['assignments']))+'.json';publish(task/member,candidate['assignments']);row['changed_membership_member']=member
            else:row['unchanged_membership_reference']=case['membership_member']
            publish(task/'diagnostics'/occurrence/'RESULT.json',row);rows.append(row);ledger.event('overlays',occurrence,'ACCEPTED')
    summaries=[]
    for s in ORDER:
        rs=[r for r in rows if r['subject']==s]
        a=[r['A_all']['fraction'] for r in rs];c=[r['candidate_all']['fraction'] for r in rs]
        am=math.fsum(a)/6;cm=math.fsum(c)/6
        summaries.append(dict(subject=s,A_mean=am,candidate_mean=cm,A_max=max(a),candidate_max=max(c),passed=cm<=am+1e-12 and max(c)<=max(a)+1e-12))
    output=dict(passed=all(r['passed'] for r in summaries),cases=rows,summaries=summaries,overlays=len(rows),new_hierarchies=0,
        limitations='Reused exposed development probes; fixed original K; no independent replication or general robustness claim.')
    publish(task/'ROBUSTNESS.json',output);inp.close();return output
