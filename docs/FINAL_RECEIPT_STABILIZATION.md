# Final receipt stabilization: Windows handoff

## Release status

The reviewed deployment baseline is `58276b7cbdec44eb0655a437ec16f27492004679` on `fix/remove-automatic-quality-inspection`. The stabilization branch is `fix/final-receipt-stabilization`. The exact local three-defect runtime commit is `e893e8fd390f910dd3f3c81f2abee072546b58f7`, with Git tree `f0701fd699f7709f1417bc4f562d8da184681edc`. The last verified published branch HEAD is `f8f0e00d9b323b2633d877ee6e8688bf48d95b0b`. The finalized handoff commit directly follows the local runtime commit and contains documentation only. In a checkout that contains the finalized local branch, `git rev-parse fix/final-receipt-stabilization` identifies the exact handoff HEAD. The local branch is unpublished and the Windows installation remains at the deployed baseline. Publication is stopped. The previous durable local history backup is preserved. The commands below use the existing local Git objects when the owner is authorized to perform Windows acceptance.

**Acceptance candidate.** The Windows owner reported `BROWSER_ACCEPTANCE_OK` for previously published HEAD `56cf793b636e8fcc922dfc9602485d152d13cc28`, including three Chromium trials with zero automatic `/quality` requests, refresh 333–339 ms, editor opening 929–944 ms and correction save 4530–4579 ms. The independent Claude Sonnet review returned `CHANGES_REQUESTED`. That initial remediation is recorded below for continuity. The final Windows follow-up identified three further release-blocking defects, addressed in the dedicated final remediation section. The installed Windows baseline remains `58276b7cbdec44eb0655a437ec16f27492004679`. Verify the new pinned runtime using the existing synthetic Windows and Claudex gates before installing or integrating it. No new browser or Claude network attempt was made in the sandbox because the previous environment restrictions remain documented.

The owner's actual private PDF and installation were not accessed. The synthetic baseline reproduced an asymmetric pair for which the missing-number row had a matching extracted receipt number while duplicate review returned no candidate. The existing evidence gate refused known-number rows, and the subsequent offer check expected both rows to have missing-number tokens. This establishes a synthetic defect, but the specific production validation blocker still needs confirmation. Other protections can legitimately prevent consolidation.

Synthetic PDFs also reproduced quantity 1 and 2 selected ahead of a labelled monetary donation total, and visual Hebrew extraction order missing the total. The updated extractor considers complete, labelled currency totals across the supported readers, gives grand totals priority, and requires review for ambiguous quantity tables. The historical diagnostic adds sanitized verified-total discrepancy and uncertain/quantity-like evidence counts. Generic newly recognized totals are available for new intake and operator review. The existing table-specific parser revision mechanism retains its prior scope.

The editor uses existing indexed publications, source hashes, the account catalog and Delta or MANUAL intake, correction history, operational lock, and matched publication recovery set. Each manual field decision records its before/after value, source SHA, extracted value and timestamp. Verified extraction is identified separately. Date movement updates both annual source and COMBINED workbooks, with dated Section 46 revalidation and portal findings rechecked when relevant receipt evidence changes. For the supported same-account asymmetric pair, the explicit comparison supports fill-and-archive, fill-and-keep-distinct and cancellation. The Review screen links to the same comparison by stable publication IDs. Protected and cross-account matches remain visible with original PDF access and a reason for further review.


## Prior Claude review remediation (9204fae)

- Accept the explicitly enumerated Delta stages `published` and `published_recheck` in the published editor, focused duplicate review and historical correction guard. A synthetic real Delta ingestion with unknown eligibility reproduced the rejection and now exercises editing, number completion, review approval, FULL and Delta persistence. The exact 2025 production validation blocker remains unestablished.
- A correction that creates a possible duplicate now opens the focused comparison after the approved field save. The comparison displays both source PDFs and the proposed surviving row. The operator can archive the duplicate, confirm distinct donations or close the comparison without changing the saved donations. Compatible amount/date and number corrections must have source-bound field history and freshly verified, consistent PDF identities. Prior distinct, O/C, donor and reporting evidence remains protected. Automatic matching retains the existing override protections. Archive ownership and field history follow the existing matched publication workflow.
- Current monetary evidence excludes aggregate donation totals, including annual and cumulative qualifiers in logical and visual Hebrew order. Conflicting current monetary evidence requires review. Line-item grand totals and genuine 1 NIS donations remain covered.
- Cross-account correction preflight honors valid MANUAL exclusions and checks all remaining possible matches. A distinct decision applies to its recorded publication pair. Unverified indexed matches remain protected.
- Cross-year preflight checks both COMBINED names, existing publication provenance, durable publication intent and required contributors before source writes. Concurrent changes and failures that can be discovered only during actual publication still use the existing fail-closed marker and matched recovery set. The full transaction still performs its own publication validation.
- `explicit_amount_verified` remains part of catalog evidence. Processing or correction requires a matched runtime, data and settings rollback.

The runtime files changed by this remediation relative to `56cf793b636e8fcc922dfc9602485d152d13cc28` are `src/combined_report.py`, `src/delta_reconcile.py`, `src/historical_review.py`, `src/published_edit.py`, `src/receipt_metadata_extractor.py` and `ui.js`. The direct upgrade from the deployed baseline includes the executable application files listed in the copy manifest below.

## Exact application files

All paths are relative to the installed `app` directory. SHA-256 values are calculated from the exact Git blob bytes. The release metadata inventory is included for verification. `src/published_edit.py` is new and has no baseline file hash.

| File | Deployed SHA-256 | Candidate SHA-256 |
|---|---|---|
| `.gitignore` | `b1c850af4af65249f03f788609b8dfae376be9fc400dc47ae8d52bacc76fc85d` | `91821ebab69515a216f95f8b6b776bfc000095e487541daf2f018178082a535c` |
| `RELEASE_FILES.txt` | `e0a3d7b34a38c48ffbfb4487790d2d2835a27638bf667855286b6363713c52ca` | `d7816da0c4f0e2b58fd77f1035ea165375b3028f07a4c1e1b2ca371a03cee213` |
| `src/combined_report.py` | `f33e0646fe4e813f3bb24fd5088e5c176077c67997b8d74388dcf2a398857655` | `cfd3b7c37534d933b37d0b67da3939a31b6793b6102554f0a09700af3bfbe034` |
| `src/delta_reconcile.py` | `34c845bba1e6a9b32c39c6c1459111b2ace55d96533334e1fbfe153021e8164a` | `d0e1a3d0075b2f8490e153646e82151543fe5ea1afd5d67df82c9ebdd5334880` |
| `src/historical_review.py` | `2cb4c1ee4726ead6cb6dd5fd894baf54de31955c054cf6ceef6e628dcd2e02fe` | `87bac98622d684a6879e963f6905f5868fdc81118aa9ae439852fcfcb5e95bde` |
| `src/manual_receipts.py` | `9b8d1641ed54ae95644e52acf64298b92b109d72b3e614cb81dc4033b393fd2b` | `72ca8cdecd8cd5c5b5e82129d95e674a4342de17ade14d920b86bae6664de470` |
| `src/published_edit.py` | absent | `b592dfc43a97fcce36c2284b2420b2cd0aab1f62ade143a5136892f01e2efef4` |
| `src/receipt_metadata_extractor.py` | `e70e63434f251b38c6f308b55c7af2b6fe44f712efdb64e31fb442f2c40d7e9e` | `9c5c87445df7f66e06e71a326d1c4ec6b06270059409ada0d9f712f7161ce847` |
| `src/report_layout.py` | `9782941d5f4b063ddb7410a43c37f80e26cc2e4f378bcc9904fc81c040e033d9` | `75cda7414a7cc4edce69c287bf15f99b6c24c0e62636f3f368e2115b1b674c1c` |
| `src/reporting.py` | `6cd1d20f5b55be9f762482fa068639ed71e68994dc50fd4a4e633fa194269542` | `c300341843c1ca38efc9f1bb335f9dad5daa507206aee9b680839dc38b7c7e09` |
| `src/sync_state.py` | `16b1f7a8e0a54e6f1aa2ec7b778be47b68549e01e4e77fd8174b4e44c2a049f5` | `623305515976a9eb4a6a57390e858506b2b49c5093928faef170fb3edba06cb1` |
| `src/sync_workbook.py` | `f5d123ac3442a33f515967289a58144ae0c9c6eb26d0f56b4f3e5fe2c6fe62e7` | `d418ccba082d4fd17596ffbed31289f4200d096e075b5413861ff56079b64ee2` |
| `ui.js` | `4309a111a390c31a0775c742e3e586c6c67f8863aa989813dd4caab62c55f753` | `f30b379628c4b1b3349e15f3e06f550dbaba2577fd2cf3a4b0fc81144f69520e` |
| `web_ui.py` | `829c82e153e0668fd88c8110a691b7ad3cb1158a2f506b5741a7d6c75f53de76` | `86410cd0a3760bfd9eefa78a2b886a6b6ae66da13bb5cd4178e645b3fa08c37e` |

