"""Explicit prospective override; immutable publications and old profiles stay intact."""
import copy
from pathlib import Path
from va.common import read,raw,sha,exact,require
CONDITION='VA-B6-FIXED-K-CANDIDATE-SELECTION-1'
REVISION='fixed-k-members-first-v1'
PROFILE='b6-prospective-k12-consumption-v1'
ROOT_ID='va-b6-k12-candidates-1730-v1'
NAMES=['jpetstore','plants','acemair']
KS=list(range(3,13))
ORDER=[(n,k) for n in NAMES for k in KS]

def effective(e,descriptor):
    e=copy.deepcopy(e);base=copy.deepcopy(e['constraints'])
    e['constraints']={**base,'k_min':3,'k_max':12}
    p=dict(version=PROFILE,condition=CONDITION,descriptor_sha256=sha(Path(descriptor).read_bytes()),input_id=e['input_id'],
        source_constraints=base,effective_constraints=e['constraints'],override=dict(k_max=12),publication_rewritten=False,
        scope='Prospective B6 initialization/data-only P0 consumption; NOT downstream R2 capacity qualification')
    p['profile_sha256']=sha(raw(p));e['consumption_profile']=p;return e

def check(e,k):
    p=e['consumption_profile'];require(p['version']==PROFILE and p['condition']==CONDITION,'K12_PROFILE')
    require(p['profile_sha256']==sha(raw({a:b for a,b in p.items() if a!='profile_sha256'})),'K12_PROFILE_HASH')
    require(p['effective_constraints']==e['constraints']=={**p['source_constraints'],'k_min':3,'k_max':12} and p['override']==dict(k_max=12),'K12_ONLY_COUNT_OVERRIDE')
    require(type(k) is int and k in KS,'K12_COUNT')

def prepare(descriptor,study,init_state,spec,*,runtime_root=None,protocol=None):
    from va.quality import prepare as real_prepare
    from .protocol import decoded_final,validate
    if protocol is not None:decoded_final,validate=protocol.decoded_final,protocol.validate
    from va.common import decode
    e=read(Path(study)/'initializer/evidence.json');check(e,spec['fixed_k'])
    require(e['consumption_profile']['descriptor_sha256']==sha(Path(descriptor).read_bytes()),'K12_IMMUTABLE_DESCRIPTOR')
    require(spec['k_min']==3 and spec['k_max']==12 and init_state['chosen_k']==spec['fixed_k'],'K12_CONSUMER_COUNT')
    decision=init_state['P0'];row=init_state['calls'][decision['map_response_ordinal']-1];value=decode(row['raw_response'])
    require(not validate(value,e,spec['fixed_k']),'K12_FINAL_HOST_VALIDITY')
    decoded=decoded_final(value,e,spec['fixed_k'])
    require(decoded['owners']==decision['owners'],'K12_PRECONSUMER_EXACT_OWNERS')
    exact(Path(study)/'CONSUMPTION_PROFILE.json',e['consumption_profile'])
    p0=real_prepare(descriptor,study,init_state,spec,runtime_root=runtime_root)
    require(p0['k']==spec['fixed_k'] and {x['entity_id']:x['service_id'] for x in p0['validated_state']['assignments']}=={x['entity_id']:x['service_id'] for x in decision['assignment']},'K12_REAL_CONSUMER_EXACT')
    exact(Path(study)/'CONSUMPTION_BINDING.json',dict(profile=e['consumption_profile'],P0_record_hash=p0['record_hash'],state_id=p0['validated_state']['state_id'],R2_qualified=False))
    return p0
