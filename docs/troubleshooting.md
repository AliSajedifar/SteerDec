# Troubleshooting

[Getting started](quickstart.md) · [Installation](installation.md) · [Workflows](workflows.md) · [Outputs](outputs.md)

Use the original error, selected route, exact input/state, and output namespace to diagnose the failing boundary. Keep existing receipts and failure files. Do not turn an uncertain run into a new one by deleting its directory.

| Symptom | Likely cause | Concrete next action |
|---|---|---|
| `inspect` exits 0 but `missing_external_assets` is nonempty | Source inspection succeeded; asset installation is incomplete | Supply the binary and withheld-file digests required for your route, run the installer, then repeat `check-assets`. The shop constructor runs with these declared omissions. |
| Installer copied zero files | Either everything was already present or mapping omitted required identities | Read `complete`, `verified_placements`, `missing_placements` and `unmapped_sha256`; use `--require-complete`. Zero copied is not itself success/failure. |
| `Distribution member changed`, `FROZEN_RELEASE_DRIFT`, `PINNED_SOURCE_DRIFT` | Wrong/edit-corrupted producer, partial extraction, or different bytes/line endings | Compare the delivered archive/manifest and restore the exact affected source. Do not edit seals or disable verification. |
| Asset size/hash mismatch | Wrong platform/build/version, truncated transfer, or a stock binary replacing the qualified artifact | Obtain the exact artifact with the declared identity and verify its transfer; a fresh arbitrary build is not an interchangeable substitute. |
| Linux `Permission denied` for a verified executable | Execute bit missing, or a no-exec filesystem | Apply the scoped mode-setting snippet in installation; use an executable task-owned filesystem. Do not run an unverified replacement. |
| `Exec format error`, CUDA/driver/library probe failure | Non-Linux/wrong architecture, missing pinned native payload, driver visibility or library resolution failure | Use the documented Linux x86-64 L4 environment and inspect the provider diagnostics. Preserve real driver paths; do not swap CUDA/libllama files blindly. |
| `PINNED_NUMERICAL_VERSIONS` or missing import | Wrong Python environment or incomplete host dependency installation | Install the documented requirements in the intended runtime, record actual versions, and restart only your own session if stale imports require it. |
| Exact model manifest/template/weight check fails | A tag changed, cache has different bytes, or provider-data is wrong | Preserve diagnostics, verify MODEL_LOCK/PROFILE and supplied data paths; obtain the exact manifest/layers. Do not substitute a newer model/tag. |
| `UNASSIGNED_FULL_TYPE_SOURCE_REQUIRED` or `SOURCE_MEMBER` | Descriptor is incomplete, already assigned, wrong universe, or separated from its manifest/capsules | Supply the accepted full directory and exact source receipt. A lone descriptor or raw checkout cannot stand in for it. |
| `SOURCE_ROOT_MUST_BE_EXACT_AUTHENTICATED_SOURCE_SLICE` | Prepared Maker's optional source-root is not the exact admitted slice | Use the exact matching slice or omit that optional check when using intact accepted capsules; use raw intake for a fresh declared checkout. |
| `INVALID_PARTITION`, `SOURCE_MISMATCH`, `NATIVE_GUARD` | Missing/duplicate/unknown TYPEs, wrong project digest, empty/overfull service, or invalid rules | Rebuild your external partition from the exact returned catalog. Keep all TYPEs, actual occupied K and all active rules. |
| `INVALID_PLAN`, ambiguity, `CONFLICT`, `NOT_APPLIED_BY_POLICY`, `CONSTRUCTION_BLOCKED` | Unsupported/stale intent, contradictory requirements, or the fixed greedy policy did not find a legal construction | Read the specific status, correct the request against the selected catalog, and make a new explicit request. Policy failure is not proof of global infeasibility; no silent rule relaxation. |
| Incompatible producer/state or broken native reference | Wrong reader, isolated moved endpoint, missing ancestors, or attempted conversion by renaming files | Restore coherent original ancestry and use its producer-compatible reader. Preserve frozen originals; do not rewrite referenced hashes. |
| `OUTPUT_EXISTS`, `DUPLICATE_MISMATCH`, `FRESH_OUTPUT_NAMESPACE_REQUIRED` | Namespace already belongs to a different/incomplete operation | For a genuinely new authorized run choose a new path. For recovery reconcile the existing journal; a new directory must not bypass uncertainty. |
| `UNKNOWN_NOT_REISSUED`, ambiguous dispatch or active output | An issued request may lack original acceptance | Preserve the intent, raw response, acceptance if present, terminal and ledger. Reconcile this operation. A matching request digest alone cannot authorize recovery. |
| Pre-Maker input rejected | Conflicting forms, invalid catalog, unsupported native profile or impossible service sizes | Preview one structured object with `--spec-file`. Check the [profile](installation.md) and the minimum and maximum for each service. |
| `INVALID_EXPORT_LAYOUT` | A destination overlaps another file, admission, staging, source or lock path | Use [separate destinations](workflows.md#export-a-composite-endpoint). For an interrupted export restore its original paths. |
| `EXPORT_CONFLICT` or `EXPORT_EVIDENCE_CHANGED` | Existing work cannot be attributed to this exact operation | Keep the prior files. Check the original producer, composite, request paths and retained evidence before retrying. |
| `UNREGISTERED_MAVEN_ARCHIVE` or `MAVEN_INSTALLED_MEMBER_CHANGED` | The selected ZIP or extracted Maven tree differs from the registered distribution | Use the [kit distribution](installation.md) and its unmodified execution files. |
| Temporary destination collides | A temporary reference, ID or display name identifies more than one service | Pick unambiguous aliases across the entire batch. Preserve imported IDs. |
| `OPERATION_IN_PROGRESS` | A live writer holds the operation lock | Wait for that writer to finish. Recheck the endpoint and its receipt before attempting recovery. |
| `STAGING_CONFLICT` or `STAGING_UNBOUND` | A staged destination cannot be tied to the same operation | Keep the stage, input, reservation and original revision. Only verified matching work may be promoted. |
| `PUBLICATION_PENDING` | A constrained root lacks a final production receipt | Preserve the seal and all attempts. Repeat the original pre-Maker command without `--cache` for offline completion. |
| `NATIVE_NOT_APPLICABLE` | A native request has fewer than six selectable components | Expect exit code 2 and no optimized endpoint. Preserve any completed baseline. |
| `RAW_EFFECTIVE_SCOPE`, `RAW_EFFECTIVE_INVENTORY` or `RAW_ADAPTER_BINDING` | The effective parser inputs disagree with the approved scope or pinned implementation | Restore the complete original preparation and bundle. Keep the original checkout identity, exclusions, Maven choice and adapter pin. |
| `MAKER_DOMAIN_CONFLICT` | The ordinary prior has no supported service count | Preserve the failure. There is no sealed baseline from this request. |
| Colab cannot allocate an L4 | Resource/provisioning availability, not a scientific result | Save local preparation, wait for actual task-owned L4 confirmation, and reconcile any prior dispatch before launch. Do not take over another task's runtime or fall back locally. |
| Maker failed after producing a seal | Subject timing, terminal, export, counts or barrier may be missing or inconsistent | Keep the entire output. Only a coherent complete invocation with the literal run ID `current_monolith` can produce a new prepared Maker parent. |
| Report is missing or conflicts | A fixed endpoint may be valid even after reporting failed | For standard results use `report finalize`. For a closed ordinary composite use `report ordinary-report` with the matching producer. Keep old reports in place and preserve failures. |
| Unknown timing/tokens or partial observations | Required owned observations were never captured or are unavailable at the supported location | Keep nulls and completeness reasons. A known subtotal, successful supplement or elapsed notebook time is not complete cost. |

## Recovery, continuation, and a fresh run are different

**Recovery** reconciles the same operation with its existing reservations, state and immutable receipts. An uncertain physical request is never automatically dispatched again.

Repeat the original request unchanged after an interrupted initialization. Native registration and edit submission appear only after a complete private write. Pre-Maker can recover a matching initial `.part` prefix only before dispatch, with no unrelated output. Preserve private directories and fragments. An existing reservation or an unidentified attempt requires its original evidence.

**Continuation** explicitly selects an authenticated completed endpoint and starts one new episode with its unchanged rules and the appropriate fresh namespace/counters. It does not pretend the earlier episode never happened.

**A fresh run** starts from the declared accepted input under a new authorized scope. It is not a way to discard an inconvenient result, missing observation, or failed attempt. Preserve failures and report actual completion/closure independently.

When seeking help, provide the route/action, software identity, error category, sanitized path layout, and relevant status/receipt filenames. Keep credentials, private request/source payloads and personal operational links out of public issue reports.
