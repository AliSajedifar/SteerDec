"""Verify retained inputs using producer byte conventions. No feature or K inference."""
from global_k54.common import read, digest, sha, require

OBJECTS = {
    'SOURCE_FEATURES': 'source_features_sha256', 'SOURCE_PROJECTION': 'projection_sha256',
    'IDENTIFIER_POOL': 'identifier_pool_sha256', 'VOCABULARY': 'vocabulary_sha256',
    'CAPSULES': 'capsules_sha256', 'SOURCE_CALIBRATION': 'calibration_sha256',
}


def source_objects(work, source, provenance=None):
    objects = {name: read(work/(name + '.json')) for name in OBJECTS}
    hashes = {name: digest(value) for name, value in objects.items()}
    require(hashes == read(work/'SOURCE_RECEIPT.json')['objects'] and
            hashes['SOURCE_FEATURES'] == digest(source), 'SOURCE_OBJECT_BINDING')
    if provenance is not None:
        require(all(provenance[field] == hashes[name] for name, field in OBJECTS.items()),
                'SOURCE_OBJECT_FREEZE_CHANGED')
    calibration = objects['SOURCE_CALIBRATION']
    require(calibration['source_features_sha256'] == digest(source) and
            calibration['vocabulary_sha256'] == hashes['VOCABULARY'], 'SOURCE_CALIBRATION_CHANGED')
    return objects


def matrix(path, n, info):
    import numpy as np
    # The producer hashes array bytes in C order, excluding the .npy header.
    with path.open('rb') as stream:
        array = np.load(stream, allow_pickle=False)
        require(isinstance(array, np.ndarray) and array.dtype == np.dtype('float64') and
                array.shape == (n, n) and not stream.read(1) and
                info['shape'] == [n, n] and info['dtype'] == 'float64' and
                info['sha256'] == sha(array.tobytes()), 'SEALED_MATRIX_CHANGED:' + path.name)
    return array


def prepared_pair(work, source, objects, terms):
    from global_k58.profile import DISPLAY
    import numpy as np
    calibration = objects['SOURCE_CALIBRATION']
    prepared = read(work/'PREPARED_A.json')
    features = prepared['features']
    n = source['N']
    profile = read(work/'K_PROFILE.json')
    receipt = read(work/'K_PROFILE_RECEIPT.json')
    a = matrix(work/'PREPARED_A.npy', n, features['A'])
    ah = features['A']['sha256']
    require(prepared['K_independent'] is True and
            prepared['source_features_sha256'] == receipt['source_features_sha256'] == digest(source) and
            prepared['term_decisions_sha256'] == receipt['term_decisions_sha256'] == digest(terms) and
            prepared['canonical_source_order_sha256'] == receipt['canonical_source_order_sha256'] ==
            digest(source['type_ids']) and features['calibration_sha256'] == digest(calibration) and
            features['selected_terms_sha256'] == digest({h: t['terms'] for h, t in terms.items()}),
            'PREPARED_FEATURE_PROVENANCE')
    rows = objects['IDENTIFIER_POOL']['rows']
    mapping = [dict(index=i, source_id=r['type_id'], TYPE=r['TYPE'], exact_name=r['type_name'])
               for i, r in enumerate(rows)]
    spectrum = receipt['spectrum']
    require(receipt['profile_sha256'] == digest(profile) and
            ah == receipt['A_sha256'] == spectrum['A_sha256'] and
            spectrum['A_shape'] == [n, n] and spectrum['A_dtype'] == 'float64' and
            receipt['TYPE_coverage'] == dict(N=n, rows=n, indices_complete=True) and
            receipt['report_only_mapping'] == mapping and [r['type_id'] for r in rows] == source['type_ids'] and
            [r[:3] for r in profile['TYPE_rows']] ==
            [[i, r['type_name'], terms[r['TYPE']]['terms']] for i, r in enumerate(rows)], 'K_PROFILE_BINDING')
    prefix = profile['header']['spectrum']['raw_eigenvalue_prefix']
    require(receipt['display_policy'] == DISPLAY and
            spectrum['raw_prefix_dtype'] == 'float64' and
            spectrum['raw_prefix_sha256'] == sha(np.asarray(prefix, dtype='float64').tobytes()) and
            spectrum['A_modified'] is False and spectrum['eigenvectors_computed'] is False,
            'K_SPECTRUM_RECEIPT_CHANGED')
    return a, prepared, profile, receipt


def retained(work, source, decision, *, baseline=None, seal=None, provenance=None):
    objects = source_objects(work, source, provenance)
    calibration = objects['SOURCE_CALIBRATION']
    terms = read(work/'TERM_DECISIONS.json')
    a, prepared, profile, receipt = prepared_pair(work, source, objects, terms)
    features = prepared['features']
    matrix(work/'L0.npy', source['N'], calibration['L_source'])
    ah, lh = features['A']['sha256'], calibration['L_source']['sha256']
    construction = read(work/'CONSTRUCTION_RECEIPT.json')
    if baseline is None:
        require(decision['A_sha256'] == ah and decision['profile_sha256'] == digest(profile) and
                construction['fixed_q_sha256'] == sha(a.sum(axis=1).tobytes()), 'CONSTRAINED_INPUT_BINDING')
    else:
        packages = [r['package'] if isinstance(r['package'], str) and r['package'] else None
                    for r in source['semantic']]
        require(ah == baseline['A_sha256'] == seal['A_sha256'] and
                lh == baseline['L0_sha256'] == seal['L0_sha256'] == construction['L0_sha256'] and
                baseline['vocabulary_sha256'] == calibration['vocabulary_sha256'] and
                baseline['D_sha256'] == source['D_sha256'] and
                baseline['package_mapping_sha256'] == construction['package_mapping_sha256'] == digest(packages) and
                construction['package_mapping'] == packages and construction['features'] == features and
                construction['A_prepared_before_K'] is True and construction['A_recomputed_after_K'] is False and
                construction['feature_seconds'] == prepared['seconds'] and
                construction['prepared_A_sha256'] == decision['prepared_A_sha256'] == digest(prepared) and
                decision['source_features_sha256'] == digest(source) and
                decision['K_profile_sha256'] == digest(profile) and decision['origin'] == baseline['K_origin'],
                'MAKER_RETAINED_INPUT_BINDING')
    return dict(prepared_sha256=digest(prepared), profile_sha256=digest(profile),
                profile_receipt_sha256=digest(receipt), A_sha256=ah, L0_sha256=lh)
