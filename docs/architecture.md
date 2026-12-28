# Architecture and method

[Overview](../README.md) · [Workflows](workflows.md) · [Implementation map](development.md) · [Result interpretation](outputs.md)

SteerDec separates model advice, deterministic decisions, and evidence publication. This page describes the ordinary method and explicit feature successors. Frozen campaign manifests can bind different per-request seeds; repackaging does not change their authority or promote an optional route.

## Data contracts and decision ownership

The admitted universe is the complete Parser-B Java **TYPE** inventory, including source TYPEs with no eligible callable/semantic evidence. Each TYPE has unit mass and one canonical `type:...` identity. Request handles such as `T0001` are aliases scoped to a catalog; names/FQNs must resolve unambiguously. A valid partition covers each TYPE exactly once, has K occupied services, and respects the configured mass/ownership guards.

[Prepared admission](../components/workflow_v2/prepared_input.py) binds one canonical descriptor to its exact member manifest, roles, consumer, source facts, index, spans and capsules. [global_k54/source.py](../components/ordinary/release/code/global_k54/source.py) reconstructs features from this authority. Its optional `source_root_adapter` authenticates an existing exact source slice. The separate [intake](../components/workflow_v2/intake.py) prepares a declared checkout with pinned parser and build metadata.

| Model proposes | Host decides and authenticates |
|---|---|
| Up to five own-source concern tokens per eligible TYPE | Vocabulary membership, response status, token/byte limits and fixed feature operands |
| One service count K from a supplied domain | Legal domain, completed-invalid fallback, one fixed construction |
| Six displayed TYPE handles as native focus, or abstention | Distinctness, admissibility, all candidate moves, exact score, guards, selection and commit |
| Structured intent translation | Catalog/snapshot references, supported commands, ownership/rule consistency and deterministic application |

The model does not provide arbitrary native moves or calculate the authoritative objective. No official metric selects a best baseline or native checkpoint.

```mermaid
flowchart TD
    A[Authenticated full TYPE source] --> F[Fixed source vocabulary and structural operands]
    F --> C[Bounded own-token selections]
    C --> K[One K decision]
    K --> M[Deterministic Maker construction and seal]
    M --> B[Real native consumer binding]
    B --> P[Published parent]
    P --> L[Model focus]
    L --> H[Complete host search and hard guards]
    H --> V[Independent exact confirmation]
    V --> D[Durable receipt and coherent checkpoint]
    D --> P
    P --> E[Last confirmed endpoint at bounded stop]
    E --> R[Fixed-endpoint reporting]
```

## Maker source evidence

[global_k57/features.py](../components/ordinary/release/code/global_k57/features.py) and [global_k58/run.py](../components/ordinary/release/code/global_k58/run.py) use a source vocabulary frozen before inference. Eligible identifiers include TYPE names, direct nonimplicit/nonsynthetic method names excluding constructors, field names, and resolved local declaration type names. Formal declaration evidence is distinguished from body-local lambda parameters. Method/field/declaration-type display caps are 32/16/16; the document-frequency population is formed **before** display caps.

Tokenization splits camel/acronym boundaries, retains alphabetic runs of length at least two, lowercases, and applies the frozen stop-token list. Identifiers are ranked by mean source IDF, exact name, then smallest record ID. A request provides bounded own identifiers and up to four nonself call neighbors. Neighbor text is context, not permission to select someone else's tokens.

Pages contain at most 16 eligible TYPEs and split recursively when exact input capacity fails. A TYPE without eligible terms needs no selection call. The model selects at most five distinct tokens from that TYPE's own displayed identifiers. Unknown tokens are discarded; missing/invalid responses produce an explicit zero-vector status. Valid empty selection is distinguishable from invalid content. Pages have no previous-page/K answer history or quality retry.

The ordinary concern/K path uses the pinned Qwen2.5:14b Q4_K_M, temperature 0 and seed 1730. Concern input ceiling is 8192 tokens, output reserve 2048, context 32768, byte ceiling 131072; K reserves 128 output tokens. Framing and native token accounting matter. The number of concern calls is the admitted page count, not invariably `ceil(N/16)`. Frozen seed-aware study occurrences retain their own seeds 0–4.

## Affinity operands and normalization

Let `c_ij` be the admitted directed count of distinct local invocation-site/TYPE-target observations. Self TYPE pairs, reference expressions, and external/unresolved targets are excluded from this off-diagonal source graph; mirrors at the same source coordinates/endpoints do not add occurrences. Admitted constructor invocations can contribute here. This observation scope is static, not all runtime behavior. See [source_graph.py](../components/ordinary/release/code/global_k54/source_graph.py)::`call_graph`.

