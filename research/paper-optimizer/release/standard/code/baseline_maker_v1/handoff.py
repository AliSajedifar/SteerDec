"""Data-only validation against statically inspected PilotConfig/Assignment schema."""
from collections import Counter
from global_k54.affinity import canonical
from .common import *

def make(baseline,bindings):
 ids=baseline['type_order'];z=baseline['canonical_assignment'];k=baseline['chosen_K'];services=[f'S{i+1:02d}' for i in range(k)]
 configuration=dict(entity_ids=ids,service_ids=services,num_services=k,constraints=[])
 assignment=[dict(entity_id=t,service_id=services[z[i]]) for i,t in enumerate(ids)]
 counts=Counter(r['service_id'] for r in assignment)
 require(len(ids)==len(set(ids))==len(z)==baseline['N'],'EXACT_TYPE_COVERAGE')
 require(set(counts)==set(services) and min(counts.values())>0 and len(counts)==k,'OCCUPIED_K_AND_NO_EMPTY_SERVICE')
 handoff=dict(schema='BASELINE_MAKER_DATA_HANDOFF_V1',configuration=configuration,assignment=assignment,service_counts={s:counts[s] for s in services},N=len(ids),chosen_K=k,occupied_K=len(counts),canonical_partition_hash=digest(z),provenance=bindings,validation_status='SCHEMA_AND_ASSIGNMENT_VALIDATED',consumer_validation_status='NOT_RUN')
 decoded=json.loads(raw(handoff));rows=decoded['assignment'];require(len(rows)==len(ids) and len({r['entity_id'] for r in rows})==len(ids) and {r['entity_id'] for r in rows}==set(ids),'ROUNDTRIP_COVERAGE')
 owners={r['entity_id']:r['service_id'] for r in rows};roundtrip=canonical([services.index(owners[t]) for t in ids]);require(roundtrip==z,'LOSSLESS_CANONICAL_ASSIGNMENT_ROUNDTRIP')
 require([counts[s] for s in services]==baseline['sizes_in_service_order'],'SERVICE_COUNTS')
 return handoff,dict(status='SCHEMA_AND_ASSIGNMENT_VALIDATED',schema_inspected='steerdec.pilot_contracts.PilotConfig.from_dict and Assignment; prepared.parser_b.consumer.bind_partition data arguments',native_functions_called=False,roundtrip_partition_sha256=digest(roundtrip),coverage=len(rows),chosen_K=k,occupied_K=len(counts),consumer_validation_status='NOT_RUN')
