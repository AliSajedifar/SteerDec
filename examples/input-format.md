# Input anatomy and example configuration

[Getting started](../docs/quickstart.md) · [Prepared workflow](../docs/workflows.md#prepared-maker-to-native-workflow)

The [shop affinities](shop-affinities.json) are a runnable fixed-K constructor input for the [Quickstart](../docs/quickstart.md). Its six fictitious TYPE names and two numeric matrices were authored for this example. The other configuration examples illustrate inputs you supply yourself. Full project admission requires your accepted Parser-B bundle and its source/identity receipt. This source selection includes no redistributable authenticated project fixture.

## Prepared input directory

The descriptor's `roles` and the original `manifest.json` determine the actual names and complete membership. A typical published bundle contains:

```text
accepted-input/
  veriarch-input.json       unassigned descriptor, exact preparation/source binding
  manifest.json             exact member sizes and hashes
  facts.jsonl               admitted source facts
  consumer.py               pinned data-only native consumer
  native/...                TYPE components and native/source context
  model-evidence/...        fact/source index and declaration evidence
  source/...                authenticated source capsules/bytes
```

This is an anatomy sketch, not a minimal file list you can assemble by hand. Preserve all declared members and exclude unexpected extra files from the accepted directory. The current unassigned boundary requires `baseline_required: true`, `chosen_k: null`, `universe_mode: "B_FULL_SOURCE_TYPES_V1"`, exact canonical TYPE coverage, and the matching published consumer/source contracts.

## Standard partition

Use `partition catalog` on the actual descriptor to obtain `project.preparation_id`, `project.descriptor_sha256` and the canonical TYPE list. Its `template.services` is intentionally empty. Fill it with records having `id`, optional `name`, and a nonempty `entities` list containing **every** returned TYPE exactly once across all services. Do not replace canonical IDs with guessed names or illustrative hashes.

The schema is [partition.schema.json](../components/standard_partition/release/partition/partition.schema.json). Optional constraints contain all five keys: `pins`, `together`, `separate`, `allowed`, `forbidden`. Membership itself does not pin an entity. A supplied `native_state` refers to authentic existing evidence, not a place to invent a digest.

## Pre-Maker specification

[pre-maker-spec.example.json](pre-maker-spec.example.json) illustrates fewer than five services, an Audit service, one pin, a together pair, a separate pair and a prohibited destination. Replace `catalog_id` with the actual `pre-maker catalog` value and map every displayed TYPE handle to your own catalog and intended requirement. The example does not assert that your source has six such handles or admits these constraints. Do not submit it unchanged.

Use `pre-maker preview --descriptor ... --spec-file ... --out ...` to inspect the K policy and planned calls. The planner enforces the [native profile](../docs/installation.md) and necessary ownership bounds. Passing these checks cannot guarantee a successful greedy construction.

The following complete empty form delegates to ordinary Maker. A supplied `catalog_id` must match, even for this form.

```json
{
  "schema_version": "steerdec-pre-maker-spec-v1",
  "k_clauses": [],
  "services": [],
  "rules": {"pins": {}, "together": [], "separate": [], "allowed": {}, "forbidden": {}}
}
```

## Local configuration

[asset-map.example.json](asset-map.example.json) illustrates how to map the three binary digests to local files. For full producer verification, add the other authorized files by the exact digests in the [placement list](../config/external-assets.json). [first-run.env.example](first-run.env.example) defines the paths reused throughout the continuous workflow and launches nothing. Keep filled local copies outside the source candidate; no credential or private operational URL is needed by these templates.
