# User workflows

[Overview](../README.md) · [Installation](installation.md) · [Command reference](commands.md) · [Outputs](outputs.md)

## Choose a workflow

| Goal | Recommended route |
|---|---|
| Inspect source without scientific dependencies | `inspect maker` or `inspect report` |
| Construct from accepted prepared input, then optimize | `maker` → `report maker-parent` → `report run-state` below |
| Express requirements before a partition exists | `report pre-maker` |
| Change an authenticated ownership state | `report apply-intent` |
| Continue an existing endpoint without a new edit | `report run-state` |
| Use an externally supplied complete partition | `partition catalog/validate/admit` → `report run-state` |
| Start with a clean raw Java checkout | `ordinary run`, with the separate raw kit |
| Inspect saved observations | `report observe`, only for its compatible states |

The walkthrough uses ordinary Maker followed by the standard constrained-capable native successor. It does not claim byte-identical requests to the raw ordinary composite or to a frozen study. Keep optional packed/repaired producers and their readers explicit.

The [current releases and their readers](../components/workflow_v2/README.md) are source revisions with no new runtime qualification. Use the specified Colab/Linux L4 environment for scientific runs. The [Quickstart](quickstart.md) covers the separate fixed-K CPU constructor. Commands under `run` dispatch real work, including file creation for admission, reporting and export.

## Prepared Maker-to-native workflow

This is one continuous worked configuration for **your supplied accepted input**, not a bundled runnable benchmark. No authenticated fixture with established redistribution permission was selected. Read [input anatomy](../examples/input-format.md), obtain the actual input and assets, then complete [installation](installation.md).

### 1. Set paths and verify prerequisites

Copy [first-run.env.example](../examples/first-run.env.example) to `/content/first-run.env`, edit its absolute paths, and load it in the Bash session used below:

```sh
set -euo pipefail
. /content/first-run.env
cd "$STEERDEC_ROOT"
test -f "$STEERDEC_DESCRIPTOR"
test ! -e "$STEERDEC_RUN_ROOT"
mkdir -p "$STEERDEC_RUN_ROOT"
python -B -m steerdec check-assets maker
python -B -m steerdec check-assets partition catalog
python -B -m steerdec check-assets report maker-parent
python -B -m steerdec check-assets report run-state
```

The checks cover the declared files for these actions. Input semantics and provider readiness are separate. Create a fresh `STEERDEC_RUN_ROOT` and leave its episode subdirectories absent. Keep `veriarch-input.json`, `manifest.json` and the exact declared members together. An alternative descriptor name or an extra file in that bundle fails admission.

### 2. Authenticate the project and obtain its catalog

```sh
python -B -m steerdec run partition -- catalog \
  --project "$STEERDEC_DESCRIPTOR" --out "$STEERDEC_RUN_ROOT/catalog.json"
```

This is deterministic scientific data authentication and catalog publication, with no model call or raw parse. It validates the exact published source member set, consumer identity, TYPE axis and source contract. The output has `project.preparation_id`, `project.descriptor_sha256`, canonical `entities`, and an intentionally empty partition `template`. The empty template is not a valid partition. If authentication fails, restore the authentic supplied input; do not edit its hashes.

### 3. Run one prepared Maker construction

```sh
python -B -m steerdec run maker -- \
  --descriptor "$STEERDEC_DESCRIPTOR" \
  --config "$STEERDEC_ROOT/components/ordinary/release/metadata/METHOD_CONFIG.json" \
  --out "$STEERDEC_RUN_ROOT/maker" \
  --provider-data "$STEERDEC_ROOT/components/ordinary/release/code" \
  --cache "$STEERDEC_PROVIDER_CACHE"
```

Maker checks the prepared descriptor and manifest, the source identity and the selected files before provider setup. It accepts a registered method config with identical bytes and the original or exactly relocated calibration files. If no subject passes admission, the source failure remains in the output and no provider starts. For a valid subject, Maker makes bounded source-token selections and one K decision. The single subject directory is `maker/current_monolith/`.

