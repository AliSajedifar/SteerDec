# Group six Java TYPEs into three services

Use SteerDec’s ordinary command-line tool to turn a small table of affinities into a grouping you can open. Each TYPE is a named Java class in this example. You supply the six names, their pairwise affinities and the desired count of three services. SteerDec’s fixed-K Maker constructor computes the memberships. The input contains no service assignments. [Example input](../../examples/shop-affinities.json) · [Constructor](../../components/ordinary/release/code/global_k62/construct.py)

## Run it on Windows

Start in a fresh copy of the **updated source tree**. Open PowerShell in the folder containing `tools/steerdec.py`, `config/routes.json` and `examples/shop-affinities.json`. Older source snapshots predate this example. If your copy came with a delivery receipt, match its archive SHA-256 before extraction.

The recipe was run on Windows 11 x64 with PowerShell 7.6.9 and CPython 3.11.9, accessible as `py -3.11`. You need a writable source copy and access to the three pinned Python packages and their dependencies through pip or its cache. A fresh virtual environment keeps the numerical libraries local to this copy. The example runs on CPU using the shipped ordinary source. It needs no Java checkout, Parser-B kit, model, credentials or GPU.

Paste the whole block into that PowerShell window. It creates a new output directory, reads back the result, checks every input name has exactly one owner, and checks that all three services contain a TYPE.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
py -3.11 -m venv .venv
$python = (Resolve-Path .venv/Scripts/python.exe).Path
& $python -m pip install numpy==2.1.3 scipy==1.16.3 scikit-learn==1.6.1

$check = & $python -B -m steerdec inspect maker | ConvertFrom-Json
"Maker source: $($check.declared_manifest_check); missing external placements: $($check.missing_external_assets.Count)"
$inputFile = 'examples/shop-affinities.json'
$out = New-Item -ItemType Directory -Path ("quickstart-" + [guid]::NewGuid().ToString("N"))
$resultFile = Join-Path $out.FullName 'grouping.json'
& $python -B -m steerdec construct --input $inputFile --output $resultFile

$spec = Get-Content -Raw $inputFile | ConvertFrom-Json
$result = Get-Content -Raw $resultFile | ConvertFrom-Json
$members = @($result.services | ForEach-Object { $_.entities })
if ($members.Count -ne $spec.types.Count -or
    @($members | Sort-Object -Unique).Count -ne $members.Count -or
    (Compare-Object ($spec.types | Sort-Object) ($members | Sort-Object)) -or
    $result.services.Count -ne $spec.service_count -or
    @($result.services | Where-Object { $_.entities.Count -eq 0 }).Count) {
    throw 'Incomplete grouping'
}
$result.services | ForEach-Object { "$($_.id)  $($_.entities -join ', ')" }
"Saved grouping: $resultFile"
```

With the source-only copy, the inspection printed `Maker source: PASS; missing external placements: 26`. Full Maker verification requires the three pinned assets, 22 withheld source/metadata placements and the historical tokenizer reference. The constructor uses the verified, shipped source. The constructor completed and the reader printed the following memberships.

```text
S01  shop.billing.Invoice, shop.billing.Payment
S02  shop.orders.Cart, shop.orders.Order
S03  shop.shipping.Label, shop.shipping.Shipment
```

The input gives Cart and Order the strongest affinity (9). They land in S02. Invoice and Payment land in S01, and the two shipping TYPEs in S03. Each service ID names one group in this run. The final `Saved grouping` line gives the absolute path. After closing PowerShell, open `quickstart-<id>/grouping.json` under the source copy in a text editor. Its `services` array records all six owners. Its `input_sha256` and `maker_manifest_sha256` identify the example bytes and the registered Maker source.

## Use your own project

For another fixed-K example, copy the JSON and change `$inputFile`. Keep both square matrices in exactly the order of `types`. Use distinct names, a whole-number `service_count` from 3 through the number of TYPEs, a symmetric nonnegative affinity with zero diagonal, and symmetric source-cosine values in [0, 1]. The shop matrices are authored teaching data. A real Java workflow derives its source evidence, affinities and K upstream and seals the resulting ownership.

| What you already have | How to get a project result |
|---|---|
| A clean, supported Java checkout | Supply its exact commit and production roots, the pinned Parser-B kit, JDK and Maven paths to `run ordinary -- run`. That composite prepares the source, runs Maker and binds the ordinary native Optimizer. Read the resulting endpoint with the compatible ordinary report reader. [Raw Java workflow](USAGE.md#raw-java-input) |
| An accepted Parser-B bundle | Keep the descriptor, manifest, consumer, facts and source capsules together. Set `STEERDEC_DESCRIPTOR`, `STEERDEC_RUN_ROOT` and `STEERDEC_PROVIDER_CACHE` in the worked configuration. Run `maker` and require a complete one-subject seal. Pass the subject directory through `report maker-parent`, then `report run-state`. Open `final-partition.json` after exporting from `native/OPTIMIZER_RESULT_STATE.json`. Preserve its referenced input and ancestry. [Prepared workflow with commands](USAGE.md#prepared-maker-to-native-workflow) |
| An accepted bundle **and** your own complete grouping | Use `partition catalog` for the project’s exact TYPE IDs, or `convert-fqn` for an unambiguous complete FQN mapping. Then `validate`, `admit` and `export` from the returned state. Validate the exported partition against the same descriptor. This provider-free path was exercised separately with a supplied project of 25 TYPEs in five services. The shop output uses example names and carries no authenticated project binding. [External partition workflow](USAGE.md#standard-external-partitions) |

The Java and prepared Maker/Optimizer workflows require the pinned Linux/Colab NVIDIA L4 runtime and model provisioning. Obtain the exact external assets from an authorized holder and install them with the mapped installer. The raw kit has its own manifest and acquisition requirements. The project records the expected hashes and build provenance. The exact qualified assets and assembled raw kit are owner-supplied. The Windows run above exercised the constructor, and the supplied-project check exercised deterministic admission and export. The scientific workflows are documented from the maintained implementation and retained evidence. [Provisioning](INSTALLATION.md#acquisition-and-build-provenance) · [Parser-B prerequisites](INSTALLATION.md#accepted-input-and-the-separate-raw-kit) · [Reading outputs](OUTPUTS.md)

## If the run stops

| Symptom | Next step |
|---|---|
| `py -3.11` fails, or an import such as `numpy` is missing | Check `py -3.11 --version`. Install CPython 3.11 with its Windows launcher if needed. Run the block in PowerShell 7 from the source root, using the venv interpreter for pip and the CLI. |
| `construct` is unknown or the shop JSON cannot be opened | Check for `steerdec/construct_grouping.py` and `examples/shop-affinities.json` next to the updated CLI in this source copy. |
| `inspect maker` succeeds and `check-assets maker` exits 2 | Run `& $python -B -m steerdec inspect maker` and read `missing_external_assets`. The constructor can use the verified source with these declared omissions. For full Maker execution, supply the listed files and repeat `check-assets maker` until it exits 0. GPU, model and accepted input still need separate checks. [Installation](INSTALLATION.md#external-assets) |
| A manifest or present member changed | Restore the matching distributed component from its verified delivery and repeat inspection. |
| The output file already exists | Choose a fresh output name or rerun the block to get a new `quickstart-<id>`. The writer preserves an existing result. |
