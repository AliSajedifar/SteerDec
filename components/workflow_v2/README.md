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

When a command needs a producer, it publishes a directory of hard links under `components/.workflow-<manifest SHA>/release`. The native loader, performance freeze, evidence references and isolated workers all need the correct sibling paths. Directory assembly never modifies the linked source. Reopening a release checks each member again. Use a writable checkout on a volume supporting hard links. Keep the directory while any evidence references it. A modified release needs its own manifest. Never edit a linked member in place.

The CPU constructor has a separate view of only the members listed in `cpu_members`. The full scientific profiles require their original external placements. The raw kit remains separate. [Installation](../../docs/installation.md) explains both contracts.

The effective code hashes identify current work. Previous restoration receipts describe the original code only. The standard [inner freeze](standard/code/steerdec/performance_p3_freeze.json) binds the updated intent policy and existing exact verifier. The study configuration, model, construction algorithm and native budgets are unchanged.

## State and recovery

A new Maker parent binds the successful invocation as well as the seal. A retained seal can coexist with a blocked invocation. An accepted model response requires an independent record created after completion checks. A raw response alone cannot authorize recovery.

The standard reader routes previous standard and intent states by their pinned producer identities. It keeps historical replay in a separate interpreter. A current selection also checks the prepared input and any Maker completion. The previous ordinary adapters use `production_v1` or `previous_production`. The `report-v1` and `legacy-report` commands are reserved for historical reading. Use the current `report` to derive corrected presentations and usage. See [outputs](../../docs/outputs.md) for what the records establish.
