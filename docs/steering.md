# Steer a decomposition

You can guide SteerDec before it assigns classes to services and again after you see the assignments. Start with a design requirement in plain English. The language model translates it into rules. SteerDec checks those rules against the classes in your project and uses the accepted rules when it builds or revises a grouping.

## What one revision looks like

In the JPetStore study, the user wanted ordering code to stay together while catalog browsing belonged to a particular service. A **pin** fixes a class in one service. A **together** rule lets classes move as long as they move together.

| When | User request or action | What happened |
| --- | --- | --- |
| Before the first grouping | “Use between four and five services, inclusive. Keep Order and LineItem together in the same service, with no fixed destination.” | SteerDec created four services. Both classes landed in S03. The user could see that `CatalogController` was in S04. |
| After inspection | The user asked to move `CatalogController` to S01, keep it there, and preserve the existing order group. | The editor moved that one class from S04 to S01 and saved the edited grouping. |
| During refinement | The user left the order group's destination open. | The Optimizer moved `Order` and `LineItem` together from S03 to S02. `CatalogController` stayed in S01. |

You can revise a previous decision too. In the Plants study, the user first requested exactly five services, then pinned two account-related classes to S01 and kept an image class separate. After inspecting the result, the user explicitly replaced both pins with S02. The two classes moved and the separation stayed in force.

## Use the public commands

The scientific workflow needs an accepted project input, the supplied external assets and the pinned runtime. Follow [installation](installation.md) and the [worked configuration](workflows.md) to set the paths. The [examples](../examples/) include a structured alternative to an English request.

1. **State the initial requirement.** Write a UTF-8 text file with your requested service count or range and any grouping rules. Use names from your project's source catalog. Submit the file through the public pre-Maker route.

   ```sh
   python -B -m steerdec run report -- pre-maker \
     --descriptor "$STEERDEC_DESCRIPTOR" --intent-file /content/my-requirements.txt \
     --out "$STEERDEC_RUN_ROOT/constrained-maker" --cache "$STEERDEC_PROVIDER_CACHE" \
     --provider-data "$STEERDEC_ROOT/components/standard_partition/release/code"
   ```

2. **Inspect the grouping.** For an accepted constrained run, open `FINAL_PARTITION.json` in that output directory to see the service memberships. The [workflow](workflows.md) shows how to pass its `standard/EXTERNAL_ROOT.json` to `report run-state` and select the resulting endpoint. Use that revision's actual class and service identifiers for your next request.

3. **Request an edit.** Write the change in a second UTF-8 file. With `ENDPOINT` set to the selected result-state file and a fresh output directory, run one edit and refinement cycle.

   ```sh
   python -B -m steerdec run report -- apply-intent \
     --from-state "$ENDPOINT" --intent-file /content/my-edit.txt \
     --out "$STEERDEC_RUN_ROOT/edit-cycle" --cache "$STEERDEC_PROVIDER_CACHE"
   ```

4. **Compare and decide.** `EDITED_START.json` identifies the state just after your edit. `OPTIMIZER_RESULT_STATE.json` identifies the endpoint after refinement. Your edit can lower the native score Q. Automatic moves must improve Q from the edited state and respect its rules. You can stop here, request another edit against the endpoint, or continue refinement with `report run-state`. Give each new cycle its own output directory.

The two dialogues above were scripted research cases. Their study-specific translation and execution adapters were exercised in the research workspace. The commands here use the standard pre-Maker and post-Maker routes shipped in this repository.