## Prepare the in-place update

Run the following in PowerShell from a separate local Git checkout containing the pinned runtime and finalized handoff. The current local-only preparation is complete before any owner-side installation. On the owner's Windows account `$app` resolves to the installed `DonationReceiptsLive\app` under Local AppData. Wait for the existing daily run to finish, work between scheduled executions, close Excel, close the browser tabs and stop the existing local UI server. Record the active data folder, application folder, port, configured accounts and next scheduled run from Installation details. Leave the scheduled task enabled or disabled as it was.

```powershell
$ErrorActionPreference = 'Stop'
$app = Join-Path $env:LOCALAPPDATA 'DonationReceiptsLive\app'
if (-not (Test-Path -LiteralPath (Join-Path $app 'start.cmd'))) { throw 'Installed app not found' }
$base = '58276b7cbdec44eb0655a437ec16f27492004679'
$runtimeCommit = 'e893e8fd390f910dd3f3c81f2abee072546b58f7'
$runtimeFiles = @(
    @{ Path = 'src\combined_report.py'; Before = 'f33e0646fe4e813f3bb24fd5088e5c176077c67997b8d74388dcf2a398857655'; After = 'cfd3b7c37534d933b37d0b67da3939a31b6793b6102554f0a09700af3bfbe034' }
    @{ Path = 'src\delta_reconcile.py'; Before = '34c845bba1e6a9b32c39c6c1459111b2ace55d96533334e1fbfe153021e8164a'; After = 'd0e1a3d0075b2f8490e153646e82151543fe5ea1afd5d67df82c9ebdd5334880' }
    @{ Path = 'src\historical_review.py'; Before = '2cb4c1ee4726ead6cb6dd5fd894baf54de31955c054cf6ceef6e628dcd2e02fe'; After = '87bac98622d684a6879e963f6905f5868fdc81118aa9ae439852fcfcb5e95bde' }
    @{ Path = 'src\manual_receipts.py'; Before = '9b8d1641ed54ae95644e52acf64298b92b109d72b3e614cb81dc4033b393fd2b'; After = '72ca8cdecd8cd5c5b5e82129d95e674a4342de17ade14d920b86bae6664de470' }
    @{ Path = 'src\published_edit.py'; Before = $null; After = 'b592dfc43a97fcce36c2284b2420b2cd0aab1f62ade143a5136892f01e2efef4' }
    @{ Path = 'src\receipt_metadata_extractor.py'; Before = 'e70e63434f251b38c6f308b55c7af2b6fe44f712efdb64e31fb442f2c40d7e9e'; After = '9c5c87445df7f66e06e71a326d1c4ec6b06270059409ada0d9f712f7161ce847' }
    @{ Path = 'src\report_layout.py'; Before = '9782941d5f4b063ddb7410a43c37f80e26cc2e4f378bcc9904fc81c040e033d9'; After = '75cda7414a7cc4edce69c287bf15f99b6c24c0e62636f3f368e2115b1b674c1c' }
    @{ Path = 'src\reporting.py'; Before = '6cd1d20f5b55be9f762482fa068639ed71e68994dc50fd4a4e633fa194269542'; After = 'c300341843c1ca38efc9f1bb335f9dad5daa507206aee9b680839dc38b7c7e09' }
    @{ Path = 'src\sync_state.py'; Before = '16b1f7a8e0a54e6f1aa2ec7b778be47b68549e01e4e77fd8174b4e44c2a049f5'; After = '623305515976a9eb4a6a57390e858506b2b49c5093928faef170fb3edba06cb1' }
    @{ Path = 'src\sync_workbook.py'; Before = 'f5d123ac3442a33f515967289a58144ae0c9c6eb26d0f56b4f3e5fe2c6fe62e7'; After = 'd418ccba082d4fd17596ffbed31289f4200d096e075b5413861ff56079b64ee2' }
    @{ Path = 'ui.js'; Before = '4309a111a390c31a0775c742e3e586c6c67f8863aa989813dd4caab62c55f753'; After = 'f30b379628c4b1b3349e15f3e06f550dbaba2577fd2cf3a4b0fc81144f69520e' }
    @{ Path = 'web_ui.py'; Before = '829c82e153e0668fd88c8110a691b7ad3cb1158a2f506b5741a7d6c75f53de76'; After = '86410cd0a3760bfd9eefa78a2b886a6b6ae66da13bb5cd4178e645b3fa08c37e' }
)
git cat-file -e "$runtimeCommit^{commit}"
if ($LASTEXITCODE -ne 0) { throw 'Pinned commit not found' }
git merge-base --is-ancestor $base $runtimeCommit
if ($LASTEXITCODE -ne 0) { throw 'Unexpected runtime ancestry' }
$stage = Join-Path $env:TEMP ('receipt-stabilization-' + [guid]::NewGuid().ToString('N'))
$zip = "$stage.zip"
$archivePaths = @($runtimeFiles | ForEach-Object { 'ui/' + ($_.Path -replace '\\','/') })
git archive --format=zip "--output=$zip" $runtimeCommit @archivePaths
if ($LASTEXITCODE -ne 0) { throw 'Archive failed' }
Expand-Archive -LiteralPath $zip -DestinationPath $stage -ErrorAction Stop
function Assert-ReceiptHash([string]$Path, [string]$Expected) {
    if (-not $Expected) {
        if (Test-Path -LiteralPath $Path) { throw "Expected absent file: $Path" }
    } elseif (-not (Test-Path -LiteralPath $Path -PathType Leaf) -or
              (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash -ne $Expected) {
        throw "SHA-256 verification failed: $Path"
    }
}
foreach ($file in $runtimeFiles) {
    Assert-ReceiptHash (Join-Path $app $file.Path) $file.Before
    Assert-ReceiptHash (Join-Path "$stage\ui" $file.Path) $file.After
}
```

