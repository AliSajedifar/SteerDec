# Outputs, state selection, and interpretation

[Workflows](workflows.md) · [Method](architecture.md) · [Troubleshooting](troubleshooting.md)

## Which artifact should I use next?

| Artifact | What it establishes | Appropriate next use |
|---|---|---|
| Accepted `veriarch-input.json` + `manifest.json` and all members | Source identity, full TYPE axis and source/capsule contracts | Maker or standard source authentication |
| `maker/current_monolith/BASELINE.json` | Constructed initial ownership; requires its surrounding seals/records | Inspect ownership, then use the whole subject directory with `maker-parent` |
| `FINAL_SEAL.json` + `ALL_OUTPUTS_SEALED.json` | Subject seal and enclosing Maker completion/barrier | Authenticate completion; neither is an arbitrary standard partition |
| `MAKER_PARENT.json` | Selectable reference to an authenticated Maker subject | Standard native binding or explicit intent |
| `standard/EXTERNAL_ROOT.json` | Authenticated complete external/constrained partition root | One explicit native episode |
| `PARTITION_START.json` | Bound actual start of a standard continuation | Preserve as lineage; not the final result |
| `EDITED_START.json` | Actual ownership/rules after a user edit, before native movements | Select only if that pre-optimization state is intended |
| `OPTIMIZER_RESULT_STATE.json` | Authenticated selectable endpoint, catalog, rules, revision, ancestry and native evidence references | Later explicit cycle, compatible report or standard export |
| `optimizer/ENDPOINT_SEAL.json`, `R2_RESULT.json`, journal/closure | Native confirmed endpoint and termination/closure evidence | Keep together; inspect through the producing reader |
| `RESULTS.json`, `RESULTS.presentation-v1.json` | Original and separately derived presentation of fixed states | Interpret comparisons; do not use a report as state authority |
| `REPORT_FINALIZATION.json` | Endpoint/report status and separate delivery status | Check each completeness field |
| `OBSERVATIONS.v1.json` | Immutable native timing/usage supplement with component completeness | Read known subtotals and unknown fields explicitly |
| Exported `steerdec-partition-v1` | Complete owners, optional names, active rules and known native reference | Compatible reimport; retain reference targets |

These locations describe the prepared/standard workflow. The raw ordinary composite has its own `report/RUN_RESULTS.json` and registration/native evidence; use `ordinary-report` for its supported producer. Do not rename raw results into standard envelopes.

## Completion has several meanings

`scientific_endpoint_complete` means an authenticated endpoint exists. `scientifically_closed` reports the native closure/audit result. `report_complete` means the derived report is present and agrees. `delivery_complete` remains false until an independently performed destination readback proves actual delivery. A process exit, a `COMPLETE` string, an output directory, or GPU availability alone proves none of the full chain.

`OBSERVATION_SUPPLEMENT_COMPLETE` means the supplement was published. Its `component_status` may still report partial or unavailable measurements. Retain the original producing directory and sibling evidence; moving only a state/report can lose ancestry or local observation availability.

## Reading an ownership result

The TYPE is the assignment unit. Every admitted canonical `type:...` appears exactly once in one occupied service. Human-readable handles such as `T0001` are catalog-local aliases. Service names are descriptive metadata, not proof of business responsibility, and can become less accurate after movements. Use catalog IDs for edits and preserve the original source binding.

In a user cycle, read comparisons separately:

- `current_user`: selected parent → actual edited start.
- `current_optimizer`: edited start → confirmed endpoint.
- `cumulative_net`: original Maker/imported root → endpoint.

A TYPE moved twice consumes two movement occurrences but may have zero net endpoint change. A user constraint may lower Q while a subsequent native commit strictly raises Q relative to that edited start.

## Native Q and official metrics

Native Q is the sum of each service's internal weighted-edge share, `2L/(2L+B)`, on the retained undirected integer-weighted graph. Exact rational improvement is required for native progress. Q is not the Maker modularity objective and is not the official evaluation score.

| Official measure | Direction | Meaning / units |
|---|---|---|
| SM | Higher | Mean internal directed pair density minus mean cross-service density; raw units, undefined for K=1 in this kernel |
| Static ICP | Lower | Share of admitted directed log-weighted call evidence crossing service boundaries; ratio |
| IFN | Lower | Distinct provider TYPEs exposed across service boundaries, summed then divided by occupied K; TYPEs/service |
| NED fixed 5–20 | Lower | Fraction of TYPE mass in services outside inclusive sizes 5..20 |
| NED relative | Lower | Fraction of TYPE mass outside inclusive sizes N/(2K)..3N/(2K) |

There are four families and five displayed columns; the two NED views are one family. A Q increase need not improve all five columns. A change in K can change IFN's denominator. A one-TYPE move across a NED threshold can move an entire service's mass in/out of the penalty. See [exact formulas](architecture.md#fixed-endpoint-evaluation).

Signed deltas are endpoint minus reference. ICP/NED percentage-point deltas are `100 * delta`, distinct from relative percent. The presentation suppresses relative percent for tiny baselines, true sign crossings, and nonpositive starting SM. Null with a reason is meaningful; do not replace it with zero or infinity.

## Usage, time, and recovery

Reservations, physical request starts, completed responses, token counters, and billed usage are different observations. Native usage totals can remain incomplete even when call counts are known. Provider counters are not billing receipts.

Unknown usage/time remains null. Known subtotals are not complete totals. Setup, native wall time, provider transport and nested segments overlap; do not add them as independent elapsed time. Preserve units: nanoseconds and seconds are not interchangeable. Newly measured finalization time does not recreate missing original evaluation time.

For a compatible completed result missing its derived report, `report finalize --from-state ...` is a supported saved-state operation. It may authenticate Q and compute official metrics, but starts no new provider/episode. Valid existing reports are preserved; corrupt/conflicting reports fail. Do not delete the conflicting file to force success. An uncertain or incomplete scientific episode needs its own authenticated reconciliation, not finalization or a casual rerun.
