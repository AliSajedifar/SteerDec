"""Source-only extraction from pinned full_batch.finish; no native fixture assignments or publish loop."""
import shutil,sys
from pathlib import Path
from m2m_adapters.veriarch_java.consumer import canonical,digest,identity,read,require,verify_manifest,write
from m2m_adapters.veriarch_java.full_batch import seal,run_command
from m2m_adapters.veriarch_java.full_selection import FULL_MODE,FULL_TREATMENT
def implementation_binding(config):
    root=Path(config['adapter_root']);pin=read(Path(config['adapter_pin']))
    for n,b in pin['members'].items():require(identity(root/n)==b,'RESTORED_ADAPTER_DRIFT:'+n)
    return dict(schema='veriarch-java-adapter-implementation-v1',repository_head=pin['repository_head'],repository_provenance=str(root),source_identity_policy='Restored exact historical bound bytes; no clean-worktree claim',members=pin['members'],interpreter=sys.executable,python=sys.version,integration_binding={p.name:identity(p) for p in Path(__file__).parent.iterdir() if p.is_file()})

def finish(config, subject, work, out, prepared):

    runtime = Path(config["native_runtime_root"])
    renderer = Path(config["renderer_root"])
    implementation = implementation_binding(config)
    write(out / "implementation-binding.json", implementation)
    # Native source files name source_root_id; the root supplies build_unit_id.
    # Resolve that exact link, rather than inventing a direct source-file field.
    source_index = read(out / "native/source-index.json")
    roots = {r["id"]: r for r in prepared["coverage"]["sources"]["source_roots"]}
    for row in source_index["files"]:
        native_root = roots[row["source_root_id"]]
        require(
            row["path"] == native_root["path"] or row["path"].startswith(native_root["path"].rstrip("/") + "/"),
            "file outside declared native source root",
        )
        require(row["build_unit_id"] in (None, native_root["build_unit_id"]), "source/root build-unit conflict")
        row["build_unit_id"] = native_root["build_unit_id"]
    for row in source_index["types"]:
        if row.get("source_root_id"):
            row["build_unit_id"] = roots[row["source_root_id"]]["build_unit_id"]
    write(out / "native/source-index.json", source_index)
    shutil.copyfile(Path(config["adapter_root"]) / "src/m2m_adapters/veriarch_java/consumer.py", out / "consumer.py")
    native_members = {
        p.relative_to(runtime).as_posix(): identity(p) for p in sorted((runtime / "veriarch").glob("*.py"))
    }
    renderer_members = {
        n: identity(renderer / n)
        for n in (
            "tm_compare/__init__.py",
            "tm_compare/common.py",
            "tm_compare/evidence.py",
            "tm_compare/initializer.py",
            "tm_compare/full_evidence.py",
        )
    }
    write(
        out / "runtime-binding.json",
        dict(schema="veriarch-java-runtime-binding-v1", members=native_members, runtime_root_provenance=str(runtime)),
    )
    write(
        out / "renderer-binding.json",
        dict(
            schema="veriarch-java-full-renderer-binding-v1",
            members=renderer_members,
            renderer_root_provenance=str(renderer),
        ),
    )
    profile = read(out / "profile.json")
    projection = read(out / "native/projection.json")
    scientific = dict(
        treatment=FULL_TREATMENT,
        subject=subject["subject_id"],
        commit=subject["commit"],
        tree=subject["tree"],
        canonical_sha256=subject["canonical_bundle_sha256"],
        profile_sha256=digest(profile),
        source_index_sha256=identity(out / "native/source-index.json")["sha256"],
        facts_sha256=identity(out / "facts.jsonl")["sha256"],
        projection_sha256=digest(projection),
        implementation_sha256=identity(out / "implementation-binding.json")["sha256"],
        model_evidence_sha256=identity(out / "model-evidence/index.json")["sha256"],
        renderer_sha256=digest(renderer_members),
    )
    prep = "parser-b:" + digest(scientific)
    roles = {
        k: v
        for k, v in [
            ("context", "native/context.json"),
            ("weighted_graph", "native/weighted-graph.json"),
            ("metric_view", "native/metric-view.json"),
            ("cards", "native/source-cards.json"),
            ("components", "native/components.json"),
            ("projection", "native/projection.json"),
            ("text_input", "native/text-input.json"),
            ("text", "native/text.json"),
            ("vectors", "native/vectors.npy"),
            ("idf", "native/idf.npy"),
            ("source_index", "native/source-index.json"),
            ("facts", "facts.jsonl"),
            ("mapping", "mapping.jsonl"),
            ("coverage", "coverage.json"),
            ("consumer", "consumer.py"),
            ("profile", "profile.json"),
            ("provenance", "input-provenance.json"),
            ("implementation_binding", "implementation-binding.json"),
            ("runtime_binding", "runtime-binding.json"),
            ("renderer_binding", "renderer-binding.json"),
            ("model_evidence", "model-evidence/index.json"),
            ("support", "native/support-index.json"),
        ]
    }
    descriptor = dict(
        schema="veriarch-java-b-input-v1",
        universe_mode=FULL_MODE,
        treatment=FULL_TREATMENT,
        subject_id=subject["subject_id"],
        preparation_id=prep,
        input_id=digest(scientific),
        roles=roles,
        scientific_binding=scientific,
        baseline_required=True,
        chosen_k=None,
        baseline_status="NOT_GENERATED",
        inference_status="NOT_RUN",
        r2_status="NOT_RUN",
        capacity_status="FUTURE_CAPACITY_UNVERIFIED",
        technical_placeholder=dict(
            status="TECHNICAL_PLACEHOLDER_ONLY_NO_OWNERS", service_ids=["TECHNICAL_" + str(i) for i in range(1, 7)]
        ),
        future_profile=profile["future_profile"],
        readiness="ADAPTED_FULL_INPUT_READY_BASELINE_PENDING",
        evidence_semantics="Full canonical TYPE IDs; exact nearest TYPE ownership; complete indexed facts and original source; previews are optional",
    )
    write(out / "veriarch-input.json", descriptor)
    print("NATIVE_MATERIALIZE " + subject["subject_id"], flush=True)
    command = [
        config["consumer_python"],
        "-B",
        str(out / "consumer.py"),
        "materialize",
        "--input-dir",
        str(out),
        "--runtime-root",
        str(runtime),
        "--output",
        str(work / "native.json"),
    ]
    materialize = run_command(command, work / "materialize-command.json")
    (out / "README.md").write_text(
        "Full Parser-B source-TYPE input for "
        + subject["subject_id"]
        + "\n\nUnassigned; baseline required, chosen_k=null.\n"
        "Use consumer.py load with --input-dir and --runtime-root. Full evidence: consumer.py evidence --input-dir INPUT --runtime-root RUNTIME --renderer-root RENDERER --include-context --output NEW.json.\n"
        "Omitting --atom-id retrieves every atom; supplying exact IDs retrieves complete requested atoms. The initializer rejects partial retrieval.\n"
        "API: open_model_evidence(input_dir,renderer_root) returns the actual tm_compare.evidence module and authenticated store; evidence.assemble(input_dir,include_context=True,store=store).\n"
        "Exact callable bodies: store.body(atom_id,member_id). Additional source/producer support: store.support(member_path). Close store after use.\n"
        "A separately supplied native configuration and complete assignment may be passed to bind_partition; this input supplies no owners or chosen k.\n"
        "Native runtime and tm_compare source modules are external dependencies with exact file bindings in runtime-binding.json and renderer-binding.json.\n"
        "Original Parser caches and absolute provenance paths are not reopened by consumers. Capacity/tokenizer/model execution is unverified.\n",
        encoding="utf-8",
    )
    seal(out)
    verify_manifest(out)
    return out / "veriarch-input.json"
