"""Detached source-bound observations, never architecture scores or prompt input."""
from collections import Counter,defaultdict
import re
from .common import read,require

def observe(study,ledger):
    e=read(study/'initializer/evidence.json');state=read(study/'initializer/INIT.json');p=state['P0']
    require(state['status']=='SEALED' and (study/'prepared/P0_SEAL.json').exists(),'AUDIT_AFTER_ACCEPTED_MODEL_P0')
    owners=p['owners'];known=e['witnesses'];axis={eid:h for h,ids in e['component_entities'].items() for eid in ids}
    types={h:known[h] for h in owners};files={v['span']['file_id']:v for v in types.values()}
    claims=p['catalog']['source_witness_rows'];rows=[];shared=defaultdict(list)
    for i,row in enumerate(claims,1):
        sid=f'S{i:02d}';w=[dict(witness=x,**known[x]) for x in row['witnesses']]
        # These are evidence gaps and literal observations, not semantic verdicts.
        for x in set(row['witnesses']):shared[x].append(sid)
        rows.append(dict(service=sid,model_claim=row['responsibility'],source_witnesses=w,
            behavior_witness_supplied=any(x['kind']=='OPERATION' for x in w),
            support_assessment='UNASSESSED; identity exists, semantic entailment not certified',
            owner_sources=[types[h] for h in owners if owners[h]==sid]))
    overlaps=[dict(witness=x,services=ss,source=known[x],judgment='REVIEW_CUE: repeated source may support overlapping or cross-cutting responsibilities') for x,ss in shared.items() if len(ss)>1]
    graph=ledger['evidence']['support']['graph'];cross=[];seen=set()
    for call in graph['observations']:
        key=tuple(call['counted_key'])
        if key in seen:continue
        seen.add(key);_,fid,start,end,a,b=key;ha,hb=axis[a],axis[b]
        if owners[ha]==owners[hb]:continue
        f=files[fid]
        cross.append(dict(caller_TYPE=ha,target_TYPE=hb,caller_owner=owners[ha],target_owner=owners[hb],
            source_path=f['source_path'],source_sha256=f['source_sha256'],start_utf8_byte=start,end_utf8_byte=end,
            site_id=call['site_id'],caller_operation=call['caller'],target_operation=call['target']))
    technical=re.compile(r'(?:Controller|Repository|Mapper|DAO|Service|Facade|Helper|Util|Exception)',re.I)
    placements=[dict(handle=h,owner=owners[h],source=v,literal_terms=technical.findall(v['label']),
        crossing_call_sites=[c for c in cross if h in (c['caller_TYPE'],c['target_TYPE'])]) for h,v in types.items() if technical.search(v['label'])]
    group_facts=[]
    for row in rows:
        members=row['owner_sources'];handles={x['handle'] for x in members}
        internal=[(axis[a],axis[b]) for a,b,n in ledger['evidence']['graph']['positive_pairs'] if axis[a] in handles and axis[b] in handles and a!=b]
        linked={h for pair in internal for h in pair}
        group_facts.append(dict(service=row['service'],TYPE_count=len(members),
            declared_packages=dict(Counter(x['label'].rsplit('.',1)[0] for x in members)),
            no_observed_within_group_call=[x for x in members if x['handle'] not in linked],
            judgment='REVIEW_CUE for heterogeneous leftovers; package diversity or absence of observed direct calls does not establish an incorrect boundary'))
    return dict(version='source-bound-boundary-observations-v1',status='POST_SEAL',
        fact_scope='Explicit accepted owner map and complete published declared-call observations; no candidate scan or architecture metric',
        uncertainty='All semantic support, overlap, layer separation and shared-placement judgments remain unassessed. Model responsibility strings are claims, not ground truth. Selected cards are bounded; stored facts are not all model-visible.',
        responsibility_claims=rows,suspected_overlap=overlaps,technical_or_shared_placements=placements,
        cross_boundary_call_sites=cross,heterogeneity_review=group_facts,selected_omitted=e['exposure'],
        input_binding=e.get('binding'),representation=e['representation'])

def prose(audit):
    text=['### Source-bound boundary observations','',audit['uncertainty'],'']
    def locator(w):
        s=w['span'];return w['source_path']+':bytes '+str(s['start_utf8_byte'])+'..'+str(s['end_utf8_byte'])
    for row in audit['responsibility_claims']:
        text.append('- '+row['service']+' model claim: '+row['model_claim']+'. Witnesses: '+('; '.join(locator(w) for w in row['source_witnesses']) or 'NONE SUPPLIED')+'. Support: UNASSESSED; behavior witness '+str(row['behavior_witness_supplied'])+'.')
    text+=['','Repeated-witness overlap cues: '+str(len(audit['suspected_overlap']))+'. Full source records and every cross-boundary declared call are in the detached ledger; no numerical architectural accuracy is inferred.']
    for p in audit['technical_or_shared_placements']:
        text.append('- Literal name cue '+p['source']['label']+' -> '+p['owner']+' at '+locator(p['source'])+'; crossing call sites '+str(len(p['crossing_call_sites']))+'. This is not a technical-layer or placement verdict.')
    return text
