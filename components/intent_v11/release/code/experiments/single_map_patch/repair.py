"""Host-bound one-slot transaction; every ownership update is model supplied."""
from pathlib import Path
from copy import deepcopy
from .contract import *
from .errors import Errors,fields,path
TRANSACTION='single-map-explicit-delta-transaction-v1'

def implementation_identity():
    root=Path(__file__).resolve().parents[2]
    names=['experiments/single_map_patch/'+n+'.py' for n in ('contract','errors','prompts','model','native','repair')]
    names+=['experiments/'+n for n in ('count_first/contract.py','count_first/model.py','count_first/prompts.py','initializer_repair/errors.py','initializer_repair/presentation.py')]
    return {n:sha((root/n).read_bytes()) for n in names}

def bind(plan,catalog,original_raw,validation,*,slot,source_binding):
    frozen(catalog);require(type(original_raw) is str and type(slot) is str and bool(slot) and bool(source_binding),'DELTA_BINDING_FIELDS')
    actual=validate_assignment(original_raw,plan,catalog)
    require(actual==validation and actual.get('repairable') and not actual.get('mechanically_valid') and actual.get('has_unique_complete_base'),'DELTA_TRUSTED_INVALID_BASE_REQUIRED')
    tx=dict(revision=TRANSACTION,slot=slot,source_binding=deepcopy(source_binding),implementation_identity=implementation_identity(),
        input_identity=identity(plan),catalog_identity=catalog['catalog_identity'],catalog_record_identity=identity(catalog),
        original_raw=original_raw,original_raw_sha256=sha(original_raw.encode('utf-8')),base_mapping=deepcopy(actual['base_mapping']),
        base_map_identity=identity(actual['base_mapping']),validation=deepcopy(actual),validation_identity=identity(actual))
    from .model import profile
    payload=profile().build_request(SYSTEM,prompt(plan,'DELTA',catalog=catalog,transaction=tx),patch_schema(plan,catalog,tx['base_mapping']))
    tx.update(prompt_sha256=sha(payload['prompt'].encode()),system_sha256=sha(payload['system'].encode()),
        expected_request_identity=identity(payload),schema_identity=identity(payload['format']),model_profile_identity=profile().identity)
    tx['transaction_identity']=identity(tx);return tx

def verify(plan,catalog,tx,*,request_binding=None,expected_source_binding=None,expected_slot=None):
    require(type(tx) is dict and tx.get('revision')==TRANSACTION,'DELTA_TRANSACTION_REVISION')
    require(tx.get('transaction_identity')==identity({k:v for k,v in tx.items() if k!='transaction_identity'}),'DELTA_TRANSACTION_TAMPERED')
    require(tx['implementation_identity']==implementation_identity(),'DELTA_SOURCE_CHANGED')
    require(tx['input_identity']==identity(plan) and tx['catalog_record_identity']==identity(catalog),'DELTA_INPUT_OR_CATALOG_CHANGED')
    if expected_source_binding is not None:require(tx['source_binding']==expected_source_binding,'DELTA_STALE_SOURCE_BINDING')
    if expected_slot is not None:require(tx['slot']==expected_slot,'DELTA_STALE_CORRECTION_SLOT')
    expected=bind(plan,catalog,tx['original_raw'],tx['validation'],slot=tx['slot'],source_binding=tx['source_binding'])
    require(expected==tx,'DELTA_STALE_OR_MISMATCHED_BASE')
    if request_binding is not None:require(request_binding==tx['expected_request_identity'],'DELTA_REQUEST_BINDING')
    return True