The in-place copy updates the 12 executable application paths in the copy manifest. The hash table also includes two package inventory files for repository verification. Verify the baseline hashes of all copied paths before continuing. A mismatch means the installed files differ from the supplied deployed baseline and must be investigated before replacement.

## Backup and apply

Keep the backup in a private local location outside the active data folder. Supply the data folder recorded from Installation details when prompted. The backups contain the original executable files, active receipt/report/catalog data and installation settings. The receipt files remain private and should never be committed to Git.

```powershell
$data = (Resolve-Path -LiteralPath (Read-Host 'Active data folder from Installation details')).Path
$settings = Join-Path $env:LOCALAPPDATA 'DonationReceiptsUI'
$backup = Join-Path $env:USERPROFILE ('DonationReceipts-backup-' + [guid]::NewGuid().ToString('N'))
function Get-ReceiptTreeInventory([string]$Root) {
    $folder = Get-Item -LiteralPath $Root -Force -ErrorAction Stop
    if (-not $folder.PSIsContainer -or ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid recovery directory' }
    $prefix = $folder.FullName.TrimEnd([char[]]'\/') + [IO.Path]::DirectorySeparatorChar
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push($folder.FullName)
    $entries = while ($pending.Count) {
        foreach ($item in Get-ChildItem -LiteralPath ($pending.Pop()) -Force -ErrorAction Stop) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point requires separate backup' }
            $relative = $item.FullName.Substring($prefix.Length)
            if ($item.PSIsContainer) {
                [pscustomobject]@{ Path = $relative; Kind = 'directory'; SHA256 = $null }
                $pending.Push($item.FullName)
            } else {
                [pscustomobject]@{ Path = $relative; Kind = 'file'; SHA256 = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash }
            }
        }
    }
    $entries | Sort-Object Path
}
function Assert-ReceiptTreeInventory([string]$Root, $Expected) {
    if ($null -eq $Expected -or $Expected -isnot [array]) { throw 'Missing or invalid directory inventory' }
    $actual = @(Get-ReceiptTreeInventory $Root)
    $expectedJson = ConvertTo-Json -InputObject $Expected -Compress -Depth 4
    $actualJson = ConvertTo-Json -InputObject $actual -Compress -Depth 4
    if ($actualJson -cne $expectedJson) { throw "Recovery tree verification failed: $Root" }
}
function Assert-BackupTree([string]$Source, [string]$Destination) {
    Assert-ReceiptTreeInventory $Destination @(Get-ReceiptTreeInventory $Source)
}
function Assert-SeparateRecoveryPaths([string[]]$Paths) {
    $normalized = @($Paths | ForEach-Object { [IO.Path]::GetFullPath($_).TrimEnd([char[]]'\/') })
    $separator = [IO.Path]::DirectorySeparatorChar
    for ($i = 0; $i -lt $normalized.Count; $i++) {
        for ($j = $i + 1; $j -lt $normalized.Count; $j++) {
            $left = $normalized[$i]; $right = $normalized[$j]
            if ($left -eq $right -or $left.StartsWith($right + $separator, [StringComparison]::OrdinalIgnoreCase) -or $right.StartsWith($left + $separator, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Application, settings, data and backup must be separate directories'
            }
        }
    }
}
Assert-SeparateRecoveryPaths @($app, $settings, $data, $backup)
New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
foreach ($file in $runtimeFiles) {
    if ($file.Before) {
        $destination = Join-Path "$backup\app" $file.Path
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
        Copy-Item -LiteralPath (Join-Path $app $file.Path) -Destination $destination -ErrorAction Stop
        Assert-ReceiptHash $destination $file.Before
    }
}
$runtimeFiles | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $backup 'runtime-manifest.json') -Encoding UTF8
robocopy $data (Join-Path $backup 'data') /E /XJ /COPY:DAT /DCOPY:DAT /R:1 /W:1
if ($LASTEXITCODE -ge 8) { throw 'Data backup failed' }
if (Test-Path -LiteralPath $settings) {
    robocopy $settings (Join-Path $backup 'settings') /E /XJ /COPY:DAT /DCOPY:DAT /R:1 /W:1
    if ($LASTEXITCODE -ge 8) { throw 'Settings backup failed' }
}
Assert-BackupTree $data (Join-Path $backup 'data')
$settingsPresent = Test-Path -LiteralPath $settings -PathType Container
if ($settingsPresent) { Assert-BackupTree $settings (Join-Path $backup 'settings') }
$recovery = [pscustomobject]@{
    Version = 1; Base = $base; Runtime = $runtimeCommit
    AppPath = $app; DataPath = $data; SettingsPath = $settings
    DataEntries = @(Get-ReceiptTreeInventory (Join-Path $backup 'data'))
    SettingsPresent = [bool]$settingsPresent
    SettingsEntries = @(if ($settingsPresent) { Get-ReceiptTreeInventory (Join-Path $backup 'settings') })
}
ConvertTo-Json -InputObject $recovery -Depth 6 | Set-Content -LiteralPath (Join-Path $backup 'recovery-manifest.json') -Encoding UTF8
Write-Host "Verified application backups and private data backup: $backup"
function Restore-ReceiptApp {
    foreach ($file in $runtimeFiles) {
        $destination = Join-Path $app $file.Path
        if ($file.Before) {
            $source = Join-Path "$backup\app" $file.Path
            Assert-ReceiptHash $source $file.Before
            Copy-Item -LiteralPath $source -Destination $destination -Force -ErrorAction Stop
            Assert-ReceiptHash $destination $file.Before
        } elseif (Test-Path -LiteralPath $destination) {
            Remove-Item -LiteralPath $destination -ErrorAction Stop
        }
    }
}
try {
    foreach ($file in $runtimeFiles) {
        Assert-ReceiptHash (Join-Path $app $file.Path) $file.Before
        Copy-Item -LiteralPath (Join-Path "$stage\ui" $file.Path) -Destination (Join-Path $app $file.Path) -Force -ErrorAction Stop
    }
    foreach ($file in $runtimeFiles) {
        Assert-ReceiptHash (Join-Path $app $file.Path) $file.After
    }
} catch {
    Restore-ReceiptApp
    throw
}
Write-Host 'All installed runtime hashes match the pinned candidate.'
```

After the browser and review gates are cleared and the owner chooses to install, start the existing `start.cmd` and hard-refresh the browser. The installed app, data path, accounts, port, virtual environment and existing daily schedule remain the installation's configured values. A correction should present a local backup identifier after successful publication.

## Rollback and recovery

A full rollback restores the matched runtime, data and settings backup together. The newer catalog can contain fields the baseline cannot deserialize. Close the application and Excel and wait for scheduled execution to be idle. Use the exact backup created by the upgrade procedure above, including its runtime and recovery manifests. Preserve the newer data and settings separately. The following is a complete procedure in a new Windows PowerShell session. It validates the exact 12 paths and hashes, baseline absence, and both backup trees before moving or restoring anything. A backup without the verified recovery inventory needs separate review before rollback.