A blocked invocation exits unsuccessfully, even if `FINAL_SEAL.json` was written. Preserve all its evidence. Successful publication requires a `SEALED` terminal, timing, `BASELINE.json`, `BASELINE_EXPORT.json`, `CONSUMER_HANDOFF.json`, a matching seal and a `COMPLETE` barrier in `../ALL_OUTPUTS_SEALED.json` with one run and one final baseline. Parent creation and reload check that these records agree.

### 4. Create an authenticated selectable Maker parent

```sh
python -B -m steerdec run report -- maker-parent \
  --descriptor "$STEERDEC_DESCRIPTOR" \
  --baseline "$STEERDEC_RUN_ROOT/maker/current_monolith" \
  --baseline-run-id current_monolith \
  --out "$STEERDEC_RUN_ROOT/MAKER_PARENT.json"
```

The command authenticates the whole subject directory, writes a reference envelope binding the seal and completion evidence, and returns its path, revision, N, K and Q. Preserve the Maker directory and original input. Reload authenticates these references again.

### 5. Bind and run one native episode

```sh
python -B -m steerdec run report -- run-state \
  --from-state "$STEERDEC_RUN_ROOT/MAKER_PARENT.json" \
  --out "$STEERDEC_RUN_ROOT/native" --cache "$STEERDEC_PROVIDER_CACHE"
```

The standard route invokes the real data-only consumer, authenticates the exact owners/source, and publishes `native/PARTITION_START.json` and the derived binding before provider setup. It then performs one model-guided native episode with the existing bounds and finalizes its fixed endpoint report. No manual conversion of `BASELINE_EXPORT.json` into a standard partition is needed or supported by this recipe.

A completed invocation returns `ENDPOINT_AND_REPORT_COMPLETE`, the `result_state` path and report/receipt paths. The selectable endpoint is:

```sh
ENDPOINT="$STEERDEC_RUN_ROOT/native/OPTIMIZER_RESULT_STATE.json"
```

Check `REPORT_FINALIZATION.v2.json` for `scientific_endpoint_complete`, `scientifically_closed`, `report_complete` and `delivery_complete` separately. A confirmed endpoint can exist with narrower audit closure. See [outputs](outputs.md).

### 6. Read observations and export the exact endpoint

```sh
python -B -m steerdec run report -- observe \
  --from-state "$ENDPOINT" --out "$STEERDEC_RUN_ROOT/native-observations"
python -B -m steerdec run partition -- export \
  --from-state "$ENDPOINT" --out "$STEERDEC_RUN_ROOT/final-partition.json"
```

`observe` authenticates retained native evidence and writes `OBSERVATIONS.v2.json` without starting a model or optimizer episode. Publication success is distinct from measurement completeness. Translation usage or whole-invocation time may remain unavailable.

`export` authenticates the selected state, writes `steerdec-partition-v1`, and reloads its binding. It preserves owners, service catalog, constraints and the `native_state` reference. A standalone exported JSON is therefore not a self-contained ancestry bundle. Keep its referenced input, producers and run directories. No remote delivery is performed; copied delivery bytes need their own readback receipt.

## Constraints before Maker

Pre-Maker requirements constrain a partition that does not yet exist. Use the source catalog, not a previous ownership snapshot:

```sh
python -B -m steerdec run pre-maker -- catalog \
  --descriptor "$STEERDEC_DESCRIPTOR" --out "$STEERDEC_RUN_ROOT/pre-catalog.json"
```

The catalog supplies the exact `catalog_id` and TYPE references. Fill [pre-maker-spec.example.json](../examples/pre-maker-spec.example.json) using that catalog, or write a UTF-8 request. Every declared service needs a nonblank ID. Handles, IDs and display names must identify a single service even when no rule mentions it.

For a structured request, inspect the producer and K policy before generation.

