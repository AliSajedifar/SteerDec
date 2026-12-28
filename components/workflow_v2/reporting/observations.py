"""Additive saved observations from authenticated native members and occurrences."""
from pathlib import Path
from bundle_runtime import HERE, PINS, atomic_create, need, read, ref, sha

VERSION = 'steerdec-saved-observations-v2'


def publish(from_state,out,*,calls_hint=None):
    from workflow_usage import native_observations, translation_usage, public_timing, original_invocation
    import user_intent_adapter as a
    import user_intent_state as s
    path=Path(from_state).resolve();destination=Path(out).resolve()/'OBSERVATIONS.v2.json'
    from workflow_operations import operation_lock
    with operation_lock(path.parent), s.validation_scope():
        final=a.load_parent(path)
        need(final['kind']==s.RESULT_ORIGIN,'VERIFIED_RESULT_STATE_REQUIRED')
        record=final['record']
        result_path=a.checked_reference(record['native_result'],path)
        archive=a.checked_reference(record['native_archive'],path)
        result=read(result_path)
        usage,timing,provenance=native_observations(result,archive,result_path.parent/'r2',record,calls_hint)
        edited = a.load_parent(a.checked_reference(record['edited_parent'], path), allow_own_active=True)
        selected = a.load_parent(a.checked_reference(record['selected_parent'], path))
        value=dict(schema=VERSION,result_state=ref(path,destination),
            identity={k:record[k] for k in ('revision_id','base_snapshot_id','producer_sha256','evidence_root_identity')},
            recorded_scientific_status=dict(result=result['status'],native_arm=result['arms'][0]['status'],closure=record['closure']),
            native_result=ref(result_path,destination),native_archive=ref(archive,destination),
            provenance=provenance,
            observations=dict(native_usage=usage,native_timings=timing,
                translation_usage=translation_usage(edited, selected),
                original_invocation=original_invocation(edited, usage),
                public_invocation_timing=public_timing(edited, usage)),
            reader=dict(feature_manifest_sha256=sha(HERE/'metadata/FEATURE_IDENTITIES.json'),
                pins_sha256=sha(HERE/'PINS.json'),standard_producer=PINS['dependencies']['standard']['sha256']),
            delivery_complete=False,new_calls=dict(model_calls=0,provider_setups=0,translations=0,native_episodes=0,candidate_scans=0))
        atomic_create(destination,value)
    return dict(status='OBSERVATION_SUPPLEMENT_COMPLETE',observation_report=str(destination),
        observation_report_sha256=sha(destination),result_state=str(path),revision_id=record['revision_id'],
        component_status={k:v['status'] for k,v in value['observations'].items()},
        delivery_complete=False,new_model_calls=0)