def apply(reply,plan,catalog,transaction,*,request_binding,expected_source_binding,expected_slot):
    require(expected_source_binding is not None and expected_slot is not None,'DELTA_CURRENT_CONTEXT_REQUIRED')
    tx=transaction;verify(plan,catalog,tx,request_binding=request_binding,expected_source_binding=expected_source_binding,expected_slot=expected_slot)
    e=Errors();parsed=e.decode(reply);fields(parsed,['reassign'],'$',e)
    updates=parsed.get('reassign') if type(parsed) is dict else None
    if type(updates) is not dict:e.add('TYPE','$.reassign','Object of explicit component-owner updates',type(updates).__name__)
    elif not e.items:
        for k,g in updates.items():
            p=path('$.reassign',k)
            if k not in plan['components']:e.add('UNKNOWN_COMPONENT',p,'Original component key',k)
            elif type(g) is not str or g not in labels(catalog):e.add('UNKNOWN_OWNER',p,labels(catalog),g)
            elif g==tx['base_mapping'][k]:e.add('NO_EFFECT_UPDATE',p,'A changed existing owner',g)
        if not updates:e.add('NO_EFFECT','$.reassign','At least one effective change while defects remain',{})
        elif all(k in tx['base_mapping'] and g==tx['base_mapping'][k] for k,g in updates.items()):
            e.add('NO_EFFECT','$.reassign','At least one effective change while defects remain',updates)
    receipt=dict(revision=TRANSACTION,transaction_identity=tx['transaction_identity'],slot=tx['slot'],request_identity=request_binding,
        original_raw_sha256=tx['original_raw_sha256'],raw_patch=reply,raw_patch_sha256=sha(reply.encode('utf-8') if type(reply) is str else reply),
        before_map_identity=tx['base_map_identity'],after_map_identity=None,effective_changes=[],changed_components=0,changed_entities=0,
        future_R2_movements_debited=0,atomic=True,publication='NO_PARTIAL_PUBLICATION',original_validation=deepcopy(tx['validation']))
    unambiguous_updates=type(updates) is dict and not any(x['code'] in ('STRICT_JSON','JSON_NESTING','DUPLICATE_OBJECT_KEY') for x in e.items)
    candidate=None;changes=[];post=None
    if unambiguous_updates:
        candidate={**tx['base_mapping'],**updates}
        changes=[dict(component=k,from_owner=tx['base_mapping'][k],to_owner=updates[k],entities=list(plan['components'][k]['entity_ids']),entity_mass=len(plan['components'][k]['entity_ids'])) for k in plan['components'] if k in updates and updates[k]!=tx['base_mapping'][k]]
        post=validate_assignment(raw(dict(assignment=candidate)).decode(),plan,catalog)
        receipt.update(post_validation=deepcopy(post),candidate_mapping=candidate,after_map_identity=identity(candidate),effective_changes=changes,
            changed_components=len(changes),changed_entities=sum(x['entity_mass'] for x in changes))
    if e.items:
        result=e.result(parsed,has_unique_complete_base=False,repair_kind='DELTA');result['repairable']=False
        receipt.update(status='REJECTED_PATCH',patch_errors=e.items)
        if not unambiguous_updates:receipt.update(post_validation=None,candidate_mapping=None,not_checked='Ambiguous/malformed patch cannot define a candidate')
    else:
        # Exactly the supplied updates, applied to a detached copy before any validation.
        result=post
        receipt.update(status='VALID_FINAL_ASSIGNMENT' if result.get('mechanically_valid') else 'REJECTED_FINAL_ASSIGNMENT',patch_errors=[],
            post_validation=deepcopy(result),candidate_mapping=candidate,after_map_identity=identity(candidate),effective_changes=changes,
            changed_components=len(changes),changed_entities=sum(x['entity_mass'] for x in changes))
        result.update(repairable=False,repair_kind='DELTA',initializer_changed_components=len(changes),initializer_changed_entities=receipt['changed_entities'],future_R2_movements_debited=0)
    require(identity(tx['base_mapping'])==tx['base_map_identity'],'DELTA_BASE_MUTATED')
    result.update(initializer_changed_components=receipt['changed_components'],initializer_changed_entities=receipt['changed_entities'],future_R2_movements_debited=0)
    result['patch_receipt']=receipt;return result
