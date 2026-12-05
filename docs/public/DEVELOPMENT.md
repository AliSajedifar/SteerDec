# Maintainer guide

Add a per-service TYPE count to the grouping produced by the [newcomer Quickstart](GETTING_STARTED.md). The exercise below uses the ordinary CLI, makes one edit in a disposable copy and checks that every existing output field retains its value. The same source map also shows where a change to the scientific method would belong.

## Follow one input from CLI to reader

From the source root, `python -B -m steerdec construct --input examples/shop-affinities.json --output before.json` enters `main`. It loads the registry, looks up `maker` and uses `inspect_route` to verify the ordinary producer and its declared closure. A missing declared external placement is visible in inspection. A changed present member or missing source file fails verification. The full `run maker` dispatch also requires all declared assets. [CLI](../../steerdec/cli.py) · [Registry](../../config/routes.json) · [Pinned release](../../components/CURRENT_RELEASE.json)

`group_from_affinities` reads the ordered TYPE names, requested K and two matrices. It passes the verified component’s code directory, the numeric arrays and package names into `global_k62.construct.construct`. It converts the returned ownership labels to `services[].id` and `services[].entities`. `write_grouping` creates a new file. The Quickstart’s PowerShell reader compares the complete saved member list with the input and checks occupancy. This path produces an unsealed grouping. The complete Maker producer also authenticates the source, derives the matrices, chooses K and seals a handoff for a compatible consumer. [Editable adapter](../../steerdec/construct_grouping.py) · [Fixed-K constructor](../../components/ordinary/release/code/global_k62/construct.py) · [Full Maker runner](../../components/ordinary/release/code/baseline_maker_v1/run.py)

## Add the size of each service

