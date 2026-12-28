# Scientific components

Start with the [architecture guide](../docs/architecture.md) for the algorithm or the [steering guide](../docs/steering.md) for a worked user request. This directory holds the implementations selected by the public [route registry](../config/routes.json).

| Question | Source entry |
| --- | --- |
| Where does the Maker assign types to services? | [Baseline Maker](ordinary/release/code/baseline_maker_v1/build.py) |
| Where are requirements applied before construction? | [Pre-Maker requirements](workflow_v2/pre_maker/implementation/pre_maker_intent.py) |
| Where can a user edit a saved grouping? | [Post-Maker intent adapter](workflow_v2/implementation/user_intent_adapter.py) |
| How can an existing partition enter the Optimizer? | [Partition admission and optimization](workflow_v2/implementation/optimizer_partition.py) |

[Workflow v2](workflow_v2/README.md) lists the current entries, their inherited modules and their readers. Use the [route registry](../config/routes.json) to distinguish these from preserved releases. The [paper Optimizer](../research/README.md) has its own configuration.
