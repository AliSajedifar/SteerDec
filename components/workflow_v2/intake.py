"""Raw kit stays isolated. Baseline execution uses the selected ordinary Maker."""
import argparse
import json
from collections import Counter
from hashlib import sha256
import shutil
import importlib.util
import os
from pathlib import Path
import sys
import time
import traceback

from release_view import COMPONENTS, HERE, maker_release, need, sha, marker, read


def retained():
    # Keep the kit's own adapter, Java sources and completion reader together.
    root = COMPONENTS / "intake/release/retained_intake_v1_3"
    for name, expected in read(marker('intake'))['files'].items():
        need(sha(root.parent/name) == expected, 'Retained intake member changed: ' + name)
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location("retained_intake", root / "intake.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def project(kit, assets, out):
    """Use the verified kit for projection, then admit exactly what it published."""
    from prepared_input import admit, check_features
    from m2m_adapters.veriarch_java.full_batch import stage_prepare
    from adapter_finish import finish
    from global_k54.source import prepare, source_root_adapter

    native = out/'native-analysis'
    package = kit.read(native/'analysis-package.json')
    canonical = native/package['canonical_bundle']
    bundle = kit.read(canonical)
    contracts = kit.read(assets/'SCHEMA_CONTRACTS.json')
    lock = kit.read(assets/'PARSER_RUNTIME_LOCK.json')
    canonical_identity = kit.identity(canonical)
    subject = dict(
        subject_id='current_monolith', commit=package['subject_commit'], tree=package['subject_git_tree'],
        input_dir=str(native), intake_kind='ADDITIONAL5_NATIVE', transport_root=str(assets/'contracts'),
        selected_native=contracts, selected_canonical=canonical_identity,
        canonical_bundle_sha256=canonical_identity['sha256'], comparison=dict(producer_commit=lock['producer_commit']),
        producer=dict(commit=lock['producer_commit'], tree=lock['producer_tree'],
                      runtime_artifact_set_sha256=lock['runtime_artifact_set_sha256']),
        source_schema=dict(canonical='2.1', static='r2', annotation_wrapper='1.1.0'),
        selection_reason='Fresh validated analysis package, primary repetition only; no cohort discovery',
        selection_status='FRESH_VALIDATED')
    config = dict(profile=kit.read(assets/'PROFILE.json'), native_runtime_root=str(assets/'p5/code/consumer_runtime'),
                  renderer_root=str(assets/'renderer'), consumer_python=sys.executable,
                  adapter_root=str(assets/'adapter'), adapter_pin=str(assets/'ADAPTER_PIN.json'))
    work = out/'projection'
    root, prepared = stage_prepare(config, subject, work)
    descriptor = finish(config, subject, work, root, prepared)
    accepted = admit(descriptor)
    source, _, receipt = prepare(accepted['descriptor'])
    check_features(accepted, source, receipt)
    _, slice_receipt = source_root_adapter(root/'source', descriptor)
    events = Counter((r['kind'], r['declared_target']['status']) for r in bundle['invocation_sites'])
    result = dict(
        status='RAW_CHECKOUT_PREPARED', parser_executed=True, old_parser_facts_reused=False,
        descriptor=str(descriptor), descriptor_identity=kit.identity(descriptor), selected_slice=str(root/'source'),
        checkout=kit.read(out/'PREPARATION_FREEZE.json')['checkout'], producer=subject['producer'],
        schema=subject['source_schema'], complete_TYPE_count=source['N'], source_files=len(bundle['source_files']),
        source_identity=kit.identity(out/'intake/subject-content-manifest.json'), coverage=kit.read(root/'coverage.json'),
        call_and_reference_resolution=[dict(kind=k, status=s, count=n) for (k, s), n in sorted(events.items())],
        source_admission_receipt=receipt, exact_slice_receipt=slice_receipt, native_package=package,
        freshness='Two fresh parser repetitions. Only run-1 facts projected. Features rebuilt from those facts.',
        generated_policy='Tracked production files only. Generated roots excluded. No annotation processing, '
                         'application or test execution. Generated members may remain unresolved.')
    kit.write(out/'INPUT_PREPARATION.json', result)
    return descriptor


def direct_maven(kit, args, out):
    """Bind the unmodified Maven distribution and the byte-exact integration launcher."""
    identity = kit.identity
    mvn = args.maven_home.resolve()/'bin/mvn'
    archive = args.maven_archive.resolve()
    binding = dict(distribution_launcher=str(mvn), distribution_launcher_sha256=identity(mvn)['sha256'])
    adapter = HERE/'maven_posix.py'
    data = kit.raw(dict(binding, integration_launcher=identity(adapter))) + b'\n'
    launcher = out/('maven-posix-' + sha256(data).hexdigest() + '.py')
    launcher.with_suffix('.json').write_bytes(data)
    shutil.copyfile(adapter, launcher)
    need(identity(launcher) == identity(adapter), 'MAVEN_ADAPTER_CHANGED')
    launcher.chmod(0o755)
    for name in ('settings.xml', 'global-settings.xml'):
        (out/name).write_text('<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0"></settings>\n')
    return dict(executable=str(launcher), executableSha256=identity(launcher)['sha256'],
                distributionArchive=str(archive), distributionSha256=identity(archive)['sha256'],
                userSettings=str(out/'settings.xml'), globalSettings=str(out/'global-settings.xml'),
                userSettingsSha256=identity(out/'settings.xml')['sha256'],
                globalSettingsSha256=identity(out/'global-settings.xml')['sha256'],
                distributionProvenance='WRAPPER_DECLARED')


def prepare_raw(kit, args):
    assets, out, root = args.assets.resolve(), args.out.resolve(), args.source_root.resolve()
    need(not out.exists(), 'FRESH_OUTPUT_NAMESPACE_REQUIRED')
    out.mkdir(parents=True)
    need(kit.git(root, 'status', '--porcelain') == '', 'CLEAN_CHECKOUT_REQUIRED')
    commit = kit.git(root, 'rev-parse', 'HEAD')
    tree = kit.git(root, 'rev-parse', 'HEAD^{tree}')
    java = args.java_home.resolve()
    need(args.repository_key, 'REPOSITORY_KEY_REQUIRED')
    need(args.production_root, 'DECLARED_PRODUCTION_ROOT_REQUIRED')
    cfg = dict(checkout=str(root), repository_key=args.repository_key, commit=commit, tree=tree,
               roots=[dict(path=p, role='PRODUCTION') for p in args.production_root], exclusions=args.exclude,
               build_descriptor=args.build_descriptor, java_home=str(java),
               direct_maven=direct_maven(kit, args, out), out=str(out))
    freeze = dict(version='STEERDEC_RAW_INTAKE_V2', started_UTC=kit.now(),
                  intake_manifest_sha256=sha(marker('workflow_intake')), retained_manifest_sha256=sha(marker('intake')),
                  checkout=cfg, adapter_pin=kit.identity(assets/'ADAPTER_PIN.json'),
                  parser_pin=kit.identity(assets/'PARSER_RUNTIME_LOCK.json'),
                  integration={p.name: kit.identity(p) for p in sorted(kit.HERE.iterdir()) if p.is_file()},
                  no_old_scientific_inputs=True, baseline_count_limit=1, experimental_repair='OFF')
    kit.write(out/'PREPARATION_FREEZE.json', freeze)
    kit.write(out/'intake-config.json', cfg)
    parser = assets/'parser-runtime/parser-real-project-analyzer-0.1.0-SNAPSHOT.jar'
    classpath = os.pathsep.join(map(str, [parser, *sorted((assets/'parser-runtime/lib').glob('*.jar'))]))
    classes = out/'bridge-classes'
    classes.mkdir()
    kit.command([java/'bin/javac', '-proc:none', '-cp', classpath, '-d', classes, kit.HERE/'PrepareCheckout.java'],
                out/'commands/01-compile-bridge.json')
    kit.command([java/'bin/java', '-cp', str(classes)+os.pathsep+classpath,
                 'org.mono2micro.parser.intake.PrepareCheckout', out/'intake-config.json'],
                out/'commands/02-fresh-metadata.json')
    authority = kit.authority(cfg, assets, out)
    kit.command([java/'bin/java', '-Xmx512m', '-jar', parser, authority, 'VALIDATED_ANALYSIS_PACKAGE'],
                out/'commands/03-fresh-parser.json')
    need(kit.git(root, 'status', '--porcelain') == '', 'CHECKOUT_MUTATED')
    need(kit.git(root, 'rev-parse', 'HEAD') == commit, 'CHECKOUT_CHANGED')
    return project(kit, assets, out)


def baseline(kit, args, release, descriptor):
    from completion_status_v1 import completion
    receipt = args.out / "commands/04-baseline.json"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (release / "code", HERE))),
               PYTHONDONTWRITEBYTECODE="1")
    child = kit.command([sys.executable, "-B", "-P", "-m", "baseline_maker_v1.run",
                         "--descriptor", descriptor, "--config", release / "metadata/METHOD_CONFIG.json",
                         "--out", args.baseline_out, "--provider-data", args.provider_data,
                         "--cache", args.cache], receipt, env, check=False)
    result = completion(args.baseline_out, descriptor, run_id="current_monolith",
                        process_returncode=child.returncode,
                        subprocess_receipt=dict(path=str(receipt), identity=kit.identity(receipt),
                                                record=kit.read(receipt)))
    identity = sha(release / "metadata/RELEASE_IDENTITIES.json")
    need(kit.read(args.baseline_out / "ALL_OUTPUTS_SEALED.json")["producer_sha256"] == identity,
         "Unexpected baseline producer")
    barrier = kit.read(args.baseline_out / "ALL_OUTPUTS_SEALED.json")
    # The child's final line is emitted only after the current completion rule
    # has reloaded the files. Keep the retained process check and bind its output.
    answer = json.loads(child.stdout.splitlines()[-1])
    verified = answer['completions']['current_monolith']
    need(answer['status'] == result['status'] == 'BASELINE_SEALED_SUCCESS' and
         verified['producer_sha256'] == answer['producer_sha256'] == identity and
         verified['barrier_sha256'] == sha(args.baseline_out/'ALL_OUTPUTS_SEALED.json') and
         verified['terminal_sha256'] == sha(args.baseline_out/'current_monolith/TERMINAL_STATUS.json') and
         verified['evidence']['seal_sha256'] == result['seal_sha256'] and
         answer['new_model_calls'] == barrier['actual_K_calls'] + barrier['actual_concern_calls'],
         'Maker process result does not match the retained invocation')
    return dict(result, maker_manifest_sha256=identity, verified_completion=verified,
                new_model_calls=barrier['actual_K_calls'] + barrier['actual_concern_calls'])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("prepare", "baseline", "run"))
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--release", type=Path, help="Ordinary Maker release for baseline or run")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source-root", type=Path)
    mode.add_argument("--prepared-descriptor", type=Path)
    parser.add_argument("--repository-key")
    parser.add_argument("--production-root", action="append")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--build-descriptor", default="pom.xml")
    for option in ("java-home", "maven-home", "maven-archive", "baseline-out", "provider-data", "cache"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    tick = time.perf_counter()
    need(not args.out.exists(), "Fresh integration output required")
    if args.stage == "prepare":
        need(args.release is None, "prepare does not select a Maker release")
        release = None
    else:
        need(all((args.baseline_out, args.provider_data, args.cache)), "Baseline environment required")
        need(not args.baseline_out.exists(), "Fresh baseline output required")
        release = maker_release(args.release)
    kit = retained()
    kit.verify_assets(args.assets.resolve())
    # This process uses only the raw kit's pinned P5 modules for extraction.
    # The current Maker runs in a fresh interpreter with its own code root.
    from prepared_input import admit, check_features
    try:
        if args.prepared_descriptor:
            from global_k54.source import prepare
            args.out.mkdir(parents=True)
            bundle = admit(args.prepared_descriptor)
            descriptor = bundle["descriptor"]
            features, _, receipt = prepare(descriptor)
            check_features(bundle, features, receipt)
            kit.write(args.out / "INPUT_PREPARATION.json",
                      dict(status="PREPARED_INPUT", parser_executed=False, source_admission_receipt=receipt,
                           descriptor=str(descriptor), descriptor_identity=kit.identity(descriptor)))
        else:
            descriptor = prepare_raw(kit, args)
            bundle = admit(descriptor)
            receipt = kit.read(args.out / "INPUT_PREPARATION.json")["source_admission_receipt"]
            need(receipt["descriptor_sha256"] == bundle["descriptor_sha256"] and
                 receipt["manifest_sha256"] == bundle["manifest_sha256"], "Fresh preparation binding changed")
        result = baseline(kit, args, release, descriptor) if release else None
        status = dict(status="BASELINE_SEALED_SUCCESS" if result else "PREPARED",
                      completion=result, new_model_calls=result["new_model_calls"] if result else 0, descriptor=str(descriptor),
                      descriptor_sha256=bundle["descriptor_sha256"], manifest_sha256=bundle["manifest_sha256"])
    except Exception as exc:
        kit.write(args.out / "INTEGRATION_STATUS.json",
                  dict(status="BASELINE_UNSEALED" if hasattr(exc, "evidence") else "BLOCKED",
                       completion=getattr(exc, "evidence", None), cause=str(exc),
                       traceback=traceback.format_exc(), seconds=time.perf_counter()-tick,
                       completed_UTC=kit.now(), fallback_to_old_facts=False))
        raise
    kit.write(args.out / "INTEGRATION_STATUS.json",
              dict(status, seconds=time.perf_counter()-tick, completed_UTC=kit.now()))
    print(kit.raw(status).decode(), flush=True)


if __name__ == "__main__":
    main()