For `i != j`:

```text
D_ij = 1 + ln(c_ij) if c_ij > 0, else 0
W = D + transpose(D)                         # symmetric; zero diagonal
d_i = sum_j W_ij
S_ij = W_ij / sqrt(d_i*d_j) if d_i*d_j > 0, else 0
idf(t) = 1 + ln((N+1)/(df(t)+1))
```

Each TYPE vector is binary token presence times source IDF, then L2-normalized. `L0` is off-diagonal cosine for the full eligible source vocabulary; `L` uses the validated selected tokens with the **same** vocabulary and IDF. A zero vector has zero similarity. No IDF is refitted on selected tokens.

Freeze `M_S = sum S_ij` and `M_0 = sum L0_ij`, counting both orientations. Choose `(alpha,beta)` as `(0.75,0.25)` when both masses are positive, `(1,0)` for structural only, `(0,1)` for semantic only, and `(0,0)` for neither. Then:

```text
A = alpha * S/M_S + beta * L/M_0
```

Unavailable terms are zero. The selected semantic denominator is `M_0`, **not** `sum L`. Realized semantic mass is `beta * sum(L)/M_0`; a nominal 25% coefficient need not become a realized 25% share. There is no percentile clipping, selected-scale refit, or quality-conditioned reweighting. A and L0 are fixed before K selection.

## One K and one construction

Ordinary [protocol.bounds](../components/ordinary/release/code/global_k54/protocol.py) defines:

```text
lo = max(3, ceil(0.5 * sqrt(N)))
hi = min(30, N, floor(1.5 * sqrt(N)))
legal K = every integer from lo through hi
completed-invalid fallback = clip(floor(sqrt(N)+0.5), lo, hi)
```

An empty domain blocks. A completed valid response fixes K. A completed malformed/out-of-domain response uses the mechanical fallback; an uncertain dispatch does not authorize another call or fallback.

The K dossier contains all TYPE rows, selected terms/status, structural neighbors, graph summaries, source omissions, and channel masses. [global_k58/profile.py](../components/ordinary/release/code/global_k58/profile.py)::`spectrum` computes float64 eigenvalues of the symmetric normalized Laplacian on positive-A-degree rows. It supplies a bounded eigenvalue/gap prefix as evidence for the model; it computes no eigenvectors and performs no spectral clustering or argmax-gap K selection. Zero-support TYPEs still count toward N, K, and coverage.

The constructor is [global_k62/construct.py](../components/ordinary/release/code/global_k62/construct.py), with attachment helpers from [global_k60/construct.py](../components/ordinary/release/code/global_k60/construct.py). Let `q_i = sum_j A_ij`, `M = math.fsum(A.flat)`, `I_C = sum_(i,j in C) A_ij` (both directions), and `V_C = sum_(i in C) q_i`:

```text
J = sum_(C:V_C>0) I_C/V_C
Q_mod = sum_C [I_C/M - (V_C/M)^2]        # when M > 0
capacity = floor(N/2) original TYPEs per service
```

Initialize positive-q TYPEs as singleton cores; defer zero-q TYPEs. Prefer capacity-feasible positive-cross-affinity core pairs. Only if none exist consider capacity-feasible zero-cross pairs. Exact equal gains choose the first lexicographic core-tuple pair.

```text
mode = J
while positive core count > K:
    enumerate eligible pairs at this actual parent
    if mode == J and best deltaJ <= 0: mode = modularity permanently
    merge the maximum gain for mode, with deterministic ties
refine active TYPEs for at most two canonical sweeps
seed remaining services from canonical zero-support TYPEs if needed
attach other zero-support TYPEs against frozen original cores
validate complete coverage, exactly K occupied services, and capacity
seal the one resulting partition before official measurement
```

For cross affinity `x` between cores C and D:

```text
deltaJ = (I_C+I_D+2x)/(V_C+V_D) - I_C/V_C - I_D/V_D
deltaQ_mod = 2x/M - 2*V_C*V_D/M^2
```

The positive-J phase ends before the first nonpositive best J merge. Modularity continuation still merges toward K when its best delta is nonpositive; capacity failure blocks instead of changing K. Fixed-K refinement requires a donor of size >1, a destination below capacity, and positive affinity to it. It accepts only a maximum `deltaQ_mod > 1e-12`, ties by lexical destination core, and stops after a zero-move sweep or the two-sweep budget. Budget exhaustion is not convergence.