```powershell
$ErrorActionPreference = 'Stop'
$app = Join-Path $env:LOCALAPPDATA 'DonationReceiptsLive\app'
$settings = Join-Path $env:LOCALAPPDATA 'DonationReceiptsUI'
$data = (Resolve-Path -LiteralPath (Read-Host 'Previously recorded active data folder')).Path
$backup = (Resolve-Path -LiteralPath (Read-Host 'Verified upgrade backup folder')).Path
$base = '58276b7cbdec44eb0655a437ec16f27492004679'
$runtimeCommit = 'e893e8fd390f910dd3f3c81f2abee072546b58f7'
$expectedRuntimeFiles = @(
    @{ Path = 'src\combined_report.py'; Before = 'f33e0646fe4e813f3bb24fd5088e5c176077c67997b8d74388dcf2a398857655'; After = 'cfd3b7c37534d933b37d0b67da3939a31b6793b6102554f0a09700af3bfbe034' }
    @{ Path = 'src\delta_reconcile.py'; Before = '34c845bba1e6a9b32c39c6c1459111b2ace55d96533334e1fbfe153021e8164a'; After = 'd0e1a3d0075b2f8490e153646e82151543fe5ea1afd5d67df82c9ebdd5334880' }
    @{ Path = 'src\historical_review.py'; Before = '2cb4c1ee4726ead6cb6dd5fd894baf54de31955c054cf6ceef6e628dcd2e02fe'; After = '87bac98622d684a6879e963f6905f5868fdc81118aa9ae439852fcfcb5e95bde' }
    @{ Path = 'src\manual_receipts.py'; Before = '9b8d1641ed54ae95644e52acf64298b92b109d72b3e614cb81dc4033b393fd2b'; After = '72ca8cdecd8cd5c5b5e82129d95e674a4342de17ade14d920b86bae6664de470' }
    @{ Path = 'src\published_edit.py'; Before = $null; After = 'b592dfc43a97fcce36c2284b2420b2cd0aab1f62ade143a5136892f01e2efef4' }
    @{ Path = 'src\receipt_metadata_extractor.py'; Before = 'e70e63434f251b38c6f308b55c7af2b6fe44f712efdb64e31fb442f2c40d7e9e'; After = '9c5c87445df7f66e06e71a326d1c4ec6b06270059409ada0d9f712f7161ce847' }
    @{ Path = 'src\report_layout.py'; Before = '9782941d5f4b063ddb7410a43c37f80e26cc2e4f378bcc9904fc81c040e033d9'; After = '75cda7414a7cc4edce69c287bf15f99b6c24c0e62636f3f368e2115b1b674c1c' }
    @{ Path = 'src\reporting.py'; Before = '6cd1d20f5b55be9f762482fa068639ed71e68994dc50fd4a4e633fa194269542'; After = 'c300341843c1ca38efc9f1bb335f9dad5daa507206aee9b680839dc38b7c7e09' }
    @{ Path = 'src\sync_state.py'; Before = '16b1f7a8e0a54e6f1aa2ec7b778be47b68549e01e4e77fd8174b4e44c2a049f5'; After = '623305515976a9eb4a6a57390e858506b2b49c5093928faef170fb3edba06cb1' }
    @{ Path = 'src\sync_workbook.py'; Before = 'f5d123ac3442a33f515967289a58144ae0c9c6eb26d0f56b4f3e5fe2c6fe62e7'; After = 'd418ccba082d4fd17596ffbed31289f4200d096e075b5413861ff56079b64ee2' }
    @{ Path = 'ui.js'; Before = '4309a111a390c31a0775c742e3e586c6c67f8863aa989813dd4caab62c55f753'; After = 'f30b379628c4b1b3349e15f3e06f550dbaba2577fd2cf3a4b0fc81144f69520e' }
    @{ Path = 'web_ui.py'; Before = '829c82e153e0668fd88c8110a691b7ad3cb1158a2f506b5741a7d6c75f53de76'; After = '86410cd0a3760bfd9eefa78a2b886a6b6ae66da13bb5cd4178e645b3fa08c37e' }
)
function Assert-ReceiptHash([string]$Path, [string]$Expected) {
    if (-not $Expected) {
        if (Test-Path -LiteralPath $Path) { throw "Expected absent file: $Path" }
    } elseif (-not (Test-Path -LiteralPath $Path -PathType Leaf) -or
              (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash -ne $Expected) {
        throw "SHA-256 verification failed: $Path"
    }
}
function Get-ReceiptTreeInventory([string]$Root) {
    $folder = Get-Item -LiteralPath $Root -Force -ErrorAction Stop
    if (-not $folder.PSIsContainer -or ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid recovery directory' }
    $prefix = $folder.FullName.TrimEnd([char[]]'\/') + [IO.Path]::DirectorySeparatorChar
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push($folder.FullName)
    $entries = while ($pending.Count) {
        foreach ($item in Get-ChildItem -LiteralPath ($pending.Pop()) -Force -ErrorAction Stop) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point requires separate backup' }
            $relative = $item.FullName.Substring($prefix.Length)
            if ($item.PSIsContainer) {
                [pscustomobject]@{ Path = $relative; Kind = 'directory'; SHA256 = $null }
                $pending.Push($item.FullName)
            } else {
                [pscustomobject]@{ Path = $relative; Kind = 'file'; SHA256 = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash }
            }
        }
    }
    $entries | Sort-Object Path
}
function Assert-ReceiptTreeInventory([string]$Root, $Expected) {
    if ($null -eq $Expected -or $Expected -isnot [array]) { throw 'Missing or invalid directory inventory' }
    $actual = @(Get-ReceiptTreeInventory $Root)
    $expectedJson = ConvertTo-Json -InputObject $Expected -Compress -Depth 4
    $actualJson = ConvertTo-Json -InputObject $actual -Compress -Depth 4
    if ($actualJson -cne $expectedJson) { throw "Recovery tree verification failed: $Root" }
}
function Assert-BackupTree([string]$Source, [string]$Destination) {
    Assert-ReceiptTreeInventory $Destination @(Get-ReceiptTreeInventory $Source)
}
function Assert-SeparateRecoveryPaths([string[]]$Paths) {
    $normalized = @($Paths | ForEach-Object { [IO.Path]::GetFullPath($_).TrimEnd([char[]]'\/') })
    $separator = [IO.Path]::DirectorySeparatorChar
    for ($i = 0; $i -lt $normalized.Count; $i++) {
        for ($j = $i + 1; $j -lt $normalized.Count; $j++) {
            $left = $normalized[$i]; $right = $normalized[$j]
            if ($left -eq $right -or $left.StartsWith($right + $separator, [StringComparison]::OrdinalIgnoreCase) -or $right.StartsWith($left + $separator, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Application, settings, data and backup must be separate directories'
            }
        }
    }
}
Assert-SeparateRecoveryPaths @($app, $settings, $data, $backup)
foreach ($root in @($app, $data, $backup, (Join-Path $backup 'app'), (Join-Path $backup 'app\src'))) {
    $item = Get-Item -LiteralPath $root -Force -ErrorAction Stop
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid recovery root' }
}
# Windows PowerShell 5.1 emits a JSON array as one object. Assign it first,
# then explicitly enumerate the assigned value, independent of that behavior.
$parsedRuntime = ConvertFrom-Json -InputObject (Get-Content -Raw -LiteralPath (Join-Path $backup 'runtime-manifest.json'))
$runtimeFiles = @(foreach ($file in $parsedRuntime) { $file })
if ($runtimeFiles.Count -ne 12 -or $expectedRuntimeFiles.Count -ne 12) { throw 'Expected exactly 12 runtime files' }
$seen = @{}
foreach ($file in $runtimeFiles) {
    if ($file -isnot [pscustomobject] -or -not $file.PSObject.Properties['Path'] -or -not $file.PSObject.Properties['Before'] -or -not $file.PSObject.Properties['After'] -or $file.Path -isnot [string]) { throw 'Invalid runtime manifest entry' }
    if ($seen.ContainsKey($file.Path)) { throw 'Duplicate runtime file' }
    $seen[$file.Path] = $true
    $expected = @($expectedRuntimeFiles | Where-Object { $_.Path -ceq $file.Path })
    if ($expected.Count -ne 1) { throw 'Unexpected runtime file' }
    if ($file.After -isnot [string] -or $file.After -notmatch '^[0-9a-f]{64}$' -or $file.After -ne $expected[0].After) { throw 'Invalid target runtime hash' }
    if ($null -eq $expected[0].Before) {
        if ($null -ne $file.Before) { throw 'Expected absent baseline file' }
    } elseif ($file.Before -isnot [string] -or $file.Before -notmatch '^[0-9a-f]{64}$' -or $file.Before -ne $expected[0].Before) { throw 'Invalid baseline runtime hash' }
    $saved = Join-Path (Join-Path $backup 'app') $file.Path
    if (Test-Path -LiteralPath $saved) {
        $item = Get-Item -LiteralPath $saved -Force -ErrorAction Stop
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid backup application file' }
    }
    Assert-ReceiptHash $saved $file.Before
    $destination = Join-Path $app $file.Path
    $parent = Get-Item -LiteralPath (Split-Path -Parent $destination) -Force -ErrorAction Stop
    if (-not $parent.PSIsContainer -or ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid application file parent' }
    if (Test-Path -LiteralPath $destination) {
        $item = Get-Item -LiteralPath $destination -Force -ErrorAction Stop
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid application file destination' }
    }
}
$recovery = ConvertFrom-Json -InputObject (Get-Content -Raw -LiteralPath (Join-Path $backup 'recovery-manifest.json'))
if ($recovery.Version -ne 1 -or $recovery.Base -ne $base -or $recovery.Runtime -ne $runtimeCommit -or $recovery.AppPath -ne $app -or $recovery.DataPath -ne $data -or $recovery.SettingsPath -ne $settings -or $recovery.SettingsPresent -isnot [bool]) { throw 'Recovery manifest does not match this installation and runtime' }
if (Test-Path -LiteralPath $settings) {
    $item = Get-Item -LiteralPath $settings -Force -ErrorAction Stop
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid active settings directory' }
}
Assert-ReceiptTreeInventory (Join-Path $backup 'data') $recovery.DataEntries
if ($recovery.SettingsPresent) {
    Assert-ReceiptTreeInventory (Join-Path $backup 'settings') $recovery.SettingsEntries
} elseif ($recovery.SettingsEntries -isnot [array] -or $recovery.SettingsEntries.Count -ne 0 -or (Test-Path -LiteralPath (Join-Path $backup 'settings'))) {
    throw 'Expected absent settings backup'
}
# All recovery inputs passed. Preserve the current trees before restoration.
$preservedData = $data.TrimEnd('\') + '-before-rollback-' + [guid]::NewGuid().ToString('N')
Move-Item -LiteralPath $data -Destination $preservedData -ErrorAction Stop
robocopy (Join-Path $backup 'data') $data /E /XJ /COPY:DAT /DCOPY:DAT /R:1 /W:1
if ($LASTEXITCODE -ge 8) { throw 'Data restore failed; keep preserved data and do not start the app' }
Assert-ReceiptTreeInventory $data $recovery.DataEntries
if (Test-Path -LiteralPath $settings) {
    Move-Item -LiteralPath $settings -Destination ($settings + '-before-rollback-' + [guid]::NewGuid().ToString('N')) -ErrorAction Stop
}
if ($recovery.SettingsPresent) {
    robocopy (Join-Path $backup 'settings') $settings /E /XJ /COPY:DAT /DCOPY:DAT /R:1 /W:1
    if ($LASTEXITCODE -ge 8) { throw 'Settings restore failed' }
    Assert-ReceiptTreeInventory $settings $recovery.SettingsEntries
} elseif (Test-Path -LiteralPath $settings) { throw 'Expected absent restored settings' }
foreach ($file in $runtimeFiles) {
    $destination = Join-Path $app $file.Path
    if ($file.Before) {
        Copy-Item -LiteralPath (Join-Path (Join-Path $backup 'app') $file.Path) -Destination $destination -Force -ErrorAction Stop
    } elseif (Test-Path -LiteralPath $destination) {
        Remove-Item -LiteralPath $destination -ErrorAction Stop
    }
    Assert-ReceiptHash $destination $file.Before
}
Write-Host 'Verified matched baseline runtime, data and settings; newer trees preserved.'
```

