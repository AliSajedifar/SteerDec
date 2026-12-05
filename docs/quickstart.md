# Quickstart: group six Java classes into three services

The shop example gives SteerDec six class names and a score for how closely each pair belongs together. You ask for three services. The constructor returns the membership of each service, with every class assigned once. It runs on CPU using the files in this repository. [Shop input](../examples/shop-affinities.json)

## Run it on Windows

Open PowerShell in the repository root, the directory containing `examples/` and `steerdec/`. Create a Python 3.11 environment and install the three numerical dependencies.

```powershell
py -3.11 -m venv .venv
$python = ".venv/Scripts/python.exe"
& $python -m pip install numpy==2.1.3 scipy==1.16.3 scikit-learn==1.6.1
```

Run the constructor and open its output.

```powershell
& $python -B -m steerdec construct --input examples/shop-affinities.json --output grouping.json
Get-Content -Raw grouping.json
```

## Run it on Linux or macOS

From the extracted source root, use Python 3.11 or 3.12. The example below uses Python 3.12.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install numpy==2.1.3 scipy==1.16.3 scikit-learn==1.6.1
.venv/bin/python -B -m steerdec construct --input examples/shop-affinities.json --output grouping.json
```

Open `grouping.json` in your editor. Use a fresh output filename if you run the example again.

## Read the grouping

In `grouping.json`, the `services` array lists the classes assigned to each service. Here is the expected membership.

| Service | Classes |
| --- | --- |
| S01 | `shop.billing.Invoice`, `shop.billing.Payment` |
| S02 | `shop.orders.Cart`, `shop.orders.Order` |
| S03 | `shop.shipping.Label`, `shop.shipping.Shipment` |

Cart and Order have the strongest input affinity (9) and share S02. To explore another grouping, copy the [example JSON](../examples/shop-affinities.json), change a pair of scores symmetrically and choose a fresh output filename. For user instructions such as keeping classes together or pinning a class to a service, see the [steering walkthrough](steering.md).

### Optional ownership check

With PowerShell still open, this checks that every input name appears exactly once and that all three services are occupied.

```powershell
$inputTypes = (Get-Content -Raw examples/shop-affinities.json | ConvertFrom-Json).types
$services = (Get-Content -Raw grouping.json | ConvertFrom-Json).services
$members = @($services | ForEach-Object { $_.entities })
if ($services.Count -ne 3 -or @($services | Where-Object { $_.entities.Count -eq 0 }).Count -gt 0 -or
    $members.Count -ne $inputTypes.Count -or @(Compare-Object ($inputTypes | Sort-Object) ($members | Sort-Object)).Count -gt 0) {
    throw 'Unexpected service membership'
}
```

## Use your own project

For another fixed-K example, copy the JSON and pass its new path to `--input`. Keep both square matrices in exactly the order of `types`. Use distinct names, a whole-number `service_count` from 3 through the number of TYPEs, a symmetric nonnegative affinity with zero diagonal, and symmetric source-cosine values in [0, 1]. The shop matrices are authored teaching data. A real Java workflow derives its source evidence, affinities and K upstream and seals the resulting ownership.

| What you already have | How to get a project result |
|---|---|
| A clean, supported Java checkout | Supply its exact commit and production roots, the pinned Parser-B kit, JDK and Maven paths to `run ordinary -- run`. That composite prepares the source, runs Maker and binds the ordinary native Optimizer. Read the resulting endpoint with the compatible ordinary report reader. [Raw Java workflow](workflows.md#raw-java-input) |
| An accepted Parser-B bundle | Keep the descriptor, manifest, consumer, facts and source capsules together. Set `STEERDEC_DESCRIPTOR`, `STEERDEC_RUN_ROOT` and `STEERDEC_PROVIDER_CACHE` in the worked configuration. Run `maker` and require a complete one-subject seal. Pass the subject directory through `report maker-parent`, then `report run-state`. Open `final-partition.json` after exporting from `native/OPTIMIZER_RESULT_STATE.json`. Preserve its referenced input and ancestry. [Prepared workflow with commands](workflows.md#prepared-maker-to-native-workflow) |
| An accepted bundle **and** your own complete grouping | Use `partition catalog` for the project’s exact TYPE IDs, or `convert-fqn` for an unambiguous complete FQN mapping. Then `validate`, `admit` and `export` from the returned state. Validate the exported partition against the same descriptor. This provider-free path was exercised separately with a supplied project of 25 TYPEs in five services. The shop output uses example names and carries no authenticated project binding. [External partition workflow](workflows.md#standard-external-partitions) |

The Java and prepared Maker/Optimizer workflows require the pinned Linux/Colab NVIDIA L4 runtime and model provisioning. Obtain the exact external assets from an authorized holder and install them with the mapped installer. The raw kit has its own manifest and acquisition requirements. The project records the expected hashes and build provenance. The exact qualified assets and assembled raw kit are owner-supplied. The Windows run above exercised the constructor, and the supplied-project check exercised deterministic admission and export. The scientific workflows are documented from the maintained implementation and retained evidence. [Provisioning](installation.md#acquisition-and-build-provenance) · [Parser-B prerequisites](installation.md#accepted-input-and-the-separate-raw-kit) · [Reading outputs](outputs.md)

## If the run stops

| Symptom | Next step |
|---|---|
| `py -3.11` fails, or an import such as `numpy` is missing | Check `py -3.11 --version`. Install CPython 3.11 with its Windows launcher if needed. Run the block in PowerShell 7 from the source root, using the venv interpreter for pip and the CLI. |
| `construct` is unknown or the shop JSON cannot be opened | Check for `steerdec/construct_grouping.py` and `examples/shop-affinities.json` next to the updated CLI in this source copy. |
| `inspect maker` succeeds and `check-assets maker` exits 2 | Run `& $python -B -m steerdec inspect maker` and read `missing_external_assets`. The constructor can use the verified source with these declared omissions. For full Maker execution, supply the listed files and repeat `check-assets maker` until it exits 0. GPU, model and accepted input still need separate checks. [Installation](installation.md#external-assets) |
| A manifest or present member changed | Restore the matching distributed component from its verified delivery and repeat inspection. |
| The output file already exists | Choose a fresh filename for `--output`. The writer preserves an existing result. |
