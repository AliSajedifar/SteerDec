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

from release_view import COMPONENTS, HERE, maker_release, need, sha, marker, read, raw_contract, classpath_names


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


def project(kit, assets, out, cfg):
    """Use the verified kit for projection, then admit exactly what it published."""
    from prepared_input import admit, check_features
    from m2m_adapters.veriarch_java.full_batch import stage_prepare
    from adapter_finish import finish
    from global_k54.source import prepare, source_root_adapter

    from raw_source import retained_scope, verify_package
    package, canonical = verify_package(out, cfg)
    bundle = kit.read(canonical)
    contracts = kit.read(assets/'SCHEMA_CONTRACTS.json')
    lock = kit.read(assets/'PARSER_RUNTIME_LOCK.json')
    canonical_identity = kit.identity(canonical)
    subject = dict(
        subject_id='current_monolith', commit=package['subject_commit'], tree=package['subject_git_tree'],
        input_dir=str(out/'native-analysis'), intake_kind='ADDITIONAL5_NATIVE', transport_root=str(assets/'contracts'),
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
    scientific = accepted['d']['scientific_binding']
    need(scientific['subject'] == subject['subject_id'] and scientific['commit'] == cfg['commit'] and
         scientific['tree'] == cfg['tree'] and scientific['canonical_sha256'] == canonical_identity['sha256'],
         'CHECKOUT_DESCRIPTOR_CHANGED')
    evidence = retained_scope(out, cfg, accepted, bundle)
    source, _, receipt = prepare(accepted['descriptor'])
    check_features(accepted, source, receipt)
    _, slice_receipt = source_root_adapter(root/'source', descriptor)
    events = Counter((r['kind'], r['declared_target']['status']) for r in bundle['invocation_sites'])
    result = dict(
        status='RAW_CHECKOUT_PREPARED', retained_scope=evidence, parser_executed=True, old_parser_facts_reused=False,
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


def prepare_raw(kit, args, plan):
    assets, out, root = args.assets.resolve(), args.out.resolve(), args.source_root.resolve()
    need(not out.exists(), 'FRESH_OUTPUT_NAMESPACE_REQUIRED')
    out.mkdir(parents=True)
    need(kit.git(root, 'status', '--porcelain') == '', 'CLEAN_CHECKOUT_REQUIRED')
    commit = kit.git(root, 'rev-parse', 'HEAD')
    tree = kit.git(root, 'rev-parse', 'HEAD^{tree}')
    if plan is not None:
        from raw_source import verify_checkout
        verify_checkout(plan, dict(checkout=str(root), repository_key=args.repository_key, commit=commit, tree=tree,
                                   roots=[dict(path=name, role='PRODUCTION') for name in args.production_root or ()],
                                   exclusions=args.exclude, build_descriptor=args.build_descriptor))
    java = args.java_home.resolve()
    need(args.repository_key, 'REPOSITORY_KEY_REQUIRED')
    need(args.production_root, 'DECLARED_PRODUCTION_ROOT_REQUIRED')
    cfg = dict(checkout=str(root), repository_key=args.repository_key, commit=commit, tree=tree,
               roots=[dict(path=p, role='PRODUCTION') for p in args.production_root], exclusions=args.exclude,
               build_descriptor=args.build_descriptor, java_home=str(java),
               direct_maven=direct_maven(kit, args, out), out=str(out))
    contract = raw_contract()
    ordered = classpath_names(contract)
    need(kit.identity(assets/'ASSET_MANIFEST.json')['sha256'] == contract['asset_manifest_sha256']
         and kit.read(assets/'ASSET_MANIFEST.json') == contract['members'], 'RAW_KIT_CONTRACT_CHANGED')
    jars = [assets/name for name in ordered]
    need(all(os.pathsep not in str(p) and kit.identity(p) == contract['members'][n]
             for n, p in zip(ordered, jars)), 'RAW_JAVA_CLASSPATH_CHANGED')
    freeze = dict(kit_sha256=contract['asset_manifest_sha256'], classpath_members=ordered,
                  version='STEERDEC_RAW_INTAKE_V2', started_UTC=kit.now(),
                  intake_manifest_sha256=sha(marker('workflow_intake')), retained_manifest_sha256=sha(marker('intake')),
                  checkout=cfg, adapter_pin=kit.identity(assets/'ADAPTER_PIN.json'),
                  parser_pin=kit.identity(assets/'PARSER_RUNTIME_LOCK.json'),
                  integration={p.name: kit.identity(p) for p in sorted(kit.HERE.iterdir()) if p.is_file()},
                  no_old_scientific_inputs=True, baseline_count_limit=1, experimental_repair='OFF')
    shutil.copyfile(assets/'ADAPTER_PIN.json', out/'ADAPTER_PIN.json')
    need(kit.identity(out/'ADAPTER_PIN.json') == contract['members']['ADAPTER_PIN.json'], 'RAW_ADAPTER_PIN_CHANGED')
    kit.write(out/'PREPARATION_FREEZE.json', freeze)
    kit.write(out/'intake-config.json', cfg)
    parser = jars[0]
    classpath = os.pathsep.join(map(str, jars))
    classes = out/'bridge-classes'
    need(os.pathsep not in str(classes), 'JAVA_CLASSPATH_SEPARATOR_IN_OUTPUT')
    classes.mkdir()
    kit.command([java/'bin/javac', '-proc:none', '-cp', classpath, '-d', classes, kit.HERE/'PrepareCheckout.java'],
                out/'commands/01-compile-bridge.json')
    kit.command([java/'bin/java', '-cp', str(classes)+os.pathsep+classpath,
                 'org.mono2micro.parser.intake.PrepareCheckout', out/'intake-config.json'],
                out/'commands/02-fresh-metadata.json')
    authority = kit.authority(cfg, assets, out)
    from raw_scope import verify_scope
    verify_scope(out, cfg, kit.read(authority))
    kit.command([java/'bin/java', '-Xmx512m', '-jar', parser, authority, 'VALIDATED_ANALYSIS_PACKAGE'],
                out/'commands/03-fresh-parser.json')
    need(kit.git(root, 'status', '--porcelain') == '', 'CHECKOUT_MUTATED')
    need(kit.git(root, 'rev-parse', 'HEAD') == commit and kit.git(root, 'rev-parse', 'HEAD^{tree}') == tree,
         'CHECKOUT_CHANGED')
    return project(kit, assets, out, cfg)


def baseline(kit, args, release, descriptor, accepted):
    from completion_status_v1 import completion
    receipt = args.out / "commands/04-baseline.json"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (release / "code", HERE))),
               PYTHONDONTWRITEBYTECODE="1")
    binding = args.out/'BASELINE_INPUT.json'
    kit.write(binding, accepted)
    child = kit.command([sys.executable, "-B", "-P", "-m", "baseline_maker_v1.run",
                         "--descriptor", descriptor, "--accepted-input", binding, "--accepted-sha256", sha(binding),
                         "--config", release / "metadata/METHOD_CONFIG.json",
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
    need(answer['request']['prepared_input'] == accepted and
         result['descriptor_sha256'] == accepted['source']['descriptor_sha256'] and
         answer['status'] == result['status'] == 'BASELINE_SEALED_SUCCESS' and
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
    parser.add_argument("--composite-plan", type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--accepted-sha256")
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
    from prepared_input import admit, check_features, pair
    from raw_source import preparation
    plan = None
    if args.composite_plan is not None:
        need(sha(args.composite_plan) == args.plan_sha256, 'EXPECTED_COMPOSITE_PLAN')
        plan = kit.read(args.composite_plan)
        need(args.composite_plan.resolve() == args.out.resolve().parent/'RUN_PLAN.json' and
             Path(plan['output_namespace']) == args.out.resolve().parent and
             ((args.stage == 'prepare' and args.source_root and args.out.name == 'preparation') or
              (args.stage == 'baseline' and args.prepared_descriptor and args.out.name == 'baseline_integration')),
             'COMPOSITE_INPUT_LOCATION')
    else:
        need(args.plan_sha256 is None and args.accepted_sha256 is None, 'MISSING_COMPOSITE_PLAN')
    accepted = None
    try:
        if args.prepared_descriptor:
            from global_k54.source import prepare
            args.out.mkdir(parents=True)
            if plan is not None:
                marker_path = args.out.resolve().parent/'ACCEPTED_INPUT.json'
                need(sha(marker_path) == args.accepted_sha256, 'ACCEPTED_INPUT_CHANGED')
                accepted = preparation(marker_path.parent, plan, args.prepared_descriptor,
                                       expected=kit.read(marker_path))
            bundle = (admit(args.prepared_descriptor) if accepted is None else
                      admit(args.prepared_descriptor, expected=accepted['source']))
            descriptor = bundle["descriptor"]
            features, _, receipt = prepare(descriptor)
            check_features(bundle, features, receipt)
            kit.write(args.out / "INPUT_PREPARATION.json",
                      dict(status="PREPARED_INPUT", parser_executed=False, source_admission_receipt=receipt,
                           descriptor=str(descriptor), descriptor_identity=kit.identity(descriptor)))
        else:
            descriptor = prepare_raw(kit, args, plan)
            bundle = admit(descriptor)
            receipt = kit.read(args.out / "INPUT_PREPARATION.json")["source_admission_receipt"]
            need(receipt["descriptor_sha256"] == bundle["descriptor_sha256"] and
                 receipt["manifest_sha256"] == bundle["manifest_sha256"], "Fresh preparation binding changed")
        if accepted is None:
            accepted = dict(source=pair(bundle), scientific_binding=bundle['d']['scientific_binding'])
        if release is not None and args.source_root:
            accepted['fresh_intake'] = dict(folder=str(args.out.resolve()), baseline_out=str(args.baseline_out.resolve()),
                    preparation_sha256=sha(args.out/'INPUT_PREPARATION.json'))
        if plan is not None and args.stage == 'baseline':
            from release_view import calibration_data
            files = kit.read(release/'metadata/RELEASE_IDENTITIES.json')['files']
            calibration_data(args.provider_data, {k[5:]: v for k,v in files.items() if k.startswith('code/')})
        result = baseline(kit, args, release, descriptor, accepted) if release else None
        status = dict(status="BASELINE_SEALED_SUCCESS" if result else "PREPARED",
                      accepted_input=accepted, completion=result, new_model_calls=result["new_model_calls"] if result else 0, descriptor=str(descriptor),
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
