# Command reference

[Workflows](workflows.md) · [Outputs](outputs.md) · [Developer guide](development.md)

The executable registry is [config/routes.json](../config/routes.json). Use `python -B -m steerdec COMMAND ROUTE -- PRODUCER_ARGUMENTS` from the extracted root. The outer `--` separates wrapper arguments; it does not make producer work an inspection.

## Paper Optimizer

The optional source under [the paper launcher](../research/paper-optimizer/RUN_OPTIMIZER.py) binds the renamed successor `9b28e318f86ff4b8d9c1b1b6ad9e6a508f6f229dcd32f9eccdc947c294b0b1bc` manifest and maintenance parent `16bd9675f150e5cd8a99875ed84be9603b4380f5f0df18261aafe9e6bfad5b76`. It selects the packed source policy internally. Before use, obtain the three external assets, 24 withheld source/metadata files and the historical tokenizer reference from an authorized holder. The reference contains a captured runtime locator. The source guard verifies all 774 members. [Installation](installation.md#external-assets) · [Working route binding](../research/paper-optimizer/WORKING_ROUTE.json)

From the extracted root, after provisioning those files, use the launcher's working file-only guard to verify the identity.

```sh
python -B research/paper-optimizer/RUN_OPTIMIZER.py --inspect-binding
```

For a **fresh** scientific episode in the pinned Linux/L4 environment, set `STEERDEC_DESCRIPTOR` to an accepted Parser-B descriptor, `STEERDEC_PARTITION` to its complete plain TYPE partition, `STEERDEC_PAPER_OUT` to a new directory and `STEERDEC_PROVIDER_CACHE` to your cache. Historical state envelopes can require additional predecessor readers at their original bound locations. This invocation starts from the extracted source root.

```sh
STEERDEC_MAIN_REPETITION_SEED=0 python -B 'research/paper-optimizer/RUN_OPTIMIZER.py' \
  --route partition --max-transfer-arity 4 --budget-profile F6_BUDGET_2X_H10_V1 -- \
  run --project "$STEERDEC_DESCRIPTOR" --partition "$STEERDEC_PARTITION" --out "$STEERDEC_PAPER_OUT" --cache "$STEERDEC_PROVIDER_CACHE"
```

T4 allows transfers of up to four TYPEs. S1 retains one-for-one swaps. The F6/H10 profile permits 30 rounds, 30 commits, 30 moved-TYPE occurrences, 90 generation starts and 90 scans. Use a fresh policy-marker namespace. Scientific execution and replay require the inputs and provisioning described above.

## Repaired user-loop study

The full research workspace used `intent-execution prepare` and `consume`, binding an accepted specification or plan with maintained standard intent producer `82d8a4ba…` and its own F6/H10 budget. The public registry omits both research-only routes, `intent-fidelity` and `intent-execution`. For supported public intent operations, use the [pre-Maker](workflows.md#constraints-before-maker) or [post-Maker](workflows.md#constraints-after-maker-and-explicit-continuation) workflow.

## Build a grouping on CPU

From the updated source root, run `python -B -m steerdec construct --input examples/shop-affinities.json --output grouping.json` with a fresh output filename. The command verifies just the registered CPU constructor and its source dependencies. Supply a whole-number K from 3 through `min(30, N)`. See the [Quickstart](quickstart.md).

## File-only tools

| Command | Behavior / success condition |
|---|---|
| `python -B -m steerdec list` | Prints route purposes/status; no scientific import. |
| `python -B -m steerdec inspect maker` | Hash-checks declared closure; missing assets may coexist with exit 0. |
| `python -B -m steerdec check-assets maker` | Exits 2 for missing assets or incomplete source coverage. A successful file check leaves execution readiness unevaluated. |
| `python -B -m steerdec inspect raw-intake prepare` | Checks the intake sources and lists the separate kit. Use `baseline` or `run` to include the ordinary Maker. |
| `python -B -m steerdec check-assets raw-intake baseline --assets /path/to/kit` | Also verifies the kit manifest and all its members. |
| `python -B -m steerdec inspect report ordinary-report --producer small_n` | Includes the selected adapter and its ordinary Maker dependency. |
| `python -B tools/install_assets.py --mapping /path/map.json --require-complete` | Verifies/copies supplied artifacts, checks all placements, exits 2 if incomplete. No download/model work. |
| `python -B tools/export_source.py --output /new/outside/path/source.zip` | Positive source export with fixed metadata and readback; refuses an existing output or output inside this source root. |

Use `inspect ROUTE [ACTION]` or `check-assets ROUTE [ACTION]`. Omission selects the union of declared actions. `--producer` narrows a composite reader. `--assets` supplies the separate kit for raw actions. Inspect `component_coverage`, `uncovered_components`, `conditional_readers_not_inspected`, `missing_external_assets` and `raw_intake_kit`. Historical ancestry may require additional readers. A changed member or unknown action fails. A missing kit prevents `check-assets` success.

## Common scientific entries

All rows below follow `python -B -m steerdec run ROUTE --`. Paths are supplied values; the continuous [workflow](workflows.md) shows shell-ready commands.

| Route / action | Required argument shape | Work performed |
|---|---|---|
| `maker` | `--descriptor D --config C --out O --provider-data P --cache K` | Model provisioning, concern/K decisions and Maker construction; optional `--source-root` authenticates an existing exact source slice, not generic parsing. |
| `report maker-parent` | `--descriptor D --baseline SUBJECT_DIR --baseline-run-id current_monolith --out FILE` | Deterministic saved-Maker authentication and reference envelope. |
| `report run-state` | `--from-state STATE --out NEW_DIR --cache K` | Native binding, one model/native episode, then finalization. |
| `report apply-intent` | `--from-state STATE --intent-file TEXT --out NEW_DIR --cache K` | Translation/edit/native episode, except blank `NO_INTENT`. |
| `report pre-maker` | `--descriptor D --out DIR` | Supply `--cache K` for live work. Optional `--intent-file` **or** `--spec-file`, `--source-root`, `--provider-data` and `--config`. Omit the cache for offline completion with a verified seal and the original submission. |
| `report finalize` | `--from-state COMPLETED_STATE` | Authenticates fixed endpoints and builds/preserves reports beside the state; may compute official metrics. |
| `report observe` | `--from-state COMPLETED_STATE --out REPORT_DIR` | Authenticated native observation supplement; optional `--calls-file` must match the already-bound member. |
| `report ordinary-report` | `--composite DIR --producer production --out FILE` | Authenticates a sealed, closed ordinary endpoint and derives its presentation offline. Also accepts `small_n`, `production_v1` and `previous_production`. |
| `report export-composite` | `--composite DIR --producer production --out PARTITION --receipt FILE --admission DIR` | Writes a verified rule-free partition and attribution receipt before publishing the standard root. Use [disjoint destinations and the same paths on retry](workflows.md#export-a-composite-endpoint). Same four producer choices. |
| `partition catalog` | `--project D --out FILE` | Source authentication and empty ownership template. |
| `partition validate` | `--project D --partition FILE` | Ownership/rules/source validation, no admission. |
| `partition admit` | `--project D --partition FILE --out NEW_DIR` | Full data-only native binding/cold restore. |
| `partition run` | `--project D --partition FILE --out NEW_DIR --cache K` | Admission followed by one native episode. |
| `partition run-state` | `--from-state STATE --out NEW_DIR --cache K` | Standard native episode; facade `report run-state` additionally finalizes its report. |
| `partition export` | `--from-state STATE --out FILE` | Authenticated complete standard partition and native reference. |
| `partition convert-fqn` | `--project D --mapping FILE --out FILE` | Exact-unique-FQN conversion; complete service mapping required. |
| `pre-maker catalog` | `--descriptor D --out FILE` | Source catalog for a structured pre-Maker specification. |
| `pre-maker preview` | `--descriptor D --out FILE --spec-file FILE` | Reports the producer, K policy and planned calls for a structured request, including ordinary delegation. A blocked ordinary domain writes `MAKER_DOMAIN_CONFLICT` and exits unsuccessfully. |
| `pre-maker execute` | `--descriptor D --out DIR` | Same live and offline rules as `report pre-maker`. Supply at most one text or JSON object file. |
| `pre-maker verify` | `--out EXISTING_DIR` | Feature receipt verification; not a provider/readiness test. |
| `intent apply-intent` | `--from-state STATE --intent-file TEXT --out NEW_DIR --cache K` | Direct standard cycle. The reporting facade also finalizes the result. |

For a direct Maker request, omit both `--accepted-input` and `--accepted-sha256` or supply both. The file must contain an object with `source` holding the exact `descriptor_sha256` and `manifest_sha256`, plus the matching `scientific_binding`. The flag digest covers the complete file bytes. A null, empty or partial envelope is invalid.

The `ordinary run` command and toolchain arguments are shown in [workflows](workflows.md#raw-java-input). `raw-intake prepare|baseline|run` requires `--assets`, `--out` and exactly one of `--source-root` or `--prepared-descriptor`. Baseline and run also require `--baseline-out`, `--provider-data` and `--cache`. The composite carries its expected commit, checkout, repository key and tree into preparation and carries the accepted descriptor and manifest hashes through baseline generation and registration. Standalone prepared-descriptor mode reports `parser_executed=false`.

For current native commands, `NATIVE_NOT_APPLICABLE` prints the eligibility counts and exits with code 2. A blank intent returns `NO_INTENT` successfully. A completed Maker baseline remains valid independently of native eligibility.

## Optional and historical routes

`packed`, `packed-rollback`, `prepared-reader`, `repairs`, `research-profile`, `focus-handles`, `exclusion`, and `exclusion-p3` fix `--source-policy packed --route optimizer_partition --` internally. Their user arguments follow that producer's partition parser. For example:

```sh
python -B -m steerdec run packed -- catalog --project /path/veriarch-input.json --out /new/catalog.json
```

Do not pass another `--source-policy` or `--route`; the public wrapper rejects those overrides. Even catalog publication on these entries writes a policy marker beside its output. Their states belong to those producers; use their retained readers and exact ancestry, not an arbitrary `report` facade. `prepared-reader` names a prepared predecessor producer, not a universal historical reader.

`small-n run` selects the small-N native adapter. Its `--release` identifies that adapter and `--maker-release` identifies the ordinary Maker. See [both release paths](workflows.md#raw-java-input). Use `production` or `small_n` for the matching current composite, `production_v1` for the previous ordinary component and `previous_production` for the earlier intake wrapper.

`report-v1` retains the preceding facade's `finalize`, `observe` and `ordinary-report` actions. `legacy-report` retains the older `finalize` and `ordinary-report` actions. Those frozen readers keep their own producer names and output formats. Use them only for their original evidence.
