# SteerDec

SteerDec combines a large language model (LLM) with graph search to propose microservice boundaries for Java monoliths. Its **decomposition builder** uses the source code to construct a first service map. Its **decomposition refiner** uses graph search to improve that map or a compatible design supplied by another tool.

Consider JPetStore. An architect knows that an order and its line items belong together. That settles one relationship in a program with 26 Java types. Where should the other types go? And if the architect later decides that catalog browsing must stay in a particular service, which parts of the design should still be free to move?

[How it works](#how-it-works) · [Benchmark](#how-do-the-boundaries-compare) · [Research studies](research/README.md) · [Try it](#try-it)

## How it works

The builder uses two clues. Calls between types show **which parts interact**. Words in class, method and field names suggest **what those parts do**. The LLM selects descriptive terms from each eligible type’s own identifiers and, when needed, proposes a service count. A deterministic algorithm combines the evidence and assigns every Java type in scope to one candidate service.

The refiner then works in rounds. The LLM can choose six types to examine. The search engine tries transfers and swaps, checks the architect’s active rules, and scores each legal change on the dependency graph. If the best move found in a round improves the refinement score *Q*, the refiner records the change. The next round can build on that version.

[![Architecture of SteerDec. Java source enters the builder. Its output, an imported design or an edited version can enter the refiner.](docs/figures/architecture.png)](docs/figures/architecture.pdf)
*An architect can set a requirement before construction, inspect a recorded version, or let the search run on its own. Select any figure to open its full-size PDF.*

## What can move in JPetStore?

In a scripted walkthrough, the architect requested four to five services and asked to keep `Order` and `LineItem` together. The builder produced four services. After inspecting them, the architect placed `CatalogController` in `S01` and pinned it there. The refiner later moved the order pair from `S03` to `S02`. The order pair could change services together. The pin kept the catalog controller in `S01`.

[![Three JPetStore maps show the builder output, the catalog edit, and the order pair moving together during refinement.](docs/figures/jpetstore.png)](docs/figures/jpetstore.pdf)

## How do the boundaries compare?

We compared the complete two-stage method with five other decomposition methods on **ten Java systems**, ranging from 23 to 536 types. We averaged five observations per system and method, using saved outputs for the five comparison methods. Across four architectural metrics, **SteerDec had the more favorable mean in 158 of 200 comparisons (79%)**. Each comparison pairs one system, one other method and one metric.

The clearest result was for communication across boundaries. In **45 of 50** comparisons, a smaller share of the statically observed call weight crossed between SteerDec’s proposed services. In the chart, each row is one application; the teal diamond is SteerDec. [How to read the four measures](research/README.md#reading-the-benchmark)

[![Ten systems compared across structural modularity, cross-service call weight, exposed types per service, and service sizes. Favorable counts are 43, 45, 33 and 37 out of 50.](docs/figures/benchmark.png)](docs/figures/benchmark.pdf)

## Can the refiner improve a design it did not build?

We ran the same refiner five times per application from each of two starts, for **100 runs**. One start came from the builder. The other grouped types by their fully qualified Java names at the same service count. Builder starts reached higher mean final *Q* on all ten systems. Starting from the name-sorted designs, refinement improved mean structural modularity and reduced mean cross-service call weight on every system.

We also imported actual decompositions of Plants from MO2oM-Hard, Data-Centric and MonoEmbed. The refiner kept their original service counts of six, four and nine. All three gained in *Q* and structural modularity. The orange arrow marks a small rise in the share of cross-service call weight for MO2oM-Hard.

[![Before and after refinement from name-sorted designs on ten systems and from three other tools’ designs on Plants.](docs/figures/refinement.png)](docs/figures/refinement.pdf)

## What if the architect changes a decision?

In a separate scripted Plants case, the architect asked for exactly five services. They initially pinned `AccountServlet` and `LoginInfo` to `S01`, then explicitly moved both pins to `S02`. The earlier instruction to keep `ImageServlet` separate still held. Across the JPetStore and Plants dialogues, **all nine accepted refinement moves preserved every active constraint**. [Use the public steering commands](docs/steering.md)

[![Five recorded versions of Plants. The account pair moves to S01 and later back to S02 when both pins change. ImageServlet remains separate.](docs/figures/plants.png)](docs/figures/plants.pdf)

## Try it

The [CPU quickstart](docs/quickstart.md) groups six shop classes into three services. With the documented dependencies installed, run this from the repository root with a fresh output filename:

```sh
python -m steerdec construct --input examples/shop-affinities.json --output grouping.json
```

Open `grouping.json` to find Cart paired with Order, Invoice with Payment, and Label with Shipment. This example uses a supplied service count. For the full LLM workflow, see [installation](docs/installation.md) and the [project workflows](docs/workflows.md).

*Manuscript in preparation.* [Research studies and the LLM’s contribution](research/README.md) · [Architecture](docs/architecture.md) · [Implementation](components/README.md) · [Development guide](docs/development.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
