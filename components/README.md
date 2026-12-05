# Scientific components

Start with the [architecture guide](../docs/architecture.md) for the algorithm or the [steering guide](../docs/steering.md) for a worked user request. This directory holds the implementations selected by the public [route registry](../config/routes.json).

| Question | Source entry |
| --- | --- |
| Where does the Maker assign types to services? | [Baseline Maker](ordinary/release/code/baseline_maker_v1/build.py) |
| Where are requirements applied before construction? | [Pre-Maker requirements](pre_maker_v11/release/implementation/pre_maker_intent.py) |
| Where can a user edit a saved grouping? | [Post-Maker intent adapter](intent_v12/release/implementation/user_intent_adapter.py) |
| How can an existing partition enter the Optimizer? | [Partition admission and optimization](standard_partition/release/implementation/optimizer_partition.py) |

Several directories contain different versions of the same modules. To identify the version selected for a command, look up its route in the registry. For the separate paper configuration, use the [paper Optimizer entry](../research/README.md).
