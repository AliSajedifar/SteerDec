"""Tie a fresh checkout to its retained raw records without reopening Git on replay."""
from pathlib import Path

from global_k54.common import read, digest, require, sha
from prepared_input import admit, check_features, pair
from release_view import marker, raw_contract, classpath_names


def checksum(path):
    return sha(Path(path).read_bytes())


def checkout(plan):
    return dict(checkout=plan['declared_checkout'], repository_key=plan['repository_key'],
                commit=plan['expected_commit'], tree=plan['expected_tree'])


def verify_checkout(plan, cfg):
    expected = checkout(plan)
    require(all(cfg[key] == value for key, value in expected.items()), 'CHECKOUT_PLAN_MISMATCH')
    return expected


def verify_package(out, cfg):
    """These files belong to the completed preparation, including its exact source package."""
    package = read(out/'native-analysis/analysis-package.json')
    canonical = (out/'native-analysis'/package['canonical_bundle']).resolve(strict=True)
    require(canonical.is_relative_to((out/'native-analysis').resolve()), 'CANONICAL_BUNDLE_PATH')
    snapshot = read(out/'intake/subject-content-manifest.json')
    authority = read(out/'authority.yaml')
    repo = authority['subject_repository']
    require(cfg['commit'] == snapshot['commit'] == repo['commit'] == package['subject_commit'] and
            cfg['tree'] == snapshot['gitTree'] == repo['git_tree'] == package['subject_git_tree'] and
            cfg['repository_key'] == repo['repository_key'] and
            cfg['checkout'] == authority['environment']['controlled_paths']['checkout_root'] and
            snapshot['snapshotId'] == repo['content_manifest']['snapshot_id'] and
            snapshot['contentManifestHash'] == repo['content_manifest']['semantic_hash'],
            'PARSER_CHECKOUT_MISMATCH')
    return package, canonical


def preparation(out, plan, descriptor, *, expected=None):
    """Run after prepare, before baseline and again at native registration/readback."""
    folder = Path(out).resolve()/'preparation'
    status = read(folder/'INTEGRATION_STATUS.json')
    freeze = read(folder/'PREPARATION_FREEZE.json')
    prepared = read(folder/'INPUT_PREPARATION.json')
    cfg = read(folder/'intake-config.json')
    require(cfg == freeze['checkout'] == prepared['checkout'] and
            freeze['version'] == 'STEERDEC_RAW_INTAKE_V2' and
            freeze['intake_manifest_sha256'] == checksum(marker('workflow_intake')) and
            freeze['retained_manifest_sha256'] == checksum(marker('intake')) and
            freeze['kit_sha256'] == raw_contract()['asset_manifest_sha256'] and
            freeze['classpath_members'] == classpath_names(raw_contract()),
            'PREPARATION_FREEZE_MISMATCH')
    source = verify_checkout(plan, cfg)
    package, canonical = verify_package(folder, cfg)
    descriptor = Path(descriptor).resolve()
    require(status['status'] == 'PREPARED' and prepared['status'] == 'RAW_CHECKOUT_PREPARED' and
            prepared['parser_executed'] is True and prepared['native_package'] == package and
            descriptor.is_relative_to(folder) and
            descriptor == Path(status['descriptor']).resolve() == Path(prepared['descriptor']).resolve(),
            'FRESH_DESCRIPTOR_OR_PACKAGE_MISMATCH')
    bundle = admit(descriptor, expected=pair(status))
    binding = bundle['d']['scientific_binding']
    require(binding['subject'] == 'current_monolith' and
            binding['commit'] == source['commit'] and binding['tree'] == source['tree'] and
            binding['canonical_sha256'] == checksum(canonical) and
            prepared['source_identity']['sha256'] == checksum(folder/'intake/subject-content-manifest.json') and
            prepared['descriptor_identity']['sha256'] == bundle['descriptor_sha256'] and
            pair(prepared['source_admission_receipt']) == pair(bundle) and
            status['accepted_input'] == dict(source=pair(bundle), scientific_binding=binding) and
            prepared['source_admission_receipt']['scientific_binding'] == binding, 'PREPARED_SCIENTIFIC_IDENTITY')
    files = ('PREPARATION_FREEZE.json', 'INPUT_PREPARATION.json', 'INTEGRATION_STATUS.json',
             'intake-config.json', 'authority.yaml', 'native-analysis/analysis-package.json',
             'intake/subject-content-manifest.json')
    value = dict(checkout=source, source=pair(bundle), scientific_binding=binding,
                 plan_sha256=digest(plan), preparation={name: checksum(folder/name) for name in files})
    if expected is not None:
        require(value == expected, 'PREPARATION_CHANGED_AFTER_ACCEPTANCE')
    return value


def verify_composite(plan, auth, evidence, status_path):
    out = Path(plan['output_namespace']).resolve()
    folder = out/'baseline_integration'
    require(Path(status_path).resolve() == folder/'INTEGRATION_STATUS.json' and
            auth['base'] == out/'baselines/current_monolith', 'COMPOSITE_SUBJECT_LOCATION')
    accepted = preparation(out, plan, auth['descriptor'], expected=evidence)
    require(read(out/'ACCEPTED_INPUT.json') == accepted and
            auth['method']['request']['prepared_input'] == accepted and
            auth['method']['source_inputs']['current_monolith']['source'] == accepted['source'],
            'COMPOSITE_PREPARATION_CHANGED')
    status = read(status_path)
    require(read(folder/'BASELINE_INPUT.json') == accepted, 'MISSING_BASELINE_INPUT_BINDING')
    prepared = read(folder/'INPUT_PREPARATION.json')
    require(status['accepted_input'] == accepted and pair(status) == accepted['source'] and
            auth['descriptor'] == Path(status['descriptor']).resolve() == Path(prepared['descriptor']).resolve() and
            prepared['status'] == 'PREPARED_INPUT' and prepared['parser_executed'] is False and
            prepared['descriptor_identity']['sha256'] == accepted['source']['descriptor_sha256'] and
            status['completion']['descriptor_sha256'] == accepted['source']['descriptor_sha256'],
            'BASELINE_INPUT_CHANGED')
    check_features(admit(auth['descriptor'], expected=accepted['source']), auth['f'],
                   prepared['source_admission_receipt'])
    return status
