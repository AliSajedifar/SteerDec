"""Lossless view of already selected v2 facts; no extraction or inferred facts."""
import random
from experiments.boundary_planner.contract import require,identity

def compact(plan,permuted=False):
    rows=[]
    for key,row in plan['dossier'].items():
        obs=[]
        for o in row['observations']:
            lines=[]
            for line in o['lines']:
                kinds=[k for k in line if k not in ('line','through','implicit_public')];require(len(kinds)==1,'SELECTED_LINE_KIND');kind=kinds[0]
                lines.append([kind,line[kind],line['line'],line.get('through'),line.get('implicit_public')])
            obs.append([o['entity'],o['typed_status'],o['member_counts'],lines,o['no_lexical_match'],o['omitted'],o['oversize_omissions']])
        rows.append([key,row['component_id'],row['entities'],len(plan['components'][key]['entity_ids']),obs,row['observed_undirected_relations'],row['omitted_relations']])
    if permuted:random.Random(314159).shuffle(rows)
    return dict(columns=['key','component_id','entities','entity_mass','observations','relations','omitted_relations'],
        observation_columns=['entity','typed_status','member_counts','lines','no_lexical_match','omitted','oversize_omissions'],
        line_columns=['kind','exact_text','line','through_or_null','implicit_public_or_null'],relation_columns=['component_key','static_sites','structural'],components=rows)

def sidecar(plan):return {k:{o['entity']:o['evidence_id'] for o in row['observations']} for k,row in plan['dossier'].items()}

def reconstruct(view,provenance):
    out={}
    for key,cid,entities,mass,observations,relations,omitted in view['components']:
        require(key not in out and mass==len(entities),'COMPACT_IDENTITY_MASS');obs=[]
        for entity,status,counts,lines,no_match,om,over in observations:
            visible=[]
            for kind,text,line,through,implicit in lines:
                v={kind:text,'line':line}
                if through is not None:v['through']=through
                if implicit is not None:v['implicit_public']=implicit
                visible.append(v)
            obs.append(dict(entity=entity,typed_status=status,member_counts=counts,lines=visible,no_lexical_match=no_match,omitted=om,oversize_omissions=over,evidence_id=provenance[key][entity]))
        out[key]=dict(key=key,component_id=cid,entities=entities,observations=obs,observed_undirected_relations=relations,omitted_relations=omitted)
    return out

def verify(plan):
    for permuted in (False,True):require(reconstruct(compact(plan,permuted),sidecar(plan))==plan['dossier'],'LOSSLESS_SELECTED_FACTS')
    return dict(status='PASS',components=len(plan['components']),selected_dossier_identity=identity(plan['dossier']),sidecar=sidecar(plan),scope='Exactly selected v2 facts, not full source semantics')
