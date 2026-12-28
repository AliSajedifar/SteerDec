"""Two narrow helpers over frozen authentication and the standard route."""
from pathlib import Path
from fractions import Fraction
import os, subprocess, sys, math
from bundle_runtime import HERE, production, atomic_create, need, read, ref
import presentation


def inspect_composite(composite, producer):
    production(producer)
    done = subprocess.run([sys.executable, '-B', str(HERE/'production_worker.py'), producer, str(Path(composite).resolve())],
        text=True, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    need(done.returncode == 0, 'PRODUCTION_AUTHENTICATION_FAILED:' + done.stderr[-8000:])
    import json
    return json.loads(done.stdout)


def maker_parent(descriptor, baseline, out, run_id):
    import user_intent_adapter as a
    import optimizer_partition as p
    import user_intent_state as s
    with s.validation_scope():
        a.make_maker_manifest(Path(descriptor), Path(baseline), Path(out), run_id)
        return p.summary(a.load_parent(out))


def export_composite(composite, producer, out, receipt, admission):
    import optimizer_partition as p
    import user_intent_adapter as a
    from steerdec.user_intent import empty_rules
    verified = inspect_composite(composite, producer)
    out, receipt, admission = Path(out).resolve(), Path(receipt).resolve(), Path(admission).resolve()
    need(out != receipt and not out.exists() and not receipt.exists() and not admission.exists(), 'FRESH_EXPORT_DESTINATIONS_REQUIRED')
    auth = p.authenticate_source(verified['descriptor'])
    payload = dict(schema_version=p.VERSION, project=p.project_identity(auth),
        services=[dict(id=sid, name=sid, entities=[e for e in auth['type_order'] if verified['assignment'][e] == sid]) for sid in verified['services']],
        constraints=empty_rules(), producer=dict(name='SteerDec production composite endpoint', version='2'))
    normalized = p.normalize(payload, auth)
    need(normalized['assignment'] == verified['assignment'], 'EXPORT_ENDPOINT_OWNERS_MISMATCH')
    atomic_create(out, payload)
    parent = p.admit(verified['descriptor'], out, admission)
    # A fresh scope forces full reload of the newly admitted root.
    parent = a.load_parent(parent['path'])
    p.payload_agrees(normalized, parent)
    need(Fraction(parent['Q_exact']) == Fraction(verified['Q_exact']) and parent['rules'] == empty_rules(), 'EXPORTED_NATIVE_Q_OR_RULE_MISMATCH')
    value = dict(schema='steerdec-production-endpoint-export-v2', partition=ref(out, receipt), standard_root=ref(parent['path'], receipt),
        original_evidence={k:ref(v['path'], receipt) for k,v in verified['evidence'].items()},
        producing_release=producer, original_status=verified['original_status'], evidence_root_identity=verified['evidence_root_identity'], verification=verified['native_verification'],
        endpoint_state_id=verified['endpoint_state_id'], Q_exact=verified['Q_exact'], scientific_closure=verified['closure'],
        attribution='NEW_STANDARD_ROOT_AT_IMPORTED_ENDPOINT; earlier production history linked only by this receipt',
        new_model_calls=0)
    atomic_create(receipt, value)
    return dict(status='EXPORTED_ADMITTED_RELOADED', partition=str(out), receipt=str(receipt), root=p.summary(parent),
                new_model_calls=0, delivery_complete=False, original_status=verified['original_status'])


def ordinary_report(composite, producer, out):
    verified = inspect_composite(composite, producer); out = Path(out).resolve()
    original = Path(composite)/'report/RUN_RESULTS.json'
    if original.exists():
        saved = read(original)
        for field in ('initial_official','endpoint_official'):
            observation=saved[field].get('evaluation_seconds')
            need(observation is None or (type(observation) in (int,float) and math.isfinite(observation) and observation>=0), 'CORRUPT_ORDINARY_EVALUATION_TIMING')
            verified[field]['evaluation_seconds']=observation
        for field, expected in dict(initial_official=verified['initial_official'], endpoint_official=verified['endpoint_official'],
            baseline_ownership=verified['baseline_assignment'], endpoint_ownership=verified['endpoint_assignments'], native=verified['native']).items():
            if field in ('initial_official','endpoint_official') and producer in ('production_v1','previous_production'):
                expected = dict(expected, runtime_stage='COLAB_CPU_OFFICIAL_EVALUATOR')
                expected.pop('metric_status')
            need(saved.get(field) == expected, 'CONFLICTING_ORDINARY_REPORT:' + field)
        need(saved['Q']['initial']['exact'] == verified['initial_Q_exact'] and saved['Q']['endpoint']['exact'] == verified['Q_exact'], 'CONFLICTING_ORDINARY_Q')
    else:
        for field in ('initial_official','endpoint_official'):verified[field]['evaluation_seconds']=None
    value = dict(schema=presentation.VERSION, scope='ORDINARY_COMPOSITE_POSTSEAL_DERIVED_REPORT',
        original_report=ref(original,out) if original.exists() else None,
        evidence={k:ref(v['path'],out) for k,v in verified['evidence'].items()},
        before=verified['initial_official'], after=verified['endpoint_official'],
        deltas={k:presentation.metric(k,verified['initial_official'][k],verified['endpoint_official'][k]) for k in presentation.METRICS},
        Q=dict(before=verified['initial_Q_exact'],after=verified['Q_exact'],signed=str(Fraction(verified['Q_exact'])-Fraction(verified['initial_Q_exact']))),
        original_status=verified['original_status'], original_usage=verified['original_usage'],
        scientific_endpoint_complete=True, scientifically_closed=True,
        report_complete=True, native=verified['native'], new_model_calls=0, original_timing='See unchanged composite evidence', delivery_complete=False)
    atomic_create(out,value)
    return dict(status='DERIVED_REPORT_COMPLETE',path=str(out),new_model_calls=0,
                original_status=verified['original_status'], scientific_endpoint_complete=True,
                scientifically_closed=True, report_complete=True, delivery_complete=False)
