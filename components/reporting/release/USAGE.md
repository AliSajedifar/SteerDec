# Completion and reporting facade v1

The supported repaired entry is `reporting_legacy/release/steerdec_complete.py`. The frozen `pre_maker_intent.py`, `optimizer_partition.py`, `user_intent_adapter.py` and `single_report.py` entries remain byte-identical. Calling them directly retains their legacy exit/report behavior. `CURRENT_RELEASE.json` and scientific defaults are unchanged.

Commands below are for the existing Linux/Colab execution environment, with the laptop trees restored byte-for-byte under `/content/steerdec_cycles`. Set `ROOT` to the actual workspace if different. Keep referenced evidence available; a native state JSON is not a self-contained export. Live commands below are instructions for a separately authorized future invocation; CPU qualification does not run them.

```bash
ROOT=/content/steerdec_cycles
F="$ROOT/reporting_legacy/release/steerdec_complete.py"
STANDARD="$ROOT/standard_partition/release"
SAVED="$ROOT/intent_v11/saved"
PROJECT="$SAVED/preparation/projection/input/veriarch-input.json"
```

## No-intent completion

Use the existing admitted descriptor, explicit cache, and a fresh output directory. Omit `--intent-file` and `--spec-file` for ordinary frozen Maker delegation. Whitespace-only text and validated-empty structured specifications take the same delegation. The wrapper checks the current terminal, barrier, sealed output, source/TYPE/ownership/K binding and invocation identity after the unchanged call. A blocked/missing/inconsistent/stale completion exits 1; genuine exceptions propagate as failure with diagnostic evidence. The wrapper never reruns Maker to repair status.

```bash
python -B "$F" pre-maker --descriptor "$PROJECT" \
  --out /content/my_fresh_baseline --cache /content/my_existing_provider_cache
# For an explicitly requested constrained run add one of:
# --intent-file /content/intent.txt
# --spec-file /content/specification.json
```

The translated-to-empty route retains its existing `finish_delegated` and receipt verification. It is distinct from omitted/blank/validated-empty delegation. Live Maker requirements, model requests, arguments, numerical/GPU requirements and defaults are unchanged. CPU qualification substitutes only the frozen call in its test harness.

## Finalize a verified continuation result offline

```bash
python -B "$F" finalize --from-state \
  "$ROOT/standard_partition/qualification/focused/direct_closed/OPTIMIZER_RESULT_STATE.json"
```

The explicit manifest is authenticated through the retained producing-version readers. The exact selected parent, edited/partition start, endpoint and original Maker/external root determine attribution. No provider, translation, episode, candidate scan, reselection or scientific-state publication occurs. A missing `RESULTS.json` is created atomically. A valid existing report stays byte-identical. `RESULTS.presentation-v1.json` is a derived view bound to it. Corrupt/conflicting reports fail without replacement. `REPORT_FINALIZATION.json` distinguishes endpoint completion, report completion and destination delivery; it records finalization duration separately. Missing original timing remains null/unavailable. Original native counters, usage records and failure evidence are retained; new finalization calls are zero.

For future explicit standard episodes and user edits, use the facade when truthful completion/report reuse is required:

```bash
python -B "$F" run-state --from-state /content/MAKER_PARENT.json \
  --out /content/new_explicit_episode --cache /content/my_existing_provider_cache
python -B "$F" apply-intent --from-state /content/new_explicit_episode/OPTIMIZER_RESULT_STATE.json \
  --intent-file /content/intent.txt --out /content/new_explicit_edit \
  --cache /content/my_existing_provider_cache
```

Completed duplicate requests first pass existing request/namespace authentication, then finalize reporting. They return `ENDPOINT_AND_REPORT_COMPLETE`, with `reused=true` and `delivery_complete=false`. Uncertain/partial work remains blocked. There is no automatic optimization loop or retry. Raw legacy duplicate labels are not upgraded by this bundle.

## Ordinary production report presentation

Ordinary raw-checkout production still runs through the pointer-selected `single_input.py run` with all existing intake/checkout/toolchain flags in `RUN_CURRENT_RELEASE.md`. That route already checks Maker completion. Once its composite is complete, use this report path for the shared safe presentation:

```bash
python -B "$F" ordinary-report --composite /content/my_completed_composite \
  --producer production --out /content/ordinary.presentation-v1.json
```

For the retained historical closeout fixture use `--producer previous_production` and `--composite "$ROOT/ordinary/saved/fresh"`. These are the only supported producing releases, pinned independently of input claims. Original registration paths must still resolve to their authentic evidence (restored directory aliases are acceptable; rewriting signed evidence is not). The original report is verified against fixed-state measurements and remains unchanged.

Every supported new view preserves raw operands and signed deltas. Relative percent is null with a specific reason for `abs(before)<1e-9`, true sign crossing, or nonpositive starting SM. `1e-10 -> 0` is suppressed; `1e-9 -> 0` is -100%. Ratio metrics Static_ICP, NED_5_20 and NED_R include percentage points; IFN uses raw units. Outcome tolerance remains EPS=1e-12. Native Q fractions, formulas, signs, selection and acceptance are unchanged. Historical Task50/65/66 reports are not rewritten.

## Maker-parent helper, then standard optimizer-only entry

```bash
python -B "$F" maker-parent --descriptor "$PROJECT" \
  --baseline "$SAVED/baselines/current_monolith" --baseline-run-id current_monolith \
  --out /content/MAKER_PARENT.json
```

The helper wraps `make_maker_manifest` and fully reloads the authenticated parent. Descriptor, baseline, run ID, output and actual N/K/Q come from explicit inputs; there are no PetClinic constants. To request a fresh optimizer-only episode, use the facade `run-state` command above, or the existing standard command:

```bash
PYTHONPATH="$STANDARD/implementation:$STANDARD/code" python -B \
  "$STANDARD/implementation/optimizer_partition.py" run-state \
  --from-state /content/MAKER_PARENT.json --out /content/new_explicit_episode \
  --cache /content/my_existing_provider_cache
```

The latter is the unchanged raw legacy entry and retains its legacy report-completion limits. Either command is a new explicitly requested episode from a sealed parent. It does not parse source, construct another Maker baseline, translate intent, or recover/reissue uncertain work. This task stops its qualification at a non-executing provider sentinel.

## Production endpoint to standard input and later edit

```bash
python -B "$F" export-composite --composite /content/my_completed_composite \
  --producer production --out /content/endpoint.partition.json \
  --receipt /content/endpoint.export-receipt.json --admission /content/imported_endpoint

PYTHONPATH="$STANDARD/implementation:$STANDARD/code" python -B \
  "$STANDARD/implementation/optimizer_partition.py" validate \
  --project /content/my_completed_composite/preparation/projection/input/veriarch-input.json \
  --partition /content/endpoint.partition.json

python -B "$F" apply-intent --from-state /content/imported_endpoint/EXTERNAL_ROOT.json \
  --intent-file /content/intent.txt --out /content/next_edit \
  --cache /content/my_existing_provider_cache
```

Export is restricted to supported completed rule-free ordinary composites. It authenticates the trusted producer, source, baseline, registration, native input, journal, exact endpoint, closure and guards. It never substitutes the Maker baseline. The standard v1 schema is unchanged: `producer` contains only name/version. A separate receipt binds the partition to all original authorities. The command invokes existing admit and reload, checking exact endpoint owners, service IDs, empty rules and rational Q.

Admission creates a **new standard root at the imported endpoint**. Later edits continue from those owners, but cumulative attribution starts at that root. The export receipt links earlier production history without inventing native ancestry. Full original-ancestry migration is deferred. Already-constrained standard/user-intent states must use existing standard `export --from-state ... --out ...`, preserving all rules and `native_state`; they cannot use this empty-rule exporter.

The standard route uses its existing successor runtime and includes the service catalog in the model view, even with empty rules. It avoids Maker work but is not request-byte-equivalent to the default production route and does not establish equivalent neural output. This bundle adds no generic optimizer-only mode on the exact production runtime, changes no smoke-specific dispatch guard, and reopens no uncertain episode.

Rollback means stop using this additive facade and select the original documented entries. No frozen producer, manifest, historical result or default pointer needs restoration.
