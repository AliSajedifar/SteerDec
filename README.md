# SteerDec

**Source-grounded service decomposition for Java monoliths, with bounded LLM suggestions and deterministic host verification.**

SteerDec helps developers explore how a Java application's types could be grouped into services. It combines static source evidence with a language model, constructs one initial partition, and applies a bounded native search. The result is an inspectable assignment of every admitted Java TYPE to one service, with its provenance, constraints, and evaluation artifacts.

It proposes architectural boundaries; it does not extract, deploy, or prove the business correctness of microservices.

Project repository: https://github.com/AliSajedifar/SteerDec

The Python package is `steerdec`. Run `python -m steerdec` from this source tree. Install the source-backed command with `python -m pip install --no-deps -e .`, then run `steerdec list`.

## Start here

- [Newcomer Quickstart — group six Java TYPEs into three services](docs/public/GETTING_STARTED.md) and open the resulting ownership file on your computer.
- [Maintainer guide — add service sizes and verify the change](docs/public/DEVELOPMENT.md) through the ordinary CLI in a disposable copy.

From the repository root, list the registered routes and inspect the ordinary Java-to-partition command.

```sh
python -B -m steerdec list
python -B -m steerdec inspect ordinary
```

These file-only commands use Python 3.11+ and report any missing external assets. For scientific execution, the CLI dispatches `run ordinary` to the implementation selected by the registry. The [raw Java workflow](docs/public/USAGE.md#raw-java-input) gives the complete command and its required inputs.

| What you want to do | Where to start | Where it is implemented |
| --- | --- | --- |
| Run the ordinary workflow | [CLI](steerdec/cli.py) → [route registry](config/routes.json) → `ordinary` | [Ordinary entry point](components/ordinary/release/implementation/single_input.py), pinned by the [release selector](components/CURRENT_RELEASE.json) |
| Build owners from a prepared Parser-B input | [Prepared Maker workflow](docs/public/USAGE.md#prepared-maker-to-native-workflow), route `maker` | [Maker runner](components/ordinary/release/code/baseline_maker_v1/run.py) and [ownership construction](components/ordinary/release/code/baseline_maker_v1/build.py) |
| Refine an existing partition | [Standard partition workflow](docs/public/USAGE.md#standard-external-partitions), route `partition` | [Partition admission and Optimizer entry](components/standard_partition/release/implementation/optimizer_partition.py) |
| Apply requirements before or after construction | [Pre-Maker workflow](docs/public/USAGE.md#constraints-before-maker) and [post-Maker workflow](docs/public/USAGE.md#constraints-after-maker-and-explicit-continuation) | [Pre-Maker requirements](components/pre_maker_v11/release/implementation/pre_maker_intent.py) and [post-Maker intent adapter](components/intent_v12/release/implementation/user_intent_adapter.py) |
| Configure the runtime and supply inputs | [Installation](docs/public/INSTALLATION.md) and [input anatomy](examples/INPUT_ANATOMY.md) | [Runtime pins](config/requirements-runtime.txt), [asset declarations](config/external-assets.json) and [example configurations](examples/) |
| Find tests and sample partitions | [Developer guide](docs/public/DEVELOPMENT.md) | [Component-local pre-Maker CPU fixtures](components/pre_maker_v11/release/implementation/qualify_pre_maker_v11.py), [partition checks](components/standard_partition/release/implementation/qualify_partition.py) and [partition examples](components/standard_partition/release/partition/examples/) |

The ordinary Maker uses [`global_k54`](components/ordinary/release/code/global_k54/) to authenticate sources and bound K, [`global_k57`](components/ordinary/release/code/global_k57/) to extract identifiers and build affinities, and [`global_k58`](components/ordinary/release/code/global_k58/) to supply the spectrum for count selection. [`global_k60`](components/ordinary/release/code/global_k60/) supplies merge and attachment helpers used by the final [`global_k62` ownership constructor](components/ordinary/release/code/global_k62/construct.py).

For result interpretation, see [Outputs](docs/public/OUTPUTS.md) and [Troubleshooting](docs/public/TROUBLESHOOTING.md). The [architecture guide](docs/public/ARCHITECTURE.md), [source-lineage registry](config/source-lineage.json) and [case study](docs/public/CASE_STUDY.md) cover the implementation and its evidence.

## Paper workspace

Maker50 and FQN50 used the reviewed predecessor of this [paper launcher](research/experiments/optimizer_wording_closeout_20261116/working/repository/native/RUN_OPTIMIZER.py) with `--route partition --max-transfer-arity 4 --budget-profile F6_BUDGET_2X_H10_V1` and one-for-one swaps (S1). The SteerDec successor manifest is `9b28e318f86ff4b8d9c1b1b6ad9e6a508f6f229dcd32f9eccdc947c294b0b1bc`, with maintenance parent `16bd9675…`. The ZIP includes the successor launcher, binding, manifest and 746 of its 774 guarded files. Completing this successor producer requires 28 separately supplied files. The ordinary CLI selects `ed0f1c74…`. [Paper command and source guard](docs/public/COMMANDS.md#paper-optimizer) · [External files](docs/public/INSTALLATION.md#external-assets)

The scripted user-loop study used the separate workspace-only `intent-execution` route. The public CLI includes ordinary pre-Maker and post-Maker intent. In the full workspace, `detailed overall/README.md` indexes the two original result packages, `02_PROJECT_STRUCTURE_AND_USAGE_HANDOFF.md` in that directory gives the study invocation, and `docs/visual_explainer/` contains the illustrated guide. [Scripted study scope](docs/public/COMMANDS.md#repaired-user-loop-study)

## What it implements

- **Maker:** source-grounded token selection, one service-count decision, and deterministic partition construction.
- **Native Optimizer:** model-suggested focus sets, host-enumerated moves, exact rational scoring, independent confirmation, and durable checkpoints.
- **User control:** constraints before Maker, ownership edits after Maker, persistent assignment rules, and explicit subsequent optimization cycles.
- **Interoperability:** complete standard partition import/export and reporting through readers compatible with the producing state.
- **Traceability:** authenticated inputs, source identities, request records, sealed endpoints, and explicit missing observations.

```mermaid
flowchart LR
    J[Declared Java checkout] --> P[Pinned Parser-B intake]
    P --> I[Accepted descriptor and source capsules]
    I --> M[Maker: one K and one partition]
    M --> B[Authenticated native binding]
    B --> N[Bounded native optimization]
    N --> E[Confirmed endpoint]
    E --> R[Compatible reporting and export]
    U[User constraints] --> M
    E --> X[Explicit ownership edit or continuation]
    X --> N
```

Prepared input starts at the descriptor/capsule boundary. Raw Java intake is a separate workflow with additional parser and toolchain requirements.

## Availability

| Available in the local candidate | What a reader can do |
|---|---|
| Runnable on CPU with the documented Python packages | Group the six shop TYPEs with `construct` and open its output. Source inspection and re-export use Python’s standard library. [Quickstart](docs/public/GETTING_STARTED.md) |
| Source with separately supplied prerequisites | The 17 registered routes include ordinary Maker/native, partition intake, intent and reporting. Full producers require their exact external files and accepted input. Scientific model work needs the pinned Linux/Colab NVIDIA L4 environment. The optional paper launcher is separate from these routes. [Installation](docs/public/INSTALLATION.md) |
| Research workspace only | The extra `intent-fidelity` and `intent-execution` routes, historical campaign inputs and outputs, and original study handoffs. The [case study](docs/public/CASE_STUDY.md) summarizes the recorded evidence. |

In the predecessor qualification, with owner-supplied inputs on an NVIDIA L4, the prepared Maker sealed 25 TYPEs into five services. The exact paper launcher ran separately from the recorded starting grouping and abstained after one provider response. It preserved all owners and Q. [Scientific qualification](docs/public/CASE_STUDY.md#evaluation-and-limits)

The shop example starts at fixed K on authored affinities. Running it exercises the constructor. Replaying a paper campaign additionally requires its original inputs, seeds, runtime, models and attempt records.

The completed **A2 amendment, reconciled on 10 November 2026**, establishes 50/50 logical completions across 51 physical main attempts, preserving the original failed attempt and 350 historical comparator observations. Its saved analysis has mixed outcomes: eight significant primary contrasts favor SteerDec and one favors RLDec. This is a post-outcome amendment on development-exposed benchmarks, not evidence of a global winner or broad raw-input coverage. See the [case study](docs/public/CASE_STUDY.md#evaluation-and-limits) for the exact scope and historical checkpoint.

SteerDec project-owned code, documentation and examples are licensed under [Apache License 2.0](LICENSE). Third-party materials and separately supplied assets retain their own terms. See the [third-party notices](THIRD_PARTY_NOTICES.md) and [license scope](docs/public/LICENSING.md). This archive contains no Git history; it does not certify historical repositories for publication.

## Export a source snapshot

```sh
python -B tools/export_source.py --output /absolute/new/path/outside/project/steerdec-source.zip
```

The exporter uses the explicit [public file list](config/public-files.json), fixed ZIP metadata, and readback verification. Use the same Python and DEFLATE versions to reproduce the ZIP digest. The exporter projects the workspace registry onto the shipped entry points and their component dependencies. The archive's `PUBLIC_MANIFEST.json` records the size and SHA-256 of every delivered member apart from the manifest itself. See [contributing](CONTRIBUTING.md) before changing source or packaging.