An interrupted receipt correction creates `runtime\users\local\delta-repair-pending.json` inside the active data folder. It identifies a matched snapshot under `runtime\users\local\report-backups\delta`. Inspect the marker and that snapshot's `snapshot.json`; it lists relative paths and SHA-256 values, with `null` denoting a path that did not exist before the correction. Keep the app and scheduled process idle. Preserve a private backup of the interrupted state, verify every stored file against the manifest, restore the entire matched set to the corresponding paths inside the active data folder, and remove only those transaction-created paths marked `null`. Confirm all restored hashes and the expected absence of the `null` paths before removing the repair marker. Resume the app only after the entire set is restored. The regression test simulates interruption after account publication, verifies the fail-closed marker and restores the complete snapshot to the pre-correction total.

For a matched repair snapshot, the following PowerShell verifies the entire set before restoring any file. It saves the affected current files and marker to a new private sibling recovery folder, then restores the exact matched files. Run only with the affected application and scheduled execution idle, with the active `$data` path and the `Assert-ReceiptHash` function from the preceding procedure defined in the session. The matched-snapshot recovery is a separate operation from a full upgrade rollback.

```powershell
$runtime = Join-Path $data 'runtime\users\local'
$marker = Join-Path $runtime 'delta-repair-pending.json'
$repair = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
if ($repair.snapshot -notmatch '^[a-f0-9]{32}$') { throw 'Invalid repair marker' }
$matched = Join-Path (Join-Path $runtime 'report-backups\delta') $repair.snapshot
$snapshot = Get-Content -LiteralPath (Join-Path $matched 'snapshot.json') -Raw | ConvertFrom-Json
$restoreRoot = Join-Path $env:USERPROFILE ('Receipt-interrupted-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $restoreRoot -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath $marker -Destination $restoreRoot -ErrorAction Stop
$operations = foreach ($item in $snapshot.files.PSObject.Properties) {
    $relative = $item.Name -replace '/', '\'
    if ([IO.Path]::IsPathRooted($relative) -or ($relative -split '\\') -contains '..') { throw 'Invalid snapshot path' }
    $destination = Join-Path $data $relative
    $source = Join-Path $matched $relative
    if ($item.Value) { Assert-ReceiptHash $source $item.Value }
    if (Test-Path -LiteralPath $destination -PathType Leaf) {
        $preserve = Join-Path $restoreRoot $relative
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $preserve) | Out-Null
        Copy-Item -LiteralPath $destination -Destination $preserve -ErrorAction Stop
        Assert-ReceiptHash $preserve (Get-FileHash -Algorithm SHA256 -LiteralPath $destination).Hash
    }
    [PSCustomObject]@{Destination=$destination; Source=$source; Hash=$item.Value}
}
foreach ($operation in $operations) {
    if ($operation.Hash) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $operation.Destination) | Out-Null
        Copy-Item -LiteralPath $operation.Source -Destination $operation.Destination -Force -ErrorAction Stop
    } elseif (Test-Path -LiteralPath $operation.Destination) {
        Remove-Item -LiteralPath $operation.Destination -ErrorAction Stop
    }
}
foreach ($operation in $operations) { Assert-ReceiptHash $operation.Destination $operation.Hash }
Remove-Item -LiteralPath $marker -ErrorAction Stop
```