Zero-q attachment compares highest average L0 to a frozen original core, highest matching-package fraction, smallest current size, then lexical core tuple. Attached zeros affect size but not that reference core. There is no later refinement. The M=0 branch records undefined modularity and explicit zero-support handling. Final service IDs are canonical `S01`, `S02`, etc. There is one final partition for K, not a bank of alternatives selected by official scores.

## Native graph, objective, and search

[Maker completion](../components/workflow_v2/code/baseline_maker_v1/completion.py) checks the source, method, model, dispatches, terminal, timing, exports and seal together with the barrier. A failed step after sealing leaves evidence but blocks parent publication. [Native binding](../components/workflow_v2/implementation/single_adapter.py) uses the actual data-only consumer.

The native graph is undirected with positive integer weights over the original TYPEs. Retained structural support and admitted local METHOD_CALL evidence form the edge union. A nonself pair has weight `max(1, admitted distinct local METHOD_CALL site count across both directions)`. Structural-only support has weight one; constructor/typed relationships can supply support but do not increment METHOD_CALL counts. The graph is neither Maker A nor the official directed log-weighted graph, and weights are not measured runtime traffic. See [weighted_representation.py](../components/ordinary/release/code/steerdec/weighted_representation.py), with the accepted input's source-origin guards.

For service s, internal undirected weight `L_s` is counted once and incident crossing weight is `B_s`:

```text
Q(P) = sum_s 2*L_s / (2*L_s + B_s)
zero-volume term = 0
progress iff Q(child) > Q(parent), exactly
```

Integer operands and `fractions.Fraction` comparisons are authoritative. Q sums the service contributions. Graph, TYPE axis and K stay fixed during an episode. Occupied services respect the admitted native mass interval. Its default is `1..N//2`. A supplied partition follows the native interval independently of the constrained constructor's cap.

The ordinary/accepted packed controller asks for six distinct displayed TYPE handles or abstention. Native grammar constrains format/vocabulary; host validation supplies distinctness and whole-set exclusion. Exclusions concern complete six-element sets, not every individual member. The retained native exclusion horizon is ten exact sets; exhaustion is `NATIVE_SCOPE_LIMIT`.

[v3_focus.py](../components/ordinary/release/code/steerdec/v3_focus.py) enumerates single transfers, two-TYPE exchanges across services, and simultaneous group2/group3 moves to a service outside their source services. Only focused TYPEs move, but scoring includes all affected graph residents/edges. Complete table capacity is `max(220, 41*(K-1))`. A truncated table cannot prove no improvement or support complete-table reuse.

Hard guards precede selection: valid simultaneous ownership, occupancy/capacity, installed assignment rules, exact positive progress, remaining movement allowance and seen-state/cycle eligibility. [weighted_assessment_p3.py](../components/ordinary/release/code/steerdec/weighted_assessment_p3.py) uses reusable parent maps and exact affected-edge deltas; the independent reference confirms the chosen result. Selection maximizes Q, then minimizes moved TYPE count, then chooses the smallest operation ID. Official SM/ICP/IFN/NED never rank moves.

## Budgets, commits, and recovery

The ordinary episode permits at most 15 rounds, 15 commits, 15 component-movement occurrences, 45 generation starts and 45 scan entries. A TYPE moved twice consumes twice. Draft, refinement_1 and conditional refinement_2 share the actual round parent; starts are charged before generation, including invalid outputs/reuse. Complete authenticated same-context table reuse may save a scan, not a generation already started. Optional research profiles retain their own bound limits.

[verifier_refinement.py](../components/ordinary/release/code/steerdec/verifier_refinement.py) and [v3_journal.py](../components/ordinary/release/code/steerdec/v3_journal.py) keep confirmed, pending and published state distinct. An independently confirmed positive candidate stays pending until the transition, immutable commit receipt, counters and checkpoint agree. A later abstention can finalize an earlier protected positive incumbent. Torn or conflicting receipts stop recovery. At the exclusion horizon, [frozen_six.py](../components/workflow_v2/code/steerdec/frozen_six.py) records the scope limit and the incumbent or stop branch even with Python assertions disabled.

The endpoint is the last confirmed published state. Complete negative evidence concerns only that focus/domain/context under its guards, not a global optimum. Abstention, information stall, scope limits and budget stops are distinct from infrastructure, cancellation or integrity failure. An issued request without a complete response is uncertain and is not automatically reissued. Same-namespace recovery preserves prior reservations; a new explicit user episode has its own contract and cannot be used to hide uncertain work.

## Constraints and explicit cycles

