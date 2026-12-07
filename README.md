# SteerDec

**Steerable, Auditable Microservice Decomposition for Java Monoliths**

[![Manuscript in preparation](docs/badges/manuscript.svg)](#project-status) [![10 Java systems and 5 comparison methods](docs/badges/benchmark.svg)](#steerdec-leads-in-158-of-200-benchmark-comparisons) [![158 of 200 pairwise wins, 79 percent](docs/badges/wins.svg)](#steerdec-leads-in-158-of-200-benchmark-comparisons) [![Apache 2.0 license](docs/badges/license.svg)](LICENSE)

Where should one service end and the next begin? In a Java shop application, a call graph shows which classes talk to each other. It takes knowledge of the business to say that an order and its line items must stay together, even when the team moves them to a different service.

SteerDec builds a first service map and then revisits its boundaries. A language model reads names in the code and suggests where to look. Deterministic algorithms assign every Java type, test the proposed changes and record the moves that improve the design’s graph score. The architect can inspect a map, add a rule in plain English and continue from that version.

- **Benchmark.** SteerDec had the better result in **158 of 200 comparisons (79%)** across ten Java systems, five other methods and four metrics. It kept a larger share of static call weight inside services in **45 of 50** comparisons.
- **Independent refinement.** The refiner improved the average modularity and cross-service call measures on **all ten systems** when starting from types grouped by name. It also refined designs from **three other tools** on Plants.
- **Architect control.** Two scripted dialogues followed a requirement from plain English through a design change. **All nine accepted moves** preserved the active rules.
- **The LLM’s contribution.** Controlled studies varied the service count, the words used to group classes, the way search picked its next target and the choice of **four language models**.

<a id="how-it-works"></a>

## Two stages build and refine a service map

[![The builder turns Java code into a complete service map. The refiner can start from that map, an imported design or an architect’s saved edit.](docs/figures/architecture.png)](docs/figures/architecture.pdf)

| Decision | LLM proposal | Deterministic execution |
| --- | --- | --- |
| Build the first map | Select words from each eligible type’s own names to describe its role. Propose a service count when needed. | Combine those words with static code dependencies and assign each type in scope to exactly one service. |
| Refine a boundary | Pick six types worth examining, or decline. | In the main study, try moving up to four selected types to one service or swapping one for one. Save the best legal move found in the round if it raises the graph score, *Q*. |
| Apply an architect’s request | Translate an English requirement into a rule or a proposed edit. | Check the named types, services and rules. Apply the accepted changes and carry the active rules into the next search. |

An architect can enter **before construction**, **after inspecting a starting map**, or **between refinement runs**. Eight edit commands cover adding or removing a service, reducing the count, placing types, keeping types together or apart, and forbidding or allowing only specified destinations. Automatic moves preserve the service count and keep every type assigned. [Steering commands and worked example](docs/steering.md)

## SteerDec leads in 158 of 200 benchmark comparisons

Each comparison pairs SteerDec with one other method on one system and one metric. We averaged five observations per system and method, using saved results for MSExtractor, HierDec, MO2oM-Hard, Data-Centric and MonoEmbed. Ten systems × five methods gives 50 comparisons per metric.

| Architectural measure | SteerDec mean | Pooled peer mean | SteerDec wins |
| --- | ---: | ---: | ---: |
| SM ↑ · strength of connections inside services relative to those between services | 0.108 | 0.052 | 43/50 |
| Static ICP ↓ · share of static call weight crossing service boundaries | 0.359 | 0.594 | **45/50** |
| IFN ↓ · average number of types per service accessed from another service | 2.70 | 4.21 | 33/50 |
| NED ↓ · share of types in services with fewer than 5 or more than 20 types | 0.314 | 0.541 | 37/50 |

[![Per-system results for all six methods across the four architectural measures. Each teal diamond is SteerDec.](docs/figures/benchmark.png)](docs/figures/benchmark.pdf)

Apache Roller makes the call measure tangible. SteerDec proposed **19 services**, with **48.5%** of static call weight crossing their boundaries. HierDec proposed **395 services**, with **93.9%** crossing. HierDec had fewer externally accessed types per service. [Benchmark details](research/README.md#reading-the-benchmark)

## The same refiner improves designs it did not build

[![Refinement of name-sorted starts on ten systems and of three imported Plants designs, showing each design before and after search.](docs/figures/refinement.png)](docs/figures/refinement.pdf)

- **Start from names alone.** We grouped types by their fully qualified Java names, matched the builder’s service count and ran each starting strategy five times per system. From name-sorted starts, *Q* rose in **45/50 runs**. Mean SM improved from **0.009 to 0.037** and Static ICP from **0.799 to 0.591**, with both measures improving on every system. Starting from the builder still yielded higher final *Q* in **49/50 matched pairs** and on average on all ten systems.
- **Start from another tool.** On Plants, we imported the complete maps from MO2oM-Hard, Data-Centric and MonoEmbed. All three retained their respective **6, 4 and 9 services** and improved in *Q*, SM and IFN. For MO2oM-Hard, the share of types in unusually sized services fell from **0.351 to zero**. [Imported designs and outcomes](research/README.md#starting-from-someone-elses-design)

## Architects can revise a decision and keep earlier rules

**JPetStore · Keep a pair together without fixing its destination.** The architect asked for four to five services and required `Order` and `LineItem` to stay together. The builder chose four. After inspection, the architect pinned `CatalogController` to S01. That edit lowered *Q* from **2.66 to 2.48**. The refiner then moved the order pair from S03 to S02 while the catalog controller stayed put. Two accepted moves brought *Q* to **2.72**.

[![JPetStore before the edit, after the catalog pin, and after the order pair moved together.](docs/figures/jpetstore.png)](docs/figures/jpetstore.pdf)

**Plants · Change the destination without losing the separation rule.** The architect asked for exactly five services, then pinned `AccountServlet` and `LoginInfo` to S01 and kept `ImageServlet` separate. With those pins in force, seven accepted moves raised *Q* from **2.91 to 3.48** and brought NED from **0.19 to zero**. The architect then moved both pins to S02. The separation still held, and the next search kept that design.

[![Plants timeline showing seven moves under the original pins, followed by the architect’s revision and a final run with no accepted moves.](docs/figures/plants.png)](docs/figures/plants.pdf)

In the original scripted dialogues, three of five requests translated as intended on the first response. After targeted translation checks, **all five fresh requests** did. Across the two repaired dialogues, all **nine** accepted moves respected every active rule.

## Controlled studies behind the design

- **Which builder decisions matter?** Holding the code evidence fixed, the LLM’s service count gave better NED than a size-based rule on five systems and tied on five. At a common service count, model-selected words beat an selector that favors words rare in the project on SM on six systems, tied on one and trailed on three.
- **Where should search look first?** After two fresh sets of moves had been evaluated, LLM-guided search had higher mean recorded *Q* than both graph-based selection rules on all ten systems. At the final endpoint, it led the boundary rule on three systems and the reference rule on one.
- **Does the choice of language model matter?** We compared Qwen2.5-14B, Qwen3-14B, Gemma 4 12B and DeepSeek-Coder-V2-Lite-Instruct on JPetStore and Plants. Qwen3 reached the highest mean final *Q* on both. On JPetStore it used 156 calls across five runs, versus 26 for Qwen2.5. [Study designs and results](research/README.md#which-decisions-benefit-from-the-language-model)

## Explore the repository

| Directory | Start here to… |
| --- | --- |
| [steerdec/](steerdec/) | Find the public Python CLI and its entry points. |
| [components/](components/README.md) | Follow the implementations of construction, refinement and steering. |
| [research/](research/README.md) | Read the experiments and find the paper configuration. |
| [docs/](docs/) | Install the software and follow a workflow on your own inputs. |
| [examples/](examples/) | Inspect the sample inputs and a structured design requirement. |

**Build a first map on CPU.** After the quickstart setup, run this from the repository root. The example groups six shop classes into three services with a supplied service count.

```sh
python -m steerdec construct --input examples/shop-affinities.json --output grouping.json
```

**Steer a design.** Follow the worked example to submit an English requirement, inspect the saved grouping and revise it. The scientific workflow uses the documented model assets and runtime. [CPU quickstart](docs/quickstart.md) · [Steering walkthrough](docs/steering.md) · [Import a design](docs/workflows.md#standard-external-partitions) · [CLI reference](docs/commands.md)

## Project status

Manuscript in preparation. [Installation](docs/installation.md) · [Paper configuration](research/README.md#run-the-research-configuration) · [Development guide](docs/development.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
