# Outputs, state selection, and interpretation

[Workflows](workflows.md) · [Method](architecture.md) · [Troubleshooting](troubleshooting.md)

## Which artifact should I use next?

| Artifact | What it establishes | Appropriate next use |
|---|---|---|
| Accepted `veriarch-input.json` + `manifest.json` and all members | Source identity, full TYPE axis and source/capsule contracts | Maker or standard source authentication |
| `maker/current_monolith/BASELINE.json` | Constructed initial ownership; requires its surrounding seals/records | Inspect ownership, then use the whole subject directory with `maker-parent` |
| `FINAL_SEAL.json` + `ALL_OUTPUTS_SEALED.json` | A retained subject seal and the enclosing barrier | Preserve the call ledger, source objects, A and L0 arrays, K profile and receipt, construction, timing, exports and terminal. A blocked subject cannot become a new parent. |
| `MAKER_PARENT.json` | Selectable reference to an authenticated Maker subject | Standard native binding or explicit intent |
| `standard/EXTERNAL_ROOT.json` | External partition root or constrained admission | For constrained roots, require the verified seal, export, terminal and final production receipt before selection. |
| `PARTITION_START.json` | Bound actual start of a standard continuation | Preserve as lineage; not the final result |
| `EDITED_START.json` | Actual ownership/rules after a user edit, before native movements | Select only if that pre-optimization state is intended |
| `OPTIMIZER_RESULT_STATE.json` | Authenticated selectable endpoint, catalog, rules, revision, ancestry and native evidence references | Later explicit cycle, compatible report or standard export |
| `optimizer/ENDPOINT_SEAL.json`, `R2_RESULT.json`, journal/closure | Native confirmed endpoint and termination/closure evidence | Keep together; inspect through the producing reader |
| `RESULTS.json`, `RESULTS.presentation-v2.json` | Original report and separately derived presentation of fixed states | Compare fixed endpoints. Keep earlier presentations unchanged. |
| `REPORT_FINALIZATION.v2.json` | Endpoint, closure, report and delivery statuses plus offline work | Check each field independently. |
| `OBSERVATIONS.v2.json` | Native and translation measurements, evidence references and timing coverage | Read subtotals and unknowns explicitly. |
| Exported `steerdec-partition-v1` | Complete owners, optional names, active rules and known native reference | Compatible reimport; retain reference targets |

These locations describe the prepared/standard workflow. A raw ordinary composite retains `COMPOSITE_STATUS.json`, `report/RUN_RESULTS.json`, `report/USAGE.json` and native evidence. `report ordinary-report` publishes a separate presentation with `original_status`. It can recover a closed endpoint after failure at `official_report`. It records missing originals and preserves the original failure. A contradictory status, seal, source, metric change, clock or usage record blocks reporting success even when the endpoint verifies.

Producer identity selects the comparison. A v1.1 import can have an original report without `next_state`. Its `all_user_edits_from_Maker` measures Maker to edited start. The current report computes Maker to endpoint separately. Keep the original bytes with their own reader. [Compatibility and reviewed revision](../components/workflow_v2/README.md#compatibility-with-earlier-work)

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

`new_model_calls` on a live result covers physical generation starts in this invocation. The `invocation` record distinguishes reservations, physical starts and completed responses. The original usage distinguishes `observed_transport_responses` from provider-confirmed `completed_responses`. A reused endpoint and offline `finalize` both have zero new calls. A recovered accepted translation may precede fresh optimizer starts. `original_usage` points to the observations of the producing operation. `finalization_work` describes offline work alone. These counts exclude provider setup loads. In `original_status`, `report_at_first_finalization` records whether a saved report existed or had to be derived.

A continuation from `PARTITION_START.json` has no translation. An edit credits a translation only through a matching submission, selected revision, request, accepted response and edited revision. Preserve `<out>.intent-reservation.json`, `<out>.translation/`, `<out>.episode-reservation.json` and `<out>/EPISODE.json` with the associated operation. Legacy ownership can be `UNAVAILABLE`.

Read each counter’s `retained_subtotal`, `observations`, `expected_physical_starts`, `complete` and `total` together. Missing cache counts and durations stay unknown. A subtotal becomes a total only with complete coverage. Counters do not establish billing. Setup, native wall time, transport and nested segments overlap. Durations use labeled nanoseconds or seconds. The current native archive closes its timing snapshot inside `aggregate_export`. That open packaging span is excluded from measured work. Other incomplete execution spans remain unknown. A verified public timing also has to agree with the original invocation counters. Newly measured finalization time cannot recover missing original evaluation time.

For a compatible completed result missing its derived report, use `report finalize --from-state ...`. It may authenticate Q and compute official metrics, with zero new model calls. Live publication, duplicate lookup and offline finalization share a lock. A busy operation must finish first. Repeated finalization retains the original receipt. Valid existing reports are preserved. Keep any conflicting report and investigate it.

If the current endpoint was sealed before the state pointer could be saved, give `report finalize` the original destination `<out>/OPTIMIZER_RESULT_STATE.json`. Recovery verifies the start, reservation, episode, native campaign, archive, result and seal before recreating that pointer. It cannot reconstruct an incomplete scientific episode or supply a missing seal.
