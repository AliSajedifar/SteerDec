"""Frozen upstream claims; no discovery, tagging, source extraction or outcome repair."""
from experiments.semantic_feasible_hybrid import contract as c
from experiments.semantic_feasible_hybrid.profile import ROOT
from . import requests as previous
from .projection import plans,inputs,ORDER

def frozen_cases():
    rows=[c.decode(x) for x in (ROOT/'comp_data/FROZEN.jsonl').read_bytes().splitlines()]
    c.require(len(rows)==4 and len({r['payload']['project'] for r in rows})==4,'FOUR_FROZEN_CASES')
    return {r['payload']['project']:r for r in rows}

def verify_frozen(record,plan,source,prepared):
    f=record['payload'];name=f['project']
    c.require('old_task_not_for_reuse' not in f,'OBSOLETE_TASK_EXCLUDED')
    c.require(c.identity(f)==record['payload_identity'],'FROZEN_PAYLOAD_IDENTITY')
    c.require(c.identity(dict(registry=f['registry'],tags=f['tags']))==f['augmentation_identity'],'FROZEN_AUGMENTATION_IDENTITY')
    c.require(c.identity(plan)==f['original_binding']['plan_identity']==source['plan_identity'],'FROZEN_PLAN_IDENTITY')
    c.require(c.sha(prepared)==plan['prepared_sha256']==source['prepared_sha256'],'FROZEN_PREPARED_BYTES')
    c.require(source['identity']==f['source_projection_identity'],'FROZEN_PROJECTION_IDENTITY')
    aliases=c.index(plan)['aliases']
    c.require(set(f['tags'])==set(f['atom_metadata'])==set(aliases),'EXACT_FROZEN_TAG_COVERAGE')
    for a,k in aliases.items():
        m=f['atom_metadata'][a]
        c.require(m['key']==k and m['mass']==len(plan['components'][k]['entity_ids']),'FROZEN_ATOM_MASS:'+a)
        c.require(m['source_binding']==source['manifest'][a]['source_binding'] and m['visible_fact_ids']==source['manifest'][a]['visible_fact_ids'],'FROZEN_ATOM_PROVENANCE:'+a)
    ids=[r['id'] for r in f['registry']];c.require(len(ids)==len(set(ids)),'FROZEN_REGISTRY_IDENTITY')
    for a,t in f['tags'].items():
        c.require(set([t['primary']]+t['used']+[x['concern'] for x in t['alternatives']])<=set(ids),'FROZEN_TAG_ID:'+a)
    tx=dict(source=source,registry=f['registry'],primary=None);tx['schema']=previous.schema(plan,previous.C1,tx)
    req=previous.request(plan,previous.C1,tx)
    c.require(c.identity(tx)==f['original_binding']['transaction_identity'],'ORIGINAL_TRANSACTION_IDENTITY')
    c.require(c.identity(req)==f['original_binding']['request_identity'],'ORIGINAL_REQUEST_IDENTITY')
    c.require(req['prompt'][req['prompt'].index('PROJECT '):]==f['frozen_model_context'],'EXACT_FROZEN_CONTEXT')
    c.require(req['system']==f['system'] and previous.POLICY==f['policy_text'] and req['options']==f['provider_options'],'FROZEN_PROFILE_POLICY')
    c.require(c.sha((ROOT/'cf_data/NEUTRAL.jsonl').read_bytes())==f['source_ledger_sha256'],'ORIGINAL_NEUTRAL_IDENTITY')
    return dict(project=name,case_sha256=record['case_sha256'],payload_identity=record['payload_identity'],
        atoms=len(aliases),concerns=len(ids),prepared_sha256=plan['prepared_sha256'],plan_identity=c.identity(plan),
        source_projection_identity=source['identity'],context_sha256=c.sha(f['frozen_model_context'].encode()),
        augmentation_identity=f['augmentation_identity'],original_request_identity=f['original_binding']['request_identity'],status='PASS')