## Windows UI acceptance checklist

Use a disposable synthetic installation or a private copy of the data for mutation tests. The owner's original PDF case is a separate owner-side validation.

- Cold and warm start, refresh, navigate the seven annual years, change filters, open a source PDF and return. Capture Chromium Network requests and verify zero automatic `/quality` requests. Verify normal browsing remains responsive.
- Open a healthy receipt with a published amount of 1 and compare the PDF. Correct to 500. Confirm the amount alone receives `הוזן ידנית` for a manual override, the right totals update in the account/COMBINED, and the PDF is unchanged. Try using a verified extracted value separately.
- Correct a missing or incorrect receipt number, including leading zeros. Cancel once and verify the report version, totals and review counts remain unchanged. Reopen an old preview after another change and confirm it is rejected.
- In a synthetic ingestion with unknown Section 46 eligibility, edit a `published_recheck` receipt, complete its number and review a duplicate. Repeat FULL and Delta. Confirm that an unpublished, rejected or pending source remains protected.
- Correct a 1 NIS receipt to the same verified 500 NIS donation as a second receipt, including a combined amount and number save. Compare both PDFs from the immediate offer or Review screen. Cancel the comparison and verify both rows remain with the approved correction. Explicitly archive once, repeat with confirmed distinct donations, and confirm source history, account/COMBINED totals, simulator and export survive FULL and Delta. Test a conflicting source and stale preview.
- Correct an unrelated receipt while an unresolved duplicate remains visible. From both the receipt and Review screens compare both PDFs of a missing/known pair, preview the survivor, explicitly choose fill-and-archive, and verify the pending alert is removed immediately. Repeat with the separate-donation outcome and verify both donations and the decision survive. A protected cross-account or original/copy pair should explain the required further review and leave the records intact.
- Correct the donation date within a year, then across a year boundary in the disposable copy. Confirm both affected reports and monthly/annual totals. Change the organization and verify eligibility reflects evidence for the new organization/date. Confirm portal verification requires review after changing reporting or donor evidence.
- Edit a MANUAL and an account-2 receipt, verify account/COMBINED and export/simulator totals, restart the app and repeat FULL and Delta with synthetic providers or the offline fixture. Check that the private review history and corrections persist. For multi-source and protected donations, review the listed sources and explanations.
- Verify 2026 CONTENT_REISSUE and strict O/C behavior with the existing synthetic regression fixture. Verify the read-only historical diagnostic provides only year/account counts, and the data hashes are unchanged. Run `& "$app\.venv\Scripts\python.exe" -B -m src.delta_reconcile --historical` from `$app` only when intentionally auditing this private installation.
- Validate the 2027 year selector, new-year empty view, synthetic 2027 intake and a late 2026 donation. Check both accounts, MANUAL, COMBINED, potential-receipt handling and the scheduled run's configuration. Use the controlled-clock regression tests for rollover and retain the actual Windows system clock. Confirm the native Windows scheduler's next run and existing account settings on the owner machine.

## Chromium and regression evidence

The pinned deployed baseline's previous browser timings are documented in [the deployed handoff](https://github.com/Ouriel91/donation-receipts/blob/58276b7cbdec44eb0655a437ec16f27492004679/docs/RECEIPT_CORRECTION_UPGRADE.md). The previous pinned runtime passed the owner's three Windows Chromium trials. Repeat the cold/warm, seven-year navigation, refresh, editor, save, Review screen and duplicate-comparison timing comparison for the remediated runtime. The existing profile runner now includes Review and duplicate comparison, and it retains its isolated seven-year fixture and request counter. It can be run from the candidate checkout with a separate exact-base checkout and the same expendable synthetic installation:

```powershell
$python = 'C:\Path\To\TestVenv\Scripts\python.exe'
$baseCheckout = 'C:\Path\To\ExactDeployedCheckout'
$profileData = Join-Path $env:TEMP ('receipt-profile-' + [guid]::NewGuid().ToString('N'))
$profileSettings = Join-Path $env:TEMP ('receipt-profile-settings-' + [guid]::NewGuid().ToString('N'))
& $python ui-tests/profile_receipt_ui.py seed $baseCheckout $profileData $profileSettings
node ui-tests/profile_receipt_ui.cjs $baseCheckout $profileData $python 3
node ui-tests/profile_receipt_ui.cjs . $profileData $python 3
```

The test environment needs the existing Python dependencies and Playwright Core with Chromium as for the deployed profiler. The profiler restores the disposable generated data after each trial, and requires its specific synthetic marker.

The supplemental in-process dispatcher journey used the same restored seven-year synthetic installation without a browser. Each number is one measured trial in seconds. Both versions made zero PDF reads during the ordinary published view journey. The candidate's focused duplicate-only preview was timed after the final focused-preview refinement.

| Dispatcher step | Deployed base | Candidate |
|---|---:|---:|
| Import and first 155-row view | 4.276 | 4.175 |
| Warm view | 1.039 | 0.983 |
| Seven-year navigation, median | 0.741 | 0.680 |
| Refresh | 0.980 | 1.001 |
| Open missing-number editor | 3.157 | 2.263 |
| Preview proposed correction | included in legacy save | 3.422 |
| Save correction | 14.657 | 13.982 |
| View containing Review entries | 1.052 | 1.079 |
| Focused duplicate comparison preview | 3.445 | 3.442 |
| PDF reads during ordinary views | 0 | 0 |

The ordinary published view uses one metadata read per active row. The duplicate-only preview presents the selected source evidence before running the account-wide archive preflight on explicit approval. The extra proposed-correction request binds validation and the user's choice to the save. These timings describe Python dispatch and workbook I/O only. The timings in this historical table precede the Claude remediation. Run the pinned Windows profile for the new runtime.

- Deployed UI suite: 178 passed, six failed. Final candidate UI suite: 196 passed, the identical six failed. Three additional focused product regressions were run separately. They are `test_worker_status_and_corrupt_history`, `test_installed_patterns[browser]`, `test_history_and_status`, `test_shortcut_refuses_overwrite`, `test_loopback_rejects_other_installation`, and `test_manual_endpoint`. Three require Windows facilities/environment and three hit the sandbox socket restriction. The failure names were reproduced on the exact deployed Git base.
- The repository-root legacy-source receipt, payment-layout, MANUAL and Delta suite had 246 passes and one skip on both versions. The supplemental application-runtime suite explicitly imported `ui/src` modules and includes the credit tests. Both the exact deployed base and the candidate had 247 passes, one skip, seven passing subtests, the same existing assertion failure (`test_offline_recovery_resolves_both_queues_and_combines_exactly_once`), and the same existing fixture setup error (`test_product_delta_refreshes_all_affected_review_sheets`). The assertion expects an exact dictionary without the additional COMBINED metrics; the older coordination fixture expects a provider helper absent in the UI runtime.
- Focused parser, correction and reporting suite: 59 passed. Six final edge scenarios passed after the recovery marker and ownership refinements, 29 correction/reporting tests passed after ordinary view optimization, and both focused pair scenarios passed after the candidate-only preview refinement. Three additional tests passed for logical multi-source editing, correction while an unrelated duplicate stays unresolved, and revalidation of a previously approved donation after a date move. The eligible-amount correction also passed actual exported workbook and simulator-basis verification. The read-only diagnostic detected the synthetic published/extracted amount mismatch, and left the source PDF and report bytes unchanged. The real PDF FULL, Delta, MANUAL and controlled 2027 tests passed, including the new 2027 and late 2026 intake, account-2 and MANUAL totals.
- Git Guard index scan, history scan and 69-case guard suite passed. The source pin additions are exact path and SHA-256 for individually checked code/schema literals and synthetic test data. All existing historical and secret scanning remains enabled. The PowerShell blocks parsed successfully using the existing PowerShell parser, and the runtime archive matched the pinned blob hashes.
- The previous owner Windows browser acceptance is recorded above. The remediated runtime has no new Windows acceptance yet. The installed baseline remains unchanged.

