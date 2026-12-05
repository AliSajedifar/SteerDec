# Standard partition input v1

This optional successor accepts two inputs: a complete admitted Parser-B project package (select its `veriarch-input.json`) and a `steerdec-partition-v1` JSON partition. No Maker run is required. The supported unit is the package's canonical TYPE universe; methods, files, and short class names are not inferred into TYPEs. The pinned published consumer must match the supported version; incompatible packages fail explicitly.

Run project commands in Colab/Linux with the successor and its two retained predecessor releases present. The laptop workspace is `components/standard_partition`. The Colab examples below assume that workspace and its siblings are under `/content/steerdec_cycles`.

```bash
export REL=/content/steerdec_cycles/standard_partition/release
export PYTHONPATH="$REL/implementation:$REL/code"
export PYTHONDONTWRITEBYTECODE=1
export PROJECT=/content/steerdec_cycles/intent_v11/saved/preparation/projection/input/veriarch-input.json

python "$REL/implementation/optimizer_partition.py" catalog --project "$PROJECT" --out /content/catalog.json
python "$REL/implementation/optimizer_partition.py" validate --project "$PROJECT" --partition /content/partition.json
python "$REL/implementation/optimizer_partition.py" admit --project "$PROJECT" --partition /content/partition.json --out /content/external-root
```

The catalog provides the exact project identity and canonical TYPE ID/FQN mapping, plus an intentionally empty template. Fill its services list completely before use. Each service needs a stable nonempty `id`, a nonempty `entities` list, and optionally a display `name`. Every TYPE occurs exactly once and every declared service is occupied. Service IDs may be `svc-billing`, retained `U-…` IDs, Maker IDs, or other native-compatible nonempty strings. No service relabeling is performed. For plain external input the catalog is ordered by exact service ID and members by the admitted TYPE axis. Omitted names display as the ID; supplied names are retained. Known states retain their own catalog order. `producer` is descriptive metadata only, excluded from semantic partition and revision identity; its original bytes remain covered by the external root's exact partition reference.

N comes from the admitted source; K is the occupied service count. There is no additional Maker K prior or ceiling. The existing native minimum service mass and maximum `floor(N/2)` guard apply, as do native configuration validity and occupied services. Configured episode ceilings remain 45 starts, 15 rounds/commits/movements, focus count 6, and candidate limit `max(220, 41*(K-1))`. These are computed internally and cannot be supplied as overrides.

Membership supplies initial ownership only. It does not pin or join the listed TYPEs. Only `constraints` adds assignment restrictions, using exactly `pins`, `together`, `separate`, `allowed`, and `forbidden`. All current owners must already satisfy them. Together rules preserve individual native TYPE components; they do not add a new group move, so large groups may have limited mobility. Rules remain active through exports and later explicit user edits. No new general rule-removal API is provided.

`validate` checks the public lists, project, rule consistency, native mass guard, and any known-state reference. `admit` additionally runs the frozen data-only binder, verifies unchanged source arrays/cards and exact Q, installs explicit rules in the current runtime, and verifies cold restoration. It publishes an immutable `EXTERNAL_ROOT.json` and `DERIVED_BINDING.json`. There is no parser, Maker, translator, optimizer search, or provider setup in those operations. Unsupported source constraints fail rather than being discarded. Scores, graph arrays, budgets, histories, and claimed success fields are not accepted from callers.

To convert a mapping of exact unique FQNs, supply `{"services":[{"id":"svc-billing","name":"Billing","entities":["org.example.Bill"]},…]}` with complete memberships. The converter rejects ambiguous or unknown FQNs, handles, file paths, and short names; it does not use a model. Add explicit constraints using the resulting canonical IDs.

```bash
python "$REL/implementation/optimizer_partition.py" convert-fqn --project "$PROJECT" --mapping /content/fqn-mapping.json --out /content/partition.json
```

One explicit native Optimizer episode, with no translator:

```bash
python "$REL/implementation/optimizer_partition.py" run --project "$PROJECT" --partition /content/partition.json --out /content/one-episode --cache /content/steerdec-model-cache
# Or select an already authenticated state directly:
python "$REL/implementation/optimizer_partition.py" run-state --from-state /content/external-root/EXTERNAL_ROOT.json --out /content/one-episode --cache /content/steerdec-model-cache
```

Only these `run` operations set up the existing provider and invoke the existing constrained Optimizer. Use a fresh output directory. One cycle ends at the native stop and publishes `OPTIMIZER_RESULT_STATE.json` only after genuine closure verification. Completed duplicate requests authenticate and reuse their result without dispatch. An existing incomplete/uncertain request is never automatically reissued. A later explicitly requested cycle uses the prior verified endpoint and a new output namespace; there is no automatic loop or cycle-count cap.

Known-state exchange preserves provenance and exact final owners:

```bash
python "$REL/implementation/optimizer_partition.py" export --from-state /content/one-episode/OPTIMIZER_RESULT_STATE.json --out /content/endpoint-partition.json
python "$REL/implementation/optimizer_partition.py" admit --project "$PROJECT" --partition /content/endpoint-partition.json --out /content/unused-for-known-state
```

Exports always include all active constraints and an exact `native_state` reference with revision. Relative paths resolve against the partition file. Retain the referenced state, ancestry, native archives, evidence, project package, and pinned producing releases together when moving a known-state bundle. The JSON alone cannot prove native completion. Missing/stale evidence, changed constraints/owners/names, wrong project, or mismatched revision fails closed. `admit` returns the original authenticated state for a matching native reference; it does not create a second root. A plain external payload intentionally declares a new root and makes no claim about a historical native run.

The unchanged one-request User Intent route also accepts `EXTERNAL_ROOT.json` or its verified descendant:

```bash
python "$REL/implementation/user_intent_adapter.py" apply-intent --from-state /content/one-episode/OPTIMIZER_RESULT_STATE.json --intent-file /content/request.txt --out /content/next-user-cycle --cache /content/steerdec-model-cache
```

This explicit user-edit route retains the existing translator. Plain admission and direct `run` do not invent user prose or call it. External reports identify the external root, selected parent, actual edited or direct start, and endpoint. Cumulative deltas refer to that external root. Maker-root records retain their original labels. Retained V1.1/V1.2 states are authenticated by the exact pinned V1.2 reader and its V1.1 boundary; unknown producers are rejected. Production `single_input` and scientific defaults are unchanged.

Python APIs in `optimizer_partition` are `catalog`, `validate`, `admit`, `export`, `convert_fqn`, `run`, and `run_state`. They have the same argument order and behavior as the CLI. A returned admitted state includes `path`, `revision_id`, `base_snapshot_id`, `assignment`, `catalog`, `rules`, and exact `Q_exact`. The schema is `partition.schema.json`; files in `examples` are fictional format examples, not project evidence. Qualification generates real fixtures separately under the task's `qualification` directory.

Qualification command (CPU; no model calls):

```bash
python "$REL/implementation/qualify_partition.py" /content/steerdec_cycles/standard_partition focused
```

Synthetic zero-round closure fixtures use genuine native checkpoint/export/audit/readback. They demonstrate lifecycle integration, not architectural quality or live neural performance. The new route is available explicitly and is not a production promotion.
