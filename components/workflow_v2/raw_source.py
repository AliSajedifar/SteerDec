"""Tie a fresh checkout to its retained raw records without reopening Git on replay."""
from pathlib import Path

from global_k54.common import read, digest, require, sha
from prepared_input import admit, check_features, pair, parser_digest, identity
from release_view import marker, raw_contract, classpath_names


def checksum(path):
    return sha(Path(path).read_bytes())


def checkout(plan):
    return dict(checkout=plan['declared_checkout'], repository_key=plan['repository_key'],
                commit=plan['expected_commit'], tree=plan['expected_tree'], roots=plan['roots'],
                exclusions=plan['exclusions'], build_descriptor=plan['build_descriptor'])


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
    require(authority['authority_seal']['payload_sha256'] ==
            parser_digest({k:v for k,v in authority.items() if k != 'authority_seal'}) and
            authority['authority_id'] == 'generic-source-intake-' + parser_digest(cfg)[:16] and
            Path(cfg['out']).resolve() == out.resolve(), 'PARSER_AUTHORITY_MISMATCH')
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
    contract = raw_contract()['members']
    require(freeze['adapter_pin'] == contract['ADAPTER_PIN.json'] and
            freeze['parser_pin'] == contract['PARSER_RUNTIME_LOCK.json'], 'PARSER_KIT_PIN_MISMATCH')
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
    implementation = read(descriptor.parent/'implementation-binding.json')
    renderer = read(descriptor.parent/'renderer-binding.json')
    require(implementation['members'] and all(contract.get('adapter/'+k) == v
            for k,v in implementation['members'].items()) and
            renderer['members'] == {n.removeprefix('renderer/'):v for n,v in contract.items()
                                    if n.startswith('renderer/')}, 'RAW_ADAPTER_BINDING')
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
    child = status['completion']
    receipt = child['subprocess_receipt']
    command = folder/'commands/04-baseline.json'
    require(Path(receipt['path']).resolve() == command and identity(command) == receipt['identity'] and
            read(command) == receipt['record'] and receipt['record']['returncode'] == 0 and
            child['run_id'] == 'current_monolith' and child['subject'] == auth['d']['subject_id'] and
            child['baseline_sha256'] == digest(auth['b']) and child['source_features_sha256'] == digest(auth['f']) and
            child['N'] == auth['b']['N'] and child['K'] == auth['b']['chosen_K'], 'MAKER_CHILD_EVIDENCE_CHANGED')
    argv = receipt['record']['command']
    for flag, value in (('--descriptor', auth['descriptor']), ('--accepted-input', folder/'BASELINE_INPUT.json'),
                        ('--out', out/'baselines'), ('--config', Path(plan['maker_release'])/'metadata/METHOD_CONFIG.json')):
        require(argv.count(flag) == 1 and Path(argv[argv.index(flag)+1]).resolve() == value,
                'MAKER_CHILD_INPUT_CHANGED:' + flag)
    require(argv[argv.index('--accepted-sha256')+1] == checksum(folder/'BASELINE_INPUT.json'),
            'MAKER_CHILD_PAIR_CHANGED')
    check_features(admit(auth['descriptor'], expected=accepted['source']), auth['f'],
                   prepared['source_admission_receipt'])
    return status
