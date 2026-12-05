# User workflows

[Overview](../../README.md) · [Installation](INSTALLATION.md) · [Command reference](COMMANDS.md) · [Outputs](OUTPUTS.md)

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

The full Maker, native and raw Java workflows below were checked against their implementations. `tools/steerdec.py run` dispatches real work, including for deterministic admission, reporting and export. Use the required task-owned Colab/Linux L4 execution environment. The [newcomer Quickstart](GETTING_STARTED.md) exercises the fixed-K constructor locally. A separate supplied-project check also exercised catalog, FQN conversion, validation, admission and export on the standard partition route.

## Prepared Maker-to-native workflow

This is one continuous worked configuration for **your supplied accepted input**, not a bundled runnable benchmark. No authenticated fixture with established redistribution permission was selected. Read [input anatomy](../../examples/INPUT_ANATOMY.md), obtain the actual input and assets, then complete [installation](INSTALLATION.md).

### 1. Set paths and verify prerequisites

Copy [first-run.env.example](../../examples/first-run.env.example) to `/content/first-run.env`, edit its absolute paths, and load it in the Bash session used below:

```sh
set -euo pipefail
. /content/first-run.env
cd "$STEERDEC_ROOT"
test -f "$STEERDEC_DESCRIPTOR"
test ! -e "$STEERDEC_RUN_ROOT"
mkdir -p "$STEERDEC_RUN_ROOT"
python -B -m steerdec check-assets maker
python -B -m steerdec check-assets report
```

The checks cover declared component files, not the provider or source semantics. `STEERDEC_RUN_ROOT` is a new container for this workflow. Do not pre-create its `maker`, `native`, or subsequent episode directories. Keep the input's original manifest member set unchanged; do not copy the input alone without its source/consumer siblings.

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

This provisions the pinned provider, makes bounded source-token selections and one K decision, and constructs one partition. It writes the single subject at `maker/current_monolith/`; the run ID is literally `current_monolith`, not the directory name you chose. Important files are `BASELINE.json`, `BASELINE_EXPORT.json`, `CONSUMER_HANDOFF.json`, and `FINAL_SEAL.json`, with provider/method/dispatch records and `ALL_OUTPUTS_SEALED.json` in the parent Maker directory.

Maker can finish with a blocked terminal recorded in its barrier. A shell exit code alone is insufficient. Require `ALL_OUTPUTS_SEALED.json.status == "COMPLETE"`, `run_count == 1`, `final_baselines == 1`, and a `SEALED` terminal for `current_monolith`. The next command authenticates those artifacts and rejects an incomplete or mismatched baseline.

### 4. Create an authenticated selectable Maker parent

```sh
python -B -m steerdec run report -- maker-parent \
  --descriptor "$STEERDEC_DESCRIPTOR" \
  --baseline "$STEERDEC_RUN_ROOT/maker/current_monolith" \
  --baseline-run-id current_monolith \
  --out "$STEERDEC_RUN_ROOT/MAKER_PARENT.json"
```

This performs deterministic authentication, writes a small reference envelope, and returns its exact path/revision, N, K and Q summary. It does not optimize. `--baseline` is the **subject directory**, not `BASELINE.json` and not the Maker parent directory. Preserve the whole Maker output and accepted input because this envelope references their authority.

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

Check `REPORT_FINALIZATION.json` for `scientific_endpoint_complete`, `scientifically_closed`, and `report_complete` separately. A confirmed endpoint can exist with narrower audit closure; `ENDPOINT_AND_REPORT_COMPLETE` does not make delivery complete. See [outputs](OUTPUTS.md).

### 6. Read observations and export the exact endpoint

```sh
python -B -m steerdec run report -- observe \
  --from-state "$ENDPOINT" --out "$STEERDEC_RUN_ROOT/native-observations"
python -B -m steerdec run partition -- export \
  --from-state "$ENDPOINT" --out "$STEERDEC_RUN_ROOT/final-partition.json"
```

`observe` authenticates retained native evidence and writes `OBSERVATIONS.v1.json`; it starts no model or new optimizer episode. Publication success is distinct from measurement completeness. Translation usage or whole-invocation time may remain unavailable.

`export` authenticates the selected state, writes `steerdec-partition-v1`, and reloads its binding. It preserves owners, service catalog, constraints and the `native_state` reference. A standalone exported JSON is therefore not a self-contained ancestry bundle. Keep its referenced input, producers and run directories. No remote delivery is performed; copied delivery bytes need their own readback receipt.

## Constraints before Maker

Pre-Maker requirements constrain a partition that does not yet exist. Use the source catalog, not a previous ownership snapshot:

```sh
python -B -m steerdec run pre-maker -- catalog \
  --descriptor "$STEERDEC_DESCRIPTOR" --out "$STEERDEC_RUN_ROOT/pre-catalog.json"
```

The published catalog supplies the exact `catalog_id` and TYPE references. Fill [pre-maker-spec.example.json](../../examples/pre-maker-spec.example.json) using that catalog, or write an explicit UTF-8 natural-language request. Submit **one** of text or structured input:

```sh
python -B -m steerdec run report -- pre-maker \
  --descriptor "$STEERDEC_DESCRIPTOR" --spec-file /content/my-pre-maker-spec.json \
  --out "$STEERDEC_RUN_ROOT/constrained-maker" --cache "$STEERDEC_PROVIDER_CACHE" \
  --provider-data "$STEERDEC_ROOT/components/standard_partition/release/code"
```

