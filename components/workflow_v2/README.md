# Workflow v2

Start from the [public CLI](../../steerdec/cli.py). The [route registry](../../config/routes.json) selects one version for each current command. This is a source-only successor. It has no new runtime qualification.

| Entry | Producer | Readback |
| --- | --- | --- |
| `maker`, `raw-intake baseline` and `raw-intake run` | [Ordinary Maker](ordinary/metadata/RELEASE_IDENTITIES.json) | [Maker completion](code/baseline_maker_v1/completion.py) |
| `ordinary run` | Ordinary Maker and ordinary native adapter | `report ordinary-report --producer production` |
| `small-n run` | Ordinary Maker and [small-N native adapter](small_n/metadata/RELEASE_IDENTITIES.json) | `report ordinary-report --producer small_n` |
| `partition`, `intent` and standard episodes through `report` | [Standard producer](standard/metadata/RELEASE_IDENTITIES.json) | [State reader](implementation/user_intent_state.py) and [reporting pins](reporting/PINS.json) |
| `pre-maker` and `report pre-maker` | [Pre-Maker feature](pre_maker/metadata/PINS.json) over the standard producer, including its ordinary delegation | `pre-maker verify` for constrained and translated-empty receipts, `report maker-parent` for an ordinary subject |
| `report` | [Reporting feature](reporting/metadata/FEATURE_IDENTITIES.json) | Explicit producer pins, including the two earlier ordinary readers |

## How a release is assembled

The [resolver](release_view.py) checks a parent manifest, the full successor file map and a short list of overrides. An override names a file here. Every other logical path names an unchanged file in the parent directory. The registry also pins the resolver, the current selector and the executable entries. The old [ordinary selector](../ordinary/CURRENT_RELEASE.json) is preserved byte for byte.

Full scientific commands publish verified copies under `components/.workflow-<manifest SHA>/release`. Keep this location available for the native loader, performance freeze, evidence links and isolated readers. Assembly uses a writable checkout and a sibling rename. Reuse rechecks both the registered files and the cached copies. Replacing a registered config with identical bytes is safe. Changes require a new release identity.

The CPU constructor copies the 12 members in `cpu_members` into temporary storage. A read-only source tree works when the output and temporary directory are writable. Full scientific profiles retain their external placements. [Installation](../../docs/installation.md) covers the separate raw kit and output filesystem requirements.

The effective code hashes identify current work. Previous restoration receipts describe the original code only. The standard [inner freeze](standard/code/steerdec/performance_p3_freeze.json) binds the updated intent policy and existing exact verifier. The study configuration, model, construction algorithm and native budgets are unchanged.

## State and recovery

The [operation ledger](code/workflow_operations.py) reserves each current Maker generation before transport. [Completion](code/baseline_maker_v1/completion.py) checks acceptances, retained arrays, profiles, construction, seals, subject terminals and the enclosing barrier. K55 capacity and the shared dispatcher agree on the 32,768-token context. The inherited ownership and concern input limit stays at 8,192. Standalone historical protocol helpers remain outside the public recovery routes.

Constrained drafts are private records. The standard [selection check](implementation/workflow_publication.py) follows the earlier scientific seal and verifies the exported partition, timing, provider cleanup and terminal before accepting the last receipt. Original user partitions keep their independent admission path. A post-Maker translation and its native episode each have a reservation beside the operation. Keep these records with the output. Live and offline writers share a nonblocking lock.

## Compatibility with earlier work

For states from [the reviewed revision](https://github.com/AliSajedifar/SteerDec/tree/c6ffc2be7680dce13d6a1c9ce174a00b3539d8cf), use that exact Git revision with its original asset layout, generated views and evidence paths. Its unqualified workflow IDs are recorded in [source lineage](../../config/source-lineage.json). Those states lack the new operation records. The current reader cannot certify or resume them. Do not copy new receipts into earlier runs.

The standard reader routes previous standard and intent states by their pinned producer identities. It keeps historical replay in a separate interpreter. A current selection also checks the prepared input and any Maker completion. The previous ordinary adapters use `production_v1` or `previous_production`. The `report-v1` and `legacy-report` commands are reserved for historical reading. Use the current `report` to derive corrected presentations and usage. See [outputs](../../docs/outputs.md) for what the records establish.
