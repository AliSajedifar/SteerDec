# Research results

[Project](../README.md) · [Method](architecture.md) · [Steering case study](steering.md) · [Developer guide](development.md)

The [illustrated project overview](../README.md) and [research studies](../research/README.md) use *decomposition builder* and *decomposition refiner*. In the code and earlier experiment records these components are called Baseline Maker and Optimizer.

The recorded GPU runs in this case study used the reviewed predecessor. SteerDec is a renamed successor with its own source bindings.

## Problem and intended use

Splitting a Java monolith into services requires reasoning about code responsibilities, coupling, service size and ownership requirements. A language model can help interpret source identifiers, but free-form architectural advice alone does not establish complete coverage, valid ownership, measured improvement, or reproducible state.

SteerDec implements a source-grounded exploration workflow for developers and researchers. Its outputs are proposed TYPE-to-service assignments and the evidence needed to inspect how those assignments were produced. It does not automatically extract deployable services or validate business transactions across a distributed system.

## Engineering approach

The design gives the model bounded decisions and keeps authority in host code. Maker asks for selected tokens from each TYPE's own source identifiers and one service count. The host builds fixed structural/semantic affinities and constructs one partition with explicit ties, capacity and zero-support handling.

Native optimization asks for a small focus set rather than an arbitrary architecture. The host enumerates the permitted moves, scores exact rational Q, applies hard validity/ownership/budget guards, and independently confirms the selected state. Durable reservations and immutable receipts separate a proposed move from a committed endpoint and distinguish uncertain requests from completed-invalid content.

This separation makes important behavior inspectable: which source evidence was admitted, what the model was allowed to suggest, what the host actually considered, and why a state was published. It also limits what a model response can override.

## Implemented capabilities

- Full admitted Java TYPE coverage, including entities with no eligible semantic terms.
- Prepared descriptor/source-capsule input and a separately scoped raw Java/Maven intake.
- One-K Maker construction and bounded native optimization with exact scoring and independent confirmation.
- Pre-Maker ownership/count requirements; post-Maker edits with persistent pins, together/separate and destination rules.
- Complete standard partition import/export, explicit continuation cycles, compatible saved-state readers, and report/observation completeness tracking.
- File identities, source lineage, positive source packaging and an inspection path that needs no model or GPU.

The full workspace declares 22 components and 19 routes. The exporter derives the [packaged registry](../config/routes.json) from the [public selection](../config/public-files.json), retaining 20 components and 17 routes. The two additional workspace entries support intent translation and scripted intent execution.

## Evaluation and limits

### Two starting designs across ten applications

The updated research Optimizer ran five times per application from a saved Baseline Maker design and five times from a design derived from fully qualified Java names. The two groups used the same service count for each application and the same search settings. Both groups completed all 50 runs. In each group, 45 runs improved the native graph score Q over their own starting point and five retained the starting score. The Maker starts produced higher mean endpoint Q on all ten applications. The four independently measured architectural metrics showed tradeoffs across applications and starting designs.

The broader comparison included five external methods using their saved partitions. The 100 runs above count the new Optimizer executions. [Paper Optimizer and configurations](../research/README.md)

### Refining an existing design

For Plants, the Optimizer also started from three externally produced partitions. It kept the six services from MO2oM, four from Data-Centric and nine from MonoEmbed. Q improved in each case. In the fourth accepted MO2oM move, `Inventory`, `ShoppingCartBean` and `OrderItem` moved from service 1, and `ShoppingBean` moved from service 4, all into service 3. All three partitions improved in structural modularity (SM) and had fewer externally accessed types per service (IFN). Static coupling and service-size balance had mixed outcomes.

### Earlier comparative benchmark and its amendment

The earlier benchmark scheduled 50 logical slots across ten systems and five seeds. Its original closed checkpoint had **49 valid chains, one retained failed Acemair attempt, and no primary Holm-adjusted rejection**. The completed A2 amendment selected **50/50 logical chains from 51 physical main attempts**. It preserved the original failure, the other 49 selected chains, and all **350 historical observations** reused across seven comparator conditions.

A2 is an explicit post-outcome single-slot amendment made after the original analysis was visible. It completes the missing slot under the unchanged corrected A1 science, selecting the first valid corrected completion. It is not an unseen preregistration, a quality-selected retry, or a new independent benchmark system. The documentation task authenticated the returned archive and read its saved findings; it ran no science or statistical recomputation.

The amended saved analysis recomputed both complete 14-test families with their existing all-five eligibility rules. **Nine primary two-sided Holm-adjusted contrasts reject: eight favor SteerDec and one favors RLDec.** The separate sign-sensitivity family has seven rejections. The adverse result must remain visible:

| Primary direction | Contrasts in the amended saved analysis |
|---|---|
| Favor SteerDec | MSExtractor: Static ICP; HierDec: SM and Static ICP; MO2oM: SM and Static ICP; data-centric: SM; MonoEmbed: SM and Static ICP |
| Favor comparator | RLDec: Static ICP (SteerDec has higher, unfavorable ICP) |
| No primary rejection / unavailable contrast | MSExtractor SM; data-centric Static ICP; both MAGNET contrasts; RLDec SM is not estimable |

MSExtractor Static ICP has adjusted p = 0.03515625; the other rejecting primary contrasts have adjusted p = 0.02734375. The MSExtractor and RLDec ICP contrasts do not reject in the separate sign-sensitivity family. These are saved fixed-family results, not a claim that every metric or every system improves.

MAGNET retains only two full-TYPE systems, and RLDec SM lacks full-five eligibility. Source-observation scope, small-sample resolution and development exposure limit generalization; these benchmarks are not untouched holdout evidence. Non-significance does not establish equivalence. Native Q improvement is a local objective guarantee for accepted commits, not evidence of a global winner or a causal neural benefit.

An owner-provisioned NVIDIA L4 check on 25 PetClinic TYPEs sealed a five-service Maker baseline (Q = 2582702/1019337). A separate T4/2X/S1 run from the recorded five-service mapping returned one abstention with zero commits. Its starting and final Q were 799052/393805. The two runs had different starting states. This qualification covers those operations on that input. Unknown original usage/timing stays unknown. Repository cleanup measurements are maintenance outcomes, not model-performance benchmarks.

## Stack and design tradeoffs

The core is Python with NumPy/SciPy/scikit-learn for the retained numerical path, structured JSON contracts and exact rational graph calculations. The pinned inference stack uses Qwen2.5:14b Q4_K_M through an Ollama-based transport, native grammar/token accounting, and Colab NVIDIA L4. Raw intake uses the separate Java Parser-B/JDT/JDK/Maven integration. SHA-256 manifests, JSON/JSONL receipts and fixed ZIP exports carry source/state identity.

The tradeoffs are explicit: dense affinity/eigenvalue computation and complete guarded search have real costs; exact producer identities make arbitrary file edits and result relocation unsuitable; bounded neighborhoods can stop without global optimality; a constrained greedy constructor can block without proving infeasibility. These choices favor inspectable decisions and honest failure boundaries over unconstrained automation.

## Current availability and next engineering steps

The source archive supports immediate file inspection and deterministic export. Execution requires accepted input and exact native/tokenizer/model assets, including artifacts without an established public supply channel in this candidate. Project-owned material is licensed under Apache-2.0. Redistribution of the external raw kit requires separate permission.

The next concrete steps are a permitted asset supply/build package, and clearer externally reproducible input provisioning. Broader quality/generalization work would require a separately designed study. The existing evidence and limits should remain visible as those steps are completed.
