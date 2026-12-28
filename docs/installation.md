# Installation, assets, and configuration

[Overview](../README.md) · [First checks](quickstart.md) · [Workflows](workflows.md) · [Troubleshooting](troubleshooting.md)

## Environment by operation

| Operation | Required environment |
|---|---|
| Read documentation | A browser or Markdown reader |
| Run `list`, `inspect`, `check-assets`, or export the source | Python 3.11+ standard library and access to the extracted source files |
| Shop fixed-K constructor | CPU and Python 3.11 or 3.12 with the three numerical dependencies in the [quickstart](quickstart.md). |
| Maker, native optimization, intent, scientific data admission/readers | The project's pinned Linux x86-64 Colab environment with NVIDIA L4 for live work; direct host dependencies below; exact component assets |
| Raw Java preparation/composite | Additionally a clean declared Java/Maven checkout, the exact Parser-B kit, JDK 21.0.12+8 and Maven 3.9.16 matching that kit |

Full scientific workflows use a writable checkout. The [release resolver](../components/workflow_v2/README.md) assembles checked copies in `components/.workflow-…/release`. Keep space for each selected release, including installed assets. Preserve these paths while evidence refers to them. Native inputs use directory symlinks. Use filesystems with working process locks, same-volume renames and durable writes. Report publication and the asset installer use same-directory hard links for exclusive creation. The CPU constructor uses a small temporary copy without checkout writes or hard links.