MAIN integration remains gated on independent Claude review, hosted privacy CI, fresh Chromium timings with zero automatic `/quality` calls, and the owner's Windows acceptance checklist for the remediated runtime. The candidate branch is isolated from MAIN and publication does not change the Windows installation.


## Prior remediation verification (9204fae)

| Verification | Result |
|---|---|
| High-blocker red tests on `56cf793` | 5 failed as expected (real Delta stage and four corrected pair cases) |
| Medium/low red tests | 4 reproduced failures (two cumulative readers, MANUAL exclusion, partial cross-year publication) |
| Focused stabilization Python suite | 45 passed |
| Final evidence protection rerun | 9 passed |
| Broader product UI Python suite | 170 passed, 50 deselected (focused suite and previously documented Windows/browser restrictions) |
| O/C, 2026 reissue, heading regressions | 82 passed, 1 skipped (Chromium) |
| Supplemental UI-runtime Python suite | 409 passed, 1 skipped, 6 failed, 1 setup error |
| Exact `56cf793` rerun of the 7 supplemental non-passes | The identical 6 failures and setup error reproduced |
| Git Guard regression suite | 81 passed |
| Index, history and pre-commit hook | Passed; the existing paths and exact SHA-256 pins are retained |

The supplemental non-passes concern three root delivery imports missing from the packaged UI runtime, two pre-existing COMBINED response dictionary mismatches, and two tests requiring a legacy potential-receipts provider function absent from the UI runtime. The exact pre-remediation rerun used the same `pythonpath=ui .` setting. The 45 focused cases include actual synthetic Delta ingestion, manually corrected duplicate review and distinct persistence, cancellation/stale previews, matched interrupted publication recovery, export/simulator totals, aggregate totals in both PDF readers, cross-account exclusion/distinct guards, cross-year missing contributors and malformed COMBINED provenance, and the 2027/late-2026 intake regression. The last evidence-protection adjustment was rerun against all nine relevant pair cases. No private data or Gmail was used.

## Bounded Windows follow-up remediation

- B1. Focused duplicate comparison validates the full source-bound field ledger, including previous number fills. It rejects conflicting correction chains, unrelated decisions, source/queue discrepancies and protected donor, reporting and O/C evidence. Corrected rows can be selected as the survivor even if their original publication order differs.
- H1. The comparison includes both verified PDF links, published and extracted values, manual corrections, remaining discrepancies and the proposed survivor. The recurring wrong extraction can be explained by its source-bound manual correction. The operator compares both PDFs and explicitly confirms receipt and donor identity before choosing archive or distinct. The decision history records `manual_confirmation`; the field history retains `manual_entry` or `verified_extraction`. Cancellation makes no changes. Automatic matching continues to require independent verification and excludes manual field corrections from generic reissue matching.
- B2. Historical amount exclusion requires cumulative or previous-period context. Plural donation totals, annual membership descriptions and ordinary current totals remain eligible as monetary evidence. An unqualified competing total with a different amount is ambiguous.
- Third-donation protection. A correction introducing a different potential duplicate remains reviewable even when another pair was explicitly confirmed distinct. Cross-account correction rejects the new match. The existing COMBINED component implementation still uses a per-publication distinct flag in its cross-account grouping; this pre-existing limitation can cause a cross-account duplicate to remain unresolved in COMBINED outside the correction workflow. No combined-report redesign was included.

The Windows operator must verify the final runtime before installation. In the explicit comparison of a manually corrected 500 NIS receipt (whose extractor still reports 1), review both source PDFs, confirm the donation/receipt and donor identity, inspect the corrected survivor and choose archive or distinct. Repeat FULL and Delta on the synthetic fixture. For a genuine conflicting donor, review both sources and leave unresolved. The fixture also tests correction of organization name and registration number, donor name, legacy number fills and three-donation review.

## Prior local verification (ed8b445)

| Check | Result |
|---|---|
| Final focused stabilization suite | 72 passed |
| Corrected duplicate, legacy fill, organization and donor, and third-donation targeted rerun | 20 passed |
| Monetary evidence, both readers and publication targeted rerun | 35 passed |
| Asymmetric, legacy fill and third-donation targeted rerun | 5 passed |
| Updated historical review product regression | 1 passed |
| Broader UI suite (before final historical review adjustment) | 177 passed, 6 failed, 1 deselected |
| Supplemental application runtime suite | 775 passed, 15 failed, 1 setup error |
| Exact original HEAD rerun of supplemental non-passes | Same 15 failures and setup error |
| Git Guard and privacy regressions | 81 passed |

The targeted reruns overlap the 72 focused cases. The historical review product regression that failed in the broader UI run passed after the adjustment. The five other UI failures concern the documented Windows facilities or sandbox socket restrictions. The supplemental runtime non-passes reproduced on the exact original HEAD and concern older layout and identifier expectations, missing delivery imports, filename-fallback expectations, COMBINED response behavior and absent provider fixture helpers. The prior runtime had not undergone a fresh Windows or Claude review at the time of these local results. Neither Chromium nor Claude was retried in the restricted environment. The existing cross-account COMBINED limitation is documented above.

The local publication audit is recorded in [FINAL_RECEIPT_PUBLICATION_AUDIT.md](FINAL_RECEIPT_PUBLICATION_AUDIT.md).

## Final three-defect remediation

- The complete fresh-session rollback explicitly enumerates the assigned JSON manifest result, validates the pinned set of 12 unique paths and exact baseline/target hashes including the absent baseline file, and checks the matched data and settings inventories before moving or restoring anything. Upgrade backups now include a matched recovery inventory, including the original settings-presence flag and installation paths. Native Windows PowerShell 5.1 is required for acceptance; the Linux simulation of non-enumeration is a separate local check.
- A validated source-bound manual correction supersedes an unreliable fresh extraction of the corrected field. Changed and missing extraction results are kept for display. Missing independently labelled receipt-number proof is allowed only for a manually corrected source number, and explicit contradictory receipt-number evidence still blocks comparison. Donor, reporting and strict original/copy protections remain in force. The operator compares both PDFs and explicitly confirms donation identity before archiving; distinct or unresolved outcomes remain available. The archive is recorded as manual confirmation.
- A total explicitly qualified as annual is aggregate evidence. Plain current donation totals and annual membership descriptions paired with current totals remain eligible. A lone annual-qualified total does not establish a current receipt amount; the prior annual-only fixture remains in the matrix with that corrected expectation. The previous annual-total-with-current-donation ambiguity fixture is retained and now expects the current amount. Both readers, logical and visual order, actual synthetic FULL and Delta intake, genuine small donations and conflicting current amounts are covered.

Reproductions on the previous runtime: the regression expansion failed four changed/missing amount cases and the missing receipt-number proof case, while the explicitly labelled conflict stayed protected. An exact-previous-runtime rerun of the expanded organization and registration cases failed both missing-fresh-field comparisons. All six annual-total reader/order cases failed. The PowerShell non-enumeration simulation produced a nested array with count one containing 12 files, which the previous nonempty-only check accepted. Native Windows PowerShell 5.1 was unavailable for reproduction.