Finish the Quickstart first. Start a PowerShell 7 session at that source root with its `.venv` present and a writable parent directory. Run these three blocks in order in the same window. The first copies the relevant source into a fresh sibling directory, reuses the known Python environment and invokes the normal CLI for the baseline.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$lab = New-Item -ItemType Directory -Path (Join-Path (Get-Item .).Parent.FullName ("reader-lab-" + [guid]::NewGuid().ToString("N")))
$null = New-Item -ItemType Directory -Path (Join-Path $lab.FullName 'components')
Copy-Item tools,config,examples -Recurse -Destination $lab.FullName
Copy-Item components/ordinary -Recurse -Destination (Join-Path $lab.FullName 'components')
Push-Location $lab.FullName
& $python -B -m steerdec construct --input examples/shop-affinities.json --output before.json
```

Open `before.json` in the lab directory. It contains `services` with entity lists. The formatter already knows their sizes, so derive the additional field directly from those lists. This edit targets only the return value of `group_from_affinities` in the lab copy. The single-match check makes an unexpected formatter version visible.

```powershell
$file = (Resolve-Path steerdec/construct_grouping.py).Path
$text = [IO.File]::ReadAllText($file)
$anchor = '        "services": services,'
$extra = '        "service_sizes": {row["id"]: len(row["entities"]) for row in services},'
if ([regex]::Matches($text, [regex]::Escape($anchor)).Count -ne 1) { throw 'Unexpected formatter version' }
[IO.File]::WriteAllText($file, $text.Replace($anchor, "$anchor`n$extra"))
```

Run the same command against the same input with a fresh result name. Read both files back. Check the sizes, then compare the entire remaining document, including the input digest, producer identity, service IDs, order and owners.

```powershell
& $python -B -m steerdec construct --input examples/shop-affinities.json --output after.json
$before = Get-Content -Raw before.json | ConvertFrom-Json
$after = Get-Content -Raw after.json | ConvertFrom-Json
if ($before.PSObject.Properties['service_sizes']) { throw 'Field already exists in baseline' }
if ($after.service_sizes.PSObject.Properties.Name.Count -ne $after.services.Count) { throw 'Wrong service count' }
foreach ($service in $after.services) {
    if ($after.service_sizes.($service.id) -ne $service.entities.Count) { throw 'Wrong size' }
}
$after.service_sizes | ConvertTo-Json -Compress
$after.PSObject.Properties.Remove('service_sizes')
if (($before | ConvertTo-Json -Depth 10 -Compress) -cne ($after | ConvertTo-Json -Depth 10 -Compress)) {
    throw 'An existing field changed'
}
'All original fields match'
Pop-Location
```

The final check printed two lines.

```text
{"S01":2,"S02":2,"S03":2}
All original fields match
```

`before.json` has six TYPEs in three services and no `service_sizes` field. `after.json` adds the three counts shown above. Both files remain in the sibling `reader-lab-<id>` directory. The working implementation of the Quickstart exposes the original output contract.

## Trace the scientific routes

The registry selects separate producer roots. Follow the selected component’s imports and matching readers. Directly importing two components’ identically named modules into the same interpreter can bind the wrong version. For an authenticated partition, a short trace is `partition catalog` → `convert-fqn` → `validate` → `admit` → `export` → `validate`. Admission of a plain external grouping writes `EXTERNAL_ROOT.json`. Export reads the referenced state and writes the standard partition. Compare exact canonical TYPE-to-service assignments on readback. [Standard partition workflow](USAGE.md#standard-external-partitions)

| Boundary | Input → output | Invariant, failure and focused check |
|---|---|---|
| Parser B and prepared input | `ordinary` calls the raw intake with a pinned kit, clean checkout, declared production roots and build/toolchain identity. Prepared execution starts at an accepted descriptor with manifest, consumer, facts and source capsules. [Composite](../../components/ordinary/release/implementation/single_input.py) · [Intake](../../components/intake/release/retained_intake_v1_3/intake.py) · [Source authentication](../../components/ordinary/release/code/global_k54/source.py) | Preserve the complete unassigned TYPE axis and exact member bytes. A changed member or consumer fails binding. With prerequisites installed, run `partition catalog` and compare the project identity and TYPE population. |
| Baseline Maker | `run maker` authenticates the descriptor, records source-grounded model selections, chooses one K and constructs owners. The subject directory contains `BASELINE_EXPORT.json`, `CONSUMER_HANDOFF.json` and `FINAL_SEAL.json`. [Build](../../components/ordinary/release/code/baseline_maker_v1/build.py) · [Runner](../../components/ordinary/release/code/baseline_maker_v1/run.py) | Every admitted TYPE has exactly one owner, with K occupied services. A blocked subject can leave a barrier. Require `ALL_OUTPUTS_SEALED.json` with `COMPLETE`, one run, one final baseline, and `SEALED` for `current_monolith`. Authenticate the subject directory with `report maker-parent`. |
| External partition intake | `authenticate_source` binds the accepted project. `normalize` checks a complete grouping. `admit` binds it with the native consumer and verifies it can be restored. `export` reloads the selected state. [Partition implementation](../../components/standard_partition/release/implementation/optimizer_partition.py) | `SOURCE_MISMATCH` identifies the wrong project, `BINDING_ERROR` a broken source contract, `INVALID_PARTITION` a malformed assignment. Check the returned state path, N, K and owners. Preserve all referenced ancestors for a later export. |
| Native Optimizer | An authenticated start and its weighted TYPE graph feed the focus, enumeration and scoring code. A committed, confirmed endpoint is selectable through `OPTIMIZER_RESULT_STATE.json`. [Focus and moves](../../components/ordinary/release/code/steerdec/v3_focus.py) · [Candidate assessment](../../components/ordinary/release/code/steerdec/weighted_assessment_p3.py) · [Controller](../../components/ordinary/release/code/steerdec/verifier_refinement.py) · [Journal](../../components/ordinary/release/code/steerdec/v3_journal.py) | Preserve fixed K, legal assignments, exact improvement and independent confirmation. A budget stop can yield a valid endpoint. A conflicting receipt blocks recovery. Compare the selected checkpoint, counters and receipt with the independently verified endpoint. |
| User intent | Pre-Maker requirements bind to a source catalog. Post-Maker requests bind to an existing revision and produce an edited start with persistent rules. A new optimization cycle needs an explicit `run-state` on the returned state. [Pre-Maker compiler](../../components/pre_maker_v11/release/implementation/pre_maker_spec.py) · [Constrained construction](../../components/pre_maker_v11/release/implementation/pre_maker_construct.py) · [Intent adapter](../../components/intent_v12/release/implementation/user_intent_adapter.py) | Check the exact catalog or revision, translation status and applied owners/rules. A stale reference or invalid plan cannot authorize an edit. `CONSTRUCTION_BLOCKED` records a failed constrained construction. Empty pre-Maker input delegates to ordinary Maker. [Commands and receipts](USAGE.md#constraints-after-maker-and-explicit-continuation) |
| Evaluation and reporting | The evaluator reads a fixed partition and source evidence. The registered `report` facade reads a compatible state and produces observations, presentation and finalization receipts. [Evaluator wrapper](../../components/ordinary/release/code/global_k54/official.py) · [Reader pins](../../components/reporting/release/bundle_runtime.py) · [Observations](../../components/reporting/release/observations.py) · [Finalizer](../../components/reporting/release/finalize.py) | Check `scientific_endpoint_complete`, `scientifically_closed` and `report_complete` separately in `REPORT_FINALIZATION.json`. Keep missing observations and their reason codes. Check coverage, units, metric status and the producing reader before comparing results. [Output contract](OUTPUTS.md) |

### Active inherited Maker helpers

The ordinary runner still imports these earlier modules. Their directory numbers identify versions with active responsibilities.

- `global_k54` authenticates source capsules, reconstructs the static call graph and sets the admissible K bounds. [Source](../../components/ordinary/release/code/global_k54/source.py) · [Graph](../../components/ordinary/release/code/global_k54/source_graph.py) · [Protocol](../../components/ordinary/release/code/global_k54/protocol.py)
- `global_k57` extracts identifiers, calibrates the structural and semantic channels on the source, then combines the selected terms into the affinity matrix. `global_k58.profile.spectrum` supplies eigenvalue/gap evidence for the single count decision. [Identifiers](../../components/ordinary/release/code/global_k57/identifiers.py) · [Features](../../components/ordinary/release/code/global_k57/features.py) · [Spectrum](../../components/ordinary/release/code/global_k58/profile.py)
- `global_k62.construct` uses `global_k60.construct` for mass, objective, merge and attachment helpers. It takes fixed K, affinities, source cosines and packages, and returns labels and a construction trace. [Inherited helpers](../../components/ordinary/release/code/global_k60/construct.py) · [Construction choices and limits](ARCHITECTURE.md#one-k-and-one-construction)

### Method settings and local paths

Ordinary native search uses six focused TYPEs with a ten-set exclusion history (F6/H10). The host enumerates single transfers, simultaneous transfers of two or three TYPEs to a legal destination, and one-for-one swaps. Each candidate must preserve K, occupancy, capacity and installed assignment rules and pass movement and cycle checks. The ordinary ceilings are 15 rounds, 15 commits, 15 moved-TYPE occurrences, 45 model starts and 45 scan entries. The endpoint is the last confirmed, published state. [Native search](ARCHITECTURE.md#native-graph-objective-and-search) · [Budget and recovery](ARCHITECTURE.md#budgets-commits-and-recovery)

The paper’s Maker50/FQN50 launcher binds the renamed successor `9b28e318…` producer. It uses `--route partition --max-transfer-arity 4 --budget-profile F6_BUDGET_2X_H10_V1`, retains one-for-one swaps (S1), and permits 30 rounds, 30 commits, 30 moved-TYPE occurrences, 90 starts and 90 scans. Ordinary `ed0f1c74…` has its own identity. The scripted user-loop case uses `intent-execution prepare` and `consume` with an accepted specification or plan and its own 15/45 budget. The candidate includes the paper launcher and selected guarded source. Its 27 external files are required for verification and execution. The original handoffs and scripted user-loop execution route are in the full research checkout. [Paper workspace and handoff](../../README.md#paper-workspace) · [Launcher and user-loop commands](COMMANDS.md#repaired-user-loop-study)

Model and tokenizer identities, prompts, seeds, K policy, graph weights, legal moves, budgets and stopping rules determine which experiment ran. Output directories, cache locations and the local paths used to supply pinned assets are operational choices. Move a cache only with its request identities and accounting intact. Give each new episode a fresh output directory and keep the original ancestors resolvable. [Installation and configuration](INSTALLATION.md#configuration-and-fresh-output-paths)

### Native Q and the four reported measures

For each service `s`, let `L_s` be the internal undirected edge weight counted once and `B_s` its incident boundary weight. Native `Q(P) = sum_s 2 L_s / (2 L_s + B_s)`, with a zero term for zero volume. A legal candidate needs exact rational `Q(child) > Q(parent)` and independent confirmation. Among eligible candidates the host prefers larger Q, then fewer moved TYPEs, then the smallest operation ID. [Exact objective and endpoint check](../../components/ordinary/release/code/steerdec/weighted_representation.py) · [Assessment](../../components/ordinary/release/code/steerdec/weighted_assessment_p3.py)

The following measures describe a fixed endpoint. Native search never uses them to rank or accept moves. [Evaluator definitions](ARCHITECTURE.md#fixed-endpoint-evaluation)

| Measure | Favorable direction | What the evaluator counts |
|---|---|---|
| SM | Higher | Unitless mean within-service density minus mean between-service density over ordered service pairs. Each distinct nonself directed TYPE pair counts once. The between-service term is undefined at K = 1. |
| Static_ICP | Lower | Fraction of admitted directed call weight crossing a service boundary. A positive aggregate count `c` contributes `1 + ln(c)` in callsite-target mode. The publication profile assigns 0 for zero observed weight only after validating a complete graph. |
| IFN | Lower | Mean number of distinct target TYPEs per occupied service reached by calls from another service. The unit is TYPEs/service. Repeated calls to the same target in the same receiving service count once. |
| NED | Lower | Fraction of all assigned TYPEs in services sized below 5 or above 20. Both endpoints are inside the band. The stored field is `NED_5_20`. The historical relative-size field `NED_R` uses a different band. |

Use the status and reason that accompany each observation. Missing or incomplete graph evidence leaves graph-based measures unavailable, invalid evidence carries an error, and undefined denominators retain their recorded status. NED uses assignment sizes. For common-axis paper comparisons the evaluator first requires complete membership of the scored population. Preserve raw fractions when a presentation renders percentages. [Structural kernel](../../components/ordinary/release/code/mono2micro_eval/metrics/structural.py) · [Publication zero-weight rule](../../components/ordinary/release/code/mono2micro_eval/publication_metrics.py) · [Size measures](../../components/ordinary/release/code/mono2micro_eval/source_entity.py) · [Research handoffs](../../README.md#paper-workspace)

## Choose the right change and check

| Intended change | Where to work and what to verify |
|---|---|
| Extend a human-readable output | Prefer an editable `tools` adapter or public reader that consumes a named format. Use a disposable input/output pair and compare complete owners, field values and provenance through the ordinary entry point, as above. |
| Extend authenticated reporting | Follow `report maker-parent` through [handoff.py](../../components/reporting/release/handoff.py) and the [Maker adapter](../../components/ordinary/release/implementation/single_adapter.py). Follow `run-state` through partition binding and report finalization. Check the matching producer/reader pins, state ancestry and closure flags. |
| Change a scientific policy | Work in a separately identified derivative. Record the change to prompts, legal moves, budget or scoring, update its actual dependency and reader chain, then qualify scope, counters, exact deltas and endpoint confirmation against the original contract. Keep historical producers, inputs, receipts and results attributable to their original versions. [Source lineage](../../config/source-lineage.json) · [Method](ARCHITECTURE.md) |
| Add a public example or helper | Select each new public file explicitly and check its dependencies and relative links. Stage 5 release qualification can verify the selected bytes in a fresh source export. [Public selection](../../config/public-files.json) · [Contribution rules](../../CONTRIBUTING.md) |

A later run on a new project is an ordinary use of the method. Reproducing a recorded study also needs its exact input, producer, runtime, seed and attempt ledgers, compatible readers, selected observations and comparator evidence. The original paper handoffs document that additional authority. [Case study and limits](CASE_STUDY.md) · [Paper workspace](../../README.md#paper-workspace)