The [current pre-Maker compiler](../components/workflow_v2/pre_maker/implementation/pre_maker_spec.py) accepts catalog-bound rules and K clauses `eq/lt/le/gt/ge`. It starts with `3..min(30,N)`. For minimum service mass `m` and maximum-mass denominator `d`, the constrained cap is `c = min(N//2, N//d)`. Each surviving K must satisfy `K*m <= N <= K*c`. The planner checks these input bounds before text translation, then checks the resulting restrictions before any concern or K requests. For example, six TYPEs with minimum two cannot fill four services.

The planner checks forced groups, available capacity, separation, minimum reachable mass and distinct service occupancy. These necessary checks cannot prove feasibility. Exact or singleton choices skip K generation. Otherwise one K call chooses from the surviving counts inside the square-root preference interval. If none are inside, the nearest supported count wins, breaking ties toward the smaller K. A completed invalid model selection falls back within the effective domain. An empty specification takes [ordinary Maker's bounds](../components/standard_partition/release/code/global_k54/protocol.py) and schedules one K request for any nonempty domain.

The [constrained constructor](../components/workflow_v2/pre_maker/implementation/pre_maker_construct.py) preserves fixed A/L0, unit TYPE mass and the merge and refinement order. It checks the effective service limits as well as together groups, pins, domains, separation and required occupancy. The original TYPEs remain the native components. A greedy `CONSTRUCTION_BLOCKED` does not establish global infeasibility or trigger a different K or relaxed rules.

Post-Maker [user_intent.py](../components/workflow_v2/code/steerdec/user_intent.py) validates one plan against the exact selected snapshot. Temporary references cannot collide with any current service ID or display name. Nullable qualified names stay null in public catalogs. Group ordering falls back to canonical IDs. Supported operations are add/remove service, reduce count **by an amount**, place/pin, together, separate, forbid, and allow_only. Explicit prior-pin replacement is narrow; generic unpin/rule deletion/widening and rename are absent. Together/separate rules persist; allowed destinations intersect and forbidden destinations accumulate. The deterministic edit policy can fail even when some legal assignment might exist.

Rules are checked on simultaneous candidate materialization and independent confirmation, not only at initialization. Large together groups can restrict mobility under group2/3 neighborhoods. User edits can lower Q; native improvement is relative to the resulting edited start. [optimizer_partition.py](../components/workflow_v2/implementation/optimizer_partition.py) and [user_intent_state.py](../components/workflow_v2/implementation/user_intent_state.py) preserve complete ownership, source identity, catalog/rules and iterative ancestry. A standard partition's membership itself creates no pin. Each later user/optimizer cycle is explicit, with a fresh namespace and immutable prior lineage.

## Fixed-endpoint evaluation

[Fixed-endpoint measurement](../components/workflow_v2/code/global_k54/official.py) checks exact TYPE coverage, occupied services and the native mass bounds. It accepts the admitted service count independently of Maker's K preference. CPU construction instead requires `3 <= K <= min(30, N)`. In the formulas below, `n_s` is the size of service s, K counts occupied services and `e_st` counts distinct positive directed nonself TYPE pairs from s to t.

```text
SM = (1/K) sum_s e_ss/n_s^2
     - (1/[K(K-1)]) sum_(s!=t) e_st/(n_s*n_t)
Static_ICP = cross-service directed log-weight / total directed log-weight
IFN = sum_s distinct cross-service-reached target TYPEs in s / K
NED_5_20 = sum_s n_s * 1[n_s < 5 or n_s > 20] / N
NED_R = sum_s n_s * 1[not(N <= 2*K*n_s <= 3*N)] / N
```

SM counts a directed pair once regardless of multiplicity and is undefined for K=1 in this kernel. ICP uses `1+ln(c)` for positive counts under the admitted callsite-target mode; an explicitly different binary mode uses one. Only a valid complete declared graph with no observed calls admits zero ICP. Missing/invalid evidence is not zero. IFN has TYPEs/service units; NED counts TYPE mass, not service count, with inclusive bounds.

Higher SM and lower ICP/IFN/NED are favorable. The five-column descriptive classification uses tolerance `1e-12`, distinct from exact native progress. Native Q improvements can trade off official metrics. See [outputs](outputs.md) for percent/null/timing interpretation.

## Guarantees and evidence limits

Source/owner checks, deterministic tie rules, hard guards and durable identities describe implemented contracts under their supported input/runtime. They are not proofs of globally optimal decomposition, business correctness, neural causality, generalization, or cross-environment deterministic inference. Dense affinity matrices/eigendecomposition, construction, authenticated I/O, model latency and native scans are material costs; this documentation establishes no speedup.

The [case study](research-results.md) separates observed evaluation from engineering capabilities. New source packaging retains distinct derivative hashes and reader compatibility. Frozen results keep their original producers; their seals are never rewritten to make a new reader accept them.
