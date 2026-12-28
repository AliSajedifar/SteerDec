"""Authenticated initial observations; validation only, no baseline re-evaluation."""
import json
from .common import read,sha,require
from .metric_cache import validate_cached
from steerdec.postrun_evaluation import EvaluationView
from steerdec.v3_turbomq import canonical_json
def records(source):
 return [json.loads(l) for l in (source/'pair_data/P0.jsonl').read_bytes().splitlines()]
def check_manifest(m,source):
 rr=records(source)
 require([r['project'] for r in rr]==m['project_order'],'Descriptor P0 order')
 require([a['project'] for a in m['arms']]==m['project_order'] and len(m['arms'])==1 and all(a['arm']=='B4' for a in m['arms']),'Descriptor single model arm')
 require(m['maximum_new_project_starts']==45,'B6 budget ceiling')
 require(sha((source/'pair_data/METRICS.jsonl').read_bytes())==m['initial_metrics_sha256'],'B6 initial metric seal')
 require(sha((source/'pair_data/OBSERVATION_RECEIPT.json').read_bytes())==m['observation_receipt_sha256'],'B6 observation dependency seal')
 for a,r in zip(m['arms'],rr):
  require(a['state_id']==r['validated_state']['state_id'] and a['k']==r['k'] and a['record_hash']==r['record_hash'],'B6 P0 arm binding')
 return rr
def observation(m,row,artifact,source,role='B4'):
 if m.get('live_adapter') in ('STEERDEC_GENERIC_SINGLE_INPUT_V2', 'STEERDEC_USER_INTENT_V1'):
  if m['live_adapter'] == 'STEERDEC_GENERIC_SINGLE_INPUT_V2':
   from single_adapter import validate_authority, ORIGIN
   _, _, bound = validate_authority(m, source)
   origin = ORIGIN
  else:
   from user_intent_adapter import validate_authority
   parent, bound = validate_authority(m, source)
   origin = parent['kind']
  if role == 'FQN_K':
   return dict(status='UNAVAILABLE_NOT_REQUESTED', observation=None, Q=None)
  saved = read(source/'pair_data/METRICS.jsonl')
  require(role == 'B4' and artifact['snapshot'] == bound['snapshot'] and
          saved['state'] == bound['snapshot']['input']['original']['parent'] and
          saved['Q']['exact'] == bound['snapshot']['start']['parent_Q'], 'CURRENT_BIND_INITIAL_Q')
  return dict(status='LEGACY_OBSERVATION_NOT_REQUESTED', observation=None, Q=saved['Q'], role=role, origin=origin)
 metrics=[json.loads(l) for l in (source/'pair_data/METRICS.jsonl').read_bytes().splitlines()]
 matches=[r for r in metrics if r['project']==row['project'] and r['role']==role]
 if role=='FQN_K' and not matches:return dict(status='UNAVAILABLE_NOT_REQUESTED',observation=None,Q=None)
 require(len(matches)==1,'Exactly one initial role')
 r=matches[0]
 if m.get('comparison_role')=='BASELINE_MAKER_V1_P0':
  if m.get('live_adapter')=='P3_BASELINE_MAKER_LIVE_V1':
   from performance_p3.adapter import observation as maker_observation
  else:
   from task66.adapter import observation as maker_observation
  return maker_observation(m,row,artifact,source,role)
 if m.get('comparison_role')=='SEALED_B6_P0':
  from .sealed_b6 import registration
  path=source/'pair_data/SEALED_B6_REGISTRATION.json'
  require(sha(path.read_bytes())==m['sealed_registration_sha256'],'SEALED_B6_REGISTRATION_HASH')
  reg=registration(path);original=reg['records']['p0']['validated_state']
  require(r['origin']=='IMPORTED_SEALED_B6_P0_Q_ONLY' and r['observation'] is None and r['state']==original
          and artifact['snapshot']==reg['records']['consumer']['bound']['snapshot'],'SEALED_B6_ORIGINAL_SNAPSHOT')
  require(r['Q']['exact']==artifact['snapshot']['start']['parent_Q'],'SEALED_B6_IMPORTED_Q')
  return dict(status='LEGACY_OBSERVATION_NOT_REQUESTED',observation=None,Q=r['Q'],role=role,
              external_evaluation_id=reg['records']['payload']['evaluation_id'])
 if m.get('comparison_role')=='CPU_STRUCTURAL':
  from va_core_r2.contract import packet
  p=packet(row['project']);require(m['run_spec']['P0_sha256']==p['selection']['P0_sha256'],'STRUCTURAL_INITIAL_BINDING')
  require(r['origin']=='IMPORTED_CPU_STRUCTURAL_P0_Q_ONLY' and r['observation'] is None and r['state']==p['P0']['validated_state'],'NO_RENAMED_LEGACY_METRICS')
  require(r['Q']['exact']==artifact['snapshot']['start']['parent_Q'],'STRUCTURAL_IMPORTED_Q')
  return dict(status='LEGACY_OBSERVATION_NOT_REQUESTED',observation=None,Q=r['Q'],role=role,
              external_evaluation_id=p['cached_external_evaluation']['evaluation_id'])
 if r['status']!='VALID':return dict(status='UNAVAILABLE_INVALID_CONTROL',detail=r)
 view=artifact['metric_view'];state=r['state']
 if role=='B4':require(state==artifact['snapshot']['input']['original']['parent'] and r['configuration']==view['configuration'],'B6 exact metric P0')
 ev=EvaluationView(view['preparation_id'],canonical_json(r['configuration']),None if view['calls'] is None else tuple(map(tuple,view['calls'])),canonical_json(view['binding']),canonical_json(view['coverage']['enriched']))
 require(ev.identity==r['metric_view_id'],'B6 observation view')
 impl={n:sha((source/'steerdec'/n).read_bytes()) for n in ['postrun_evaluation.py','pilot_replication.py','pilot_contracts.py']}
 receipt=read(source/'pair_data/OBSERVATION_RECEIPT.json')
 for n,h in impl.items():
  require(any(p.replace(chr(92),'/').endswith('/steerdec/'+n) and saved==h for p,saved in receipt['imported_dependencies'].items()),'B6 observer implementation '+n)
 identity=dict(state_id=state['state_id'],view_id=ev.identity,implementation=impl)
 value=dict(binding=identity,observation=r['observation'],origin='AUTHENTICATED_PREPARATION_INITIAL_OBSERVATION',observation_id=r['observation_id'],observed_at=r['observed_at'],Q=r['Q'],role=role)
 return validate_cached(value,identity,ev,state)