| Final three-defect local verification | Result |
|---|---|
| Changed/missing extraction, unchanged result, receipt-number proof and protected date/identifier regressions | 16 passed (overlapping monetary cases) |
| Organization, registration and donor corrections, conflict controls and quantity/ambiguous evidence | 16 passed |
| Final logical/visual amount matrix, both readers and independent FULL/Delta intake | 26 passed |
| Cumulative and ambiguous evidence, legacy fill, published recheck and third-donation protection | 14 passed |
| Relevant reissue, O/C, abbreviated/legacy/COMPACT layouts, extractor, identifiers and deduplication suites | 337 passed, 1 browser case deselected |
| Git Guard and privacy regression tests | 81 passed |
| Local PowerShell parse and fresh-session rollback simulation | Passed; eight invalid recovery cases rejected before writes |
| Native Windows PowerShell 5.1 rollback and Windows Chromium | Pending |

The targeted suites overlap. The annual-only fixture is retained and now expects no verified current amount under the final annual-total contract; the final 26-case matrix passed after this expectation was aligned. The prior local verification tables document the earlier release history and pre-existing platform/runtime limitations. The current native acceptance procedure must be run in Windows PowerShell 5.1. No publication or external review was attempted for this runtime.

The Python and Chromium regression commands use the existing test environment and synthetic fixtures. Run from a separate checkout of the exact runtime commit, never the installed app directory. The pinned Git archive and hash checks above support a direct in-place upgrade of the installed baseline. The local hash check verified all 14 baseline/target inventory entries, both 12-file manifests and the exact runtime Git archive. Seven PowerShell blocks and the native acceptance script parsed successfully. A disposable Linux PowerShell simulation using non-enumerating JSON output and a local copy substitute rejected all eight corrupt or malformed backup cases before any mutation, and then restored all baseline hashes, data, settings and an empty directory while preserving the newer trees. Native Windows PowerShell 5.1 and actual Windows robocopy remain untested here. The owner must complete native Windows PowerShell 5.1 rollback acceptance and fresh Chromium acceptance before any installation. Native Windows acceptance, independent Claude review and hosted CI remain pending.

```powershell
$ErrorActionPreference = 'Stop'
$runtimeCommit = 'e893e8fd390f910dd3f3c81f2abee072546b58f7'
$deliveryHead = (git rev-parse fix/final-receipt-stabilization).Trim()
if ($LASTEXITCODE -ne 0 -or (git rev-parse "$deliveryHead^") -ne $runtimeCommit) { throw 'Missing local handoff commit' }
git diff --exit-code $runtimeCommit $deliveryHead -- ui ui-tests src/private_git_guard.py tests/test_reconciliation_privacy.py
if ($LASTEXITCODE -ne 0) { throw 'Unexpected runtime or test files in delivery HEAD' }
# Run in the finalized documentation checkout before detaching the runtime.
powershell.exe -NoProfile -NonInteractive -File ui-tests/test_windows_rollback.ps1
if ($LASTEXITCODE -ne 0) { throw 'Native Windows PowerShell 5.1 rollback acceptance failed' }
git switch --detach $runtimeCommit
if ($LASTEXITCODE -ne 0 -or (git rev-parse HEAD) -ne $runtimeCommit) { throw 'Unexpected runtime commit' }
$python = 'C:\Path\To\ExistingTestVenv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:RECEIPT_BROWSER = '1'
$testRoot = Join-Path $env:TEMP ('receipt-remediation-tests-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testRoot -ErrorAction Stop | Out-Null
& $python -m pytest -q -p no:cacheprovider -o 'pythonpath=ui .' --basetemp (Join-Path $testRoot 'focused') ui-tests/test_final_receipt_stabilization.py
if ($LASTEXITCODE -ne 0) { throw 'Focused regression failed' }
& $python -m pytest -q -p no:cacheprovider -o 'pythonpath=ui .' --basetemp (Join-Path $testRoot 'reissue') ui-tests/test_delta_reissue.py ui-tests/test_delta_reissue_product.py ui-tests/test_abbreviated_receipt.py -k 'not browser'
if ($LASTEXITCODE -ne 0) { throw 'Reissue regression failed' }
& $python -m pytest -q -p no:cacheprovider -o 'pythonpath=ui .' --basetemp (Join-Path $testRoot 'layouts') tests/test_rivhit_compact_total.py tests/test_table_amount_release.py tests/test_legacy_receipt_layout.py tests/test_receipt_metadata_extractor.py tests/test_receipt_deduplication.py tests/test_receipt_identifier_evidence.py
if ($LASTEXITCODE -ne 0) { throw 'Amount layout regression failed' }
& $python -m pytest -q -p no:cacheprovider --basetemp (Join-Path $testRoot 'guard') tests/test_private_git_guard.py tests/test_reconciliation_privacy.py
if ($LASTEXITCODE -ne 0) { throw 'Privacy regression failed' }
& $python -m src.private_git_guard --repo . --history
if ($LASTEXITCODE -ne 0) { throw 'Git Guard history failed' }
& $python -m pytest -q -p no:cacheprovider --basetemp (Join-Path $testRoot 'browser') 'ui-tests/test_delta_reissue_product.py::test_installed_patterns[browser]'
if ($LASTEXITCODE -ne 0) { throw 'Real Chromium acceptance failed' }
node ui-tests/browser.cjs
if ($LASTEXITCODE -ne 0) { throw 'Responsive UI test failed' }
```

Run the three-trial comparison in the Chromium section using the same pinned runtime and the exact deployed baseline checkout. Each trial must record zero automatic `/quality` calls. The correction browser test also checks that ordinary view and status requests do not read PDFs. Record the refresh, editor, correction save and Review timings.

After separate authorization for independent review, follow `docs/CLAUDE_WORKFLOW.md` with Claude Sonnet in the existing Claudex review environment. Use a clean source-only checkout and the exact reviewed parent and runtime commit. The review prompt below uses the existing restricted review command and makes no changes to the runner or its authentication.

```powershell
git switch --detach $deliveryHead
if ($LASTEXITCODE -ne 0 -or (git rev-parse HEAD) -ne $deliveryHead) { throw 'Unexpected documentation commit' }
$reviewPrompt = @'
Independent Claude Sonnet review of fix/final-receipt-stabilization.
Reviewed parent: 7f06f48441d764906e66351962c03eaf250dab02
Remediated runtime: e893e8fd390f910dd3f3c81f2abee072546b58f7
Deployed baseline: 58276b7cbdec44eb0655a437ec16f27492004679
Read docs/RULES.md, docs/CLAUDE_WORKFLOW.md, the exact commit diff and surrounding code. Review only the final PowerShell 5.1 rollback, general source-bound manual correction evidence and annual-total findings, and the associated focused regressions. Inspect evidence-bound published_recheck workflow, explicit manual correction comparison/archive/distinct, original PDFs and field history, cumulative amounts, exclusions, pair-specific distinct decisions, cross-year preflight, recovery, and rollback schema compatibility. Examine Git Guard exact pins separately. Report concrete remaining defects and test limits with file and line. Review only. No real data, Gmail, external state changes or implementation.
'@
$reviewPrompt | claude -p --model sonnet --restricted --safe-mode --tools Read,Glob,Grep --permission-mode dontAsk --disallowedTools 'mcp__*' --strict-mcp-config --no-session-persistence
```
