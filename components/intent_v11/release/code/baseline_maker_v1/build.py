"""Thin fresh-input build/export wrapper; unchanged Task62 constructor."""
import time
import numpy as np
from global_k54.affinity import validate
from global_k57.features import calibrate
from global_k62.construct import construct
from .common import *
from .handoff import make as make_handoff
def build(source, vocabulary, calibration, terms, k, directory, config_hash, a, features, feature_seconds):
    directory = Path(directory)
    require(read(directory/'K_DECISION.json') == k and read(directory/'TERM_DECISIONS.json') == terms, 'PERSISTED_DECISIONS_REQUIRED')
    require(not (directory/'CONSTRUCTION_INTENT.json').exists(), 'INTERRUPTED_CONSTRUCTION_INSPECTION_REQUIRED')
    save(directory/'CONSTRUCTION_INTENT.json', dict(started_UTC=now(), K_decision_sha256=digest(k), term_decisions_sha256=digest(terms), calibration_sha256=digest(calibration), config_sha256=config_hash))
    tick = time.perf_counter()
    prepared = read(directory/'PREPARED_A.json')
    a_hash = sha(a.tobytes())
    require(a_hash == prepared['features']['A']['sha256'] == features['A']['sha256'], 'CONSTRUCT_EXACT_PRE_K_A')
    recovery_tick = time.perf_counter()
    _, l0, recovered = calibrate(source, vocabulary)
    require(recovered == calibration and sha(l0.tobytes()) == calibration['L_source']['sha256'], 'EXACT_SOURCE_L0')
    recovery_seconds = time.perf_counter() - recovery_tick
    packages = [r['package'] if isinstance(r['package'],str) and r['package'] else None for r in source['semantic']]
    require([r['type_id'] for r in source['semantic']] == source['type_ids'], 'PACKAGE_SOURCE_ORDER')
    np.save(directory/'L0.npy',l0,allow_pickle=False)
    final, trace = construct(a, k['chosen_K'], l0, packages)
    require(sha(a.tobytes()) == a_hash, 'A_UNCHANGED')
    sizes = validate(final, source['N'])
    code_hashes = {p.name:sha(p.read_bytes()) for p in sorted(Path(__file__).parent.glob('*.py'))}
    receipt = dict(version=VERSION, features=features, feature_seconds=feature_seconds, prepared_A_sha256=digest(prepared),
                   A_prepared_before_K=True, A_recomputed_after_K=False, L0_sha256=sha(l0.tobytes()), L0_recovered_by_unchanged_calibrate=True,
                   L0_recovery_seconds=recovery_seconds, package_mapping=packages, package_mapping_sha256=digest(packages),
                   package_provenance='Authenticated source.semantic.package from exact PACKAGE declaration records in global_k54.source.prepare',
                   construction=trace, constructor_executions=1, refinement_executions=1 if len(trace['active_TYPE_indices'])>=k['chosen_K'] else 0,
                   final_baselines=1, alternative_candidates=0, official_metric_evaluations=0, code_sha256=code_hashes,
                   total_seconds=time.perf_counter()-tick, completed_UTC=now())
    bindings = dict(version=VERSION, constructor_origin='TASK62_FIXED_K_MODULARITY_CONTINUATION_V1', constructor_sha256=sha((Path(__file__).parent.parent/'global_k62/construct.py').read_bytes()), model_identity_sha256=digest(read(directory.parent/'MODEL_IDENTITY.json')), source_preparation_id=source['input_id'], source_features_sha256=digest(source), source_binding=source['source_binding'], descriptor_sha256=source['descriptor_sha256'],
                    D_sha256=source['D_sha256'], type_order_sha256=digest(source['type_ids']), method_config_sha256=config_hash, K_origin=k['origin'],
                    K_decision_sha256=digest(k), term_decisions_sha256=digest(terms), calibration_sha256=digest(calibration), vocabulary_sha256=digest(vocabulary),
                    A_sha256=a_hash, L0_sha256=sha(l0.tobytes()), package_mapping_sha256=digest(packages), code_sha256=code_hashes,
                    construction_receipt_sha256=digest(receipt), export_status='SCHEMA_AND_ASSIGNMENT_VALIDATED', consumer_validation_status='NOT_RUN')
    baseline = dict(**bindings, N=source['N'], type_order=source['type_ids'], canonical_assignment=final, canonical_partition_hash=digest(final),
                    chosen_K=k['chosen_K'], occupied_K=len(sizes), sizes=sorted(sizes), sizes_in_service_order=sizes, completed_UTC=now())
    export = dict(**bindings, type_order=source['type_ids'], assignment=[dict(entity_id=t,service_id=f'S{final[i]+1:02d}') for i,t in enumerate(source['type_ids'])],
                  services=[dict(id=f'S{i+1:02d}',name=f'Service {i+1:02d}',TYPE_count=n) for i,n in enumerate(sizes)],
                  chosen_K=k['chosen_K'], occupied_K=len(sizes), canonical_partition_hash=digest(final))
    handoff, validation = make_handoff(baseline,bindings)
    export.update(configuration=handoff['configuration'],service_counts=handoff['service_counts'],N=source['N'],validation_status=validation['status'])
    save(directory/'CONSUMER_HANDOFF.json',handoff)
    save(directory/'EXPORT_VALIDATION.json',validation)
    save(directory/'CONSTRUCTION_RECEIPT.json',receipt)
    save(directory/'BASELINE.json',baseline)
    save(directory/'BASELINE_EXPORT.json',export)
    seal = dict(status='SEALED_BEFORE_EVALUATION', sealed_UTC=now(), baseline_sha256=digest(baseline), export_sha256=digest(export), construction_sha256=digest(receipt),
                K_decision_sha256=digest(k), term_decisions_sha256=digest(terms), calibration_sha256=digest(calibration), source_features_sha256=digest(source),
                A_sha256=a_hash, L0_sha256=sha(l0.tobytes()), code_sha256=code_hashes, canonical_partition_hash=digest(final), official_metrics_computed=False)
    seal.update(handoff_sha256=digest(handoff),validation_sha256=digest(validation),method_version=VERSION,constructor_origin='TASK62_FIXED_K_MODULARITY_CONTINUATION_V1')
    save(directory/'FINAL_SEAL.json',seal)
    return baseline,seal
