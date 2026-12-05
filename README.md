# SteerDec

SteerDec helps you decide which parts of a Java monolith belong in the same service. Describe a design requirement in plain English, inspect the proposed grouping, then change it and ask for another round of refinement. The output shows which service owns each Java type, including classes and interfaces.

## Steer the grouping as you go

Suppose you are splitting JPetStore. You know that an order and its line items belong together, but you want to see the rest of the design before deciding where the catalog belongs.

| Your decision | What happened in the JPetStore study |
| --- | --- |
| **Set the starting rules.** Ask for four to five services and keep `Order` and `LineItem` together. Leave their destination open. | The Baseline Maker built four services. The two order classes shared `S03`. |
| **Inspect and revise.** After seeing the grouping, ask to move `CatalogController` from `S04` to `S01` and keep it there. | SteerDec applied the edit and preserved the rule for the order classes. |
| **Refine under your rules.** Let the Optimizer look for improvements. | It moved `Order` and `LineItem` together to `S02`. `CatalogController` stayed in `S01`. |

You can stop with the saved result or use it as the starting point for another request. The [steering guide](docs/steering.md) shows the public commands, the files to inspect and a second example in which a user changes an earlier decision. The JPetStore trace comes from a scripted research run with dedicated study adapters.

## Try it

**For a first run on your computer**, the [CPU quickstart](docs/quickstart.md) walks you through setup and the shop example. If your Python environment already has the numerical dependencies, run the example from the repository root with a fresh output filename:

```sh
python -m steerdec construct --input examples/shop-affinities.json --output grouping.json
```

Open `grouping.json`. Its three services group Invoice with Payment, Cart with Order, and Label with Shipment. This small example runs the grouping algorithm with a supplied service count and pairwise scores. It needs no model or GPU.

**To steer your own Java project**, follow the [scientific setup](docs/installation.md) and the [worked steering example](docs/steering.md). This path takes a prepared project, the separately supplied model and runtime assets, and a request saved as text. If you already have a proposed decomposition, you can also [import it and start directly with the Optimizer](docs/workflows.md#standard-external-partitions).

## How the parts work together

- **The user** can choose a service count or range, keep types together or separate, or pin a type to a service. After inspecting a saved grouping, you can change a rule or request a new placement.
- **The Baseline Maker** combines connections in the code with terms the language model selects from source identifiers. For an unconstrained run the model also suggests a service count. The constructor uses this evidence to assign every admitted type to one service.
- **The Optimizer** asks the model which types to inspect. The search engine tries transfers and swaps, checks the active rules and accepts automatic moves that improve its score, Q. A user-requested edit establishes a new starting point for that search.

Read the [method](docs/architecture.md) for the construction and scoring details or the [research results](docs/research-results.md) for what the experiments measured.

## Find your way around

| If you want to… | Start here |
| --- | --- |
| Run, inspect or revise a grouping | [Workflows](docs/workflows.md) · [Commands](docs/commands.md) · [Output files](docs/outputs.md) |
| Understand input and configuration | [Example inputs](examples/) · [Input format](examples/input-format.md) |
| Read or extend the implementation | [Python package](steerdec/) · [Scientific components](components/README.md) · [Development guide](docs/development.md) |
| Find the Optimizer used for the paper | [Paper Optimizer](research/README.md) |
| Reproduce a source snapshot | [Contributing](CONTRIBUTING.md) · [Source exporter](tools/export_source.py) |

SteerDec's own code, documentation and examples use the [Apache License 2.0](LICENSE). [Third-party notices](THIRD_PARTY_NOTICES.md) cover material with separate terms.
