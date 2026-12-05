# SteerDec

SteerDec combines a large language model (LLM) with graph search to propose microservice boundaries for Java monoliths. In the first stage, the **Baseline Maker** builds a service map from the source code. In the second, the **Optimizer** revisits those boundaries one change at a time. The Optimizer can also start from another tool’s design.

## How it works

**1. Build the first service map.** Calls between Java types show which parts of the program interact. Names of classes, methods and fields offer clues about what those parts do. For each eligible type, the Maker asks the LLM to select words from its own identifiers that describe its responsibility. It combines that evidence with the call graph and asks the model to propose a service count. A deterministic algorithm then assigns every analyzed type to exactly one service.

**2. Refine the boundaries.** From the current map, the LLM can nominate six types worth examining. The Optimizer tries moving types between services or swapping them. It checks the active rules and scores each legal change by how much of each service’s connectivity stays inside its boundary. If the best change found in a round improves that score, the Optimizer saves it and searches again from the new map. When the search stops, you get the last accepted grouping.

On the **Plants** application, for example, the Optimizer started from a six-service design produced by MO2oM. In one accepted move it brought `Inventory`, `ShoppingCartBean`, `OrderItem` and `ShoppingBean` into the same service while keeping all six services. [Refining an existing design](docs/research-results.md#refining-an-existing-design)

**Developers can guide either stage.** You can set a service count or range before construction, inspect the result, then ask in plain English to keep two classes together or pin one to a service. Subsequent refinement respects the accepted rules. [Steering walkthrough](docs/steering.md)

## Evaluation

The research study compared two ways to start the same Optimizer across **10 Java applications and 100 runs**. Each application had five runs from a Maker design and five from a grouping based on fully qualified Java names, with the same service count. **Maker starts reached a higher average final graph score (Q) on all ten applications.** The separately measured architectural metrics showed a mix of gains and tradeoffs. [Study design and results](docs/research-results.md#evaluation-and-limits)

## Try it

The [CPU quickstart](docs/quickstart.md) walks through setup and a six-class shop example. From the repository root, with the numerical dependencies installed, run:

```sh
python -m steerdec construct --input examples/shop-affinities.json --output grouping.json
```

Open `grouping.json` to see Invoice paired with Payment, Cart with Order, and Label with Shipment. This example exercises the constructor with a supplied service count. For the full LLM workflow on your own project, see the [runtime and model requirements](docs/installation.md) and [project workflows](docs/workflows.md).

[Architecture](docs/architecture.md) · [Implementation](components/README.md) · [Paper Optimizer](research/README.md) · [Development guide](docs/development.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
