# SteerDec

**Steerable, auditable microservice decomposition for Java monoliths, with an LLM-guided builder and graph-search refiner.**

[![Manuscript in preparation](docs/badges/manuscript.svg)](#project-status) [![10 Java systems and 5 comparison methods](docs/badges/benchmark.svg)](#steerdec-leads-in-158-of-200-benchmark-comparisons) [![158 of 200 pairwise wins, 79 percent](docs/badges/wins.svg)](#steerdec-leads-in-158-of-200-benchmark-comparisons) [![Apache 2.0 license](docs/badges/license.svg)](LICENSE)

## Why SteerDec?

When an architect splits a Java monolith into services, a call graph can show which types interact most. It takes knowledge of the system to say that two components must run in separate services for security. A language model can interpret that requirement and recognize domain terms in the code, but a proposed service map still needs to account for every type and honor the rule each time a boundary moves.

SteerDec gives the language model a specific decision in each stage. In the **Decomposition Builder**, it selects terms that describe what each type does and proposes a service count when the architect has left that choice open. A deterministic algorithm combines those terms with code dependencies to build the first map. In the **Decomposition Refiner**, the model points to types worth reconsidering, while the engine tests possible moves on the graph. The engine records an automatic move only when it respects the active rules and improves the graph score. Because each revision is saved, an architect can inspect what changed, give the next instruction in plain English and continue from that version.

### Key results at a glance

- **Outperforms five state-of-the-art baselines in 79% of comparisons (158/200).** Evaluated across 10 Java systems (23–536 types) and 4 architectural metrics against recent published methods (`MSExtractor`, `HierDec`, `MO2oM-Hard`, `Data-Centric`, and `MonoEmbed`), SteerDec more than **doubles average structural modularity** (`0.108` vs. `0.052`, **43/50 wins**) and cuts **cross-service call weight by ~40%** (`0.359` vs. `0.594`, **45/50 wins**), while also leading on interface count (`IFN`) and service-size balance (`NED`).
- **Plain-English steering at three points.** Architects can set requirements before construction, edit a starting map before refinement, or revise a saved result between runs. Across two scripted cases with **targeted translation checks**, all five fresh requests were interpreted accurately on the first response, and **all 9/9 accepted moves** preserved every active rule with **zero violations**.
- **One refiner for compatible service maps.** Starting from types grouped by name, the refiner raised its graph score in **45/50 runs**. On **all ten systems**, mean modularity rose and a smaller share of static call weight crossed service boundaries. On Plants it also refined maps from **three other tools** while preserving each tool’s service count.
- **Controlled studies of the LLM’s contribution.** We varied the choice of source terms, the number of services and the way search selected its next target. We also compared four language models on the same refiner to see how the choice of model affected the final map and the work it took to get there.

<a id="how-it-works"></a>

## Two-stage architecture and three steering entry points

[![The builder turns Java code into a complete service map. The refiner can start from that map, an imported design or an architect’s saved edit.](docs/figures/architecture.png)](docs/figures/architecture.pdf)

| Decision | What the LLM proposes | What the deterministic engine does |
| --- | --- | --- |
| Build the initial map | Select up to five terms from each eligible type’s own identifiers and propose a service count when more than one count is permitted. | Combine terms and static dependencies to assign every type in scope to exactly one service under the initial rules. |
| Refine a boundary | Choose six types to examine, or decline. | In the main configuration, try transfers of one to four types and one-for-one swaps at the current service count. Save the best legal move found in the round if it strictly increases the exact graph score, *Q*. |
| Apply a requirement | Translate an English request into an initial specification or an edit to a saved map. | Check type and service references, apply the accepted rules and enforce them throughout the next search. |

Before construction, an architect can give an exact service count, specify a range or require particular types to stay together or apart. Once a map exists, eight edit commands let the architect reshape it before refinement or between runs. Three change the service set (`add_service`, `remove_service`, `reduce_count`), and five govern placement (`place`, `together`, `separate`, `forbid`, `allow_only`). [Worked steering example and commands](docs/steering.md)

## SteerDec leads in 158 of 200 benchmark comparisons

To compare SteerDec with the state of the art in microservice decomposition, we selected five research baselines from the 2022–2026 literature. We evaluated ten Java systems with 23–536 types, including five from earlier studies and five additional open-source applications. For each system and metric, we compared SteerDec’s mean over five observations with the corresponding mean from each baseline’s saved runs, giving **50 comparisons per metric**. The benchmark uses the single-assignment view of Mo2oM (MO2oM-Hard) and the fixed-representation variant of MonoEmbed. [MSExtractor](https://doi.org/10.1016/j.infsof.2022.106996) · [HierDec](https://doi.org/10.1145/3530019.3530040) · [Mo2oM](https://arxiv.org/abs/2508.07486) · [Data-Centric](https://doi.org/10.1016/j.infsof.2026.108141) · [MonoEmbed](https://doi.org/10.1007/s10664-025-10732-z)

| Architectural measure | SteerDec mean | Pooled peer mean | SteerDec wins |
| --- | ---: | ---: | ---: |
| **SM ↑** · structural modularity | 0.108 | 0.052 | 43/50 (86%) |
| **Static ICP ↓** · share of static call weight crossing service boundaries | 0.359 | 0.594 | **45/50 (90%)** |
| **IFN ↓** · externally accessed types per service | 2.70 | 4.21 | 33/50 (66%) |
| **NED ↓** · share of types in services smaller than 5 or larger than 20 types | 0.314 | 0.541 | 37/50 (74%) |
| **Overall** | | | **158/200 (79%)** |

[![Per-system results for all six methods across the four architectural measures. Each teal diamond is SteerDec.](docs/figures/benchmark.png)](docs/figures/benchmark.pdf)

**Apache Roller** (536 types) shows why balanced boundaries matter. `HierDec` reaches a lower per-service interface count (`0.74` vs. `6.25`) only by fracturing the codebase into **395 tiny services**, leaving **93.9%** of static call weight crossing service boundaries. SteerDec organizes the same system into **19 cohesive services**, cutting cross-boundary call weight nearly in half to **48.5%**.

[Reading the benchmark](research/README.md#reading-the-benchmark)

## A refiner for designs built elsewhere

**Starting from Java names.** To isolate what the refiner could contribute, we grouped types by fully qualified name and gave each application the same service count as its builder-produced map. From those name-sorted starts, the refiner raised *Q* in **45/50 runs**. Mean modularity rose and mean cross-service call weight fell on every application, with ten-system averages of SM **0.009 → 0.037** and Static ICP **0.799 → 0.591**. Giving the same refiner a builder-produced map yielded a higher final *Q* in **49/50 matched pairs** and a higher mean endpoint on all ten systems.

**Starting from another tool’s output.** Each external tool supplied its own complete grouping of the 37 Java types in Plants. The refiner took MO2oM-Hard’s six services, Data-Centric’s four and MonoEmbed’s nine as given, then improved *Q*, SM and IFN for all three maps. In the six-service MO2oM-Hard map, all types ended up in services within the 5–20 size range (NED **0.351 → 0.000**). [Imported designs and results](research/README.md#starting-from-someone-elses-design)

[![Refinement of name-sorted starts on ten systems and of three imported Plants designs, showing each design before and after search.](docs/figures/refinement.png)](docs/figures/refinement.pdf)

## Plain-English steering in practice

### JPetStore · Keep an order together while pinning the catalog

The architect asked for four to five services and wanted `Order` and `LineItem` to remain together wherever they ended up. After the builder returned four services, the architect inspected the map and pinned `CatalogController` to S01. Although that edit lowered *Q* from 2.66 to 2.48, it left the order pair free to move together. Over two accepted moves, the refiner shifted the pair from S03 to S02 while the catalog controller stayed in S01, raising the score from its edited value (Q **2.48 → 2.72**).

[![JPetStore before the edit, after the catalog pin, and after the order pair moved together.](docs/figures/jpetstore.png)](docs/figures/jpetstore.pdf)

### Plants · Change a pin and carry the earlier rule forward

With exactly five services requested, the architect pinned `AccountServlet` and `LoginInfo` to S01 and asked to keep `ImageServlet` separate. Under those rules, seven automatic moves improved the graph score (**Q 2.91 → 3.48**) and brought every type into a service within the 5–20 size range (**NED: 0.19 → 0.00**). When the architect later moved both pins to S02, the separation rule carried over and the next search retained that version.

[![Plants timeline showing seven moves under the original pins, followed by the architect’s revision and a final run with no accepted moves.](docs/figures/plants.png)](docs/figures/plants.pdf)

The two dialogues let us check both what SteerDec understood and what it subsequently enforced. In the original study, the first translation captured the architect’s meaning for three of five requests. After we added targeted translation checks, **all five fresh requests** produced the intended rules on the first response. Across those revised dialogues, the two JPetStore moves and seven Plants moves **preserved every active rule**.

## Controlled studies behind the design

- **Choosing terms and service counts.** With term selection held fixed, the LLM’s choice of service count gave better size balance (NED) than a size-based rule on five systems and tied on the other five. Holding the count fixed let us test a different decision. Compared with selecting up to five terms per type by highest inverse document frequency (IDF), selecting terms with the LLM yielded higher SM on six systems, equal SM on one and lower SM on three.
- **Choosing where to search.** Within the first two fresh neighborhood evaluations, LLM-guided search achieved higher mean recorded $Q$ than both deterministic graph rules on **all 10/10 systems**, while evaluating far fewer candidates per run (`5.7k` vs. `10.3k`–`24.7k`). Over the full search budget, deterministic graph rules reached higher final endpoints (with the LLM leading the boundary rule on 3 systems and the graph-neighbor rule on 1).
- **Changing the language model.** We compared Qwen2.5-14B, Qwen3-14B, Gemma 4 12B and DeepSeek-Coder-V2-Lite-Instruct on JPetStore and Plants. Qwen3 reached the highest mean final *Q* on both systems, using 156 calls across five JPetStore runs compared with 26 for Qwen2.5. [Study designs and results](research/README.md#which-decisions-benefit-from-the-language-model)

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

For plain-English steering, the scientific workflow takes you from an initial requirement to a saved map and a second request against that map. It requires the documented assets and runtime. [Workflow v2](components/workflow_v2/README.md) describes the current source revision and historical readers. Recorded experiments apply to their original producers.

[CPU quickstart](docs/quickstart.md) · [Steering walkthrough](docs/steering.md) · [Import a service map](docs/workflows.md#standard-external-partitions) · [CLI reference](docs/commands.md)

## Project status

Manuscript in preparation. [Installation](docs/installation.md) · [Paper configuration](research/README.md#run-the-research-configuration) · [Development guide](docs/development.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
