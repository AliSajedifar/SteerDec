# Research behind SteerDec

Where should the next service boundary go? SteerDec makes that question testable in two steps. The builder constructs a complete assignment from code terms and dependencies. The refiner chooses among legal changes to an existing assignment. This lets us compare whole designs and also change a single decision, such as which types the language model asks the refiner to inspect. [The method in five figures](../README.md#how-it-works)

## Reading the benchmark

Five of the ten Java applications were selected for comparability with earlier decomposition research, and five were additional open-source systems. We compared SteerDec’s builder followed by its refiner with saved results from MSExtractor, HierDec, MO2oM-Hard, Data-Centric and MonoEmbed. MO2oM-Hard is the single-assignment version used in the comparison. Each system contributed equally to the counts.

| Measure | What it tells you about a proposed design | Favorable comparisons |
| --- | --- | ---: |
| Structural modularity (SM ↑) | How densely types connect within services relative to connections between services. | 43/50 |
| Static ICP ↓ | The share of static call weight crossing service boundaries. | 45/50 |
| IFN ↓ | The average number of types per service accessed from other services. | 33/50 |
| NED ↓ | The share of types in services with fewer than 5 or more than 20 types. | 37/50 |

The benchmark figure plots the individual method means for each application. Its vertical reference lines summarize SteerDec and the pooled peers. The **158/200** count compares individual system–method–metric means in the direction shown above.

Apache Roller illustrates why several measures matter. HierDec placed its types in 395 services; SteerDec used 19. HierDec had fewer externally accessed types per service. SteerDec had a lower share of call weight crossing boundaries (0.485 versus 0.939) and a lower fraction of types in services outside the size band (0.798 versus 0.924). [Benchmark figure](../docs/figures/benchmark.pdf)

## Starting from someone else’s design

The two main groups used the same Java types, graph, service count and search settings within each application. From the name-sorted start, the refinement score *Q* rose in 45 of 50 runs. Across the ten systems, mean SM went from 0.009 to 0.037 and mean Static ICP from 0.799 to 0.591. With the same search settings, runs from the builder’s designs reached higher mean final *Q* on all ten systems.

The three imported Plants designs tested a different use case. Each tool supplied its own service count and a complete assignment of the same 37 Java types. SteerDec checked that the imported membership matched the source project before refining it. In one move on the six-service MO2oM-Hard design, the refiner brought `Inventory`, `ShoppingCartBean`, `OrderItem` and `ShoppingBean` into the same service. Across the three designs, the mean number of externally accessed types per service fell in every case. [Before and after refinement](../docs/figures/refinement.pdf)

## Which decisions benefit from the language model?

**Choosing the service count.** We held the builder’s evidence about code terms fixed and changed only how the count was selected. The LLM-selected count placed a smaller fraction of types outside the 5–20 size band on five systems and tied the size-based rule on the other five. Changing the selected terms at a common count gave mixed results.

**Choosing where to search.** We kept the move rules, score and search limits fixed and compared the model with two graph-based selection rules. After two new sets of candidate moves had been evaluated, the LLM-guided search had a higher mean recorded *Q* than both rules on all ten systems. At the end of the full runs, the LLM led the boundary-ranked rule on three systems and the graph-neighbor rule on one. The choice of where to look affected both the early progress and the eventual design.

**Changing the model.** On JPetStore and Plants we compared Qwen2.5-14B, Qwen3-14B, Gemma 4 12B and DeepSeek-Coder-V2-Lite-Instruct. Qwen3 reached the highest mean final *Q* on both systems and used more search. Across five JPetStore runs it made 156 calls, compared with 26 for Qwen2.5. This comparison concerns the model selecting types for refinement.

## From an English request to a recorded change

The two scripted dialogues tested different responsibilities. A request must first translate to the intended rule. The refiner must then keep enforcing it. In the repaired dialogues, all five fresh requests matched the intended meaning on the first response. Two automatic moves in JPetStore and seven in Plants preserved the active rules. The Plants timeline also records a later run that kept the architect’s newly chosen grouping. [JPetStore walkthrough](../docs/figures/jpetstore.pdf) · [Plants timeline](../docs/figures/plants.pdf)

## Run the research configuration

In the main research configuration the model can select six types or decline. The refiner can transfer up to four selected types to one destination or swap two types. The launcher settings for this configuration are known as `T4/2X/S1`. The [paper launcher](paper-optimizer/RUN_OPTIMIZER.py) selects the reviewed SteerDec successor to the implementation that produced these results. Its [binding](paper-optimizer/WORKING_ROUTE.json) identifies the required source. See the [command](../docs/commands.md#paper-optimizer), [provisioning guide](../docs/installation.md) and [research results](../docs/research-results.md#evaluation-and-limits).

*Manuscript in preparation.*