For text, replace `--spec-file ...` with `--intent-file /content/my-requirements.txt`. Text can invoke one translation; structured input bypasses that translation, but effective constraints still run Maker's concern/K/construction path. Exact/singleton K can avoid a K model call. The legal constrained count domain and greedy feasibility limits are in [the method](ARCHITECTURE.md#constraints-and-explicit-cycles).

For an effective constrained request, inspect `PRODUCTION_RECEIPT.json` and `FINAL_PARTITION.json`; its native parent is `constrained-maker/standard/EXTERNAL_ROOT.json`. Pass that parent explicitly to `report run-state` with a fresh output directory. Data-only admission is not native optimization.

Omitted/blank intent or a validated empty specification delegates to ordinary Maker. That branch produces `current_monolith`, not a constrained external root; use `maker-parent` as above. Nonblank text translated to empty has a separately authenticated delegation receipt. Check the returned branch/status before choosing the next input. Failed or uncertain translation never silently becomes unconstrained execution.

## Constraints after Maker and explicit continuation

Write a UTF-8 request against the exact selected catalog, for example keeping two identified TYPEs together or pinning a TYPE to a named existing service. Unambiguous IDs/FQNs are preferable to ambiguous simple names. Then:

```sh
python -B -m steerdec run report -- apply-intent \
  --from-state "$ENDPOINT" --intent-file /content/my-edit.txt \
  --out "$STEERDEC_RUN_ROOT/edit-cycle" --cache "$STEERDEC_PROVIDER_CACHE"
```

This is one translation, deterministic edit, one native episode, and reporting. It returns rather than running an automatic loop. A successful cycle's next selectable state is `edit-cycle/OPTIMIZER_RESULT_STATE.json`; `edit-cycle/EDITED_START.json` is the pre-optimization edit and deliberately omits later optimizer moves. Blank text returns `NO_INTENT` and starts no provider or edit.

Supported plans can add/remove services, reduce the count by an amount, place/pin TYPEs, enforce together/separate rules, forbid destinations, and restrict allowed destinations. There is no generic rename, unpin, or rule-deletion operation. A request can lower Q; the subsequent native episode compares against that actual edited start and preserves its rules.

For a later continuation without a new edit:

```sh
python -B -m steerdec run report -- run-state \
  --from-state "$STEERDEC_RUN_ROOT/edit-cycle/OPTIMIZER_RESULT_STATE.json" \
  --out "$STEERDEC_RUN_ROOT/continuation" --cache "$STEERDEC_PROVIDER_CACHE"
```

A new explicit episode is different from recovery of uncertain work. Do not create a new allowance to bypass a pending request. See [recovery guidance](TROUBLESHOOTING.md).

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

`partition convert-fqn --project ... --mapping ... --out ...` converts a complete exact-unique-FQN service mapping; ambiguity rejects. Its input has only `services`; add canonical rules after conversion. External K obeys native occupancy/capacity/focus requirements, not Maker's square-root/30 preference.

## Raw Java input

Raw intake executes parsing and build/source metadata preparation. It requires the separate pinned kit and toolchains described in [installation](INSTALLATION.md), as well as the external files for the ordinary producer. Set the following to actual supplied paths/revision before the command:

```sh
RAW_ASSETS=/content/supplied-raw-kit
JAVA_CHECKOUT=/content/source-checkout
JDK_HOME=/content/supplied-jdk
MAVEN_HOME=/content/supplied-maven
MAVEN_ARCHIVE=/content/supplied-maven.zip
EXPECTED_COMMIT=REPLACE_WITH_EXACT_CHECKOUT_COMMIT
REPOSITORY_KEY=my-project
PRODUCTION_ROOT=src/main/java
python -B -m steerdec run ordinary -- run \
  --assets "$RAW_ASSETS" --release "$STEERDEC_ROOT/components/ordinary/release" \
  --intake "$STEERDEC_ROOT/components/intake/release/retained_intake_v1_3/intake.py" \
  --source-root "$JAVA_CHECKOUT" --expected-commit "$EXPECTED_COMMIT" \
  --repository-key "$REPOSITORY_KEY" --production-root "$PRODUCTION_ROOT" \
  --java-home "$JDK_HOME" --maven-home "$MAVEN_HOME" --maven-archive "$MAVEN_ARCHIVE" \
  --provider-data "$STEERDEC_ROOT/components/ordinary/release/code" \
  --cache "$STEERDEC_PROVIDER_CACHE" --run-id my-first-raw-run --out "$STEERDEC_RUN_ROOT/raw-composite"
```

This is a fresh raw composite: intake → Maker → authenticated ordinary native binding → endpoint/report. Repeat `--production-root` only for actual declared production roots. `--exclude` and `--build-descriptor` scope intake; they are not filters to improve scores. Checkout drift, parser/kit mismatch, or unsealed Maker completion blocks the chain.

For a compatible completed ordinary composite, use `report ordinary-report --composite "$STEERDEC_RUN_ROOT/raw-composite" --producer production --out "$STEERDEC_RUN_ROOT/raw-presentation.json"`. The narrower `export-composite` accepts only completed rule-free production/previous-production endpoints, creates a new standard attribution root, and links earlier authority in a separate receipt. See [command reference](COMMANDS.md). A repackaged reader is not automatically compatible with old frozen results.
