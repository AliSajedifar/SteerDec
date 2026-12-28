"""Two narrow helpers over frozen authentication and the standard route."""
from pathlib import Path
from fractions import Fraction
import os, subprocess, sys, json
from bundle_runtime import HERE, production, atomic_create, need, ref, sha
import presentation


def inspect_composite(composite, producer):
    production(producer)
    done = subprocess.run([sys.executable, '-B', str(HERE/'production_worker.py'), producer, str(Path(composite).resolve())],
        text=True, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    need(done.returncode == 0, 'PRODUCTION_AUTHENTICATION_FAILED:' + done.stderr[-8000:])
    verified = json.loads(done.stdout)
    for name, item in verified['evidence'].items():
        need(sha(item['path']) == item['sha256'], 'COMPOSITE_CHANGED_AFTER_VERIFICATION:' + name)
    return verified


def maker_parent(descriptor, baseline, out, run_id):
    import user_intent_adapter as a
    import optimizer_partition as p
    import user_intent_state as s
    with s.validation_scope():
        a.make_maker_manifest(Path(descriptor), Path(baseline), Path(out), run_id)
        return p.summary(a.load_parent(out))


def original_observations(verified):
    return {key:verified[key] for key in ('original_status', 'secondary_failure', 'wrapper_timing')}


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
        report_conflict=verified['report_conflict'], original_evidence={k:ref(v['path'], receipt) for k,v in verified['evidence'].items()},
        producing_release=producer, **original_observations(verified), evidence_root_identity=verified['evidence_root_identity'], verification=verified['native_verification'],
        endpoint_state_id=verified['endpoint_state_id'], Q_exact=verified['Q_exact'], scientific_closure=verified['closure'],
        attribution='NEW_STANDARD_ROOT_AT_IMPORTED_ENDPOINT; earlier production history linked only by this receipt',
        new_model_calls=0)
    atomic_create(receipt, value)
    return dict(status='EXPORTED_ADMITTED_RELOADED', partition=str(out), receipt=str(receipt), root=p.summary(parent),
                new_model_calls=0, delivery_complete=False, **original_observations(verified))


def ordinary_report(composite, producer, out):
    verified = inspect_composite(composite, producer); out = Path(out).resolve()
    files = verified['evidence']
    original = files.get('results')
    if verified['report_conflict']:
        print(json.dumps(dict(status='ORDINARY_REPORT_CONFLICT', detail=verified['report_conflict'],
              scientific_endpoint_complete=True, scientifically_closed=True, report_complete=False,
              endpoint_seal=files['endpoint_seal'], closure=verified['closure'],
              original_invocation=verified['original_usage'].get('invocation'), new_model_calls=0,
              recovery='Restore the matching original evidence before repeating ordinary-report.')), flush=True)
        raise ValueError(verified['report_conflict'])
    value = dict(schema=presentation.VERSION, scope='ORDINARY_COMPOSITE_POSTSEAL_DERIVED_REPORT',
        original_report=ref(original['path'],out) if original else None,
        observed_originals=verified['observed_originals'],
        evidence={k:ref(v['path'],out) for k,v in verified['evidence'].items()},
        before=verified['initial_official'], after=verified['endpoint_official'],
        deltas={k:presentation.metric(k,verified['initial_official'][k],verified['endpoint_official'][k]) for k in presentation.METRICS},
        Q=dict(before=verified['initial_Q_exact'],after=verified['Q_exact'],signed=str(Fraction(verified['Q_exact'])-Fraction(verified['initial_Q_exact']))),
        **original_observations(verified), original_usage=verified['original_usage'],
        scientific_endpoint_complete=True, scientifically_closed=True,
        report_complete=True, native=verified['native'], new_model_calls=0, delivery_complete=False)
    try:
        atomic_create(out,value)
    except Exception as exc:
        print(json.dumps(dict(status='ORDINARY_REPORT_PUBLICATION_FAILED', detail=str(exc),
              scientific_endpoint_complete=True, scientifically_closed=True, report_complete=False,
              endpoint_seal=files['endpoint_seal'], closure=verified['closure'],
              original_invocation=verified['original_usage'].get('invocation'), new_model_calls=0,
              recovery='Repeat ordinary-report with a fresh destination.')), flush=True)
        raise
    return dict(status='DERIVED_REPORT_COMPLETE',path=str(out),new_model_calls=0,
                observed_originals=verified['observed_originals'],
                **original_observations(verified), scientific_endpoint_complete=True,
                scientifically_closed=True, report_complete=True, delivery_complete=False)
