"""Explicit offline saved-response import; no provider or initializer entry."""
import time
from .common import read,raw,sha,decode,require,exact
from .initializer import validate_catalog,validate_map,apply_delta,complete_base
def import_responses(path,root,evidence,spec):
    require(path is not None,'REPLAY_REQUIRES_EXPLICIT_SAVED_RESPONSE_RECORD')
    record=read(path)
    require(record['schema']=='va-saved-responses-v1' and record['input_id']==spec['input_id'] and
        record['evidence_sha256']==sha(raw(evidence)),'REPLAY_SOURCE_IDENTITY')
    catalog=decode(record['catalog_raw']);require(not validate_catalog(catalog),'INVALID_SAVED_CATALOG')
    base=decode(record['map_raw']);delta=record.get('delta_raw');final=apply_delta(decode(delta),base,evidence,catalog) if delta else base
    require(not validate_map(final,evidence,catalog),'INVALID_SAVED_REPLAY_RESULT')
    assignment=[dict(entity_id=e,service_id=final['owners'][k]) for k,ids in evidence['component_entities'].items() for e in ids]
    decision=dict(catalog=catalog,assignment=assignment,chosen_k=catalog['k'],owners=final['owners'],
        source='SAVED_MODEL_RESPONSE_REPLAY_NOOP_TOLERANT_V1',map_response_ordinal=3 if delta else 2,
        map_response_sha256=sha((delta or record['map_raw']).encode()),evidence_sha256=sha(raw(evidence)),
        transformation='Atomic replay of all explicit saved model values; no new initializer calls',lineage=dict(raw_saved_record=record))
    exact(root/'MODEL_DECISION.json',decision)
    seal_path=root/'MODEL_SEAL.json';seal=read(seal_path) if seal_path.exists() else dict(decision_sha256=sha(raw(decision)),sealed_at=time.time(),metric_scoring_started=False,R2_dispatch_started=False)
    require(seal['decision_sha256']==sha(raw(decision)),'REPLAY_SEAL_CHANGED');exact(seal_path,seal)
    init=dict(version='va-explicit-replay-v1',status='SEALED',P0=decision,chosen_k=catalog['k'],seal=seal,calls=[],
        historical_calls=record.get('historical_costs'),new_initializer_calls=0)
    exact(root/'INIT.json',init);exact(root/'evidence.json',evidence);return init
