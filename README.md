# SteerDec

**Two-stage, LLM-guided microservice decomposition for Java monoliths, with deterministic verification and plain-English steering.**

[![Manuscript in preparation](docs/badges/manuscript.svg)](#project-status) [![10 Java systems and 5 comparison methods](docs/badges/benchmark.svg)](#steerdec-leads-in-158-of-200-benchmark-comparisons) [![158 of 200 pairwise wins, 79 percent](docs/badges/wins.svg)](#steerdec-leads-in-158-of-200-benchmark-comparisons) [![Apache 2.0 license](docs/badges/license.svg)](LICENSE)

A call graph shows which Java types depend on one another. It cannot tell you that two components must run in separate services for security. An architect can state that rule in a sentence. A decomposition tool has to enforce it each time a boundary moves.

SteerDec gives the language model a bounded role in each stage. The **Builder** uses words the model selects from the code to construct a complete first map. The **Refiner** uses the model to choose where to search. A deterministic engine tries the changes, checks every active rule and records a move only when it improves the graph score. The architect can inspect the result and steer the next run.

- **79% pairwise wins (158/200).** Across ten Java systems and five competing methods, SteerDec won **45/50** comparisons on cross-service call weight and **43/50** on structural modularity.
- **Plain-English steering at three decision points.** Set requirements before construction, edit a map before refinement, or revise a saved result between runs. In two scripted cases, all **nine accepted moves** preserved the active rules.
- **One refiner for designs from different tools.** The same engine improved three external designs on Plants. From name-sorted starts, it improved mean modularity and reduced cross-service call weight on **all ten systems**.
- **Controlled studies isolate the LLM’s contribution.** We varied its choice of terms, service count and search focus, then compared **four language models** as guides for the same refiner.

<a id="how-it-works"></a>

## Two-stage architecture and three points of architect control

[![The builder turns Java code into a complete service map. The refiner can start from that map, an imported design or an architect’s saved edit.](docs/figures/architecture.png)](docs/figures/architecture.pdf)

| Decision | What the LLM proposes | What the engine does |
| --- | --- | --- |
| Build the first map | Select up to five terms from each eligible type’s own identifiers. Propose a permitted service count when there is a choice. | Combine the selected terms with static dependencies. Assign each type in scope to exactly one service under the initial rules. |
| Refine a boundary | Select six types to examine, or decline. | In the main configuration, test transfers of one to four types and one-for-one swaps. Save the best legal move found in the round only if it strictly improves the exact graph score, *Q*. |
| Apply an architect’s request | Translate plain English into an initial requirement or an edit to a recorded map. | Validate references, apply the accepted rules and enforce them on subsequent automatic moves. |

Before construction, an architect can specify an exact service count or a range. After inspection or between runs, eight edit commands can change the service set or constrain where types belong. Automatic refinement keeps the service count fixed and every type in exactly one service. [Worked steering example and commands](docs/steering.md)

<details>
<summary>The eight edit commands</summary>

`add_service`, `remove_service` and `reduce_count` change the service set. `place` pins a type to a service. `together` and `separate` govern which types may share a service. `forbid` and `allow_only` restrict destinations.

</details>

## SteerDec leads in 158 of 200 benchmark comparisons

We evaluated ten Java systems spanning 23–536 types. Five came from prior decomposition studies and five were additional open-source applications. Each comparison uses the mean of five observations for SteerDec and one peer on the **same system and metric**. The peer results came from saved runs of MSExtractor, HierDec, MO2oM-Hard, Data-Centric and MonoEmbed.

| Architectural measure | SteerDec mean | Pooled peer mean | SteerDec wins |
| --- | ---: | ---: | ---: |
| **SM ↑** · structural modularity | 0.108 | 0.052 | 43/50 (86%) |
| **Static ICP ↓** · share of static call weight crossing service boundaries | 0.359 | 0.594 | **45/50 (90%)** |
| **IFN ↓** · externally accessed types per service | 2.70 | 4.21 | 33/50 (66%) |
| **NED ↓** · share of types in services smaller than 5 or larger than 20 types | 0.314 | 0.541 | 37/50 (74%) |
| **Overall** | | | **158/200 (79%)** |

[![Per-system results for all six methods across the four architectural measures. Each teal diamond is SteerDec.](docs/figures/benchmark.png)](docs/figures/benchmark.pdf)

On Apache Roller, SteerDec grouped 536 Java types into **19 services**, with **48.5%** of static call weight crossing boundaries. HierDec produced **395 services**, with **93.9%** crossing. HierDec had fewer externally accessed types per service. [Reading the benchmark](research/README.md#reading-the-benchmark)

## The refiner works with other tools’ service maps

**From name-sorted groups.** We grouped Java types by fully qualified name and matched the builder’s service count. Refinement raised *Q* in **45/50 runs**. Mean SM rose and mean Static ICP fell on each system. Across the ten systems, SM went from **0.009 to 0.037** and Static ICP from **0.799 to 0.591**. The initial map also mattered. With the same search settings, builder starts reached higher final *Q* in **49/50 matched pairs**.

**From three external tools.** On Plants, we imported complete maps from MO2oM-Hard, Data-Centric and MonoEmbed. All three improved in *Q*, SM and IFN while retaining their original **six, four and nine services**, respectively. For MO2oM-Hard, NED fell from **0.351 to zero**. [Imported designs and results](research/README.md#starting-from-someone-elses-design)

[![Refinement of name-sorted starts on ten systems and of three imported Plants designs, showing each design before and after search.](docs/figures/refinement.png)](docs/figures/refinement.pdf)

## Plain-English steering in practice

### JPetStore · Keep an order together and pin the catalog

The architect requested four to five services and asked to keep `Order` and `LineItem` together. The builder chose four. After inspecting the map, the architect pinned `CatalogController` to S01. That edit took *Q* from **2.66 to 2.48**. During refinement the order pair moved together from S03 to S02, the catalog controller stayed in S01, and *Q* reached **2.72** after two accepted moves.

[![JPetStore before the edit, after the catalog pin, and after the order pair moved together.](docs/figures/jpetstore.png)](docs/figures/jpetstore.pdf)

### Plants · Revise a pin while keeping a separation rule

The architect requested exactly five services, pinned `AccountServlet` and `LoginInfo` to S01 and kept `ImageServlet` separate. Seven automatic moves raised *Q* from **2.91 to 3.48** and reduced NED from **0.19 to zero**. The architect then moved both pins to S02. The separation still held, and the next search kept the revised map.

[![Plants timeline showing seven moves under the original pins, followed by the architect’s revision and a final run with no accepted moves.](docs/figures/plants.png)](docs/figures/plants.pdf)

These cases tested translation and enforcement separately. In the original two scripted dialogues, three of five requests translated as intended on the first response. After targeted translation checks, **all five fresh requests** did. Across the repaired dialogues, the engine accepted **two moves on JPetStore and seven on Plants**, with zero active-rule violations.

## Controlled studies behind the design

- **Choosing terms and service counts.** Holding term selection fixed, the LLM’s service count improved NED over a size-based rule on five systems and tied on five. At a common service count, we compared LLM-selected terms with the highest-ranked terms by inverse document frequency (IDF), up to five per type. The LLM’s terms gave higher SM on **six systems**, the same SM on one and lower SM on three.
- **Choosing where to search.** After two fresh neighborhoods had been evaluated, LLM-guided search had higher mean recorded *Q* than both graph-based rules on **all ten systems**. At the end of the runs it led the boundary rule on three systems and the reference rule on one.
- **Changing the language model.** On JPetStore and Plants, we compared Qwen2.5-14B, Qwen3-14B, Gemma 4 12B and DeepSeek-Coder-V2-Lite-Instruct. Qwen3 reached the highest mean final *Q* on both. On JPetStore it used **156 calls across five runs**, versus **26** for Qwen2.5. [Study designs and results](research/README.md#which-decisions-benefit-from-the-language-model)

## Repository map and quickstart

| Directory | What you’ll find |
| --- | --- |
| [steerdec/](steerdec/) | The public Python CLI and its entry points. |
| [components/](components/README.md) | Implementations of construction, refinement and steering. |
| [research/](research/README.md) | The experimental results and the paper configuration. |
| [docs/](docs/) | Installation, steering commands and worked workflows. |
| [examples/](examples/) | Sample inputs and a structured design requirement. |

The CPU quickstart groups six shop classes into three services using a supplied service count. After setup, run this command from the repository root.

```sh
python -m steerdec construct --input examples/shop-affinities.json --output grouping.json
```

To try plain-English steering, the worked scientific workflow takes you from an initial requirement to a saved map and a second request against that map. It uses the documented model assets and runtime. [CPU quickstart](docs/quickstart.md) · [Steering walkthrough](docs/steering.md) · [Import a service map](docs/workflows.md#standard-external-partitions) · [CLI reference](docs/commands.md)

## Project status

Manuscript in preparation. [Installation](docs/installation.md) · [Paper configuration](research/README.md#run-the-research-configuration) · [Development guide](docs/development.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