```sh
python -B -m steerdec run pre-maker -- preview \
  --descriptor "$STEERDEC_DESCRIPTOR" --spec-file /content/my-pre-maker-spec.json \
  --out "$STEERDEC_RUN_ROOT/pre-preview.json"
```

Read `delegated`, `producer`, `K_policy.allowed_K` and `planned_calls`. The number of concern pages depends on the later page plan. To request generation, submit one form.

```sh
python -B -m steerdec run report -- pre-maker \
  --descriptor "$STEERDEC_DESCRIPTOR" --spec-file /content/my-pre-maker-spec.json \
  --out "$STEERDEC_RUN_ROOT/constrained-maker" --cache "$STEERDEC_PROVIDER_CACHE" \
  --provider-data "$STEERDEC_ROOT/components/standard_partition/release/code"
```

For text, replace `--spec-file ...` with `--intent-file /content/my-requirements.txt`. Direct `pre-maker execute` and `report pre-maker` reject repeated or conflicting forms. A specification must be a JSON object. Preview accepts a specification alone. Structured input skips translation. Nonblank text can invoke one translation after the input-only mass check. The translated restrictions are checked before further inference. An exact or singleton constrained K skips K generation. See [the method](architecture.md#constraints-and-explicit-cycles).

For an effective constrained request, keep `maker/CONSTRAINED_SEAL.json`, `TIMING.json`, the provider attempts, `FINAL_PARTITION.json`, `TERMINAL_STATUS.json` and `PRODUCTION_RECEIPT.json`. The last receipt permits selection only when the earlier records agree. The native parent is `constrained-maker/standard/EXTERNAL_ROOT.json`. Pass it explicitly to `report run-state` with a fresh output directory. Data-only admission starts no native episode.

If publication failed after a sound seal, repeat the same command with the original input, submission, output path and calibration bytes. Omit `--cache` to allow only offline completion. `COMPLETED_OFFLINE` preserves earlier failures and unknown or failed cleanup. `SUCCESS` describes a clean first attempt. `COMPLETED_AFTER_RETRY` retains the preceding attempts. A reserved call with missing or uncertain evidence blocks further dispatch. With a cache, a verified pending operation may still issue never-reserved calls.

Omission, blank text or a valid empty specification delegates to ordinary Maker. An empty specification can omit `catalog_id`. Any supplied ID must match. At N=3 an empty request has no allowed K and preview reports `MAKER_DOMAIN_CONFLICT`. At N=4 ordinary Maker schedules one K request even though only 3 is allowed. Use `current_monolith` with `maker-parent` after ordinary delegation.

For nonblank text translated to empty, keep the translation, `CALL_RESERVATIONS.json`, `DELEGATION.json`, `legacy/current_monolith`, `DELEGATED_COMPLETION.json` and `DELEGATED_MAKER_PARENT.json` together. Only the original complete delegated run can finish that reservation. A raw response alone never permits reuse.

Keep `provider_attempts/`, `setup_attempts/` and `failures/` with the parent. The v2.3 delegated receipt binds the translation, ordinary selection policy, child request, parent location and retained attempt history. `SUCCESS_DELEGATED` indicates a clean attempt. `COMPLETED_DELEGATED_WITH_HISTORY` preserves the child's sealed result alongside earlier failures or additional attempts. Check `parent_provider.cleanup_status` for `COMPLETE`, `FAILED` or `UNKNOWN`.

## Constraints after Maker and explicit continuation

Write a UTF-8 request against the exact selected catalog, for example keeping two identified TYPEs together or pinning a TYPE to a named existing service. Unambiguous IDs/FQNs are preferable to ambiguous simple names. Then:

```sh
python -B -m steerdec run report -- apply-intent \
  --from-state "$ENDPOINT" --intent-file /content/my-edit.txt \
  --out "$STEERDEC_RUN_ROOT/edit-cycle" --cache "$STEERDEC_PROVIDER_CACHE"
```

A fresh cycle checks native eligibility before translation, edits the selected revision, invokes one native episode and reports. The next selectable state is `edit-cycle/OPTIMIZER_RESULT_STATE.json`. `edit-cycle/EDITED_START.json` contains the edit before native movements. Keep its references, the sibling reservation and the translation directory. Blank text returns `NO_INTENT` and starts no provider or edit. Reusing the same completed cycle reports zero new calls.

Plans can add or remove services, reduce the count, place or pin TYPEs, enforce together or separate rules, forbid destinations and restrict allowed destinations. Check temporary references, display names and service IDs across the entire batch. Each alias must identify a single service regardless of command order. Different aliases can refer to the same service. Existing IDs with the `new:` prefix remain valid. There is no generic rename, unpin or rule deletion. Native improvement is measured from the edited start.

For a later continuation without a new edit:

```sh
python -B -m steerdec run report -- run-state \
  --from-state "$STEERDEC_RUN_ROOT/edit-cycle/OPTIMIZER_RESULT_STATE.json" \
  --out "$STEERDEC_RUN_ROOT/continuation" --cache "$STEERDEC_PROVIDER_CACHE"
```

A new explicit episode is different from recovery of uncertain work. Do not create a new allowance to bypass a pending request. See [recovery guidance](troubleshooting.md).

## Standard external partitions

Use the catalog from step 2, then fill complete ownership in its standard template: every canonical TYPE exactly once, no empty service, actual occupied K and native mass guards satisfied. Membership alone does not create a persistent pin. If `constraints` is present it has all five keys; a declared `native_state` must remain valid and is never ignored on failure.

```sh
python -B -m steerdec run partition -- validate \
  --project "$STEERDEC_DESCRIPTOR" --partition /content/my-partition.json
python -B -m steerdec run partition -- admit \
  --project "$STEERDEC_DESCRIPTOR" --partition /content/my-partition.json \
  --out "$STEERDEC_RUN_ROOT/external-root"
```

`validate` authenticates data and returns `VALID`; it does not prove a full native bind. `admit` performs the actual data-only bind and cold restore, without model work, and returns the selected parent path. For a plain partition this is `external-root/EXTERNAL_ROOT.json`. If the payload already references a valid known native state, admission returns that state instead; use the returned path rather than assuming a new root was created. Pass it to `report run-state` explicitly.

`partition convert-fqn --project ... --mapping ... --out ...` requires real, unique, exact FQNs for a complete service mapping. Use canonical IDs when a name is missing, null or ambiguous. The mapping has only `services`. Add canonical rules after conversion. External K follows native occupancy, mass and focus requirements. Fixed-endpoint evaluation accepts admitted maps with two or more than 30 services. This does not guarantee provider admission for a particular input.

## Raw Java input

`raw-intake prepare` needs the separate pinned kit and the applicable toolchains in [installation](installation.md). `raw-intake baseline` and `raw-intake run` also need the ordinary Maker placements. The raw composite below binds its native adapter and ordinary Maker before Java preparation.

```sh
RAW_ASSETS=/content/supplied-raw-kit
JAVA_CHECKOUT=/content/source-checkout
JDK_HOME=/content/supplied-jdk
MAVEN_HOME=/content/supplied-maven
MAVEN_ARCHIVE=/content/supplied-maven.zip
EXPECTED_COMMIT=REPLACE_WITH_EXACT_CHECKOUT_COMMIT
REPOSITORY_KEY=my-project
PRODUCTION_ROOT=src/main/java
python -B -m steerdec check-assets raw-intake prepare --assets "$RAW_ASSETS"
python -B -m steerdec check-assets ordinary run --assets "$RAW_ASSETS"
python -B -m steerdec run ordinary -- run \
  --assets "$RAW_ASSETS" --release "$STEERDEC_ROOT/components/workflow_v2/ordinary" \
  --intake "$STEERDEC_ROOT/components/workflow_v2/intake.py" \
  --source-root "$JAVA_CHECKOUT" --expected-commit "$EXPECTED_COMMIT" \
  --repository-key "$REPOSITORY_KEY" --production-root "$PRODUCTION_ROOT" \
  --java-home "$JDK_HOME" --maven-home "$MAVEN_HOME" --maven-archive "$MAVEN_ARCHIVE" \
  --provider-data "$STEERDEC_ROOT/components/ordinary/release/code" \
  --cache "$STEERDEC_PROVIDER_CACHE" --run-id my-first-raw-run --out "$STEERDEC_RUN_ROOT/raw-composite"
```

This fresh composite runs intake, Maker, ordinary native binding and reporting in sequence. Repeat `--production-root` for additional production roots. Set `--build-descriptor` to the repository-relative Maven descriptor. Checkout, tree, parser package, descriptor and manifest must agree from preparation through readback.

For a repository-root layout use `--production-root .` with explicit exclusions such as `--exclude src/test --exclude target`. Only use this when all remaining tracked Java files are production inputs. File identities stay repository-relative, for example `src/Foo.java`. A more specific matching root such as `src/main/java` wins. The pinned Java selector compares literal path lengths. A single UTF-16 unit such as `x` can tie with `.` and lose to it in sorted order. Intake rejects that conflicting combination before Java or Maven. Excluding the entire repository is also invalid.

Preserve the complete preparation directory, including `ADAPTER_PIN.json`, `scope.json`, `intake/source-inventory.json`, the Java path ledger, build records and source snapshot. Keep `MAVEN_DISTRIBUTION.json`, the copied ZIP, content-addressed POSIX launcher and both settings files together. `INPUT_PREPARATION.json` binds the effective roots, exclusions, Maven selection, file inventory and adapter members. The child, registration and composite reader check that evidence without the live checkout or Maven home. An independently supplied prepared bundle retains its file-only admission path.

For `small-n run` use the same arguments with `--release "$STEERDEC_ROOT/components/workflow_v2/small_n"` and `--maker-release "$STEERDEC_ROOT/components/workflow_v2/ordinary"`. The latter defaults to the current ordinary selector. A successful small-N native run needs its own reader.

Both composites and standard native episodes need six distinct selectable components. If Maker completed but fewer than six are available, `NATIVE_NOT_APPLICABLE` preserves that baseline, starts no optimizer and exits unsuccessfully. The ordinary Maker prior has its own bounds. At N=3 the interval is empty (`MAKER_DOMAIN_CONFLICT`). At N=4 it permits K=3. Fixed-K CPU construction uses separate bounds. An imported assignment with two occupied services can still be measured when it meets the native mass and occupancy rules.

Use `report ordinary-report --composite "$STEERDEC_RUN_ROOT/raw-composite" --producer production --out "$STEERDEC_RUN_ROOT/raw-presentation.json"` for the ordinary adapter. Use `--producer small_n` for its small-N counterpart. See the [command reference](commands.md) for historical readers.

### Export a composite endpoint

To start a new standard history from a sealed, rule-free composite endpoint, keep the original evidence and use three separate destinations outside it.

```sh
python -B -m steerdec run report -- export-composite \
  --composite "$STEERDEC_RUN_ROOT/raw-composite" --producer production \
  --out "$STEERDEC_RUN_ROOT/import/partition.json" \
  --receipt "$STEERDEC_RUN_ROOT/import/receipt.json" \
  --admission "$STEERDEC_RUN_ROOT/import/standard"
```

Start with absent destinations. The partition and receipt must be files outside the admission directory and its `.staging` sibling. Reserve the adjacent `.operation.lock` paths. The exporter checks the producer, endpoint, exact Q, empty rules and original evidence. It writes the two files before publishing `standard/EXTERNAL_ROOT.json`. The receipt links the new root to its earlier history.

After an interruption keep all files and repeat the same command with the same producer and paths. The exporter revalidates the operation and existing bytes, completes missing publication steps and reloads the root. It never requests model work. Preserve conflicting or unidentified files for review.
