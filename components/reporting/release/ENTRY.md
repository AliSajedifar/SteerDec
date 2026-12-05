# Saved observation supplement

This explicit derivative preserves the corrected comparator, original reports,
receipts and all scientific producer pins. Existing commands keep their behavior.

```bash
ROOT=/content/steerdec_cycles
python "$ROOT/reporting/release/steerdec_complete.py" observe \
  --from-state "$ROOT/intent_v12/continuation/OPTIMIZER_RESULT_STATE.json" \
  --out "$ROOT/reporting/observations"
```

The public result names OBSERVATIONS.v1.json, its hash and component statuses.
The immutable supplement has no creation timestamp; identical inputs at the same
destination are idempotent. A changed input requires a separate destination.
Delivery completeness remains false. The old finalizer is not invoked.

Supported evidence is a result accepted by the unchanged pinned loader, its
checked native result/archive references, authenticated native member bytes,
and exact retained journal stage/request/completion occurrences. The existing
native reader and call codec are reused. Current support is one native arm with
the required authentic saved closure and its sibling dependency layout.
Only the report destination relocates; scientific references are not rewritten.
No directories are searched for replacement evidence.

Optional --calls-file PATH locates a copy of the already bound CALLS.jsonl member.
Its digest must match the retained archive member binding, and all occurrence
checks still apply. A hint or fresh hash never creates ownership.

Logical reservations, physical starts and completed responses are distinct.
Partial observations retain counts/subtotals and explicit completeness; unknown
totals remain null. Provider tokens are reported counters, not billing.
Nanoseconds and host seconds remain separate; nested clocks are not added.
Native timing records retain invocation, segment and scope.

Translation usage and whole public-invocation timing remain unavailable because
this version consumes no retained ownership chain for them. Adjacent TIMING.json,
MODEL_CALLS.jsonl and translation files are not cost authority. Original reports
and receipts are referenced only as preserved related artifacts. Their recorded
evaluation and finalization observations are not rewritten.

Release identity: metadata/FEATURE_IDENTITIES.json. Select the prior facade to
roll back. No global pointer, producer pin or scientific default is changed.

Native usage completeness

The private _native_usage reduction runs only after the existing source, journal,
occurrence, ownership and stage-coverage checks. counts_complete retains the
original count/response rule. Aggregate complete requires that rule plus every
advertised provider metric and generation-transport duration to be complete.
Missing measurements yield PARTIAL with a usage/transport reason while valid call
counts remain known. Nested totals, retained subtotals, units and null semantics
are unchanged; only an explicitly complete zero-start ledger establishes zero.
Native timings, translation, public timing and delivery completeness remain
independent. OBSERVATION_SUPPLEMENT_COMPLETE means immutable publication succeeded;
component_status reports measurement completeness separately.