Provider checks cover device and model placement. The recorded L4 qualification covers a prepared PetClinic Maker run and a separate paper Optimizer run with owner-supplied inputs. It does not extend to the new workflow release. See [research notes](research-results.md#evaluation-and-limits).

## Host Python dependencies

In a task-owned Colab environment, install the documented direct requirements before importing scientific modules:

```sh
python -m pip install -r config/requirements-runtime.txt
```

The [requirements file](../config/requirements-runtime.txt) contains NumPy 2.1.3, SciPy 1.16.3, scikit-learn 1.6.1, ijson 3.5.1, zstandard 0.25.0, and jsonschema 4.25.1. Maker explicitly checks the three numerical versions. ijson supports streamed source/evidence reads, zstandard the pinned runtime archive, and jsonschema structured partition/intent validation. The latter pins follow the retained intent setup; they do not replace older research environments that explicitly pin zstandard 0.23.0 or other dependencies.

This is a direct dependency recipe, not a complete transitive lock of every dependency on every platform. Use a supported CPython version for those packages (3.11/3.12 for the documented environment), and record the actual environment before a scientific run. The official [SciPy 1.16.3](https://pypi.org/project/scipy/1.16.3/) and [jsonschema 4.25.1](https://pypi.org/project/jsonschema/4.25.1/) release pages provide their distributions; do not substitute latest versions for project pins.

From the extracted source root, run `python -m steerdec list` to inspect the available commands and routes. To use the `steerdec` command in the current virtual environment, run `python -m pip install --no-deps -e .` from that same directory, then `steerdec list`. Keep the source directory in place for this editable installation. Full scientific runs also require the model, native executables and accepted input described below. Raw Java intake additionally requires the parser kit.

## External assets

Full producer verification covers 393 external placements. Three binary identities occupy 45 placements. Another 23 identities occupy 333 placements for frozen scripts, documentation and metadata that embed recorded research locations. One further identity occupies 15 tokenizer reference placements. The captured provider record includes its original runtime locator. Supply the original file under its source digest. The installer verifies that digest, applies the declared substitutions to affected project-owned files, and verifies the successor size and digest against the producer manifest. Obtain these files through an authorized maintainer. The shop Quickstart needs none of them.

| Artifact | Purpose / platform | Required bytes and SHA-256 |
|---|---|---|
| `schema-converter-linux` | Native JSON-schema-to-grammar converter; Linux x86-64, recorded static musl build | 12,834,744; `8ee9b6cc4cdc80da2703c6804930b68b8bba636b310743e44ddba1b63a99ab13` |
| `vocabulary-only.gguf` | Zero-tensor vocabulary used for exact native token accounting; consumed with the pinned llama library | 5,934,656; `f5d2ba87dbff53a145562d34ee2675a3fb7e051c95e08ababdc5cf95142cc9bf` |
| `ollama-transport-linux-amd64` | Project-qualified transport executable, used with the pinned upstream native payload | 48,656,200; `90994c66507e5ed1989c6889d79aaffa1c2d27cbebdc57133afa41184130065c` |

The [placement list](../config/external-assets.json) records every required filename, size, SHA-256 and role. It covers the registered component trees and the optional paper release. Ordinary Maker has 26 external placements. The paper guard has 28. The mapping supplies a source for each digest and the installer uses the declared destinations.

### Acquisition and build provenance

The exact three files must presently be supplied from a legitimately held, authenticated project asset bundle. These three files are provisioned separately for this release. Ask the maintainer for a permitted supply route and its identity receipt before allocating a scientific runtime.

- **Converter:** the retained build recipe uses the upstream [llama.cpp b10760](https://github.com/ggml-org/llama.cpp/releases/tag/b10760) JSON-schema-to-grammar source, a small project entry, three unchanged common utility functions, and Zig C++17 `-O2 -target x86_64-linux-musl -static`. Historical scripts have workstation/tool-layout assumptions; they are provenance, not a portable command guaranteed to reproduce the required hash.
- **Vocabulary:** the retained preparation reads metadata from the pinned Qwen Ollama blob and serializes a zero-tensor GGUF. Calibration files and [BINDING.json](../components/ordinary/release/code/tokenizer/BINDING.json) bind vocabulary, template, native ABI, and known token sequences. A freshly generated vocabulary is acceptable only if it has the exact declared bytes and passes the existing checks; no substitute token counter is supported.
- **Transport:** [RUNTIME.json](../components/ordinary/release/code/transport_phase/RUNTIME.json) records Ollama commit `b79067b0db7417f20108363bc22adb97f35c966a`, Go 1.26.0, CGO enabled, PIE, and Zig targeting glibc 2.28. The patch raises a bounded internal SSE line limit and detects missing terminal events. A stock Ollama executable is not this artifact. The source patch hash and compiler hash are recorded, but a complete verified public rebuild kit is not included.

Those build descriptions do not grant redistribution rights or assert reproducible binary builds. Keep authoritative upstream notices with separately obtained assets. See [licensing](licensing.md).

### Install and verify supplied files

Copy [asset-map.example.json](../examples/asset-map.example.json) outside the source tree. Set the three binary paths and add a SHA-256-to-local-path entry for each additional withheld file supplied by the maintainer. A full installation uses the 27 distinct hashes in the placement list. Without access to those original files, full producer verification remains blocked. For a full installation, run the following commands.

```sh
python -B tools/install_assets.py --mapping /content/local-asset-map.json --require-complete
python -B -m steerdec check-assets maker
python -B -m steerdec check-assets report run-state
```

The installer performs no downloads or execution. It verifies source sizes/hashes, refuses conflicting destinations, and reports `installed_placements`, `verified_placements`, `missing_placements`, and `complete`. A second successful installation may copy zero files because all declared placements already verify. Without `--require-complete`, a partial or empty mapping can exit 0; **`complete: true` and no missing placements** is the all-placement success condition. With that flag, missing placements produce exit 2. This still does not establish provider/input readiness.

On Linux, make only the declared native executable placements executable. This file-mode operation runs no binary:

```sh
python - <<'PY'
import json
from pathlib import Path
for item in json.loads(Path('config/external-assets.json').read_text())['files']:
    path = Path(item['path'])
    if path.name in ('schema-converter-linux', 'ollama-transport-linux-amd64'):
        path.chmod(path.stat().st_mode | 0o111)
PY
```

The provider also sets its installed transport copy executable. If a shared-library/CUDA probe fails, preserve `PROVISIONING_DIAGNOSTICS.jsonl` and follow the reported library/path failure. The pinned provider preserves actual driver paths, checks its native payload, and refuses CPU fallback; changing `LD_LIBRARY_PATH` blindly or substituting a random `libllama.so` is not a repair.

## Model and runtime provisioning

The distributed package credits copied evaluator, Adapter and calibration material in the [third-party notices](../THIRD_PARTY_NOTICES.md).

The original provider uses the official [Ollama 0.33.3 release](https://github.com/ollama/ollama/releases/tag/v0.33.3), whose archive locator and SHA-256 are fixed in [PROFILE.json](../components/ordinary/release/code/v5_assets/PROFILE.json). It installs that archive in the explicit `--cache`, uses its sibling libraries with the qualified transport, and acquires the exact model manifest/layers from the Ollama registry. It does not require a separately running global Ollama service.

The model is Qwen2.5:14b Q4_K_M. [MODEL_LOCK.json](../components/ordinary/release/code/b6_q25_rc1/MODEL_LOCK.json) binds the 8,988,110,688-byte weight blob (`2049f567…f9a54`), manifest (`7cdf5a01…b22f6`), and template. The complete identities, not the tag alone, are authoritative. No training or fine-tuning is part of this workflow.

`--cache` is a task-owned provider cache. Its `models/` holds the authenticated manifest and blobs; `ollama-0.33.3.tar.zst` and the extracted runtime live beside it. Allow space for the approximately 9 GB weight plus the runtime archive/extraction, temporary downloads, and retained run evidence. Provisioning validates full L4 placement, context 32768, f16 KV cache, one loaded model and sequential requests. Runtime setup can download large files and load the model; it is not a documentation check. A changed upstream tag fails the exact-manifest check rather than selecting a newer model.

For `--provider-data` supply the selected component's `code` directory or a relocated copy containing the exact `tokenizer/TOKENIZER_REFERENCE.json` and all referenced requests at their registered relative paths. For example, `python -B -m steerdec check-assets maker --provider-data /path/to/code` verifies the effective inputs alongside the registered release. Current providers use those verified bytes independently of `STEERDEC_PROVIDER_DATA` and import order. Native episodes use their own selected release. Model weights, templates and placement have separate checks.

## Accepted input and the separate raw kit

Prepared input must retain the exact directory membership, `manifest.json`, unassigned `veriarch-input.json`, descriptor roles, source capsules and data-only consumer. [Admission](../components/workflow_v2/prepared_input.py) checks the scientific binding, both derived IDs, subject, profile, projection, implementation, consumer and pinned compatibility runtime. Earlier bundles may omit renderer evidence as a unit. Prepared Maker needs neither a live checkout nor an installed parser kit. See [input anatomy](../examples/input-format.md).

Both copies of `future_profile` must agree. `minimum_service_mass` and `maximum_mass_denominator` are positive integers. The minimum cannot exceed the number of TYPEs divided by the denominator and rounded down. The supported native campaign is `veriarch-six-uniform-fqn-p0-seed1730-r2-final-v1` in `native_fresh_campaign`. It requires `movements=15`, `rounds=15`, `domain_floor=220` and `domain_per_destination=41`. If present, `focus_components=6`, `generation_starts=45` and `domain_rule=max(220,41*(k-1))` must also agree. Boolean and floating-point values cannot stand in for integers.

Raw intake additionally requires the **853-member** kit in [raw-intake-assets.json](../config/raw-intake-assets.json), with original `ASSET_MANIFEST.json` SHA-256 `e7aa1560c739965f0e24820a93605588495ccde903544aed0774587821d641c5`. The adapter reads the kit in place. Never regenerate the manifest to excuse a mismatch.

Use `python -B -m steerdec check-assets raw-intake prepare --assets /path/to/kit` to verify the kit and intake sources. Replace `prepare` with `baseline` or `run` to require the 26 ordinary placements too. `check-assets small-n run --assets /path/to/kit` includes both ordinary and small-N placements. Without `--assets`, `inspect` can describe the required kit but cannot establish its presence.

The owner supplies the exact assembled kit. Its Parser and Adapter have component licenses. An equivalent public delivery of all 853 authenticated members has not been established. The Java bridge compiles and launches with the main JAR followed by the 48 authenticated libraries in producer order.

The [raw command](workflows.md#raw-java-input) requires JDK 21.0.12+8 and the kit's Apache Maven 3.9.16 distribution. Point `--maven-archive` at a byte-identical copy of `apache-maven-3.9.16-bin.zip` and `--maven-home` at its extracted home with executable `bin/mvn`. Both can be relocated. The [POSIX launcher](../components/workflow_v2/maven_posix.py) checks every file in `bin`, `boot`, `lib` and `conf`, including extra files and links. The checkout needs matching wrapper metadata. Allow space for a retained copy of the ZIP in each fresh preparation.

## Configuration and fresh output paths

Use [first-run.env.example](../examples/first-run.env.example) to define source root, accepted descriptor, provider cache, and a new run root. It contains no credentials or private IDs. Source/output/cache directories serve different roles. Preserve the accepted input as immutable and choose a run directory outside the source extraction. Individual producer output directories must not exist beforehand; creating the enclosing run directory is sufficient.

The scientific Bash recipes assume one shell with those variables loaded. In Colab, use a `%%bash` cell and source the edited environment file in every new cell, or keep the steps in one cell. `!export` in one notebook shell does not configure later shells. Do not use or alter another task's runtime.

Prepared Parser-B bundles pin a historical consumer runtime. SteerDec reconstructs its exact module bytes in an isolated temporary directory for the original consumer. Both the renamed source and reconstructed bytes are checked. The original consumer validates its own input bindings. New partition files use the SteerDec schema.
